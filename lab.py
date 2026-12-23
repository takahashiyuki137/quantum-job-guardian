"""Build the public page's offline, synthetic decision examples with production logic."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from guardian import fixtures
from guardian.logic import reconcile

PAGE = Path(__file__).resolve().parent / "docs/index.html"
OPEN = '<script type="application/json" id="local-cases">'
CLOSE = "</script>"


def cases():
    t0 = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)  # A synthetic clock
    t1 = t0 + timedelta(seconds=20)
    ledger = fixtures.ledger()
    first = reconcile(ledger, fixtures.queue(t0), now=t0)
    failed, running = fixtures.queue(t1)
    changes = (
        ("Unchanged", "The client timed out on both jobs. The latest queue still has two different states.",
         [failed, running]),
        ("Result ready", "Q-17 finished while you were looking at the first snapshot.",
         [dict(running, status="COMPLETED"), failed]),
        ("Missing ID", "The second response has no record for Q-17. Its previous state cannot fill the gap.",
         [failed]),
        ("Conflicting rows", "Two fresh rows disagree about Q-17. Choosing the last row would hide the problem.",
         [running, failed, dict(running, status="COMPLETED")]),
        ("New error", "Q-42 now carries an unfamiliar error code. The old diagnosis needs new evidence.",
         [dict(failed, error="UNMAPPED_FAULT"), running]),
        ("Stale data", "The timestamp for Q-17 is 301 seconds old. The freshness limit is 300 seconds.",
         [failed, dict(running, observed_at=(t1 - timedelta(seconds=301)).isoformat())]),
        ("No response", "The second request timed out. Neither previous reading is a current observation.",
         None),
    )
    return [
        {"label": label, "note": note, "rows": reconcile(ledger, jobs, now=t1, previous=first)}
        for label, note, jobs in changes
    ]


def refresh(html):
    if html.count(OPEN) != 1:
        raise ValueError("Missing scenario data element.")
    before, body = html.split(OPEN)
    _, end = body.split(CLOSE, 1)
    data = json.dumps(cases(), ensure_ascii=True, separators=(",", ":")).replace("<", r"\u003c")
    return before + OPEN + data + CLOSE + end


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update the examples in the project page.")
    args = parser.parse_args()
    original = PAGE.read_text(encoding="utf-8")
    updated = refresh(original)
    if args.write:
        PAGE.write_text(updated, encoding="utf-8", newline="\n")
    elif updated != original:
        raise SystemExit("Scenario data changed. Inspect the decisions before running with --write.")
    print("LOCAL TEST | Seven synthetic examples match the decision code.")
