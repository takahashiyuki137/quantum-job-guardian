"""Deterministic timeout triage. This module has no I/O and no retry action."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import re


MAX_AGE = timedelta(seconds=300)
JOB_ID = re.compile(r"Q-[0-9]{1,8}")
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
UTC_STAMP = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})"
    r"(?:\.([0-9]{1,6}))?(?:Z|\+00:00)"
)

# Only local, fixed copy reaches the agent and the Markdown table. A job name,
# description or free-form error from the queue cannot supply instructions.
ACTIONS = {
    "RUNNING": "WAIT",
    "QUEUED": "WAIT",
    "COMPLETED": "CHECK_RESULT",
    "FAILED": "REVIEW",
    "UNKNOWN": "REVIEW",
}
DECISIONS = {
    "RUNNING": ("RUNNING", "Still running. Wait for the result."),
    "QUEUED": ("QUEUED", "Already queued. Check its progress later."),
    "COMPLETED": ("COMPLETED", "Finished. Check the existing result."),
    "FAILED": ("FAILED", "Job failed. Inspect the failure details before any retry."),
    "INVALID_SHOTS": ("FAILED", "Invalid shot count. Check the shots field before any retry."),
    "LEDGER": ("UNKNOWN", "Duplicate ledger ID. Check the timeout records."),
    "UNAVAILABLE": ("UNKNOWN", "Queue unavailable. Fetch a fresh snapshot."),
    "MALFORMED": ("UNKNOWN", "Malformed queue. Check the source and refresh."),
    "MISSING": ("UNKNOWN", "No matching queue entry. Verify the job ID."),
    "DUPLICATE": ("UNKNOWN", "Multiple queue entries. Resolve the duplicate ID."),
    "CONFLICT": ("UNKNOWN", "Conflicting queue evidence. Verify the job state."),
    "TIME": ("UNKNOWN", "Invalid observation time. Verify the clock and refresh."),
    "STALE": ("UNKNOWN", "Observation is over five minutes old. Refresh the queue."),
    "UNRECOGNIZED": ("UNKNOWN", "Unrecognized state. Verify the job in the queue."),
}


def _valid_id(value: object) -> bool:
    return isinstance(value, str) and JOB_ID.fullmatch(value) is not None


def extract_ids(ledger: list[dict]) -> list[str]:
    """List timeout IDs once, in stable order. Never guess an invalid ID."""
    if not isinstance(ledger, list):
        raise ValueError("Expected a ledger array.")
    targets = set()
    for row in ledger:
        if not isinstance(row, dict) or not _valid_id(row.get("id")):
            raise ValueError("Invalid ledger ID.")
        event = row.get("event")
        if not isinstance(event, str) or not re.fullmatch(r"[A-Z][A-Z_]{0,31}", event):
            raise ValueError("Invalid ledger event.")
        if event == "TIMEOUT":
            targets.add(row["id"])
    return sorted(targets)


def _observation_time(value: object) -> datetime | None:
    match = UTC_STAMP.fullmatch(value) if isinstance(value, str) else None
    if not match:
        return None
    # Normalize fractions before parsing so Python 3.10 and 3.11 agree.
    micros = (match[2] or "").ljust(6, "0")
    try:
        return datetime.fromisoformat(f"{match[1]}.{micros}+00:00")
    except ValueError:
        return None


def _classify(entries: list[dict], now: datetime) -> str:
    if not entries:
        return "MISSING"
    if len(entries) != 1:
        if any(row.get("status") != entries[0].get("status") for row in entries):
            return "CONFLICT"
        return "DUPLICATE"
    entry = entries[0]
    observed = _observation_time(entry.get("observed_at"))
    if observed is None or observed > now:
        return "TIME"
    if now - observed > MAX_AGE:
        return "STALE"
    status = entry.get("status")
    if not isinstance(status, str) or status not in ACTIONS or status == "UNKNOWN":
        return "UNRECOGNIZED"
    error = entry.get("error")
    if status == "FAILED":
        return "INVALID_SHOTS" if error == "INVALID_SHOTS" else "FAILED"
    if error is not None:
        return "CONFLICT"
    return status


def _prior_states(rows: list[dict]) -> dict[str, str]:
    states = {}
    if not isinstance(rows, list):
        raise ValueError("Expected a decision array.")
    for row in rows:
        if not isinstance(row, dict) or not _valid_id(row.get("id")) or row["id"] in states:
            raise ValueError("Invalid or duplicate decision ID.")
        state = row.get("status")
        if not isinstance(state, str) or state not in ACTIONS or row.get("action") != ACTIONS[state]:
            raise ValueError("Invalid decision.")
        states[row["id"]] = state
    return states


def reconcile(
    ledger: list[dict],
    queue: list[dict] | None,
    *,
    now: datetime,
    previous: list[dict] | None = None,
) -> list[dict]:
    """Join by ID. Pass None if a queue read failed, never a cached answer."""
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Supply an aware time.")
    now = now.astimezone(timezone.utc)
    ids = extract_ids(ledger)
    counts = Counter(row["id"] for row in ledger)
    prior = {} if previous is None else _prior_states(previous)
    if previous is not None and set(prior) != set(ids):
        raise ValueError("The timeout IDs changed between reads.")

    by_id = defaultdict(list)
    problem = None
    if queue is None:
        problem = "UNAVAILABLE"
    elif not isinstance(queue, list):
        problem = "MALFORMED"
    else:
        for row in queue:
            if not isinstance(row, dict) or not _valid_id(row.get("id")):
                problem = "MALFORMED"
                break
            if row["id"] in counts:
                by_id[row["id"]].append(row)

    decisions = []
    for job_id in ids:
        code = "LEDGER" if counts[job_id] != 1 else problem or _classify(by_id[job_id], now)
        status, reason = DECISIONS[code]
        before = prior.get(job_id)
        change = f"{before} -> {status}" if before and before != status else None
        decisions.append({
            "id": job_id,
            "status": status,
            "action": ACTIONS[status],
            "reason": reason,
            "change": change,
        })
    return decisions


def handoff(rows: list[dict], run_id: str) -> str:
    """Render a bounded vocabulary instead of copying untrusted job text."""
    if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
        raise ValueError("Invalid run ID.")
    _prior_states(rows)
    lines = [
        "# Quantum Job Guardian | Synthetic handoff",
        "",
        f"Run **{run_id}**. A person must decide on any retry.",
        "",
        "| Job | Queue state | Action | Evidence and next step | Change |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        status, reason, change = row["status"], row.get("reason"), row.get("change")
        if (status, reason) not in DECISIONS.values():
            raise ValueError("Invalid decision reason.")
        if change is not None and not any(
            change == f"{old} -> {status}" for old in ACTIONS if old != status
        ):
            raise ValueError("Invalid state change.")
        lines.append(
            f"| {row['id']} | {status} | {row['action']} | {reason} | {change or '-'} |"
        )
    return "\n".join(lines) + "\n"
