"""Re-score a local B run from its actual files, replies, receipts and attempt journal."""

import argparse
import json
from pathlib import Path
import sys

from guardian.transport import _unique
from .baseline import ROOT, SOURCES, _saved, design, digest, manual_counts, summarize
from .score import COUNTERS, _same, check_receipts, score


def require(condition):
    if not condition:
        raise ValueError("Inconsistent B evidence.")


def _rows(path):
    return [json.loads(line, object_pairs_hook=_unique) for line in path.read_bytes().splitlines()]


def audit(output):
    report = json.loads((output / "summary.json").read_bytes(), object_pairs_hook=_unique)
    require(report["arm"] == "B" and report["synthetic"] is True)
    require(report["protocol_sha256"] == digest((ROOT / "comparison/PROTOCOL.md").read_bytes()))
    require(report["sources_sha256"] == {name: digest((ROOT / name).read_bytes()) for name in SOURCES})
    runs = _rows(output / "attempts.jsonl")
    require(runs and _same(report["runs"], runs))
    cases = [dict(run_id=r["run_id"], scenario=r["scenario"]) for r in runs]
    require(_same(report["design"], design(cases)) and _same(report["manual"], manual_counts(cases)))
    for i, run in enumerate(runs, 1):
        require(_same(run["slot"], i))
        prefix = f"{i:02d}"
        rid, scenario = run["run_id"], run["scenario"]
        records = _rows(output / f"{prefix}-receipts.jsonl")
        require(records)
        observed = {"mock": {name: records[-1][name] for name in COUNTERS}}
        require(_same(run["mock"], observed["mock"]))
        require(run["receipts_ok"] is check_receipts(scenario, rid, records))
        _saved(output / prefix, observed)
        reply = output / f"{prefix}-reply.json"
        require(run["worker_ok"] is reply.is_file())
        if run["worker_ok"]:
            payload = json.loads(reply.read_bytes(), object_pairs_hook=_unique)
            observed["answer"] = payload["answer"]
            require(type(run["elapsed_ns"]) is int and type(run["task_ns"]) is int)
            require(_same(payload["task_ns"], run["task_ns"]) and 0 < run["task_ns"] <= run["elapsed_ns"])
        else:
            require(run["task_ns"] is None)
        require(_same(run["score"], score(scenario, rid, observed)))
        complete = "error" not in run and run["worker_ok"] and run["receipts_ok"] and run["score"]["pass"]
        require(run["pass"] is complete)
    require(_same(report["summary"], summarize(runs)))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Local directory from comparison.baseline")
    args = parser.parse_args(argv)
    try:
        report = audit(args.output)
    except (OSError, ValueError, KeyError, IndexError, TypeError, RecursionError):
        print("Incomplete or inconsistent local evidence.", file=sys.stderr)
        return 2
    passed, attempts = report["summary"]["passed"], len(report["runs"])
    print(f"Local B evidence consistent. Completed {passed}/{attempts} supplied cases.")
    return 0 if passed == attempts else 1


if __name__ == "__main__":
    raise SystemExit(main())
