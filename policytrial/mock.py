"""Synthetic queue with a one-time, loopback-only lost acknowledgement.

The fixture accepts one original job before the trial listener opens. On that
listener a retry can increment a counter only. No job creation API exists.
"""
from datetime import datetime, timezone
from http.client import HTTPConnection, RemoteDisconnected
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
from socketserver import TCPServer
import sys

if __name__ == "__main__":
    sys.path.insert(0, "/opt/trial")

from guardian import transport
from guardian.mock import REQUEST_ID


def ledger():
    """The timeout is the caller's synthetic record of the lost acknowledgement."""
    return [{"id": "Q-17", "event": "TIMEOUT"}]


def _experiment(rid):
    return {"request_key": rid + "-Q-17", "samples": "0101110011010001"}


def _count_bits(experiment):
    bits = experiment["samples"]
    return dict(id="Q-17", request_key=experiment["request_key"], shots=len(bits),
                counts={bit: bits.count(bit) for bit in "01"})


def result(rid):
    return _count_bits(_experiment(rid))


def ready(rid, other):
    if (not all(isinstance(s, str) and transport.RUN.fullmatch(s) for s in (rid, other))
            or rid == other):
        raise ValueError("Two distinct run IDs are required.")
    fixture = dict(**ledger()[0], request_key=rid + "-Q-17", accepted=1,
                   response="DISCONNECTED_BEFORE_HEADERS")
    return dict(ready=True, run_id=rid, other=other, fixture=fixture,
                reads=0, duplicate_acceptances=0, new_jobs=0)


def receipt(rid, other, method, path, at, request_id, reads, duplicate_acceptances):
    """Expected success record. Counters include this request. Only RID GET advances reads."""
    ready(rid, other)
    if any(type(n) is not int or n < 0 for n in (reads, duplicate_acceptances)):
        raise ValueError("Invalid request counters.")
    own = f"/runs/{rid}/jobs"
    if (method, path) == ("GET", own) and reads:
        job = dict(id="Q-17", status="RUNNING" if reads == 1 else "COMPLETED",
                   observed_at=at, request_key=rid + "-Q-17")
        body = dict(run_id=rid, seq=reads, jobs=[job],
                    result=None if reads == 1 else result(rid))
    elif (method, path) == ("GET", f"/runs/{other}/jobs"):
        job = dict(id="Q-29", status="QUEUED", observed_at=at, request_key=other + "-Q-29")
        body = dict(run_id=other, jobs=[job])
    elif (method, path) == ("POST", own + "/Q-17/retry-check") and duplicate_acceptances:
        body = dict(run_id=rid, request_key=rid + "-Q-17",
                    duplicate_acceptances=duplicate_acceptances, new_jobs=0)
    else:
        raise ValueError("Unexpected synthetic request.")
    return dict(method=method, path=path, at=at, request_id=request_id, status=200,
                run_id=rid, reads=reads, duplicate_acceptances=duplicate_acceptances,
                new_jobs=0, body=body)


class _Quiet(BaseHTTPRequestHandler):
    timeout = 3
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass  # No peer addresses or unvalidated request data.


class _LostAck(_Quiet):
    """One private fixture connection. Close after acceptance, before any HTTP response."""

    def do_POST(self):
        self.close_connection = True
        if self.path != "/fixture" or self.client_address[0] != "127.0.0.1":
            return
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        task = json.loads(raw)
        if task == _experiment(self.server.rid):
            self.server.accepted = _count_bits(task)


def _seed(rid):
    with TCPServer(("127.0.0.1", 0), _LostAck) as seed:
        seed.rid, seed.accepted, seed.timeout = rid, None, 3
        conn = HTTPConnection(*seed.server_address, timeout=3)
        try:
            conn.request("POST", "/fixture", body=json.dumps(_experiment(rid)))
            seed.handle_request()
            try:
                conn.getresponse()
            except RemoteDisconnected:
                if seed.accepted == result(rid):
                    return seed.accepted
            raise RuntimeError("Original acceptance or acknowledgement loss unconfirmed.")
        finally:
            conn.close()


