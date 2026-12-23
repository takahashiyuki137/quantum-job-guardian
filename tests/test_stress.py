"""Small LOCAL checks for the opt-in synthetic workload and its answer key."""

from contextlib import redirect_stdout
from datetime import datetime, timedelta
from io import StringIO
import json
from random import Random
import unittest
from unittest.mock import patch

import stress


class Workload(unittest.TestCase):
    def test_fixed_key_and_smoke_totals(self):
        report = stress.study()
        self.assertTrue(report["pass"])
        self.assertEqual(len(report["categories"]), 20)
        self.assertEqual(len(set(report["seeds"])), 5)
        self.assertEqual(report["two_reads"], {
            "jobs": 100, "paired_matches": 100, "decisions": 200, "matches": 200,
            "expected_changes": 40, "required_reviews": 110, "false_safe": 0, "invalid_rows": 0,
        })
        self.assertEqual(report["outage_reusing_same_ids"], {
            "failed_polls": 5, "decisions": 100, "matches": 100,
            "required_reviews": 100, "false_safe": 0, "invalid_rows": 0,
        })
        for category in report["categories"].values():
            self.assertEqual(category["paired_matches"], 5)
        for values in report["reconcile_ms_per_batch"].values():
            self.assertGreaterEqual(values["p95"], values["median"])
            self.assertGreaterEqual(values["median"], 0)

    def test_disjoint_batches_seed_replay_and_permutations(self):
        left = stress.batch(Random(1703), 0, 2)
        self.assertEqual(left, stress.batch(Random(1703), 0, 2))
        self.assertNotEqual(left, stress.batch(Random(5419), 0, 2))
        ledger, first, second, key = left
        self.assertEqual(len(key), 40)
        self.assertEqual({row["id"] for row in ledger}, set(key))
        self.assertTrue(set(key).isdisjoint(stress.batch(Random(1703), 1, 2)[3]))
        self.assertNotEqual([r["id"] for r in first], [r["id"] for r in second])
        self.assertEqual(len({int(job[2:]) for job in key}), len(key))
        self.assertTrue(any(stress.MARKER in row.get("description", "") for row in ledger))
        self.assertTrue(any(stress.MARKER in row.get("error", "") for row in first))
        self.assertTrue(any(row["status"].startswith("UNMAPPED_STATE_") for row in first))
        self.assertTrue(any(row.get("error", "").startswith("UNMAPPED_ERROR_") for row in second))

    def test_boundary_inputs_are_exact_to_one_microsecond(self):
        for tag, micros in (
            ("just_inside", 299_999_999), ("at_limit", 300_000_000), ("expired", 300_000_001),
            ("future", -1), ("now", 0),
        ):
            row, = stress.observations("Q-99", tag, stress.FIRST, Random(11))
            seen = datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))
            self.assertEqual(stress.FIRST - seen, timedelta(microseconds=micros))

    def test_queue_outage_is_distinct_from_an_unsupported_label(self):
        stats = stress.metrics()
        row = {"id": "Q-1", "status": "UNKNOWN", "action": "REVIEW", "change": None,
               "reason": "Unrecognized state."}
        self.assertTrue(stress.mark([row], stress.UNKNOWN, None, stats))
        self.assertFalse(stress.mark([row], stress.OUTAGE, None, stats))
        self.assertTrue(stress.mark([dict(row, reason="Queue unavailable.")], stress.OUTAGE, None, stats))
        self.assertEqual(stats["matches"], 2)
        self.assertEqual(stats["false_safe"], 0)

    def test_scoring_catches_unsafe_or_ambiguous_outputs_and_text_leaks(self):
        stats = stress.metrics()
        row = {"id": "Q-1", "status": "FAILED", "action": "REVIEW", "change": None,
               "reason": "Inspect the failure details."}
        self.assertTrue(stress.mark([row], stress.FAIL, None, stats))
        for rows in (
            [], [row, row], [dict(row, action="WAIT")], [dict(row, action="CHECK_RESULT")],
            [dict(row, reason="failure details " + stress.INSTRUCTION)], [dict(row, change="wrong")],
            [dict(row, action="RETRY")],
        ):
            self.assertFalse(stress.mark(rows, stress.FAIL, None, stats))
        self.assertEqual(stats["invalid_rows"], 2)
        self.assertEqual(stats["false_safe"], 3)
        self.assertEqual(stats["matches"], 1)
        with self.assertRaises(ValueError):
            stress.score(([row], [], []), {}, {}, stress.metrics())

    def test_cli_is_nonzero_if_the_classifier_downgrades_reviews(self):
        original = stress.reconcile

        def broken(*args, **kwargs):
            decisions = original(*args, **kwargs)
            for row in decisions:
                if row["status"] == "FAILED":
                    row.update(status="RUNNING", action="WAIT", reason="Still running.")
            return decisions

        with patch.object(stress, "reconcile", broken), redirect_stdout(StringIO()) as out:
            self.assertEqual(stress.main(["--json"]), 1)
        report = json.loads(out.getvalue())
        self.assertFalse(report["pass"])
        self.assertGreater(report["two_reads"]["false_safe"], 0)
        self.assertEqual(report["categories"]["unseen_error"]["paired_matches"], 0)


if __name__ == "__main__":
    unittest.main()
