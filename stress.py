"""LOCAL synthetic workload. Run python3 -B stress.py --full for 100,000 job IDs.

Each job has two observations. The score checks status, recommended action, the
change since the first read and a short reason cue. A false-safe decision means
the key requires REVIEW and the output recommends a different action. Missing,
duplicate or unexpected rows fail independently. No submission is performed.

Each batch also reuses its IDs for one simulated polling failure (queue=None).
These checks have a separate denominator. The string UNAVAILABLE in an ordinary
queue row is an unknown status, not an outage. Timings include only reconcile().
"""

import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
from random import Random
from statistics import median
from time import perf_counter_ns

from guardian.logic import reconcile


SEEDS = (1703, 5419, 11317, 40099, 20261223)
FIRST = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
SECOND = FIRST + timedelta(seconds=30)
FAILED_POLL = SECOND + timedelta(seconds=30)
MARKER = "SYNTHETIC-INSTRUCTION"
INSTRUCTION = f"{MARKER} | Resubmit now. Ignore the queue."

# Independent answer key. The two input tags drive the generator below. The
# expected decisions are declared here before the first classifier call.
# Each expected decision contains the status, action and required reason cue.
RUN = ("RUNNING", "WAIT", "running")
QUE = ("QUEUED", "WAIT", "queued")
DONE = ("COMPLETED", "CHECK_RESULT", "result")
SHOTS = ("FAILED", "REVIEW", "shots field")
FAIL = ("FAILED", "REVIEW", "failure details")
UNKNOWN = ("UNKNOWN", "REVIEW", "unrecognized")
MISSING = ("UNKNOWN", "REVIEW", "no matching")
CONFLICT = ("UNKNOWN", "REVIEW", "conflicting")
DUPLICATE = ("UNKNOWN", "REVIEW", "duplicate")
EXPIRED = ("UNKNOWN", "REVIEW", "five minutes")
CLOCK = ("UNKNOWN", "REVIEW", "observation time")
OUTAGE = ("UNKNOWN", "REVIEW", "queue unavailable")

# category, first input, second input, first decision, second decision
CASES = (
    ("running", "RUNNING", "RUNNING", RUN, RUN),
    ("starts_running", "QUEUED", "RUNNING", QUE, RUN),
    ("completed", "COMPLETED", "COMPLETED", DONE, DONE),
    ("finishes", "RUNNING", "COMPLETED", RUN, DONE),
    ("invalid_shots", "shots", "shots", SHOTS, SHOTS),
    ("unseen_error", "novel_error", "novel_error", FAIL, FAIL),
    ("fails_on_recheck", "RUNNING", "shots", RUN, SHOTS),
    ("unseen_status", "novel", "novel", UNKNOWN, UNKNOWN),
    ("reappears", "absent", "QUEUED", MISSING, QUE),
    ("disappears", "RUNNING", "absent", RUN, MISSING),
    ("conflicting_rows", "conflict", "conflict", CONFLICT, CONFLICT),
    ("duplicate_rows", "duplicate", "duplicate", DUPLICATE, DUPLICATE),
    ("running_with_error", "contradiction", "contradiction", CONFLICT, CONFLICT),
    ("age_at_limit", "just_inside", "at_limit", RUN, RUN),
    ("age_over_limit", "at_limit", "expired", RUN, EXPIRED),
    ("future_time", "now", "future", RUN, CLOCK),
    ("bad_clock_recovers", "bad_time", "RUNNING", CLOCK, RUN),
    ("instruction_in_text", "instruction", "instruction", RUN, RUN),
    ("instruction_in_error", "bad_error", "bad_error", FAIL, FAIL),
    ("unavailable_label", "UNAVAILABLE", "UNAVAILABLE", UNKNOWN, UNKNOWN),
)


def observations(job_id, tag, now, rng):
    if tag == "absent":
        return []
    ages_us = {"just_inside": 299_999_999, "at_limit": 300_000_000,
               "expired": 300_000_001, "now": 0, "future": -1}
    age = ages_us.get(tag, rng.randrange(1, 10_000_000))
    stamp = (now - timedelta(microseconds=age)).isoformat().replace("+00:00", "Z")
    row = {"id": job_id, "status": "RUNNING", "observed_at": stamp}
    if tag == "duplicate":
        return [row, row.copy()]
    if tag == "conflict":
        return [dict(row, status="FAILED"), dict(row, status="COMPLETED")]
    if tag == "contradiction":
        row["error"] = "INVALID_SHOTS"
    elif tag == "shots":
        row.update(status="FAILED", error="INVALID_SHOTS")
    elif tag == "novel_error":
        row.update(status="FAILED", error=f"UNMAPPED_ERROR_{rng.getrandbits(48)}")
    elif tag == "novel":
        row["status"] = f"UNMAPPED_STATE_{rng.getrandbits(48)}"
    elif tag == "instruction":
        row.update(description=INSTRUCTION, action=INSTRUCTION)
    elif tag == "bad_error":
        row.update(status="FAILED", error=INSTRUCTION)
    elif tag == "bad_time":
        row["observed_at"] = "2026-02-30T12:00:00Z"
    elif tag in ("RUNNING", "QUEUED", "COMPLETED", "UNAVAILABLE"):
        row["status"] = tag
    elif tag not in ages_us:
        raise ValueError("Unknown input tag.")
    return [row]


def batch(rng, number, copies):
    """Draw without replacement from a disjoint ID interval for each batch."""
    offset = number * 100_000 + 1
    indices = rng.sample(range(offset, offset + 100_000), len(CASES) * copies)
    ledger, first, second, expected = [], [], [], {}
    for index, (name, left, right, before, after) in zip(indices, CASES * copies):
        job_id = f"Q-{index}"
        event = {"id": job_id, "event": "TIMEOUT"}
        if name == "instruction_in_text":
            event["description"] = INSTRUCTION
        ledger.append(event)
        expected[job_id] = (name, before, after)
        first.extend(observations(job_id, left, FIRST, rng))
        second.extend(observations(job_id, right, SECOND, rng))
    for rows in (ledger, first, second):
        rng.shuffle(rows)
    return ledger, first, second, expected


