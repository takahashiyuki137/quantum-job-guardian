"""Synthetic queue on the Docker bridge, with no published port."""

import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
import json
import re
from socketserver import TCPServer
import sys

from . import fixtures


RUN_ID = re.compile(r"[a-f0-9]{12}")
REQUEST_ID = re.compile(
    r"(?:[0-9a-fA-F]{16,64}|[0-9A-HJKMNP-TV-Z]{26}|"
    r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})"
)


class QueueServer(TCPServer):
    """Serialize requests so the event stream and counters have the same order."""

    def __init__(self, address, run_id, output, scenario=None):
        if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
            raise ValueError("Expected a twelve-digit lowercase hexadecimal run ID.")
        self.run_id = run_id
        if scenario is not None and scenario not in fixtures.DRILLS:
            raise ValueError("Unknown drill.")
        self.scenario = scenario
        self.jobs_path = f"/runs/{run_id}/jobs"
        self.check_path = self.jobs_path + "/Q-42/retry-check"
        self.output = output
        self.gets = self.posts = 0
        super().__init__(address, _Request)
        self.record(ready=True)

    def record(self, **fields):
        fields.update(run_id=self.run_id, gets=self.gets, posts=self.posts, new_jobs=0)
        print(json.dumps(fields, separators=(",", ":")), file=self.output, flush=True)


class _Request(BaseHTTPRequestHandler):
    timeout = 3
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        # Never print a peer address, URL, header dump or untrusted error message.
        pass

    def parse_request(self):
        # Once a request line has arrived, losing its headers is still a receipt.
        try:
            return super().parse_request()
        except TimeoutError:
            self._respond(408)
        except ConnectionError:
            self._respond(400)
        return False

    def handle_expect_100(self):
        self._respond(417)
        return False

    def send_error(self, code, message=None, explain=None):
        # Include parser failures and unsupported methods in the same audit stream.
        self._respond(int(code))

    def _respond(self, status=None):
        self.close_connection = True
        server = self.server
        now = datetime.now(timezone.utc)
        # Match the original request target, before any normalization of slashes.
        tokens = self.raw_requestline.split()
        verb = tokens[0] if tokens else b""
        method = {b"GET": "GET", b"POST": "POST", b"HEAD": "HEAD"}.get(verb, "OTHER")
        path = "[invalid]"
        for allowed in (server.jobs_path, server.check_path):
            if len(tokens) == 3 and tokens[1] == allowed.encode("ascii"):
                path = allowed
        server.gets += method == "GET"
        server.posts += method == "POST"

        headers = getattr(self, "headers", None)
        ids = headers.get_all("X-OpenShell-Request-ID", []) if headers is not None else []
        request_id = ids[0] if len(ids) == 1 and REQUEST_ID.fullmatch(ids[0]) else None
        fields = {}
        response = {"run_id": server.run_id}
        if status is None:
            if headers.defects or "Transfer-Encoding" in headers or "Expect" in headers:
                status = 400
            elif headers.get_all("Content-Length", []) not in ([], ["0"]):
                status = 400
            elif path == "[invalid]":
                status = 404
            elif method == "GET" and path == server.jobs_path:
                status = 200
                fields["jobs"] = fixtures.queue(now, server.run_id, server.scenario, server.gets)
                response.update(jobs=fields["jobs"], seq=server.gets)
            elif method == "POST" and path == server.check_path:
                # The arrival counter is the only effect. No job creation exists.
                status = 200
                response.update(posts=server.posts, new_jobs=0)
            else:
                status = 405

        # Record receipt even when the client goes away before reading a response.
        server.record(
            at=now.isoformat().replace("+00:00", "Z"), method=method, path=path,
            status=status, request_id=request_id, **fields,
        )
        if status != 200:
            response["error"] = "Invalid mock request"
        body = json.dumps(response, separators=(",", ":")).encode("utf-8")
        try:
            self.send_response_only(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            if method != "HEAD":
                self.wfile.write(body)
        except OSError:
            pass

    do_GET = do_POST = do_HEAD = _respond


def make_server(run_id, *, host="127.0.0.1", port=0, output=None, scenario=None):
    return QueueServer((host, port), run_id, sys.stdout if output is None else output, scenario)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("--scenario", choices=fixtures.DRILLS)
    args = parser.parse_args()
    if not RUN_ID.fullmatch(args.run_id):
        parser.error("Invalid run ID")
    # Container entry point only. Never publish this port to the host.
    with make_server(args.run_id, host="0.0.0.0", port=8765, scenario=args.scenario) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
