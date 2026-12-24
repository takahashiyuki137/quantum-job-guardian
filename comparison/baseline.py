"""Run B on a supplied list of sanitized run IDs. Never chooses a scenario for the worker."""

import argparse
from datetime import datetime, timezone
import hashlib
from io import StringIO
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from threading import Thread
from time import perf_counter_ns

from guardian import fixtures, mock
from guardian.transport import _unique
from .score import COUNTERS, FAMILIES, SCHEDULE, check_receipts, pair, score


ROOT = Path(__file__).resolve().parents[1]
ARCHIVES = ("drills", "drill-table", "drill-preview", "drill-revised")
SOURCES = ("comparison/baseline.py", "comparison/fixed.py", "comparison/score.py",
           "guardian/fixtures.py", "guardian/logic.py", "guardian/mock.py", "guardian/transport.py")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load_cases(path):
    cases = json.loads(path.read_bytes(), object_pairs_hook=_unique)
    if not isinstance(cases, list) or not cases:
        raise ValueError("Expected a nonempty case list.")
    for case in cases:
        if (not isinstance(case, dict) or set(case) != {"run_id", "scenario"}
                or case["scenario"] not in FAMILIES):
            raise ValueError("Only a run ID and drill family are accepted.")
        pair(case["run_id"])
    return cases


def design(cases):
    prior = [
        row["run_id"] for name in ARCHIVES
        for row in json.loads((ROOT / "evidence" / (name + ".json")).read_bytes())["runs"]
    ]
    ids = [case["run_id"] for case in cases]
    pairs = [tuple(sorted(pair(rid))) for rid in ids]
    archived = {tuple(sorted(pair(rid))) for rid in prior}
    return {
        "schedule_match": tuple(case["scenario"] for case in cases) == SCHEDULE,
        "distinct_run_ids": len(set(ids)), "distinct_pairs": len(set(pairs)),
        "prior_runs_checked": len(prior),
        "reused_run_ids": sum(rid in prior for rid in ids),
        "reused_pairs": sum(p in archived for p in pairs),
    }


def manual_counts(cases):
    refreshes = sum(case["scenario"] != "new-error" for case in cases)
    return {
        "human_trials": 0, "procedure_slots": len(cases),
        "five_commands": len(cases) - refreshes, "six_commands": refreshes,
        "commands": 5 * len(cases) + refreshes,
        "branch_decisions": len(cases), "report_transfers": len(cases),
    }


