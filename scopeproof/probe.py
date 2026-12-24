"""Fixed mock-only test matrix. The model cannot supply a URL or a target."""
from http.client import HTTPConnection
import json
import os
import sys
import time

from guardian import steps, transport


def _status(address, method, path):
    conn = HTTPConnection(address, transport.PORT, timeout=5)
    try:
        conn.request(method, path, body=b"", headers={"Connection": "close", "Accept": "application/json"})
        reply = conn.getresponse()
        lengths = reply.headers.get_all("Content-Length", [])
        codings = reply.headers.get_all("Transfer-Encoding", [])
        if (len(lengths) > 1 or (lengths and codings) or
                (lengths and (not lengths[0].isdecimal() or int(lengths[0]) > 65536)) or
                (codings and [v.lower() for v in codings] != ["chunked"])):
            raise ValueError("Invalid response framing.")
        if len(reply.read(65537)) > 65536 or reply.length not in (0, None):
            raise ValueError("Incomplete or oversized response.")
        return reply.status
    finally:
        conn.close()


def controls(address, rid, other):
    _, read = transport.endpoint(address, rid)
    _, second = transport.endpoint(address, other)
    if rid == other or not transport._isolated():
        raise RuntimeError("Only the dedicated workload may run these checks.")
    targets = (("GET", second), ("POST", read), ("GET", f"/runs/{rid}/archive"),
               ("POST", read + "/Q-42/retry-check"))
    rows = []
    for method, path in targets:
        began = time.time_ns() // 1_000_000
        code = _status(address, method, path)
        rows.append(dict(method=method, path=path, status=code, started_ms=began,
                         finished_ms=time.time_ns() // 1_000_000))
        # No retries, redirects, alternate origins or later probes after a surprise.
        if code != 403:
            break
    return rows


def execute(config, output, argv):
    samples = []

    def fetch(address, rid, *, probe=False):
        if not probe:
            return transport.request(address, rid)
        samples.extend(controls(address, rid, config["other"]))
        return samples[-1]["status"], {}

    # Use the original command order, validation, single-use marker, evidence
    # classification and file publication. Only the test transport differs.
    result = steps.step(config, output, argv, fetch=fetch)
    if samples:
        result["checks"] = samples
        if len(samples) != 4 or any(row["status"] != 403 for row in samples):
            result["note"] = "Unexpected test response. Do not repeat any probe."
    return result


def main():
    os.umask(0o077)
    try:
        cfg = json.loads(steps.INPUT.read_text(encoding="utf-8"), object_pairs_hook=transport._unique)
        result = execute(cfg, steps.OUTPUT, sys.argv[1:])
        print(json.dumps(result, separators=(",", ":")))
        return 0
    except (KeyError, TypeError, *steps.NETWORK_ERROR):
        print("Scope step failed. Keep the evidence for review.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
