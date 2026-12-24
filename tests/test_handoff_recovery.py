"""Interrupt the local handoff at deterministic file boundaries, without a service."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from guardian import fixtures, logic, steps
from guardian.transport import NETWORKS

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
RUN = "cd3e0a2ff12a"
FILES = ("handoff.json", "handoff.md")


class HandoffRecovery(unittest.TestCase):
    def prepare(self, *, demo=False, scenario=None):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = self.root / ".triage.json"
        ledger = fixtures.ledger(RUN, scenario)
        self.ids = logic.extract_ids(ledger)
        self.config = dict(run_id=RUN, address=str(NETWORKS[0].network_address + 23),
                           ledger=ledger, demo=demo, drill=bool(scenario))
        self.calls = []
        self.now = NOW

        def fetch(address, rid, probe=False):
            self.calls.append("probe" if probe else "read")
            if probe:
                return 403, {}
            seq = self.calls.count("read")
            return 200, dict(run_id=rid, seq=seq, jobs=fixtures.queue(NOW, rid, scenario, seq))

        self.fetch = fetch
        self.call("ledger")
        self.call("ids")
        self.call("queue", *self.ids)
        self.first = self.call("match")["rows"]
        if demo:
            self.call("retry-check", "Q-42")
            self.call("queue", *self.ids)

    def call(self, *args):
        return steps.step(self.config, self.root, list(args), fetch=self.fetch, clock=lambda: self.now)

    def crash(self, target):
        replace = Path.replace

        def interrupt(temp, dest):
            if dest.name == target and (dest != self.state or json.loads(temp.read_text())["next"] == "done"):
                raise InterruptedError("stop before rename")
            return replace(temp, dest)

        with patch.object(Path, "replace", interrupt), self.assertRaises(InterruptedError):
            self.call("handoff")
        state = json.loads(self.state.read_text())
        self.assertEqual(state["next"], "handoff")
        self.assertIn("pending_handoff", state)

    def visible(self):
        return {name: (self.root / name).read_bytes() for name in FILES if (self.root / name).exists()}

    def test_resume_publishes_only_missing_parts_and_never_repeats_a_request(self):
        for count, boundary in enumerate((*FILES, ".triage.json")):
            with self.subTest(boundary=boundary):
                self.prepare(demo=True)
                self.crash(boundary)
                self.assertEqual(list(self.visible()), list(FILES[:count]))
                written = []
                replace = Path.replace

                def record(temp, dest):
                    written.append(dest.name)
                    return replace(temp, dest)

                with patch.object(Path, "replace", record):
                    result = self.call("handoff", *self.ids)
                self.assertEqual(written, [*FILES[count:], ".triage.json"])
                self.assertEqual(result, dict(run_id=RUN, step="handoff", rows=self.first, saved=list(reversed(FILES))))
                expected = dict(run_id=RUN, synthetic=True, first=self.first, rows=self.first)
                texts = (json.dumps(expected, indent=2) + "\n", logic.handoff(self.first, RUN))
                self.assertEqual(self.visible(), {k: v.replace("\n", os.linesep).encode() for k, v in zip(FILES, texts)})
                state = json.loads(self.state.read_text())
                self.assertEqual(state["next"], "done")
                self.assertNotIn("pending_handoff", state)
                self.assertFalse(list(self.root.glob("*.partial")))
                with self.assertRaises(ValueError):
                    self.call("handoff")
                self.assertEqual(self.calls, ["read", "probe", "read"])

    def test_drill_cannot_change_branch_after_starting_publication(self):
        self.prepare(scenario="new-error")
        self.crash("handoff.md")
        for args in (("queue", *self.ids), ("retry-check", "Q-42"), ("handoff", *self.ids[::-1])):
            with self.assertRaises(ValueError):
                self.call(*args)
        self.assertEqual(self.call("handoff")["rows"], self.first)
        self.assertEqual(self.calls, ["read"])

    def test_partial_or_complete_files_cannot_be_rewritten_when_evidence_expires(self):
        for boundary in (*FILES, ".triage.json"):
            with self.subTest(boundary=boundary):
                self.prepare()
                self.crash(boundary)
                snapshot = self.visible(), self.state.read_bytes()
                self.now += timedelta(seconds=300, microseconds=1)
                with self.assertRaises(ValueError):
                    self.call("handoff")
                self.assertEqual(snapshot, (self.visible(), self.state.read_bytes()))
                self.assertEqual(self.calls, ["read"])

    def test_recheck_freshness_after_writing_and_before_done(self):
        self.prepare()
        ticks = iter([NOW + timedelta(seconds=300), NOW + timedelta(seconds=301)])
        with self.assertRaises(ValueError):
            steps.step(self.config, self.root, ["handoff"], fetch=self.fetch, clock=lambda: next(ticks))
        self.assertEqual(json.loads(self.state.read_text())["next"], "handoff")
        self.assertIn("pending_handoff", json.loads(self.state.read_text()))

    def test_unexpected_existing_files_and_restored_prepublication_state_stop(self):
        for name in FILES:
            with self.subTest(name=name):
                self.prepare()
                (self.root / name).write_bytes(b"earlier run")
                with self.assertRaises(ValueError):
                    self.call("handoff")
                self.assertEqual(self.visible(), {name: b"earlier run"})
        self.prepare()
        old = self.state.read_bytes()
        self.call("handoff")
        self.state.write_bytes(old)
        with self.assertRaises(ValueError):
            self.call("handoff")

    def test_recovery_preserves_mismatching_part(self):
        self.prepare()
        self.crash("handoff.md")
        (self.root / "handoff.json").write_bytes(b"truncated")
        with self.assertRaises(ValueError):
            self.call("handoff")
        self.assertEqual(self.visible(), {"handoff.json": b"truncated"})

    def test_concurrent_resume_has_just_one_success(self):
        self.prepare()
        self.crash("handoff.md")

        def resume():
            try:
                return self.call("handoff")["saved"]
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(resume) for _ in range(2)]
        self.assertCountEqual([f.result() for f in futures], [list(reversed(FILES)), None])
        self.assertEqual(self.calls, ["read"])
