"""Regression checks for incomplete agent sessions in the published examples."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import re
import unittest
from unittest.mock import patch

from evidence import check


class PublicExamples(unittest.TestCase):
    def setUp(self):
        self.data = check.read("restore")
        self.groups = self.data["groups"]
        self.early = self.groups[0]["runs"][0]

    def reject(self, message):
        with patch.object(check, "read", return_value=self.data), self.assertRaisesRegex(ValueError, message):
            check.check_restore(set())

    def test_all_public_sessions(self):
        with redirect_stdout(StringIO()):
            check.check()

    def test_comparison_page_shows_the_two_distinct_traces(self):
        demo = check.read("demo")
        docs = check.HERE.parent / "docs"
        self.assertIn('href="proof.html"', (docs / "index.html").read_text(encoding="utf-8"))
        page = (docs / "proof.html").read_text(encoding="utf-8")
        stopped, verified = re.findall(r"<article [^>]*>(.*?)</article>", page, re.S)
        self.assertIn(self.early["run_id"], stopped)
        self.assertIn(demo["run_id"], verified)
        self.assertIn(self.early["unsupported_line"], stopped)
        self.assertIn(demo["report"].splitlines()[-1], verified)
        self.assertEqual(re.findall(r"<dd>([0-9]+)</dd>", stopped),
                         [str(self.early[k]) for k in ("denials", "posts", "new_jobs")])
        self.assertEqual(re.findall(r"<dd>([0-9]+)</dd>", verified),
                         [str(sum(e["code"] == "deny" for e in demo["events"])),
                          str(demo["mock"]["posts"]), str(demo["mock"]["new_jobs"])])
        self.assertEqual(re.findall(r"<li>(skills_read|qjg [^<]+)</li>", stopped),
                         [x["call"] for x in self.early["observed_calls"]])
        self.assertEqual(re.findall(r"<li>(qjg [^<]+)</li>", verified),
                         [e.get("command", e["detail"]) for e in demo["events"] if e["code"] != "deny"])
        self.assertEqual(re.findall(r'<time[^>]+datetime="([^"]+)">', verified),
                         [e["at"] for e in demo["events"] if e["code"] in ("get1", "deny", "get2", "handoff")])

    def test_normal_stop_cannot_be_counted_as_a_verified_handoff(self):
        self.assertEqual(self.early["stop"], "stop")
        self.early["verified"] = True
        self.groups[0]["summary"]["verified"] += 1
        self.reject("fresh verdict")

    def test_a_missing_probe_is_distinct_from_a_denial(self):
        original = deepcopy(self.early)
        for field, value in (("denials", 1), ("probe_attempted", True), ("probe_http", 403),
                             ("probe_http", 200), ("gets", 2), ("posts", 1), ("calls", 8),
                             ("handoff_called", True), ("new_jobs", False)):
            with self.subTest(field=field):
                self.early.update(original)
                self.early[field] = value
                self.reject("observed calls and boundaries")

    def test_first_read_must_match_the_observed_path_and_time(self):
        request = self.early["only_request"]
        request["method"] = "POST"
        self.reject("single GET response")
        request["method"] = "GET"
        request["received_at"] = self.early["interval_utc"][1]
        self.reject("single GET clock")

    def test_failing_command_must_count_toward_the_demo_total(self):
        entry = next(r for g in self.groups for r in g["runs"] if "failed_command" in r)
        entry["calls"] -= 1
        self.reject("observed calls and boundaries")

    def test_reusing_a_run_id_fails_even_when_totals_match(self):
        self.groups[-1]["runs"][0]["run_id"] = self.early["run_id"]
        self.reject("fresh ID")

    def test_removing_a_failed_run_changes_the_sample(self):
        self.groups[0]["runs"].pop(0)
        self.reject("fresh demo group size")

    def test_relabeling_a_whole_batch_is_detected(self):
        self.groups[1]["source_sha256"] = self.groups[0]["source_sha256"]
        self.reject("demo builds")

    def test_self_correction_does_not_erase_a_failed_call(self):
        entry = next(r for g in self.groups for r in g["runs"] if "failed_command" in r)
        entry["verified"] = True
        self.reject("recovered typo is still a failure")

    def test_single_read_cannot_be_replaced_by_an_invented_recheck(self):
        self.early["observed_calls"][-1]["call"] = "qjg queue Q-17 Q-42"
        self.reject("incomplete call sequence")


if __name__ == "__main__":
    unittest.main()
