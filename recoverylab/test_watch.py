"""Independent expectations for the fictional clock, controls and negative cases."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .drills import JOB, markdown, needs_review, notify, packet, plan_for, run, simulate, snapshot, verify_pair
from .watch import DAY, HOUR, MAX_READS, Watch, append, identity, resume


class Scenarios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = [run(case) for case in range(13)]

    def test_all_decisions_and_file_verdicts(self):
        # The reference is fixed separately from the producer and its recorded bytes.
        trace = ("D", "?RD", "RD", "?" * 64, "?", "??", "?D", "QR?D", "D" * 41,
                 "D", "RD", "D", "?")
        codes = {"D": ("COMPLETED", "CHECK_RESULT"), "?": ("UNKNOWN", "REVIEW"),
                 "R": ("RUNNING", "WAIT"), "Q": ("QUEUED", "WAIT")}
        for i, (summary, events) in enumerate(self.samples):
            with self.subTest(case=i):
                self.assertEqual([(e["status"], e["action"]) for e in events], [codes[c] for c in trace[i]])
                self.assertEqual(summary["pair_checks"], {11: [False, True], 12: [False]}.get(i, [True]))
                self.assertEqual(summary["notice"]["topic"],
                                 "review" if i in (3, 4, 5, 8, 10, 12) else "handoff")

    def test_lost_ack_and_crash_preserve_uncertainty_until_unique_link(self):
        _, rows = self.samples[1]
        self.assertIsNone(rows[0]["job"])
        self.assertEqual(rows[0]["reason"], "unavailable")
        self.assertEqual([r["job"] for r in rows[1:]], [JOB, JOB])
        self.assertEqual(self.samples[2][0]["restarts_s"], [0])
        self.assertEqual(self.samples[2][1][0]["job"], JOB)

    def test_backoff_limit_and_no_candidate_ever_bound(self):
        summary, rows = self.samples[3]
        self.assertEqual([r["second"] for r in rows[:5]], [0, 60, 180, 420, 900])
        self.assertTrue(all(r["job"] is None and r["reason"] == "no_receipt" for r in rows))
        self.assertEqual(max(b["second"] - a["second"] for a, b in zip(rows, rows[1:])), 21600)
        self.assertEqual((summary["reads"], summary["pulses"], summary["seconds"]), (64, 332, 1197060))
        self.assertIn("read_limit", summary["final"]["alerts"])
        self.assertEqual(summary["final"]["budget"]["held"], 12)
        self.assertIsNone(summary["final"]["budget"]["final"])

    def test_unknown_is_causal(self):
        for case, reasons in ((4, ["ambiguous"]), (5, ["identity", "conditions"]),
                              (6, ["stale"]), (7, ["out_of_order"]), (12, ["missing_result"])):
            rows = self.samples[case][1]
            self.assertEqual([r["reason"] for r in rows if r["action"] == "REVIEW"], reasons)
        self.assertIsNone(self.samples[4][0]["final"]["job"])
        self.assertEqual(self.samples[6][1][0]["second"], 601)

    def test_delayed_settlement_across_window(self):
        summary, rows = self.samples[8]
        self.assertEqual(summary["reads_during_hold"], 41)
        self.assertEqual(summary["seconds"], 700260)
        self.assertEqual(summary["final"]["alerts"], ["above_reserve", "cap"])
        for row in rows[:-1]:
            self.assertEqual(row["budget"], dict(estimate=7, final=None, held=12,
                             window_confirmed=90 if row["second"] < 3 * DAY else 0))
        self.assertEqual(rows[-1]["budget"], dict(estimate=7, final=15, held=0, window_confirmed=0))

    def test_notification_and_restarted_monitor(self):
        notice = self.samples[9][0]["notice"]
        self.assertEqual((notice["deliveries"], notice["created"], notice["last_delay_s"]), (2, 1, 60))
        summary, events = self.samples[10]
        self.assertEqual(summary["restarts_s"], [10920])
        self.assertEqual(summary["max_pulse_gap_s"], 10920)
        self.assertEqual(summary["final"]["alerts"], ["missed_heartbeat"])
        self.assertEqual([e["second"] for e in events], [0, 10920])


class AdversarialInputs(unittest.TestCase):
    def setUp(self):
        self.plan = plan_for(0)
        self.intent = self.plan["intent"]
        self.frame = snapshot(self.intent, 0, 1, 0)

    def test_every_condition_is_required_and_types_do_not_coerce(self):
        for field in self.intent:
            for missing in (False, True):
                with self.subTest(field=field, missing=missing):
                    trial = deepcopy(self.frame)
                    plan = trial["receipts"][0]["plan"]
                    if missing:
                        del plan[field]
                    else:
                        plan[field] = True if field == "sequence" else "changed"
                    self.assertEqual(identity(self.intent, None, trial), (None, "conditions"))

    def test_no_partial_page_or_duplicate_can_bind(self):
        for patch in (dict(complete=False), dict(count=2), dict(count=True),
                      dict(receipts=None), dict(count=2, receipts=self.frame["receipts"] * 2)):
            self.assertIsNone(identity(self.intent, None, dict(self.frame, **patch))[0])

    def test_reversed_layout_does_not_change_recorded_intent(self):
        self.frame["receipts"][0]["plan"]["layout"].reverse()
        self.assertEqual(self.intent["layout"], [1, 4])
        self.assertEqual(identity(self.intent, None, self.frame), (None, "conditions"))

    def test_same_alias_from_a_different_investigation_cannot_supply_evidence(self):
        other = snapshot(plan_for(2)["intent"], 0, 1, 0)
        for key in ("queue", "result", "meter"):
            state = Watch(self.plan)
            state.apply([0, "read", dict(self.frame, **{key: other[key]})])
            if key == "meter":
                self.assertIsNone(state.settled)
                self.assertEqual(state.funds()["held"], 12)
            else:
                self.assertEqual(state.history[-1]["action"], "REVIEW")

    def test_permanent_identity_conflict_even_if_one_candidate_disappears(self):
        watch = Watch(self.plan)
        watch.apply([0, "read", snapshot(self.intent, 4, 1, 0)])
        watch.apply([60, "read", self.frame])
        self.assertEqual(watch.history[-1]["reason"], "prior_conflict")
        self.assertIsNone(watch.bound)

    def test_queue_errors_cannot_be_dropped_from_success_or_wait(self):
        for status in ("COMPLETED", "QUEUED", "RUNNING", "FAILED"):
            with self.subTest(status=status):
                state = Watch(self.plan)
                frame = deepcopy(self.frame)
                frame["queue"].update(state=status, error="INVALID_SHOTS")
                state.apply([0, "read", frame])
                row = state.history[-1]
                expected = "FAILED" if status == "FAILED" else "UNKNOWN"
                self.assertEqual((row["status"], row["action"]), (expected, "REVIEW"))
                self.assertTrue(needs_review(row))
                if status != "FAILED":
                    self.assertIsNone(row["budget"]["final"])

    def test_explicit_cross_job_or_ticket_mismatch_stays_under_review(self):
        for key in ("queue", "meter", "result"):
            for field, value in (("job", "Q-502"), ("request", "other-ticket")):
                with self.subTest(key=key, field=field):
                    state = Watch(self.plan)
                    frame = deepcopy(self.frame)
                    frame[key][field] = value
                    state.apply([0, "read", frame])
                    state.apply([60, "read", snapshot(self.intent, 0, 2, 60)])
                    for row in state.history:
                        self.assertEqual((row["status"], row["action"]), ("UNKNOWN", "REVIEW"))
                        self.assertIn("identity_conflict", row["alerts"])
                        self.assertEqual(row["budget"]["held"], 12)
                        self.assertTrue(needs_review(row))

    def test_conflicting_terminal_states_cannot_be_silently_cleared(self):
        for first, second in (("COMPLETED", "FAILED"), ("FAILED", "COMPLETED")):
            watch = Watch(self.plan)
            for t, status in ((0, first), (60, second), (180, first)):
                data = snapshot(self.intent, 0, 1, t)
                data["queue"]["state"] = status
                watch.apply([t, "read", data])
            for row in watch.history[1:]:
                self.assertIn("terminal_conflict", row["alerts"])
                self.assertEqual((row["status"], row["action"]), ("UNKNOWN", "REVIEW"))
                self.assertTrue(needs_review(row))

    def test_pending_usage_keeps_visible_review_until_settled(self):
        state = Watch(self.plan)
        frame = deepcopy(self.frame)
        frame["meter"]["final"] = False
        state.apply([0, "read", frame])
        before = packet(state, "example")
        self.assertTrue(needs_review(before))
        self.assertIn(b"Usage pending", markdown(before))
        self.assertIn(b"Manual review required", markdown(before))
        state.apply([60, "read", snapshot(self.intent, 0, 2, 60)])
        after = packet(state, "example")
        self.assertFalse(needs_review(after))
        self.assertNotIn(b"Usage pending", markdown(after))

    def test_unexpected_queue_time_or_result_cannot_clear_review(self):
        for key, change in (
            ("queue", {"at": -1}), ("queue", {"at": 1}), ("queue", {"at": False}),
            ("queue", {"state": "DONE"}), ("queue", {"job": "Q-502"}),
            ("result", {"shots": 127}), ("result", {"available": 1}),
            ("result", {"job": "Q-502"}),
        ):
            trial = deepcopy(self.frame)
            trial[key].update(change)
            state = Watch(self.plan)
            state.apply([0, "read", trial])
            self.assertEqual(state.history[-1]["action"], "REVIEW")

    def test_terminal_and_simultaneous_conflicts(self):
        for at, code in ((0, "out_of_order"), (60, "terminal_conflict")):
            watch = Watch(self.plan)
            watch.apply([0, "read", self.frame])
            later = snapshot(self.intent, 2, 1, at)
            watch.apply([60, "read", later])
            self.assertEqual(watch.history[-1]["reason"], code)

    def test_usage_never_comes_from_wall_time_or_ambiguous_meter(self):
        for patch in (dict(amount=0), dict(amount=-5), dict(amount=True), dict(final=1),
                      dict(final=False), dict(job="Q-999"), dict(amount=None),
                      dict(reported_s=1), dict(reported_s=None), dict(reported_s=True)):
            frame = dict(self.frame, meter=dict(self.frame["meter"], **patch))
            watch = Watch(self.plan)
            watch.apply([0, "read", frame])
            watch.apply([10 * DAY, "read", None])
            self.assertEqual(watch.funds(), dict(estimate=7, held=12, final=None, window_confirmed=0))

    def test_duplicate_charge_is_idempotent_and_disagreement_holds(self):
        watch = Watch(self.plan)
        for t, amount in ((0, 9), (60, 9), (180, 10), (420, 9)):
            frame = snapshot(self.intent, 0, 1, t)
            frame["meter"]["amount"] = amount
            watch.apply([t, "read", frame])
        self.assertEqual([r["budget"]["final"] for r in watch.history], [9, 9, None, None])
        self.assertIn("conflicting_meter", watch.alerts)
        self.assertEqual(watch.funds()["held"], 12)

    def test_exact_budget_ceiling_keeps_existing_reads_alive(self):
        watch = Watch(dict(self.plan, prior=88))
        self.assertIn("cap", watch.alerts)
        watch.apply([0, "read", self.frame])
        self.assertEqual(watch.history[0]["action"], "CHECK_RESULT")
        self.assertEqual(watch.history[0]["alerts"], ["cap"])

    def test_phase_regression_is_not_an_ordinary_wait(self):
        watch = Watch(self.plan)
        watch.apply([0, "read", snapshot(self.intent, 2, 1, 0)])
        later = snapshot(self.intent, 2, 1, 60)
        later["queue"]["state"] = "QUEUED"
        watch.apply([60, "read", later])
        self.assertEqual(watch.history[-1]["reason"], "phase_regression")
        self.assertEqual(watch.history[-1]["action"], "REVIEW")

    def test_clock_window_and_read_limit_enforced_by_reducer(self):
        watch = Watch(self.plan)
        watch.apply([0, "read", None])
        for t in (-1, 59, 14 * DAY + 1, False):
            with self.assertRaises(ValueError):
                watch.apply([t, "read", None])
            self.assertEqual((watch.now, watch.reads), (0, 1))
        for _ in range(1, MAX_READS):
            watch.apply([watch.due, "read", None])
        with self.assertRaises(ValueError):
            watch.apply([14 * DAY, "read", None])


class OnDisk(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.path = self.root / "observations"
        self.plan = plan_for(0)

    def test_persisted_schedule_cannot_poll_early(self):
        summary, _ = simulate(self.root, 0)
        state, key = resume(self.path, self.plan)
        self.assertEqual(key, summary["final"]["head"])
        self.assertEqual(state.due, 60)
        with self.assertRaises(ValueError):
            state.apply([0, "read", None])
        with self.assertRaises(ValueError):
            resume(self.path, plan_for(1))
        with self.assertRaises(ValueError):
            append(self.path, "", self.plan)
        self.assertEqual(resume(self.path, self.plan)[1], key)

    def test_reject_stale_mixed_and_broken_files(self):
        simulate(self.root, 0)
        self.assertTrue(verify_pair(self.root, self.plan, as_of=300))
        self.assertFalse(verify_pair(self.root, self.plan, as_of=301))
        self.assertFalse(verify_pair(self.root, self.plan, as_of=-1))
        self.assertFalse(verify_pair(self.root, plan_for(1), as_of=0))
        for name in ("handoff.json", "handoff.md", "observations", "observations.head"):
            path = self.root / name
            original = path.read_bytes()
            path.write_bytes(original[:-1])
            self.assertFalse(verify_pair(self.root, self.plan, as_of=0))
            path.write_bytes(original)

    def test_truncated_suffix_is_rejected_even_at_a_record_boundary(self):
        key = append(self.path, "", self.plan)
        prefix = self.path.read_bytes()
        append(self.path, key, [0, "read", None])
        self.path.write_bytes(prefix)
        with self.assertRaises(ValueError):
            resume(self.path, self.plan)

    def test_same_status_in_a_different_journal_cannot_supply_a_missing_file(self):
        summary, _ = simulate(self.root, 0)
        stale = dict(summary["final"], head="previous")
        (self.root / "handoff.md").write_bytes(markdown(stale))
        self.assertFalse(verify_pair(self.root, self.plan, as_of=0))

    def test_explicit_identity_conflict_survives_a_journal_restart(self):
        key = append(self.path, "", self.plan)
        data = snapshot(self.plan["intent"], 0, 1, 0)
        data["result"]["request"] = "another-ticket"
        append(self.path, key, [0, "read", data])
        state, _ = resume(self.path, self.plan)
        state.apply([60, "read", snapshot(self.plan["intent"], 0, 2, 60)])
        self.assertIn("identity_conflict", state.alerts)
        self.assertEqual(state.history[-1]["action"], "REVIEW")

    def test_missing_checkpoint_does_not_start_another_record(self):
        simulate(self.root, 0)
        data = self.path.read_bytes()
        self.path.with_suffix(".head").unlink()
        self.assertFalse(verify_pair(self.root, self.plan, as_of=0))
        with self.assertRaises(FileNotFoundError):
            resume(self.path, self.plan)
        self.assertEqual(self.path.read_bytes(), data)

    def test_unacknowledged_notice_stops_after_three_attempts(self):
        first = notify(self.root, ("example", "review"), lost_acks=6)
        self.assertEqual(first, dict(deliveries=3, created=1, acknowledged=False, last_delay_s=180))
        again = notify(self.root, ("example", "review"), lost_acks=0)
        self.assertEqual(again["created"], 0)
        self.assertEqual(len(list(self.root.glob("*.notice"))), 1)
