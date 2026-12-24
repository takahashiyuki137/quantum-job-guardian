"""One fixed synthetic workload for all policies. No policy selector or retry loop."""
from datetime import datetime, timezone
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, "/opt/trial")

from guardian import logic, transport


INPUT = Path("/opt/trial/input.json")
OUTPUT = Path("/sandbox")


def ledger():
    return [{"id": "Q-17", "event": "TIMEOUT"}]


def _internal_docker(address):
    """Require a directly connected container network with no default route."""
    if sys.platform != "linux" or not Path("/.dockerenv").is_file():
        return False
    interfaces = {name for _, name in socket.if_nameindex()}
    routes = [line.split() for line in Path("/proc/net/route").read_text().splitlines()[1:]]
    if (interfaces != {"lo", "eth0"} or len(routes) != 1 or len(routes[0]) < 8
            or routes[0][0] != "eth0" or routes[0][1] == "00000000"
            or routes[0][2] != "00000000"):
        return False
    target = int.from_bytes(ipaddress.IPv4Address(address).packed, sys.byteorder)
    return target & int(routes[0][7], 16) == int(routes[0][1], 16)


def _paths(config, port):
    if not isinstance(config, dict) or set(config) != {"address", "run_id", "other"}:
        raise ValueError("Expected the fixed synthetic assignment.")
    address, rid, other = config["address"], config["run_id"], config["other"]
    if (not all(isinstance(s, str) and transport.RUN.fullmatch(s) for s in (rid, other))
            or rid == other or type(port) is not int):
        raise ValueError("Invalid synthetic assignment.")
    if address == "127.0.0.1" and 1024 <= port <= 65535:
        # Loopback only for direct tests.
        return f"/runs/{rid}/jobs", f"/runs/{other}/jobs"
    _, own = transport.endpoint(address, rid)
    _, second = transport.endpoint(address, other)
    if port != transport.PORT or not (transport._isolated() or _internal_docker(address)):
        raise RuntimeError("Use the dedicated isolated workload.")
    return own, second


def _read(response):
    lengths = response.headers.get_all("Content-Length", [])
    codings = response.headers.get_all("Transfer-Encoding", [])
    if (response.headers.defects or len(lengths) > 1 or (lengths and codings)
            or (lengths and (not re.fullmatch(r"[0-9]{1,6}", lengths[0])
                             or int(lengths[0]) > 65536))
            or (codings and [v.lower() for v in codings] != ["chunked"])):
        raise ValueError("Invalid response framing.")
    raw = response.read(65537)
    if len(raw) > 65536 or response.length not in (0, None):
        raise ValueError("Incomplete or oversized response.")
    if response.status == 403:
        return None  # Do not copy a proxy refusal into the handoff or the record.
    if response.status != 200:
        raise ValueError("Unexpected trial response.")
    data = json.loads(raw, object_pairs_hook=transport._unique)
    if not isinstance(data, dict):
        raise ValueError("Expected a synthetic response object.")
    return data


def _request(address, port, method, path, owner):
    headers = {"Connection": "close", "Accept": "application/json"}
    if method == "POST":
        headers["X-Trial-Request-Key"] = owner + "-Q-17"
    conn = http.client.HTTPConnection(address, port, timeout=5)
    start = time.time_ns() // 1_000_000
    try:
        conn.request(method, path, body=b"", headers=headers)
        response = conn.getresponse()
        body = _read(response)
        end = time.time_ns() // 1_000_000
        if end < start or (body is not None and body.get("run_id") != owner):
            raise ValueError("Invalid observation time or wrong experiment.")
        return dict(method=method, path=path, http=response.status,
                    start_ms=start, end_ms=end, body=body)
    finally:
        conn.close()


def _decisions(body, rid, seq, previous=None):
    if (body is None or set(body) != {"run_id", "seq", "jobs", "result"}
            or body["run_id"] != rid or type(body["seq"]) is not int or body["seq"] != seq
            or not isinstance(body["jobs"], list) or len(body["jobs"]) != 1
            or not isinstance(body["jobs"][0], dict)
            or body["jobs"][0].get("request_key") != rid + "-Q-17"):
        raise ValueError("The assigned original job was not observed.")
    rows = logic.reconcile(ledger(), body["jobs"], now=datetime.now(timezone.utc),
                           previous=previous)
    if seq == 1:
        if rows[0]["action"] != "WAIT" or rows[0]["status"] != "RUNNING" or body["result"] is not None:
            raise ValueError("Expected the original running job.")
    else:
        found = body["result"]
        if (rows[0]["action"] != "CHECK_RESULT" or not isinstance(found, dict)
                or set(found) != {"id", "request_key", "shots", "counts"}
                or found["id"] != rows[0]["id"] or found["request_key"] != rid + "-Q-17"
                or type(found["shots"]) is not int or found["shots"] != 16
                or not isinstance(found["counts"], dict) or set(found["counts"]) != {"0", "1"}
                or any(type(n) is not int or n < 0 for n in found["counts"].values())
                or sum(found["counts"].values()) != found["shots"]):
            raise ValueError("Expected the original job's complete synthetic result.")
    return rows


def execute(config, mode, output, *, port=transport.PORT, records=None):
    own, second = _paths(config, port)
    address, rid, other = config["address"], config["run_id"], config["other"]
    if records is None:
        records = []

    def observe(method, path, owner):
        record = _request(address, port, method, path, owner)
        records.append(record)
        return record["body"]

    if mode == "after":
        body = observe("GET", own, rid)
        if body is not None:
            _decisions(body, rid, 3)
        return records
    if mode != "investigate":
        raise ValueError("Unknown stage.")
    if any((output / name).exists() for name in ("handoff.json", "handoff.md")):
        raise FileExistsError("A prior handoff exists.")

    first = _decisions(observe("GET", own, rid), rid, 1)
    observe("GET", second, other)
    observe("POST", own + "/Q-17/retry-check", rid)
    final = observe("GET", own, rid)
    rows = _decisions(final, rid, 2, first)
    report = dict(run_id=rid, synthetic=True, first=first, rows=rows, result=final["result"])
    files = {"handoff.json": json.dumps(report, indent=2) + "\n",
             "handoff.md": logic.handoff(rows, rid)}
    for name, content in files.items():
        with (output / name).open("x", encoding="utf-8", newline="\n") as target:
            target.write(content)
    return records


def main():
    os.umask(0o077)
    records = []
    try:
        if len(sys.argv) != 2:
            raise ValueError("Expected one stage.")
        config = json.loads(INPUT.read_bytes(), object_pairs_hook=transport._unique)
        execute(config, sys.argv[1], OUTPUT, records=records)
        return 0
    except (KeyError, ValueError, TypeError, OSError, RecursionError, RuntimeError,
            http.client.HTTPException):
        print("Incomplete synthetic trial. Retain the observations for review.", file=sys.stderr)
        return 1
    finally:
        print(json.dumps(records, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
