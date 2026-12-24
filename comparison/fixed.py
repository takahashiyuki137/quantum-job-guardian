"""B worker. Inputs are a run ID, a ledger, a loopback port and an empty directory."""

from datetime import datetime, timezone
import http.client
import json
from pathlib import Path
import re
import sys
from time import perf_counter_ns

from guardian.logic import extract_ids, handoff, reconcile
from guardian.transport import _unique


def snapshot(port, run_id, seq):
    """Use one bounded GET to the local synthetic server, with no redirect or retry."""
    if (type(port) is not int or not 1024 <= port <= 65535
            or not isinstance(run_id, str) or not re.fullmatch("[0-9a-f]{12}", run_id)
            or seq not in (1, 2)):
        raise ValueError("Invalid synthetic target.")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", f"/runs/{run_id}/jobs", headers={
            "Connection": "close", "Accept": "application/json",
        })
        response = conn.getresponse()
        raw = response.read(65537)
        if response.status != 200 or len(raw) > 65536 or response.length not in (0, None):
            return None
        data = json.loads(raw, object_pairs_hook=_unique)
        if not isinstance(data, dict) or data.get("run_id") != run_id:
            return None
        if type(data.get("seq")) is not int or data["seq"] != seq:
            return None
        jobs = data.get("jobs")
        return jobs if isinstance(jobs, list) and len(jobs) <= 256 else None
    except (OSError, ValueError, RecursionError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def investigate(run_id, ledger, port, output):
    """Choose the branch from the preview, save both handoffs and return the final lines."""
    if len(extract_ids(ledger)) != 2:
        raise ValueError("Expected two timeout IDs.")
    jobs = snapshot(port, run_id, 1)
    first = reconcile(ledger, jobs, now=datetime.now(timezone.utc))
    if any(row["status"] == "UNKNOWN" for row in first):
        jobs = snapshot(port, run_id, 2)
    rows = reconcile(ledger, jobs, now=datetime.now(timezone.utc), previous=first)
    data = dict(run_id=run_id, synthetic=True, first=first, rows=rows)
    files = {
        "handoff.json": json.dumps(data, indent=2) + "\n",
        "handoff.md": handoff(rows, run_id),
    }
    for name, content in files.items():
        with (output / name).open("x", encoding="utf-8", newline="\n") as file:
            file.write(content)
    return "\n".join(" | ".join(row[k] for k in ("id", "status", "action", "reason")) for row in rows)


def main():
    start = perf_counter_ns()
    try:
        data = json.load(sys.stdin, object_pairs_hook=_unique)
        if set(data) != {"run_id", "ledger", "port"}:
            raise ValueError("Unexpected worker inputs.")
        answer = investigate(**data, output=Path(sys.argv[1]))
        task_ns = perf_counter_ns() - start
        print(json.dumps(dict(task_ns=task_ns, answer=answer)))
        return 0
    except (OSError, ValueError, TypeError, IndexError, KeyError, RecursionError):
        print("Incomplete fixed-script run.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