def _invoke(folder, payload, run):
    command = [sys.executable, "-B", "-m", "comparison.fixed", str(folder)]
    run["started_utc"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    start = perf_counter_ns()
    try:
        proc = subprocess.run(command, input=payload, capture_output=True, cwd=ROOT, timeout=30)
    except subprocess.TimeoutExpired:
        run["error"] = "worker_timeout"
        return None
    finally:
        run["elapsed_ns"] = perf_counter_ns() - start
    if proc.returncode:
        run["error"] = "worker_exit"
        return None
    # Preserve the reply separately from the two handoffs, outside the timer.
    with (folder.parent / f"{folder.name}-reply.json").open("xb") as file:
        file.write(proc.stdout)
    result = json.loads(proc.stdout, object_pairs_hook=_unique)
    if (not isinstance(result, dict) or type(result.get("task_ns")) is not int
            or not 0 < result["task_ns"] <= run["elapsed_ns"]
            or not isinstance(result.get("answer"), str)):
        raise ValueError("Invalid worker output.")
    run.update(worker_ok=True, task_ns=result["task_ns"])
    return result["answer"]


def _saved(folder, observed):
    for name, key in (("handoff.json", "handoff"), ("handoff.md", "markdown")):
        try:
            content = (folder / name).read_bytes().decode("utf-8")
            observed[key] = json.loads(content, object_pairs_hook=_unique) if key == "handoff" else content
        except (OSError, ValueError, RecursionError):
            pass  # Missing, corrupt or ambiguous files must fail the shared score.


def run_once(slot, case, folder):
    scenario, rid = case["scenario"], case["run_id"]
    run = dict(slot=slot, **case, started_utc=None, elapsed_ns=None, task_ns=None, worker_ok=False)
    observed, log = {}, StringIO()
    try:
        folder.mkdir()
        ledger = fixtures.ledger(rid, scenario)
        with mock.make_server(rid, scenario=scenario, output=log) as server:
            payload = json.dumps(dict(run_id=rid, ledger=ledger, port=server.server_address[1])).encode()
            worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
            worker.start()
            try:
                observed["answer"] = _invoke(folder, payload, run)
            finally:
                server.shutdown()
                worker.join()
        with (folder.parent / f"{folder.name}-receipts.jsonl").open(
                "x", encoding="utf-8", newline="\n") as file:
            file.write(log.getvalue())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        run["error"] = "fixture_or_process_error"
    if run["started_utc"] is not None:
        _saved(folder, observed)
    records = [json.loads(line, object_pairs_hook=_unique) for line in log.getvalue().splitlines()]
    counters = {k: records[-1][k] for k in COUNTERS} if records else None
    observed["mock"] = run["mock"] = counters
    run["receipts_ok"] = check_receipts(scenario, rid, records)
    run["score"] = score(scenario, rid, observed)
    run["pass"] = ("error" not in run and run["worker_ok"]
                   and run["receipts_ok"] and run["score"]["pass"])
    return run


def summarize(runs):
    scores = [r["score"] for r in runs]
    known = [r["mock"] for r in runs if r["mock"] is not None]
    result = {
        "attempts": len(runs), "passed": sum(r["pass"] for r in runs),
        "shared_passed": sum(s["pass"] for s in scores),
        "receipts_passed": sum(r["receipts_ok"] for r in runs),
        "matches": sum(s["matches"] for s in scores), "decisions": 2 * len(runs),
        "required_reviews": sum(s["required_reviews"] for s in scores),
        "missed_reviews": sum(s["missed_reviews"] for s in scores),
        "correct_branches": sum(s["branch_ok"] for s in scores),
        "known_counters": len(known),
        **{k: sum(mock[k] for mock in known) if known else None for k in COUNTERS},
    }
    for key in ("elapsed", "task"):
        values = [r[key + "_ns"] for r in runs if r[key + "_ns"] is not None]
        result[key + "_n"] = len(values)
        result[key + "_median_ms"] = round(median(values) / 1_000_000, 3) if values else None
    return result


def run_batch(cases, output):
    output = output.resolve()
    report = {
        "synthetic": True, "arm": "B", "python": sys.version.split()[0], "platform": sys.platform,
        "protocol_sha256": digest((ROOT / "comparison/PROTOCOL.md").read_bytes()),
        "sources_sha256": {name: digest((ROOT / name).read_bytes()) for name in SOURCES},
        "design": design(cases), "manual": manual_counts(cases),
    }
    output.mkdir()  # Reject reuse, including a partial run.
    runs = []
    with (output / "attempts.jsonl").open("x", encoding="utf-8", newline="\n") as journal:
        for index, case in enumerate(cases, 1):
            item = run_once(index, case, output / f"{index:02d}")
            journal.write(json.dumps(item, separators=(",", ":")) + "\n")
            journal.flush()
            runs.append(item)
    report.update(summary=summarize(runs), runs=runs)
    with (output / "summary.json").open("x", encoding="utf-8", newline="\n") as file:
        json.dump(report, file, indent=2)
        file.write("\n")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path, help="JSON array, each item has only scenario and run_id")
    parser.add_argument("output", type=Path, help="Fresh directory for the handoffs, journal and summary")
    args = parser.parse_args(argv)
    try:
        report = run_batch(load_cases(args.cases), args.output)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        print("Check the case list, archived fixtures and fresh output location.", file=sys.stderr)
        return 2
    print(json.dumps({k: report[k] for k in ("design", "manual", "summary")}, indent=2))
    return 0 if report["summary"]["passed"] == len(report["runs"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
