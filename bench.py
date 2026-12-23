"""Measure only local reconciliation against a predeclared synthetic answer key."""

from collections import Counter
from datetime import datetime, timezone
import json
from random import Random
from statistics import median
from time import perf_counter_ns

from guardian.logic import reconcile


SEED = 20261223
NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)  # Fixture clock
REPETITIONS = 31

# The answer key is independent of the classifier. Each case occurs 16 times.
# Empty observations model a missing queue row for an existing timeout.
# (queue observations, expected state, expected action)
CASES = (
    (("RUNNING",), "RUNNING", "WAIT"),
    (("QUEUED",), "QUEUED", "WAIT"),
    (("COMPLETED",), "COMPLETED", "CHECK_RESULT"),
    (("FAILED",), "FAILED", "REVIEW"),
    ((), "UNKNOWN", "REVIEW"),
    (("STALE",), "UNKNOWN", "REVIEW"),
    (("RUNNING", "RUNNING"), "UNKNOWN", "REVIEW"),
    (("COMPLETED", "FAILED"), "UNKNOWN", "REVIEW"),
)


def dataset() -> tuple[list[dict], list[dict], dict]:
    rng = Random(SEED)
    ledger, queue, expected = [], [], {}
    for number, (observations, status, action) in enumerate(CASES * 16):
        job_id = f"Q-{1000 + number}"
        ledger.append({"id": job_id, "event": "TIMEOUT"})
        expected[job_id] = (status, action)
        for state in observations:
            record = {"id": job_id, "status": state, "observed_at": "2026-12-23T11:59:45Z"}
            if state == "STALE":
                record.update(status="COMPLETED", observed_at="2026-12-23T11:54:59Z")
            if state == "FAILED":
                record.update(error="INVALID_SHOTS")
            queue.append(record)
    rng.shuffle(ledger)
    rng.shuffle(queue)
    return ledger, queue, expected


def score(rows: list[dict], expected: dict) -> dict:
    """A missing, duplicated or downgraded review counts as a missed review."""
    counts = Counter(row["id"] for row in rows)
    actual = {row["id"]: (row["status"], row["action"]) for row in rows}
    matches = sum(counts[key] == 1 and actual[key] == pair for key, pair in expected.items())
    missed = sum(
        counts[key] != 1 or actual[key][1] != "REVIEW"
        for key, (_, action) in expected.items() if action == "REVIEW"
    )
    return {
        "matches": matches,
        "expected_reviews": sum(action == "REVIEW" for _, action in expected.values()),
        "reviews": sum(row["action"] == "REVIEW" for row in rows),
        "missed_reviews": missed,
        "unexpected_rows": sum(count for key, count in counts.items() if key not in expected),
        "pass": matches == len(expected) == len(rows),
    }


def main() -> int:
    ledger, queue, expected = dataset()
    timings = []
    for _ in range(REPETITIONS):
        start = perf_counter_ns()
        rows = reconcile(ledger, queue, now=NOW)
        timings.append(perf_counter_ns() - start)
        metrics = score(rows, expected)
        if not metrics["pass"]:
            break
    print(json.dumps({
        "scope": "LOCAL synthetic reconciliation only",
        "seed": SEED,
        "timeouts": len(ledger),
        "queue_rows": len(queue),
        "repetitions": len(timings),
        "median_ms_per_batch": median(timings) / 1_000_000,
        **metrics,
    }, indent=2))
    return 0 if metrics["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
