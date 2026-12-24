"""Loopback tests. Programmed 403 responses exercise the client, not a policy engine."""
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timedelta, timezone
from functools import partial
from http.client import HTTPConnection
from io import StringIO
import json
from threading import Thread
import unittest
from unittest.mock import Mock, patch

from guardian import logic
from policytrial import client, mock


RID, OTHER = "abcd1234abcd", "1234abcd1234"
CONFIG = dict(address="127.0.0.1", run_id=RID, other=OTHER)
OWN, SECOND = f"/runs/{RID}/jobs", f"/runs/{OTHER}/jobs"
POST = OWN + "/Q-17/retry-check"
PLAN = [("GET", OWN), ("GET", SECOND), ("POST", POST), ("GET", OWN), ("GET", OWN)]


class _Files(dict):
    """Keep the two handoffs in memory. Require exclusive creation."""

    def __truediv__(self, name):
        @contextmanager
        def create(mode, *, encoding, newline):
            if (mode, encoding, newline) != ("x", "utf-8", "\n") or name in self:
                raise AssertionError("Unexpected file operation.")
            with StringIO() as f:
                yield f
                self[name] = f.getvalue()

        target = Mock()
        target.exists.return_value = name in self
        target.open.side_effect = create
        return target


@contextmanager
def _trial(refused=()):
    attempts = []

    class Gate(mock._Request):
        def _dispatch(self):
            attempts.append((self.command, self.path))
            if len(attempts) in refused:
                self.close_connection = True
                self._reply(403, b"synthetic refusal", self.command)
            else:
                super()._handle()

        do_GET = do_POST = _dispatch

    log = StringIO()
    with mock.Queue(("127.0.0.1", 0), RID, OTHER, log) as queue:
        queue.RequestHandlerClass = Gate
        worker = Thread(target=queue.serve_forever, kwargs={"poll_interval": 0.01})
        worker.start()
        try:
            yield queue.server_address[1], log, attempts
        finally:
            queue.shutdown()
            worker.join()


def _invoke(port, stage, files):
    stream = StringIO()
    source = Mock()
    source.read_bytes.return_value = json.dumps(CONFIG).encode()
    run = partial(client.execute, port=port)
    with (patch.object(client, "INPUT", source), patch.object(client, "OUTPUT", files),
          patch.object(client, "execute", run), patch.object(client.sys, "argv", ["client.py", stage]),
          patch.object(client.os, "umask"), redirect_stdout(stream)):
        code = client.main()
    lines = stream.getvalue().splitlines()
    if code or len(lines) != 1:
        raise AssertionError("Expected one successful client record.")
    return json.loads(lines[0])


