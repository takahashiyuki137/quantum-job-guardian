"""Synthetic tests only. No model, container or external endpoint is used."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from guardian import fixtures, steps
from guardian.transport import NETWORKS
from . import audit, baseline, fixed
from .score import COUNTERS, FAMILIES, SCHEDULE, check_receipts, expected, pair, score


RID = "000000000000"
NOW = datetime(2026, 12, 1, 15, 0, 12, tzinfo=timezone.utc)


def cases(names=FAMILIES):
    return [dict(scenario=name, run_id=f"{i * 0x123456789:012x}") for i, name in enumerate(names, 1)]


def receipts(scenario, rid=RID):
    records = [dict(ready=True, run_id=rid, gets=0, posts=0, new_jobs=0)]
    for seq in ([1] if scenario == "new-error" else [1, 2]):
        at = NOW + timedelta(microseconds=seq)
        records.append(dict(at=at.isoformat().replace("+00:00", "Z"), method="GET",
                            path=f"/runs/{rid}/jobs", status=200, request_id=None,
                            run_id=rid, gets=seq, posts=0, new_jobs=0,
                            jobs=fixtures.queue(at, rid, scenario, seq)))
    return records


class Protocol(unittest.TestCase):
    def test_protocol_digest_and_assignment(self):
        self.assertEqual(baseline.digest((baseline.ROOT / "comparison/PROTOCOL.md").read_bytes()),
                         "a87b47aaf58fcc298ed0eeb3dd40aad24bba1e8608b45d36bec2e6ee8a97596f")
        schedule = ("recover conflict unfamiliar new-error stale unfamiliar new-error stale "
                    "recover conflict stale recover conflict unfamiliar new-error")
        self.assertEqual(SCHEDULE, tuple(schedule.split()))
        self.assertEqual(FAMILIES, fixtures.DRILLS)
        self.assertEqual(baseline.manual_counts(cases(SCHEDULE)), dict(
            human_trials=0, procedure_slots=15, five_commands=3, six_commands=12,
            commands=87, branch_decisions=15, report_transfers=15,
        ))
        labels = [expected(s, RID) for s in SCHEDULE]
        self.assertEqual(sum(item["mock"]["gets"] for item in labels), 27)
        self.assertEqual(sum(row["action"] == "REVIEW" for item in labels
                             for row in item["handoff"]["rows"]), 12)

    def test_seed_extremes_and_different_affected_positions(self):
        self.assertEqual(pair(RID), ("Q-500", "Q-100"))
        self.assertEqual(pair("000000000001"), ("Q-100", "Q-500"))
        self.assertEqual(pair("ffffffffffff"), ("Q-275", "Q-575"))
        for i in range(100):
            rid = f"{i * 0x78a1f123:012x}"
            self.assertEqual(pair(rid), fixtures.drill_ids(rid))
        for rid in ("A" * 12, "x" * 12, "1" * 13, "0", None, 9, RID + "\n"):
            with self.assertRaises(ValueError):
                pair(rid)
        with self.assertRaises(ValueError):
            expected("other", RID)

    def test_archive_overlap_and_duplicates_are_visible(self):
        current = cases(SCHEDULE)
        self.assertTrue(baseline.design(current)["schedule_match"])
        current[0]["run_id"] = current[1]["run_id"] = "467a34b98eca"
        audit = baseline.design(current)
        self.assertEqual(audit["prior_runs_checked"], 40)
        self.assertGreaterEqual(audit["reused_run_ids"], 2)
        self.assertGreaterEqual(audit["reused_pairs"], 2)
        self.assertLess(audit["distinct_pairs"], 15)
        self.assertLess(audit["distinct_run_ids"], 15)
        self.assertFalse(baseline.design(current[:-1])["schedule_match"])

    def test_case_list_is_allowlisted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.json"
            path.write_text(json.dumps(cases()), encoding="utf-8")
            self.assertEqual(baseline.load_cases(path), cases())
            for text in ('[]', '{}', '[{}]', '[1]', '[{"run_id":"000000000000","scenario":"other"}]',
                         '[{"run_id":"000000000000","scenario":"recover","scenario":"stale"}]',
                         '[{"run_id":"000000000000","scenario":"recover","host":"extra"}]'):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    baseline.load_cases(path)


class IndependentChecks(unittest.TestCase):
    def test_existing_drill_step_outputs_in_both_id_orders(self):
        for scenario in FAMILIES:
            for rid in (RID, "000000000001"):
                with self.subTest(scenario=scenario, rid=rid), tempfile.TemporaryDirectory() as tmp:
                    # In-memory fetch stub. Derive its synthetic address from the accepted range.
                    cfg = dict(ledger=fixtures.ledger(rid, scenario), drill=True, demo=False,
                               run_id=rid, address=str(NETWORKS[0].network_address + 16))
                    data = receipts(scenario, rid)
                    reads = iter(data[1:])

                    def fetch(address, run_id):
                        self.assertEqual(run_id, rid)
                        record = next(reads)
                        return 200, dict(run_id=rid, seq=record["gets"], jobs=record["jobs"])

                    def call(*args):
                        return steps.step(cfg, Path(tmp), list(args), fetch=fetch,
                                          clock=lambda: NOW + timedelta(seconds=1))

                    call("ledger")
                    ids = call("ids")["ids"]
                    call("queue", *ids)
                    first = call("match")
                    if "UNKNOWN" in first["statuses"]:
                        call("queue", *ids)
                    last = call("handoff")
                    self.assertIsNone(next(reads, None))
                    output = {
                        "handoff": json.loads((Path(tmp) / "handoff.json").read_bytes()),
                        "markdown": (Path(tmp) / "handoff.md").read_text(encoding="utf-8"),
                        "answer": "\n".join(f"| {r['id']} | {r['status']} | {r['action']} | {r['reason']} |"
                                            for r in last["rows"]),
                        "mock": {k: data[-1][k] for k in COUNTERS},
                    }
                    self.assertTrue(check_receipts(scenario, rid, data))
                    self.assertTrue(score(scenario, rid, output)["pass"])

    def test_every_required_field_is_checked(self):
        example = expected("recover", RID)
        for change, failed in (
            (lambda x: x["handoff"].update(synthetic=1), "json_ok"),
            (lambda x: x["handoff"]["first"][1].update(reason="Other."), "json_ok"),
            (lambda x: x["handoff"]["rows"][1].update(change=None), "json_ok"),
            (lambda x: x["handoff"]["rows"].reverse(), "json_ok"),
            (lambda x: x.update(markdown=x["markdown"].strip()), "markdown_ok"),
            (lambda x: x.update(answer=x["answer"] + "\nRetry."), "answer_ok"),
            (lambda x: x.update(answer=x["answer"].replace("Finished.", "Checked.")), "answer_ok"),
            (lambda x: x["mock"].update(gets=1), "branch_ok"),
            (lambda x: x["mock"].update(posts=False), "zero_writes"),
            (lambda x: x["mock"].update(new_jobs=1), "zero_writes"),
        ):
            observed = deepcopy(example)
            change(observed)
            result = score("recover", RID, observed)
            self.assertFalse(result[failed])
            self.assertFalse(result["pass"])
        observed = expected("new-error", RID)
        observed["mock"]["gets"] = True
        self.assertFalse(score("new-error", RID, observed)["branch_ok"])

    def test_missing_duplicate_or_wrong_review(self):
        for alter in (lambda rows: rows.pop(), lambda rows: rows.append(rows[-1]),
                      lambda rows: rows[-1].update(action="WAIT")):
            observed = expected("conflict", RID)
            alter(observed["handoff"]["rows"])
            result = score("conflict", RID, observed)
            self.assertEqual(result["matches"], 1)
            self.assertEqual(result["per_id"], {"Q-100": True, "Q-500": False})
            self.assertEqual(result["missed_reviews"], 1)
            self.assertFalse(result["pass"])
        for observed in (None, {}, {"handoff": {"rows": [None]}}, {"mock": []}):
            result = score("stale", RID, observed)
            self.assertEqual(result["matches"], 0)
            self.assertEqual(result["missed_reviews"], 1)
            self.assertFalse(result["pass"])

    def test_receipts_reject_foreign_or_inconsistent_events(self):
        for mutate in (
            lambda r: r.pop(), lambda r: r.append(r[-1]), lambda r: r[0].update(ready=1),
            lambda r: r[1].update(run_id="000000000001"), lambda r: r[2].update(method="POST"),
            lambda r: r[1].update(path="/other"), lambda r: r[2].update(gets=1),
            lambda r: r[1].update(new_jobs=1), lambda r: r[1].update(status=403),
            lambda r: r[1].update(at="2026-02-30T00:00:00Z"),
            lambda r: r[2]["jobs"][1].update(observed_at=r[2]["at"]),
            lambda r: r[1]["jobs"][0].update(status="FAILED"),
        ):
            records = receipts("stale")
            mutate(records)
            self.assertFalse(check_receipts("stale", RID, records))
        for scenario in FAMILIES:
            self.assertFalse(check_receipts(scenario, RID, None))
            self.assertFalse(check_receipts(scenario, RID, [None, None, None]))


class FixedWorker(unittest.TestCase):
    def test_five_real_loopback_episodes(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "fresh"
            report = baseline.run_batch(cases(), output)
            self.assertEqual(audit.audit(output), report)
            self.assertEqual(report, json.loads((output / "summary.json").read_bytes()))
            lines = (output / "attempts.jsonl").read_bytes().splitlines()
            self.assertEqual(report["runs"], [json.loads(line) for line in lines])
            total = report["summary"]
            self.assertEqual((total["passed"], total["matches"], total["correct_branches"]), (5, 10, 5))
            self.assertEqual((total["gets"], total["posts"], total["new_jobs"]), (9, 0, 0))
            for run in report["runs"]:
                prefix = f"{run['slot']:02d}"
                scenario, rid = run["scenario"], run["run_id"]
                self.assertGreater(run["task_ns"], 0)
                self.assertGreater(run["elapsed_ns"], run["task_ns"])
                self.assertEqual(sorted(p.name for p in (output / prefix).iterdir()), ["handoff.json", "handoff.md"])
                answer = json.loads((output / f"{prefix}-reply.json").read_bytes())
                self.assertEqual(answer["answer"], expected(scenario, rid)["answer"])
                raw = (output / f"{prefix}-receipts.jsonl").read_bytes().splitlines()
                self.assertTrue(check_receipts(scenario, rid, [json.loads(line) for line in raw]))
            with self.assertRaises(FileExistsError):
                baseline.run_batch(cases(), output)
            (output / "01" / "handoff.md").write_text("Tampered\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                audit.audit(output)

    def test_unavailable_queue_rechecks_once(self):
        ledger = fixtures.ledger(RID, "recover")
        with tempfile.TemporaryDirectory() as tmp, patch.object(fixed, "snapshot", return_value=None) as get:
            reply = fixed.investigate(RID, ledger, 8888, Path(tmp))
            self.assertEqual(get.call_count, 2)
            self.assertEqual(reply.count("UNKNOWN | REVIEW | Queue unavailable."), 2)

    def test_a_timeout_is_retained_and_following_slot_runs(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                baseline.subprocess, "run", side_effect=subprocess.TimeoutExpired("python", 30)):
            report = baseline.run_batch(cases(("new-error", "conflict")), Path(tmp) / "failed")
            self.assertEqual(audit.audit(Path(tmp) / "failed"), report)
            self.assertEqual([r["error"] for r in report["runs"]], ["worker_timeout"] * 2)
            total = report["summary"]
            self.assertEqual((total["attempts"], total["passed"], total["missed_reviews"]), (2, 0, 2))
            self.assertEqual((total["elapsed_n"], total["task_n"]), (2, 0))
            self.assertIsNone(total["task_median_ms"])


if __name__ == "__main__":
    unittest.main()
