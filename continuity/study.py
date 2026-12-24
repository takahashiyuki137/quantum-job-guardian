"""One virtual fortnight. Only disposable local files have side effects."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from recoverylab.drills import notify
from recoverylab.watch import (
    DAY, HORIZON, HOUR, LIMIT, START, WINDOW, Watch, append, encode, resume,
)


SCOPE = dict(job="Q-802", request="sample-2")
DEFAULT_PERCENT = 20


def plan(percent=DEFAULT_PERCENT):
    if type(percent) is not int or not 1 <= percent <= 100:
        raise ValueError("Expected an integer percentage from 1 through 100")
    intent = dict(request=SCOPE["request"], sequence=2, slot_s=0, circuit="pair-v3",
                  device="fictional", calibration="A", initial_state="00", shots=128,
                  seed=37, compiler="2.1", runtime="1.4", layout=[1, 4])
    return dict(known=SCOPE["job"], intent=intent, prior=68,
                previous=dict(job="Q-801", sequence=1, slot_s=-60, calibration="A"),
                recent=dict(job="Q-799", executed_s=-1800, confirmed=20),
                hourly_allocation=100, percent=percent)


def frame(t):
    """The receipt describes a request. Execution metadata comes from another record."""
    if t in (60, 180):
        return None
    receipt = dict(job=SCOPE["job"], plan=plan()["intent"])
    queue = dict(**SCOPE, at=t, state="RUNNING" if t == 0 else "COMPLETED")
    data = dict(complete=True, count=1, receipts=[receipt], queue=queue)
    if t:
        actual = dict(request="sample-2", sequence=2, slot_s=0, circuit="pair-v3",
                      device="fictional", calibration="A", initial_state="00", shots=128,
                      seed=None, compiler="2.1", runtime="1.4", layout=[1, 4])
        later = dict(job="Q-803", sequence=3, slot_s=60, calibration="B",
                     counts={"00": 63, "11": 65})
        data["capture"] = dict(**SCOPE, actual=actual, counts={"00": 62, "11": 66},
                               previous=None, later=later)
        data["result"] = dict(**SCOPE, shots=128, available=True)
        data["meter"] = dict(**SCOPE, reported_s=t, final=t == HORIZON,
                             amount=15 if t == HORIZON else 0)
    return data


def valid_counts(record, shots):
    counts = record.get("counts") if type(record) is dict else None
    return (type(counts) is dict and set(counts) <= {"00", "01", "10", "11"}
            and all(type(n) is int and n >= 0 for n in counts.values())
            and sum(counts.values()) == shots)


def assess(p, capture):
    """Preserve missing fields and the missing predecessor, even with a later sample."""
    actual = capture["actual"] if type(capture.get("actual")) is dict else {}
    unknown = sorted(k for k in p["intent"] if actual.get(k) is None)
    changed = sorted(k for k, v in p["intent"].items()
                     if k not in unknown and encode(actual[k]) != encode(v))
    valid = (capture.get("job") == p["known"] and capture.get("request") == p["intent"]["request"]
             and valid_counts(capture, p["intent"]["shots"]))
    previous = capture.get("previous")
    gap = (not valid_counts(previous, p["intent"]["shots"])
           or any(encode(previous.get(k)) != encode(v) for k, v in p["previous"].items()))
    decision = "REVIEW" if unknown or changed or gap or not valid else "CONDITIONS_MATCH"
    return dict(unknown=unknown, changed=changed, counts_and_id_match=valid,
                missing_original=gap, decision=decision)


def capacity(p, t, budget):
    """Use execution times in (t - window, t]. Keep outstanding reserves separate."""
    other = p["recent"]
    age = t - other["executed_s"]
    hour = other["confirmed"] if 0 <= age < HOUR else 0
    week = budget["window_confirmed"] + (other["confirmed"] if 0 <= age < WINDOW else 0)
    # The watched job belongs to second zero, however late its final amount arrives.
    if 0 <= t < HOUR:
        hour += budget["final"] or 0
    flags = []
    if 100 * hour >= p["hourly_allocation"] * p["percent"]:
        flags.append("hourly_rate")
    if week + budget["held"] >= LIMIT:
        flags.append("week_limit")
    return dict(hour_confirmed=hour, week_confirmed=week, held=budget["held"],
                final=budget["final"], active=flags)


def admission(p, request, flags):
    if request == p["intent"]["request"]:
        return "DUPLICATE"
    return "HOLD" if flags else "HUMAN_REVIEW"


def timeline(watch, capture):
    """Rebuild the hold on restart. A window rolling forward never releases it."""
    p, flags = watch.plan, set()
    series = assess(p, capture) if capture is not None else None
    for row in watch.history:
        usage = capacity(p, row["second"], row["budget"])
        flags.update(usage["active"])
        flags.update(row["alerts"])
        if row["action"] == "REVIEW":
            flags.add(row["reason"])
        if row["action"] == "CHECK_RESULT" and (not series or series["decision"] == "REVIEW"):
            flags.add("series_review")
        yield dict(second=row["second"], observed_s=row["observed_s"], job=row["job"],
                   status=row["status"], action=row["action"],
                   reason=row["reason"], usage=usage, flags=sorted(flags),
                   new_work=admission(p, "sample-4", flags),
                   repeated_request=admission(p, SCOPE["request"], flags))


def save_capture(root, watch, data):
    """Save the original once. Later reads must agree byte for byte."""
    if watch.history[-1]["action"] != "CHECK_RESULT":
        return False
    capture = data["capture"]
    if not watch.matches(capture):
        raise ValueError("Wrong capture identity")
    path = root / "sample.json"
    try:
        with path.open("xb") as f:
            f.write(encode(capture))
        return True
    except FileExistsError:
        if path.read_bytes() != encode(capture):
            raise ValueError("Conflicting capture")
        return False


def send_notice(root, row):
    """A local receiver stores one copy. The sender loses the first acknowledgment."""
    path = root / "delivery.jsonl"
    attempts = path.read_bytes().splitlines() if path.exists() else []
    if row["new_work"] != "HOLD" or len(attempts) >= 3:
        return
    if attempts:
        due = json.loads(attempts[0])["second"] + (0, 60, 180)[len(attempts)]
        if json.loads(attempts[-1])["ack"] or row["second"] < due:
            return
    receipt = notify(root, (SCOPE["request"], "review"), lost_acks=0)
    event = dict(second=row["second"], created=receipt["created"],
                 ack=bool(attempts) and receipt["acknowledged"])
    with path.open("ab") as f:
        f.write(encode(event) + b"\n")


def handoff(root, p):
    """Reconstruct a report from the checkpoint and compare the saved sample."""
    journal = root / "events"
    watch, head = resume(journal, p)
    saved = (root / "sample.json").read_bytes()
    capture = json.loads(saved)
    final = list(timeline(watch, capture))[-1]
    if final["second"] != HORIZON or final["action"] != "CHECK_RESULT":
        raise ValueError("Expected a final read of the original result")
    readings = iter(watch.history)
    for line in journal.read_bytes().splitlines()[1:]:
        _, (_, kind, data) = json.loads(line)
        if kind == "read" and next(readings)["action"] == "CHECK_RESULT":
            if not watch.matches(capture) or saved != encode(data["capture"]):
                raise ValueError("Archive disagrees with the journal")
    return dict(head=head, job=watch.bound, final=final, series=assess(p, capture))


def verify(root, p):
    try:
        return (root / "report.json").read_bytes() == encode(handoff(root, p))
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, StopIteration):
        return False


def simulate(root, percent=DEFAULT_PERCENT):
    p = plan(percent)
    journal = root / "events"
    watch, head = Watch(p), append(journal, "", p)
    restarts, writes = [], []

    def record(event):
        nonlocal head
        watch.apply(event)
        head = append(journal, head, event)

    while watch.due <= HORIZON:
        t = watch.due
        if watch.reads in (1, 9):
            del watch, head
            watch, head = resume(journal, p)
            t = watch.due if watch.reads == 1 else DAY
            restarts.append(dict(second=t, due=watch.due, restored_reads=watch.reads))
            if t == DAY:
                record([t, "pulse", None])
        while watch.pulse + HOUR <= t:
            record([watch.pulse + HOUR, "pulse", None])
        data = frame(t)
        record([t, "read", data])
        if save_capture(root, watch, data):
            writes.append(t)
        send_notice(root, list(timeline(watch, data and data.get("capture")))[-1])

    capture = json.loads((root / "sample.json").read_bytes())
    history = list(timeline(watch, capture))
    report = dict(head=head, job=watch.bound, final=history[-1], series=assess(p, capture))
    verdicts = {}
    false = dict(report, series=dict(report["series"], decision="CONDITIONS_MATCH",
                                     missing_original=False, unknown=[]))
    for name, claim in (("false_success", false), ("evidence", report)):
        (root / "report.json").write_bytes(encode(claim))
        verdicts[name] = verify(root, p)
    notices = [json.loads(line) for line in (root / "delivery.jsonl").read_bytes().splitlines()]
    summary = dict(kind="Fictional observations and units", start_utc=START.isoformat(),
                   seconds=watch.now, reads=watch.reads, pulses=watch.beats, max_gap_s=watch.gap,
                   plan=p, estimate=watch.funds()["estimate"], week_limit=LIMIT,
                   restarts=restarts, notices=notices, saved_s=writes, sample=capture, checks=verdicts,
                   new_probes_held=sum(r["new_work"] == "HOLD" for r in history),
                   repeat_probes_blocked=sum(r["repeated_request"] == "DUPLICATE" for r in history),
                   changes=[r for i, r in enumerate(history)
                            if not i or any(r[k] != history[i - 1][k] for k in ("status", "usage", "flags"))],
                   report=report)
    return summary, history


def run(percent=DEFAULT_PERCENT):
    with TemporaryDirectory(dir=Path(__file__).resolve().parent) as root:
        return simulate(Path(root), percent)
