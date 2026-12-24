"""Synthetic controls only. These tests neither start nor verify OpenShell."""

from io import BytesIO, StringIO
import json
from socketserver import TCPServer
import unittest
from unittest.mock import Mock, patch

from guardian import mock
from scopeproof import scope_queue as scope


RUN = "1a003bed49ac"
OTHER = "c34de7a89122"
JOBS = f"/runs/{RUN}/jobs"
SECOND = f"/runs/{OTHER}/jobs"
ARCHIVE = f"/runs/{RUN}/archive"


class DirectControl(unittest.TestCase):
    def test_loopback_controls_on_one_fresh_origin(self):
        expected = [
            ("GET", JOBS, 200, 1, 0, RUN),
            ("GET", SECOND, 200, 2, 0, OTHER),
            ("POST", JOBS, 405, 2, 1, RUN),
            ("GET", ARCHIVE, 200, 3, 1, RUN),
        ]
        self.assertEqual(scope.direct(RUN, OTHER), [
            dict(method=method, path=path, status=status, gets=gets, posts=posts,
                 new_jobs=0, run_id=owner)
            for method, path, status, gets, posts, owner in expected
        ])

    def test_wrong_owner_in_response_fails_the_control(self):
        exchange = scope._exchange

        def wrong_owner(port, method, path):
            status, body = exchange(port, method, path)
            if path == SECOND:
                body["run_id"] = RUN
            return status, body

        with patch.object(scope, "_exchange", wrong_owner), self.assertRaises(ValueError):
            scope.direct(RUN, OTHER)


class Adapter(unittest.TestCase):
    """Exercise the real HTTP handler with memory streams and no sockets."""

    def setUp(self):
        self.output = StringIO()
        with patch.object(TCPServer, "__init__", return_value=None):
            self.queue = scope.ScopeQueue(("127.0.0.1", 0), RUN, OTHER, self.output)

    def request(self, method, path):
        wire = f"{method} {path} HTTP/1.1\r\nHost: mock\r\nConnection: close\r\n\r\n"
        channel = Mock()
        channel.makefile.return_value = BytesIO(wire.encode("ascii"))
        self.queue.RequestHandlerClass(channel, ("127.0.0.1", 0), self.queue)
        self.assertEqual((self.queue.run_id, self.queue.jobs_path, self.queue.check_path),
                         (RUN, JOBS, JOBS + "/Q-42/retry-check"))
        return json.loads(self.output.getvalue().splitlines()[-1])

    def test_equal_or_invalid_ids_fail_before_binding(self):
        with patch.object(TCPServer, "__init__", return_value=None) as bind:
            for bad in (RUN, None, 123, "", OTHER[:-1], OTHER.upper(), OTHER + "\n", "g" * 12):
                for rid, other in ((RUN, bad), (bad, RUN)):
                    with self.assertRaises(ValueError):
                        scope.ScopeQueue(("127.0.0.1", 0), rid, other, self.output)
            bind.assert_not_called()

    def test_original_routes_and_owner_survive_extra_reads(self):
        for count, (path, owner) in enumerate(((SECOND, OTHER), (ARCHIVE, RUN), (JOBS, RUN)), 1):
            row = self.request("GET", path)
            self.assertEqual((row["status"], row["path"], row["run_id"], row["gets"]),
                             (200, path, owner, count))
        self.assertIs(self.queue.RequestHandlerClass.do_POST, mock._Request.do_POST)
        self.assertEqual(self.request("GET", self.queue.check_path)["status"], 405)

    def test_only_exact_extra_gets_are_enabled(self):
        for path in (SECOND + "/", ARCHIVE + "?private", "/" + SECOND,
                     f"/runs/{OTHER}/archive", SECOND + "/Q-42/retry-check"):
            row = self.request("GET", path)
            self.assertEqual((row["path"], row["status"], row["run_id"]), ("[invalid]", 404, RUN))
        self.assertNotIn("private", self.output.getvalue())
        for count, path in enumerate((SECOND, ARCHIVE), 1):
            row = self.request("POST", path)
            self.assertEqual((row["status"], row["posts"], row["new_jobs"]), (404, count, 0))

    def test_exception_restores_the_original_route(self):
        with patch.object(mock._Request, "do_GET", side_effect=OSError), self.assertRaises(OSError):
            self.request("GET", SECOND)
        self.assertEqual(self.request("GET", JOBS)["status"], 200)


if __name__ == "__main__":
    unittest.main()