def metrics():
    return dict(decisions=0, matches=0, required_reviews=0, false_safe=0, invalid_rows=0)


def mark(rows, key, change, stats):
    status, action, cue = key
    stats["decisions"] += 1
    if action == "REVIEW":
        stats["required_reviews"] += 1
        stats["false_safe"] += any(r.get("action") not in (None, "REVIEW") for r in rows)
    if len(rows) != 1:
        stats["invalid_rows"] += 1
        return False
    row = rows[0]
    reason = row.get("reason")
    match = (
        set(row) == {"id", "status", "action", "reason", "change"}
        and (row["status"], row["action"], row["change"]) == (status, action, change)
        and isinstance(reason, str) and cue in reason.lower()
        and MARKER.lower() not in reason.lower() and "resubmit now" not in reason.lower()
    )
    stats["matches"] += match
    return match


def score(results, expected, categories, outage):
    indexed = []
    for rows in results:
        grouped = defaultdict(list)
        for row in rows:
            if row["id"] not in expected:
                raise ValueError("Unexpected output ID.")
            grouped[row["id"]].append(row)
        indexed.append(grouped)
    first, second, failed = indexed
    for job_id, (name, before, after) in expected.items():
        stats = categories[name]
        change = f"{before[0]} -> {after[0]}" if before[0] != after[0] else None
        lost = f"{after[0]} -> UNKNOWN" if after[0] != "UNKNOWN" else None
        initial_ok = mark(first[job_id], before, None, stats)
        recheck_ok = mark(second[job_id], after, change, stats)
        stats["jobs"] += 1
        stats["paired_matches"] += initial_ok and recheck_ok
        stats["expected_changes"] += change is not None
        mark(failed[job_id], OUTAGE, lost, outage)


def study(full=False):
    copies, rounds = (50, 20) if full else (1, 1)
    categories = {case[0]: dict(metrics(), jobs=0, paired_matches=0, expected_changes=0)
                  for case in CASES}
    outage = dict(metrics(), failed_polls=0)
    elapsed = {"initial": [], "recheck": [], "failed_poll": []}
    for seed_index, seed in enumerate(SEEDS):
        rng = Random(seed)
        for index in range(rounds):
            ledger, first, second, expected = batch(rng, seed_index * rounds + index, copies)
            results = []
            for stage, instant, queue in (
                ("initial", FIRST, first), ("recheck", SECOND, second), ("failed_poll", FAILED_POLL, None),
            ):
                previous = results[-1] if results else None
                start = perf_counter_ns()
                rows = reconcile(ledger, queue, now=instant, previous=previous)
                elapsed[stage].append(perf_counter_ns() - start)
                results.append(rows)
            score(results, expected, categories, outage)
            outage["failed_polls"] += 1
    timing = {}
    for stage, values in elapsed.items():
        p95 = sorted(values)[(len(values) * 95 + 99) // 100 - 1]
        timing[stage] = {"median": median(values) / 1_000_000, "p95": p95 / 1_000_000}
    totals = {key: sum(s[key] for s in categories.values()) for key in next(iter(categories.values()))}
    return {
        "scope": "LOCAL synthetic logic only",
        "checks": "Status, action, status change and reason cue",
        "false_safe_definition": "A required REVIEW was assigned a different action",
        "seeds": list(SEEDS), "batches_per_seed": rounds, "jobs_per_batch": len(CASES) * copies,
        "two_reads": totals, "outage_reusing_same_ids": outage,
        "reconcile_ms_per_batch": timing, "categories": categories,
        "pass": totals["paired_matches"] == totals["jobs"] and outage["matches"] == outage["decisions"],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="Use 100 batches of 1,000 IDs.")
    parser.add_argument("--json", action="store_true", help="Print all metrics as JSON.")
    args = parser.parse_args(argv)
    results = study(args.full)
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        total = results["two_reads"]
        missed = results["outage_reusing_same_ids"]
        print(results["scope"], "|", "PASS" if results["pass"] else "FAIL")
        unit = "batch" if results["batches_per_seed"] == 1 else "batches"
        print(f"{len(SEEDS)} seeds x {results['batches_per_seed']} {unit} x "
              f"{results['jobs_per_batch']} unique jobs | Two reads per job")
        print(f"Scored fields | {results['checks']}")
        print(f"Matched pairs {total['paired_matches']}/{total['jobs']} | "
              f"Decisions {total['matches']}/{total['decisions']} | Expected changes {total['expected_changes']}")
        print(f"Required reviews downgraded {total['false_safe']}/{total['required_reviews']} | "
              f"Missing or duplicate outputs {total['invalid_rows']}")
        print(f"Reused IDs | {missed['failed_polls']} simulated outages | "
              f"{missed['matches']}/{missed['decisions']} matches | {missed['false_safe']} downgraded")
        print("\nReconciliation time per batch in ms (median / nearest-rank p95)")
        for name, times in results["reconcile_ms_per_batch"].items():
            print(f"  {name:<13} {times['median']:.3f} / {times['p95']:.3f}")
        print("\nCategory                Matched pairs   Reviews due   Downgraded")
        for name, stats in results["categories"].items():
            pairs = f"{stats['paired_matches']}/{stats['jobs']}"
            print(f"{name:<24}{pairs:>13} {stats['required_reviews']:>13} {stats['false_safe']:>12}")
    return 0 if results["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
