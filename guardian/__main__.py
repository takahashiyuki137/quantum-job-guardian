"""Compare two synthetic timeouts locally, without a service or account."""

import argparse
from datetime import datetime, timezone

from . import fixtures, logic


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario", choices=("initial", "changed", "missing"), default="initial",
        help="Show the original decisions, a completed job or a missing queue row.",
    )
    scenario = parser.parse_args(argv).scenario
    ledger = fixtures.ledger()
    now = datetime.now(timezone.utc)
    rows = logic.reconcile(ledger, fixtures.queue(now), now=now)

    print("Quantum Job Guardian | LOCAL TEST | Synthetic data")
    print("Two jobs timed out. Which one is still running?")
    if scenario != "initial":
        now = datetime.now(timezone.utc)
        queue = fixtures.queue(now)
        if scenario == "changed":
            print("Second snapshot. The running job has finished.")
            queue = [dict(job, status="COMPLETED") if job["status"] == "RUNNING" else job
                     for job in queue]
        else:
            print("Second snapshot. The running job is missing from the queue.")
            queue = [job for job in queue if job["status"] != "RUNNING"]
        rows = logic.reconcile(ledger, queue, now=now, previous=rows)

    for row in rows:
        change = f"  ({row['change']})" if row["change"] else ""
        print(f"\n{row['id']}  {row['status']:<10}  {row['action']}{change}")
        print(f"      {row['reason']}")
    print("\nRead-only. No POST. A person decides on any retry.")
    print("This local test does not run or verify OpenClaw or OpenShell.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