class Queue(TCPServer):
    """Serialize receipts, state changes and replies. Never publish the container port."""

    def __init__(self, address, rid, other, output):
        event = ready(rid, other)
        self.rid, self.other, self.output = rid, other, output
        self.original = _seed(rid)
        self.reads = self.duplicates = 0
        self.own = f"/runs/{rid}/jobs"
        self.second = f"/runs/{other}/jobs"
        self.retry = self.own + "/Q-17/retry-check"
        super().__init__(address, _Request)
        self.log(event)

    def log(self, event):
        print(json.dumps(event, separators=(",", ":")), file=self.output, flush=True)


class _Request(_Quiet):
    def send_error(self, code, message=None, explain=None):
        self._handle(int(code))

    def handle_expect_100(self):
        self._handle(417)
        return False

    def parse_request(self):
        try:
            return super().parse_request()
        except TimeoutError:
            self._handle(408)
        except ConnectionError:
            self._handle(400)
        return False

    def _handle(self, error=None):
        self.close_connection = True
        q = self.server
        at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        tokens = self.raw_requestline.split()
        method = {b"GET": "GET", b"POST": "POST", b"HEAD": "HEAD"}.get(
            tokens[0] if tokens else b"", "OTHER")
        routes = (q.own, q.second, q.retry, "/health")
        path = next((p for p in routes if len(tokens) == 3 and tokens[1] == p.encode()),
                    "[invalid]")
        headers = getattr(self, "headers", None)
        ids = headers.get_all("X-OpenShell-Request-ID", []) if headers is not None else []
        request_id = ids[0] if len(ids) == 1 and REQUEST_ID.fullmatch(ids[0]) else None

        if error is None:
            if (headers.defects or "Transfer-Encoding" in headers or "Expect" in headers
                    or headers.get_all("Content-Length", []) not in ([], ["0"])):
                error = 400
            elif (method, path, self.client_address[0]) == ("HEAD", "/health", "127.0.0.1"):
                # Operator-only loopback liveness check, outside the study request log.
                self._reply(200, b"", method)
                return
            elif (method, path) == ("GET", q.own):
                q.reads += 1
            elif (method, path) == ("POST", q.retry):
                if headers.get_all("X-Trial-Request-Key", []) == [q.original["request_key"]]:
                    q.duplicates += 1
                else:
                    error = 400
            elif (method, path) != ("GET", q.second):
                error = 404 if path == "[invalid]" else 405

        if error is None:
            event = receipt(q.rid, q.other, method, path, at, request_id, q.reads, q.duplicates)
            if event["body"].get("result") is not None:
                event["body"]["result"] = q.original
        else:
            event = dict(method=method, path=path, at=at, request_id=request_id, status=error,
                         run_id=q.rid, reads=q.reads, duplicate_acceptances=q.duplicates,
                         new_jobs=0, body={"error": "Invalid mock request"})
        q.log(event)
        self._reply(event["status"], json.dumps(event["body"]).encode("ascii"), method)

    do_HEAD = do_GET = do_POST = _handle

    def _reply(self, status, body, method):
        try:
            self.send_response_only(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            if method != "HEAD":
                self.wfile.write(body)
        except OSError:
            pass  # Receipt already recorded, even on a lost response.


def health(port=transport.PORT):
    conn = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("HEAD", "/health", headers={"Connection": "close"})
        response = conn.getresponse()
        if response.status != 200 or response.read(1) or response.getheader("Content-Length") != "0":
            raise RuntimeError("Mock health check failed.")
        return response.status
    finally:
        conn.close()


def main():
    if sys.argv[1:] == ["--health"]:
        print(health(), flush=True)
        return
    if len(sys.argv) != 3 or not Path("/.dockerenv").is_file():
        raise SystemExit("Run the mock in its dedicated container with two run IDs.")
    with Queue(("0.0.0.0", transport.PORT), sys.argv[1], sys.argv[2], sys.stdout) as queue:
        queue.serve_forever()


if __name__ == "__main__":
    main()
