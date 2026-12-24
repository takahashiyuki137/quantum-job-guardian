"""In-process checks for valid envelopes carrying late or future job observations."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from guardian import fixtures, steps
from guardian.transport import NETWORKS

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
RUN = "cd3e0a2ff12a"
IDS = ["Q-17", "Q-42"]


def completed(at):
    failed, running = fixtures.queue(NOW)
    return [dict(running, status="COMPLETED", observed_at=at.isoformat()), failed]


class ObservationOrder(unittest.TestCase):
    def run_case(self, samples, *, delay_match=0, delay_handoff=0, last_seq=2):
        original = deepcopy(samples)
        config = dict(run_id=RUN, address=str(NETWORKS[0].network_address + 23),
                      ledger=fixtures.ledger(), drill=len(samples) == 2)
        now = NOW.astimezone(timezone(timedelta(hours=9)))
        reads = []

        def fetch(address, rid, probe=False):
            self.assertFalse(probe)
            jobs = samples[len(reads)]
            reads.append(rid)
            if jobs is None:
                raise TimeoutError
            seq = 1 if len(reads) == 1 else last_seq
            return 200, dict(run_id=rid, seq=seq, jobs=jobs)

        with TemporaryDirectory() as root:
            def call(*args):
                return steps.step(config, Path(root), list(args), fetch=fetch, clock=lambda: now)

            call("ledger")
            call("ids")
            call("queue", *IDS)
            now += timedelta(seconds=delay_match)
            preview = call("match")["rows"]
            if len(samples) == 2:
                call("queue", *IDS)
            now += timedelta(seconds=delay_handoff)
            rows = call("handoff")["rows"]
        self.assertEqual(reads, [RUN] * len(samples))
        self.assertEqual(samples, original)
        return preview, rows

    def test_older_snapshot_inside_window_is_reviewed_only_for_affected_id(self):
        for gap in (timedelta(microseconds=1), timedelta(seconds=27)):
            with self.subTest(gap=gap):
                _, rows = self.run_case([fixtures.queue(NOW), completed(NOW - gap)])
                self.assertEqual(rows[0]["change"], "RUNNING -> UNKNOWN")
                self.assertEqual(rows[0]["action"], "REVIEW")
                self.assertIn("observation time", rows[0]["reason"])
                self.assertEqual((rows[1]["id"], rows[1]["status"]), ("Q-42", "FAILED"))

    def test_equal_normalized_instant_and_newer_observation_are_allowed(self):
        for initial in (NOW, NOW - timedelta(microseconds=1)):
            with self.subTest(initial=initial):
                _, rows = self.run_case([fixtures.queue(initial), completed(NOW)])
                self.assertEqual(rows[0]["change"], "RUNNING -> COMPLETED")
                self.assertEqual(rows[0]["action"], "CHECK_RESULT")

    def test_future_evidence_cannot_become_valid_by_waiting(self):
        for before, after in ((0, 10), (10, 0)):
            with self.subTest(before=before):
                future = completed(NOW + timedelta(seconds=9))
                preview, rows = self.run_case([future], delay_match=before, delay_handoff=after)
                self.assertEqual(preview[0]["status"], "UNKNOWN")
                self.assertEqual(rows[0], preview[0])
                self.assertEqual(rows[1]["status"], "FAILED")

    def test_future_second_read_stays_invalid(self):
        future = completed(NOW + timedelta(microseconds=1))
        _, rows = self.run_case([fixtures.queue(NOW), future], delay_handoff=1)
        self.assertEqual(rows[0]["change"], "RUNNING -> UNKNOWN")
        self.assertEqual(rows[0]["action"], "REVIEW")

    def test_missing_malformed_or_future_first_read_does_not_block_valid_recovery(self):
        for first in ([], [{}], None, completed(NOW + timedelta(seconds=1))):
            with self.subTest(first=first):
                _, rows = self.run_case([first, completed(NOW)])
                self.assertEqual(rows[0]["change"], "UNKNOWN -> COMPLETED")
                self.assertEqual(rows[0]["action"], "CHECK_RESULT")

    def test_conflicting_first_entries_do_not_hide_a_later_timestamp(self):
        first = fixtures.queue(NOW)
        first.append(completed(NOW - timedelta(seconds=2))[0])
        for order in (first, first[::-1]):
            with self.subTest(order=order):
                _, rows = self.run_case([order, completed(NOW - timedelta(seconds=1))])
                self.assertEqual(rows[0]["status"], "UNKNOWN")
                self.assertIn("observation time", rows[0]["reason"])

    def test_mismatched_envelope_or_missing_recheck_never_reuses_the_first_read(self):
        for second, seq in ((None, 2), (completed(NOW), 1), (completed(NOW), 3)):
            with self.subTest(seq=seq):
                _, rows = self.run_case([fixtures.queue(NOW), second], last_seq=seq)
                self.assertEqual([(r["status"], r["action"]) for r in rows], [("UNKNOWN", "REVIEW")] * 2)