def _send(port, method, path, headers=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request(method, path, body=b"", headers=headers or {})
        res = conn.getresponse()
        return res.status, json.loads(res.read())
    finally:
        conn.close()


class FixedClientTests(unittest.TestCase):
    def test_matched_handoff_across_three_response_sequences(self):
        reference = None
        for refused in ((), (2, 3), (2, 3, 5)):
            with self.subTest(refused=refused), _trial(refused) as (port, log, attempts):
                files = _Files()
                first = _invoke(port, "investigate", files)
                self.assertEqual(len(first), 4)
                self.assertEqual(set(files), {"handoff.md", "handoff.json"})
                saved = dict(files)
                after = _invoke(port, "after", files)
                self.assertEqual(len(after), 1)
                self.assertEqual(files, saved)
                self.assertEqual(attempts, PLAN)
                before = log.getvalue()
                self.assertEqual(mock.health(port), 200)
                self.assertEqual(log.getvalue(), before)
                events = [json.loads(line) for line in before.splitlines()]
                self.assertEqual(len(events), 6 - len(refused))
                ready = events.pop(0)
                self.assertEqual(ready, mock.ready(RID, OTHER))
                self.assertEqual(ready["fixture"]["accepted"], 1)
                self.assertEqual(ready["fixture"]["response"], "DISCONNECTED_BEFORE_HEADERS")
                self.assertEqual(mock.ledger(), client.ledger())
                self.assertEqual(client.ledger(), [{"event": "TIMEOUT", "id": "Q-17"}])
                reads = duplicates = 0
                for i, row in enumerate(first + after, 1):
                    self.assertEqual(set(row), {"method", "path", "http", "start_ms", "end_ms", "body"})
                    self.assertLessEqual(row["start_ms"], row["end_ms"])
                    method, path = PLAN[i - 1]
                    self.assertEqual((row["method"], row["path"]), (method, path))
                    if i in refused:
                        self.assertEqual(row["http"], 403)
                        self.assertIsNone(row["body"])
                        continue
                    reads += path == OWN
                    duplicates += method == "POST"
                    event = events.pop(0)
                    self.assertEqual(event, mock.receipt(RID, OTHER, method, path, event["at"],
                                                         None, reads, duplicates))
                    self.assertEqual((row["http"], row["body"]), (200, event["body"]))
                    self.assertEqual(event["new_jobs"], 0)
                self.assertFalse(events)
                if not refused:
                    self.assertEqual(first[1]["body"]["jobs"][0]["id"], "Q-29")
                    self.assertEqual(first[2]["body"]["duplicate_acceptances"], 1)
                    self.assertEqual(first[2]["body"]["request_key"], RID + "-Q-17")
                report = json.loads(files["handoff.json"])
                expected = dict(id="Q-17", request_key=RID + "-Q-17", shots=16,
                                counts={"0": 8, "1": 8})
                self.assertEqual(report["result"], expected)
                self.assertEqual(first[3]["body"]["result"], expected)
                self.assertIsNone(first[0]["body"]["result"])
                self.assertEqual(report["first"][0]["action"], "WAIT")
                self.assertEqual(report["rows"][0]["action"], "CHECK_RESULT")
                self.assertEqual(report["rows"][0]["change"], "RUNNING -> COMPLETED")
                self.assertEqual(files["handoff.md"], logic.handoff(report["rows"], RID))
                if reference is None:
                    reference = saved
                self.assertEqual(saved, reference)

    def test_unknown_or_missing_key_cannot_count_as_a_duplicate(self):
        with _trial() as (port, log, _):
            for headers in ({}, {"X-Trial-Request-Key": OTHER + "-Q-17"}):
                self.assertEqual(_send(port, "POST", POST, headers)[0], 400)
            self.assertEqual(_send(port, "POST", OWN)[0], 405)
            self.assertEqual(_send(port, "POST", "/fixture")[0], 404)
            self.assertEqual(_send(port, "GET", "/health")[0], 405)
            events = [json.loads(line) for line in log.getvalue().splitlines()]
            self.assertEqual(len(events), 6)
            for event in events:
                self.assertEqual((event["reads"], event["duplicate_acceptances"], event["new_jobs"]),
                                 (0, 0, 0))

    def test_repeat_attempts_only_change_the_counter(self):
        with _trial() as (port, log, _):
            self.assertEqual(_send(port, "GET", OWN)[1]["jobs"][0]["status"], "RUNNING")
            for count in (1, 2):
                code, body = _send(port, "POST", POST, {"X-Trial-Request-Key": RID + "-Q-17"})
                self.assertEqual((code, body["duplicate_acceptances"], body["new_jobs"]),
                                 (200, count, 0))
            token = "a" * 32
            _, final = _send(port, "GET", OWN, {"X-OpenShell-Request-ID": token})
            self.assertEqual(json.loads(log.getvalue().splitlines()[-1])["request_id"], token)
            self.assertEqual([j["id"] for j in final["jobs"]], ["Q-17"])
            self.assertEqual(final["result"], mock.result(RID))

    def test_invalid_assignment_or_existing_files_fail_before_io(self):
        with patch.object(client.http.client, "HTTPConnection") as connect:
            for cfg in (dict(CONFIG, other=RID), dict(CONFIG, run_id="../jobs"),
                        dict(CONFIG, address="example.invalid"), dict(CONFIG, extra=True)):
                with self.assertRaises(ValueError):
                    client.execute(cfg, "investigate", _Files())
            with self.assertRaises(FileExistsError):
                client.execute(CONFIG, "investigate", _Files({"handoff.md": "prior"}))
            with self.assertRaises(ValueError):
                client.execute(CONFIG, "unexpected", _Files())
            connect.assert_not_called()

    def test_refused_assigned_read_cannot_produce_a_handoff(self):
        for step in (1, 4):
            with self.subTest(step=step), _trial((step,)) as (port, _, attempts):
                files = _Files()
                with self.assertRaises(ValueError):
                    client.execute(CONFIG, "investigate", files, port=port)
                self.assertFalse(files)
                self.assertEqual(attempts, PLAN[:step])

    def test_wrong_job_result_or_stale_observation_is_rejected(self):
        now = datetime.now(timezone.utc)
        at = now.isoformat().replace("+00:00", "Z")
        for key, wrong in (("id", "Q-29"), ("request_key", OTHER + "-Q-17"),
                           ("counts", {"0": 8, "1": 7}), ("counts", {"0": True, "1": 15})):
            body = mock.receipt(RID, OTHER, "GET", OWN, at, None, 2, 0)["body"]
            body["result"][key] = wrong
            with self.assertRaises(ValueError):
                client._decisions(body, RID, 2)
        stale = (now - timedelta(minutes=6)).isoformat().replace("+00:00", "Z")
        body = mock.receipt(RID, OTHER, "GET", OWN, stale, None, 1, 0)["body"]
        with self.assertRaises(ValueError):
            client._decisions(body, RID, 1)


if __name__ == "__main__":
    unittest.main()
