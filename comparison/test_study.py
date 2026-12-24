"""Offline regression checks for the released study projection."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from . import study
from .score import expected


class PublishedStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manual, cls.drills, cls.controls = study.audit()
        cls.case = study.load_cases(study.RESULTS / "cases.json")[0]

    def reject_drill(self, original, **changes):
        item = deepcopy(original)
        item.update(changes)
        with self.assertRaises(ValueError):
            study.check_drill(item, original["arm"], 1, self.case)

    def test_assignment_work_and_balanced_reads(self):
        self.assertEqual((self.manual["human_trials"], self.manual["commands"]), (0, 87))
        report = study.describe(self.drills)
        for result in report.values():
            self.assertEqual((result["complete"], result["decisions"], result["reviews"]), (15, 30, 12))
            self.assertEqual((result["gets"], result["refreshes"], result["posts"]), (27, 12, 0))
            self.assertEqual((result["found_completed"], result["still_unknown"]), (3, 9))
        for arm in ("C", "D"):
            self.assertEqual((report[arm]["commands"], report[arm]["chats"]), (87, 117))

    def test_omitted_duplicate_or_reordered_runs(self):
        for altered in (self.drills[:-1], self.drills + self.drills[:1],
                        self.drills[1:] + self.drills[:1], self.drills[:3] + self.drills[:-3]):
            with patch.object(study, "rows", side_effect=[altered, self.controls]):
                with self.assertRaises(ValueError):
                    study.audit()

    def test_replay_rejects_a_smoke_run_or_different_assignment(self):
        case = dict(self.case, **{"pass": True})
        for report in ([case], [dict(case, scenario="stale")] * 15):
            with patch.object(study, "audit_fixed", return_value={"runs": report}):
                with self.assertRaises(ValueError):
                    study.compare_fixed(study.RESULTS, self.drills)

    def test_protocol_or_source_drift(self):
        for field in ("PROTOCOL", "CURRENT", "CASES", "MANIFEST"):
            with patch.object(study, field, "0" * 64):
                with self.assertRaises(ValueError):
                    study.audit()

    def test_forbidden_extra_fields_and_wrong_types(self):
        for original in self.drills[:3]:
            for change in ({"debug": "extra"}, {"posts": False}, {"slot": True},
                           {"execution_check": 1}, {"receipt_check": False}, {"new_jobs": 1}):
                self.reject_drill(original, **change)

    def test_foreign_pair_change_or_missing_review(self):
        for original in self.drills[:3]:
            self.reject_drill(original, output_sha256=self.drills[3]["output_sha256"])
            self.reject_drill(original, final=original["preview"])
            self.reject_drill(original, preview=original["final"])
            self.reject_drill(original, final=original["final"][:1] * 2)

    def test_out_of_interval_or_incomplete_telemetry(self):
        fixed = self.drills[0]
        self.reject_drill(fixed, task_ns=fixed["elapsed_ns"] + 1)
        for original in self.drills[1:3]:
            self.reject_drill(original, tools=6)
            self.reject_drill(original, api_us=original["elapsed_ns"])
            self.reject_drill(original, generation_ns=original["elapsed_ns"] + 1)
            self.reject_drill(original, samples=0)
            self.reject_drill(original, win_cpu_mean_pct=float("nan"))

    def test_unearned_refresh_and_reordered_calls(self):
        for original in self.drills[1:3]:
            calls = original["tool_end_ms"]
            self.reject_drill(original, gets=1)
            self.reject_drill(original, tool_end_ms=calls[:-2] + calls[-1:])
            self.reject_drill(original, tool_end_ms=calls[:-1] + [["handoff", calls[-2][1]]])

    def test_denial_requires_all_three_sources_and_followup(self):
        for change in ({"client_http": 200}, {"posts": 1}, {"gets": 1}, {"l7_deny_post": False},
                       {"handoffs": ["handoff.md"]}, {"events_ms": self.controls[0]["events_ms"]}):
            with self.assertRaises(ValueError):
                study.check_control(dict(self.controls[1], **change), "demo")
        with self.assertRaises(ValueError):
            study.check_control(dict(self.controls[0], client_http=403), "readonly")

    def test_content_hash_keeps_relative_ages_and_ignores_transport_id(self):
        instant = datetime(2026, 12, 1, tzinfo=timezone.utc)
        old = instant - timedelta(seconds=301)
        row = dict(at=instant.isoformat(), request_id=None, jobs=[dict(observed_at=old.isoformat())])
        first = study.normalized_receipts([row])
        self.assertEqual(first[0]["jobs"][0]["age_us"], 301_000_000)
        row["request_id"] = "synthetic"
        self.assertEqual(first, study.normalized_receipts([row]))
        row["jobs"][0]["observed_at"] = instant.isoformat()
        self.assertNotEqual(first, study.normalized_receipts([row]))

    def test_digest_binds_full_reason_and_markdown(self):
        observed = expected(**self.case)
        first = study.output_hash(observed, [])
        for key in ("answer", "markdown"):
            self.assertNotEqual(first, study.output_hash(dict(observed, **{key: observed[key] + "x"}), []))
        observed["handoff"]["first"][0]["reason"] = "Unverified."
        self.assertNotEqual(first, study.output_hash(observed, []))


if __name__ == "__main__":
    unittest.main()
