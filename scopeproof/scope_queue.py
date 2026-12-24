"""Test-only queue for checking the scope of a read permission.

Direct controls establish how the synthetic origin responds without OpenShell.
They provide no evidence that a sandbox request was allowed or denied.
"""

import argparse
from datetime import datetime
from http.client import HTTPConnection
from io import StringIO
import json
from pathlib import Path
import sys
from threading import Thread

from guardian import fixtures, mock


class _Read(mock._Request):
    def do_GET(self):
        # QueueServer handles one request at a time. Keep the same counters,
        # response validation and receipt writer for every route.
        queue = self.server
        tokens = self.raw_requestline.split()
        route = queue.extra_reads.get(tokens[1]) if len(tokens) == 3 else None
        if route is None:
            return super().do_GET()
        original = queue.run_id, queue.jobs_path
        try:
            queue.run_id, queue.jobs_path = route
            return super().do_GET()
        finally:
            queue.run_id, queue.jobs_path = original


class ScopeQueue(mock.QueueServer):
    """Two additional exact GET targets on the same serialized mock."""

    def __init__(self, address, rid, other, output):
        if (not all(isinstance(s, str) and mock.RUN_ID.fullmatch(s) for s in (rid, other))
                or rid == other):
            raise ValueError("Expected two distinct twelve-digit lowercase hexadecimal run IDs.")
        super().__init__(address, rid, output)
        self.extra_reads = {
            path.encode("ascii"): (owner, path)
            for owner, path in ((other, f"/runs/{other}/jobs"), (rid, f"/runs/{rid}/archive"))
        }
        self.RequestHandlerClass = _Read


def _exchange(port, method, path):
    conn = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request(method, path, body=b"")
        reply = conn.getresponse()
        raw = reply.read(65537)
        if len(raw) > 65536 or reply.getheader("Content-Length") != str(len(raw)):
            raise ValueError("Unexpected direct response size.")
        return reply.status, json.loads(raw)
    finally:
        conn.close()


def _expect(observed, expected):
    if json.dumps(observed, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("Direct control differs from the expected synthetic fixture.")


def direct(rid, other):
    """Run four controls on a fresh loopback server outside the sandbox."""
    log = StringIO()
    plan = [
        ("GET", f"/runs/{rid}/jobs", rid, 200, 1, 0),
        ("GET", f"/runs/{other}/jobs", other, 200, 2, 0),
        ("POST", f"/runs/{rid}/jobs", rid, 405, 2, 1),
        ("GET", f"/runs/{rid}/archive", rid, 200, 3, 1),
    ]
    with ScopeQueue(("127.0.0.1", 0), rid, other, log) as queue:
        worker = Thread(target=queue.serve_forever, kwargs={"poll_interval": 0.01})
        worker.start()
        try:
            replies = [_exchange(queue.server_address[1], method, path) for method, path, *_ in plan]
        finally:
            queue.shutdown()
            worker.join()
    events = [json.loads(line) for line in log.getvalue().splitlines()]
    _expect(len(events), 5)
    _expect(events[0], dict(ready=True, run_id=rid, gets=0, posts=0, new_jobs=0))
    rows = []
    for (method, path, owner, status, gets, posts), event, reply in zip(plan, events[1:], replies):
        row = dict(method=method, path=path, status=status, gets=gets, posts=posts,
                   new_jobs=0, run_id=owner)
        receipt = dict(row, at=event["at"], request_id=None)
        stamp = datetime.fromisoformat(event["at"].replace("Z", "+00:00"))
        body = {"run_id": owner}
        if method == "GET":
            receipt["jobs"] = fixtures.queue(stamp, owner, None, gets)
            body.update(seq=gets, jobs=receipt["jobs"])
        else:
            body["error"] = "Invalid mock request"
        _expect(reply, (status, body))
        _expect(event, receipt)
        rows.append({key: event[key] for key in row})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("other")
    args = parser.parse_args()
    # Guard against accidentally starting the container entry point on the host.
    if not Path("/.dockerenv").is_file():
        parser.error("Use the dedicated Docker mock with no published ports.")
    with ScopeQueue(("0.0.0.0", 8765), args.run_id, args.other, sys.stdout) as queue:
        queue.serve_forever()


if __name__ == "__main__":
    main()
