"""Fixed synthetic events, a local file consumer and a disposable local inbox."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from guardian.logic import MAX_AGE
from .watch import DAY, HORIZON, HOUR, MAX_READS, START, Watch, append, encode, resume


CASES = (
    "clean control",
    "connection lost after acceptance",
    "stop before saving ID",
    "no candidates",
    "multiple candidates",
    "wrong ID and changed conditions",
    "delayed response",
    "older state received again",
    "delayed usage report",
    "duplicate notification",
    "monitor restart",
    "incomplete handoff",
    "false agent claim",
)
JOB = "Q-501"


def plan_for(case):
    intent = dict(request=f"ticket-{case:02}", sequence=case + 1, date=START.date().isoformat(),
                  circuit="example-pair", device="fictional", calibration="cycle-B",
                  layout=[1, 4], seed=37, compiler="example-2", shots=128)
    return dict(intent=intent, known=JOB if case == 5 else None, prior=90 if case == 8 else 80)


def snapshot(intent, case, n, t):
    """One local, request-scoped fixture. A missing response carries no old fields."""
    if case == 1 and n == 1:
        return None
    receipt = dict(job=JOB, plan=deepcopy(intent))
    scope = dict(job=JOB, request=intent["request"])
    queue = dict(**scope, state="COMPLETED", at=t)
    frame = dict(complete=True, count=1, receipts=[receipt], queue=queue)
    if case == 3:
        return dict(complete=True, count=0, receipts=[])
    if case == 4:
        return dict(complete=True, count=2, receipts=[receipt, dict(receipt, job="Q-502")])
    if case == 5:
        if n == 1:
            receipt["job"] = "Q-502"
        else:
            receipt["plan"]["calibration"] = "cycle-C"
    if (case, n) in ((1, 2), (2, 1), (10, 1)):
        queue["state"] = "RUNNING"
    if case == 6 and n == 1:
        queue.update(state="RUNNING", at=0)
    if case == 7 and n <= 3:
        queue.update(state="RUNNING" if n == 2 else "QUEUED", at=0 if n == 3 else t)
    if queue["state"] == "COMPLETED":
        if case != 12:
            frame["result"] = dict(**scope, available=True, shots=128)
        if case == 8:
            ready = t >= 8 * DAY
            frame["meter"] = dict(**scope, reported_s=t, final=ready, amount=15 if ready else 0)
        else:
            frame["meter"] = dict(**scope, reported_s=t, final=True, amount=9)
    return frame


def packet(watch, head):
    if not watch.history or watch.history[-1]["second"] != watch.now:
        raise ValueError("Require a current read before handoff")
    return dict(request=watch.plan["intent"]["request"], head=head, **watch.history[-1])


def markdown(row):
    job = row["job"] or "unresolved"
    attention = "Manual review required." if needs_review(row) else "Follow the recorded action."
    if row["budget"]["final"] is None:
        attention += f" Usage pending. The reserve holds {row['budget']['held']} fictional units."
    if row["alerts"]:
        attention += " Review flags include " + ", ".join(row["alerts"]) + "."
    return (f"# Synthetic handoff for {row['request']}\n\n"
            f"At second {row['second']}, job {job} was {row['status']} / {row['action']}.\n\n"
            f"Evidence code `{row['reason']}`. {attention}\n\n"
            f"The paired JSON carries journal digest `{row['head']}`.\n").encode()


def needs_review(row):
    return bool(row["alerts"]) or row["action"] == "REVIEW" or row["budget"]["final"] is None


def verify_pair(root, plan, *, as_of):
    """Recompute from local evidence without using the sender's in-memory decision."""
    try:
        expected = packet(*resume(root / "observations", plan))
        if type(as_of) is not int or as_of < expected["second"]:
            return False
        sampled = expected["observed_s"]
        if as_of - (expected["second"] if sampled is None else sampled) > MAX_AGE.total_seconds():
            return False
        return ((root / "handoff.json").read_bytes() == encode(expected) and
                (root / "handoff.md").read_bytes() == markdown(expected))
    except (OSError, ValueError, TypeError):
        return False


def deliver(root, plan, row, case):
    when = row["second"]
    if case == 12:
        # A fictional agent claims an available result. Both files tell the same lie.
        row = dict(row, status="COMPLETED", action="CHECK_RESULT", reason="linked")
    with (root / "handoff.json").open("xb") as f:
        f.write(encode(row))
    checks = []
    if case == 11:
        checks.append(verify_pair(root, plan, as_of=when))
        # Resume by re-reading the journal. Preserve the existing file.
        row = packet(*resume(root / "observations", plan))
        if (root / "handoff.json").read_bytes() != encode(row):
            raise ValueError("Conflicting partial handoff")
    with (root / "handoff.md").open("xb") as f:
        f.write(markdown(row))
    checks.append(verify_pair(root, plan, as_of=when))
    return checks


def notify(root, key, lost_acks):
    """The receiver deduplicates repeated notices. A retry only resends a notice."""
    content = encode(key)
    receipt = root / (sha256(content).hexdigest() + ".notice")
    created = 0
    for attempt, delay in enumerate((0, 60, 180), start=1):
        try:
            with receipt.open("xb") as f:
                f.write(content)
            created += 1
        except FileExistsError:
            if receipt.read_bytes() != content:
                raise ValueError("Conflicting notification receipt")
        if attempt > lost_acks:
            break
    return dict(deliveries=attempt, created=created, acknowledged=attempt > lost_acks,
                last_delay_s=delay)


def simulate(root, case):
    """Use an empty temporary folder, a virtual clock and one local writer."""
    plan = plan_for(case)
    journal = root / "observations"
    head = append(journal, "", plan)
    watch = Watch(plan)
    restarts = []

    def record(event):
        nonlocal head
        watch.apply(event)
        head = append(journal, head, event)

    if case == 2:
        # A response existed only in volatile memory. Nothing after the intent survived.
        acknowledgment = {"job": JOB}
        del acknowledgment, watch, head
        watch, head = resume(journal, plan)
        restarts.append(0)

    stopped_reads = 0
    while watch.reads < MAX_READS and watch.due <= HORIZON:
        n = watch.reads + 1
        t = 601 if (case, n) == (6, 1) else watch.due
        if (case, n) == (10, 2):
            del watch, head
            watch, head = resume(journal, plan)
            t = 3 * HOUR + 120
            restarts.append(t)
            record([t, "pulse", None])
        while watch.pulse + HOUR <= t:
            record([watch.pulse + HOUR, "pulse", None])
        if watch.alerts:
            stopped_reads += 1
        record([t, "read", snapshot(plan["intent"], case, n, t)])
        row = watch.history[-1]
        if row["status"] == "COMPLETED" and watch.settled is not None:
            break
        if row["reason"] in ("ambiguous", "conditions", "missing_result"):
            break

    report = packet(watch, head)
    checks = deliver(root, plan, report, case)
    # The impostor's handoff triggers a review notice, never a success notice.
    topic = "review" if not checks[-1] or needs_review(report) else "handoff"
    notice = notify(root, (head, topic), lost_acks=int(case == 9))
    summary = dict(case=case, fault=CASES[case], reads=watch.reads, seconds=watch.now,
                   restarts_s=restarts, pulses=watch.beats, max_pulse_gap_s=watch.gap,
                   read_limit=watch.reads == MAX_READS, reads_during_hold=stopped_reads,
                   final=report, pair_checks=checks, notice=dict(topic=topic, **notice))
    return summary, watch.history


def run(case):
    with TemporaryDirectory(dir=Path(__file__).resolve().parent) as root:
        return simulate(Path(root), case)
