"""Independent expected times, amounts, identity checks and report challenges."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from recoverylab.watch import Watch, encode
from .study import admission, assess, capacity, frame, plan, save_capture, simulate, timeline, verify


class Fortnight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = TemporaryDirectory(dir=Path(__file__).resolve().parent)
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name)
        cls.summary, cls.rows = simulate(cls.root)

    def test_restored_schedule_has_one_late_read_and_no_catch_up_burst(self):
        times = [0, 60, 180, 420, 900, 1860, 3780, 7620, 15300]
        times.extend(range(86400, 1209601, 21600))
        self.assertEqual([r["second"] for r in self.rows], times)
        self.assertEqual(self.summary["restarts"], [
            dict(second=60, due=60, restored_reads=1),
            dict(second=86400, due=30660, restored_reads=9)])
        self.assertEqual((self.summary["pulses"], self.summary["max_gap_s"]), (317, 72000))
        for i, r in enumerate(self.rows):
            self.assertEqual("missed_heartbeat" in r["flags"], i >= 9)
            self.assertEqual(r["observed_s"], None if i in (1, 2) else times[i])

    def test_hold_allows_reads_one_saved_sample_and_delivery_after_restart(self):
        states = [("RUNNING", "WAIT")] + [("UNKNOWN", "REVIEW")] * 2
        states += [("COMPLETED", "CHECK_RESULT")] * 59
        self.assertEqual([(r["status"], r["action"]) for r in self.rows], states)
        self.assertEqual({r["job"] for r in self.rows}, {"Q-802"})
        self.assertEqual({r["new_work"] for r in self.rows}, {"HOLD"})
        self.assertEqual({r["repeated_request"] for r in self.rows}, {"DUPLICATE"})
        self.assertEqual(self.summary["saved_s"], [420])
        self.assertEqual(self.summary["notices"], [
            dict(second=0, created=1, ack=False), dict(second=60, created=0, ack=True)])
        self.assertEqual(len(list(self.root.glob("*.notice"))), 1)
        self.assertEqual(self.summary["checks"], dict(false_success=False, evidence=True))

    def test_provisional_zero_and_late_final(self):
        pending = dict(window_confirmed=0, held=12, final=None)
        self.assertEqual(capacity(plan(), 602999, pending)["week_confirmed"], 20)
        self.assertEqual(capacity(plan(), 603000, pending)["week_confirmed"], 0)
        self.assertEqual(next(r["second"] for r in self.rows if r["second"] >= 603000), 604800)
        for row in self.rows:
            t, b = row["second"], row["usage"]
            self.assertEqual(b["hour_confirmed"], 20 if t < 1800 else 0)
            self.assertEqual(b["week_confirmed"], (68 if t < 259200 else 0) + (20 if t < 603000 else 0))
            self.assertEqual((b["held"], b["final"]), (12, None) if t < 1209600 else (0, 15))
            self.assertEqual("above_reserve" in row["flags"], t == 1209600)
            self.assertEqual("hourly_rate" in b["active"], t < 1800)
            self.assertEqual("week_limit" in b["active"], t < 259200)
            self.assertIn("hourly_rate", row["flags"])
            self.assertIn("week_limit", row["flags"])

    def test_report_rejects_broken_checkpoint_sample_and_lifted_hold(self):
        self.assertTrue(verify(self.root, plan()))
        self.assertFalse(verify(self.root, plan(21)))
        forged = deepcopy(self.summary["report"])
        forged["final"].update(new_work="HUMAN_REVIEW", flags=[])
        substituted = deepcopy(self.summary["sample"])
        substituted["actual"]["seed"] = 37
        for name, data in (("report.json", encode(forged)), ("sample.json", encode(substituted)),
                           ("events.head", b""), ("events", b"[]\n")):
            path = self.root / name
            original = path.read_bytes()
            try:
                path.write_bytes(data)
                self.assertFalse(verify(self.root, plan()), name)
            finally:
                path.write_bytes(original)
        self.assertTrue(verify(self.root, plan()))

    def test_conflicting_archive_is_never_overwritten(self):
        data, state = frame(420), Watch(plan())
        state.apply([420, "read", data])
        data["capture"]["counts"] = {"00": 128}
        with self.assertRaises(ValueError):
            save_capture(self.root, state, data)
        self.assertTrue(verify(self.root, plan()))

    def test_frozen_bytes(self):
        expected = Path(__file__).with_name("results.json").read_bytes()
        self.assertEqual(expected, (json.dumps(self.summary, indent=2) + "\n").encode("ascii"))


class Decisions(unittest.TestCase):
    def test_configurable_hour_limit_and_open_left_endpoint(self):
        budget = dict(window_confirmed=0, held=12, final=None)
        for pct, t, expected in ((19, 1799, True), (20, 1799, True), (21, 1799, False),
                                 (20, 1800, False), (20, 3600, False)):
            self.assertEqual("hourly_rate" in capacity(plan(pct), t, budget)["active"], expected)
        budget.update(held=0, final=15)
        self.assertEqual(capacity(plan(15), 3599, budget)["active"], ["hourly_rate"])
        self.assertEqual(capacity(plan(15), 3600, budget)["active"], [])
        for pct in (False, 0, -1, 101, 0.2, "20"):
            with self.assertRaises(ValueError):
                plan(pct)
        self.assertEqual(admission(plan(), "new", []), "HUMAN_REVIEW")
        self.assertEqual(admission(plan(), "sample-2", []), "DUPLICATE")

    def test_ambiguous_receipts_or_changed_execution_alone_can_hold(self):
        p = dict(plan(21), prior=0)
        for issue in ("clean", "duplicate", "layout", "wrong_id", "unknown_seed"):
            data, state = frame(420), Watch(p)
            # The control and every single-fault case have the original predecessor.
            sample = data["capture"]
            sample["previous"] = dict(p["previous"], counts={"00": 66, "11": 62})
            if issue != "unknown_seed":
                sample["actual"]["seed"] = 37
            receipt = data["receipts"][0]
            if issue == "duplicate":
                data.update(count=2, receipts=[receipt, deepcopy(receipt)])
            elif issue == "layout":
                receipt["plan"]["layout"].reverse()
            elif issue == "wrong_id":
                receipt["job"] = "Q-999"
            state.apply([420, "read", data])
            row, = timeline(state, sample)
            self.assertEqual(row["usage"]["active"], [])
            self.assertEqual(row["new_work"], "HUMAN_REVIEW" if issue == "clean" else "HOLD")
            if issue in ("clean", "unknown_seed"):
                outcome = assess(p, sample)
                self.assertFalse(outcome["missing_original"])
                self.assertEqual(outcome["changed"], [])
                self.assertEqual(outcome["unknown"], [] if issue == "clean" else ["seed"])
                self.assertEqual(row["flags"], [] if issue == "clean" else ["series_review"])
                self.assertEqual(row["action"], "CHECK_RESULT")
            else:
                self.assertEqual(row["action"], "REVIEW")

    def test_later_sample_cannot_replace_a_time_dependent_predecessor(self):
        p, sample = plan(), frame(420)["capture"]
        outcome = assess(p, sample)
        self.assertTrue(outcome["counts_and_id_match"])
        self.assertEqual(outcome["unknown"], ["seed"])
        self.assertIsNone(sample["actual"]["seed"])
        sample["actual"]["seed"] = 37
        for candidate in (None, sample["later"], p["previous"],
                          dict(p["previous"], slot_s=1, counts={"00": 128})):
            sample["previous"] = candidate
            self.assertTrue(assess(p, sample)["missing_original"])
            self.assertEqual(assess(p, sample)["decision"], "REVIEW")

    def test_exact_conditions_are_distinct_from_valid_shot_totals(self):
        p, sample = plan(), frame(420)["capture"]
        sample["actual"]["seed"] = 37
        sample["previous"] = dict(p["previous"], counts={"00": 66, "11": 62})
        self.assertEqual(assess(p, sample)["decision"], "CONDITIONS_MATCH")
        for key in ("calibration", "initial_state", "shots", "seed", "compiler", "runtime",
                    "device", "layout", "sequence", "slot_s", "circuit", "request"):
            trial = deepcopy(sample)
            del trial["actual"][key]
            self.assertEqual(assess(p, trial)["unknown"], [key])
            trial["actual"][key] = False
            self.assertEqual(assess(p, trial)["changed"], [key])
            self.assertEqual(assess(p, trial)["decision"], "REVIEW")
        for patch in (dict(job="Q-803"), dict(request="sample-3"), dict(counts={"11": 127}),
                      dict(counts={"00": True, "11": 127}), dict(counts={"00": -1, "11": 129})):
            self.assertFalse(assess(p, dict(sample, **patch))["counts_and_id_match"])
