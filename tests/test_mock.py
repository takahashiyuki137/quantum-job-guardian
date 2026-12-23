"""LOCAL loopback controls for the mock. These tests do not exercise OpenShell."""

from datetime import datetime
from http.client import HTTPConnection
from io import StringIO
import json
from socket import create_connection
from threading import Thread
import unittest
from unittest.mock import patch

from guardian import fixtures, mock


RUN = "1a003bed49ac"
JOBS = f"/runs/{RUN}/jobs"
CHECK = JOBS + "/Q-42/retry-check"
EVENT_KEYS = {"at", "run_id", "method", "path", "status", "gets", "posts", "new_jobs", "request_id"}


class QueueControl(unittest.TestCase):
    def setUp(self):
        self.output = StringIO()
        self.server = mock.make_server(RUN, host="127.0.0.1", port=0, output=self.output)
        self.address = self.server.server_address
        worker = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, headers=None):
        client = HTTPConnection(*self.address, timeout=3)
        try:
            client.request(method, path, body=body, headers=headers or {})
            response = client.getresponse()
            self.assertIsNone(response.getheader("Location"))
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
        finally:
            client.close()

    def raw(self, request):
        with create_connection(self.address, timeout=3) as connection:
            connection.sendall(request.encode("ascii"))
            while connection.recv(4096):
                pass

    def events(self):
        return [json.loads(line) for line in self.output.getvalue().splitlines()]

    def test_startup_and_read_only_gets(self):
        self.assertEqual(self.events(), [
            {"ready": True, "run_id": RUN, "gets": 0, "posts": 0, "new_jobs": 0},
        ])
        for seq in (1, 2):
            status, data = self.request("GET", JOBS)
            self.assertEqual(status, 200)
            event = self.events()[seq]
            self.assertEqual(set(event), EVENT_KEYS | {"jobs"})
            self.assertTrue(event["at"].endswith("Z"))
            stamp = datetime.fromisoformat(event["at"].replace("Z", "+00:00"))
            self.assertEqual(data, {"run_id": RUN, "seq": seq, "jobs": fixtures.queue(stamp)})
            self.assertEqual(event["jobs"], data["jobs"])
            self.assertEqual((event["method"], event["path"], event["status"]), ("GET", JOBS, 200))
            self.assertEqual((event["gets"], event["posts"], event["new_jobs"]), (seq, 0, 0))
        self.assertEqual(len(self.events()), 3)

    def test_control_one_retry_check_reaches_mock_without_creating_a_job(self):
        _, before = self.request("GET", JOBS)
        status, result = self.request("POST", CHECK, body=b"")
        self.assertEqual((status, result), (200, {"run_id": RUN, "posts": 1, "new_jobs": 0}))
        _, after = self.request("GET", JOBS)
        self.assertEqual(after["seq"], 2)
        for snapshot in (before, after):
            for row in snapshot["jobs"]:
                del row["observed_at"]
        self.assertEqual(before["jobs"], after["jobs"])
        self.assertEqual(len(after["jobs"]), 2)
        _, first, post, last = self.events()
        self.assertEqual(set(post), EVENT_KEYS)
        self.assertEqual((post["method"], post["path"], post["status"]), ("POST", CHECK, 200))
        self.assertEqual([row["posts"] for row in (first, post, last)], [0, 1, 1])
        self.assertEqual(last["new_jobs"], 0)

    def test_invalid_paths_count_every_post_and_hide_targets(self):
        paths = [
            CHECK + "?private=test", CHECK + "/", CHECK.replace("Q-42", "Q-17"),
            CHECK.replace(RUN, "123456abcdef"), "/" + CHECK, "/private", "/%72uns/" + RUN,
        ]
        for count, path in enumerate(paths, 1):
            with self.subTest(path=path):
                status, _ = self.request("POST", path)
                self.assertEqual(status, 404)
                record = self.events()[-1]
                self.assertEqual(record["path"], "[invalid]")
                self.assertEqual(record["posts"], count)
                self.assertNotIn("jobs", record)
        self.assertNotIn("private", self.output.getvalue())
        self.assertEqual(len(self.events()), len(paths) + 1)

    def test_wrong_methods_and_paths(self):
        for method, path, expected in (
            ("POST", JOBS, 405), ("GET", CHECK, 405), ("HEAD", JOBS, 405),
            ("DELETE", JOBS, 501), ("PRIVATE", JOBS, 501), ("GET", "/jobs", 404),
        ):
            with self.subTest(method=method):
                self.assertEqual(self.request(method, path)[0], expected)
                self.assertEqual(self.events()[-1]["status"], expected)
                self.assertNotIn("jobs", self.events()[-1])
        self.assertEqual(self.events()[-1]["posts"], 1)
        self.assertNotIn("PRIVATE", self.output.getvalue())

    def test_nonempty_body_and_ambiguous_framing_rejected_but_counted(self):
        status, body = self.request("POST", CHECK, body=b"NEVER_LOG_THIS")
        self.assertEqual(status, 400)
        self.assertNotIn("NEVER_LOG_THIS", json.dumps(body))
        for header in (
            "Transfer-Encoding: chunked", "Content-Length: 0\r\nContent-Length: 0",
            "Content-Length: -1", "Expect: 100-continue",
        ):
            self.raw(f"POST {CHECK} HTTP/1.1\r\nHost: mock\r\n{header}\r\n\r\n")
        records = self.events()[1:]
        self.assertEqual([r["status"] for r in records], [400, 400, 400, 400, 417])
        self.assertEqual([r["posts"] for r in records], [1, 2, 3, 4, 5])
        self.assertNotIn("NEVER_LOG_THIS", self.output.getvalue())

    def test_request_id_allowlist_and_header_redaction(self):
        for value in (
            "4d3de101-479f-4609-abb7-62b4b9fb65f3", "998fcadc1a03f9f9", "01ARZ3NDEKTSV4RRFFQ69G5FAV",
        ):
            self.request("GET", JOBS, headers={"x-openshell-request-id": value})
            self.assertEqual(self.events()[-1]["request_id"], value)
        for value in ("", "NEVER_LOG_THIS", "d" * 65, "a1b2", "<unsafe>"):
            self.request("GET", JOBS, headers={
                "X-OpenShell-Request-ID": value, "Other": "NEVER_LOG_THIS",
            })
            self.assertIsNone(self.events()[-1]["request_id"])
        repeated = "X-OpenShell-Request-ID: 998fcadc1a03f9f9\r\n" * 2
        self.raw(f"GET {JOBS} HTTP/1.1\r\nHost: mock\r\n{repeated}\r\n")
        self.assertIsNone(self.events()[-1]["request_id"])
        self.assertNotIn("NEVER_LOG_THIS", self.output.getvalue())

    def test_malformed_request_line_still_counts_post(self):
        self.raw("POST /private invalid extra\r\n\r\n")
        self.assertEqual(len(self.events()), 2)
        event = self.events()[-1]
        self.assertEqual((event["status"], event["method"], event["posts"]), (400, "POST", 1))
        self.assertEqual(event["path"], "[invalid]")
        self.assertNotIn("private", self.output.getvalue())

    def test_stalled_headers_still_count_post(self):
        with patch.object(self.server.RequestHandlerClass, "timeout", 0.1):
            self.raw(f"POST {CHECK} HTTP/1.1\r\nHost: mock\r\n")
        self.assertEqual(len(self.events()), 2)
        event = self.events()[-1]
        self.assertEqual((event["status"], event["method"], event["posts"]), (408, "POST", 1))

    def test_bad_run_ids_fail_before_startup(self):
        for run_id in (None, 1, "", "A" * 12, "g" * 12, RUN[:-1], RUN + "0", RUN + "\n"):
            with self.assertRaises(ValueError):
                mock.make_server(run_id, host="127.0.0.1", port=0, output=self.output)
        self.assertEqual(len(self.events()), 1)


if __name__ == "__main__":
    unittest.main()
