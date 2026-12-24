"""Read a fictional receipt, queue, result and meter on a virtual clock."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os

from guardian.logic import JOB_ID, MAX_AGE, reconcile


START = datetime(2040, 7, 19, 23, 59, 30, tzinfo=timezone.utc)
HOUR = 3600
DAY = 24 * HOUR
MAX_READS = 64
HORIZON = 14 * DAY
WINDOW = 7 * DAY
LIMIT, ESTIMATE, RESERVE = 100, 7, 12


def encode(value):
    """Canonical bytes preserve types, including the difference between 1 and true."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def stamp(elapsed):
    return START + timedelta(seconds=elapsed)


def identity(intent, bound, frame):
    """A search must be exhaustive before its one matching receipt can bind an ID."""
    if frame is None:
        return None, "unavailable"
    if type(frame) is not dict or frame.get("complete") is not True:
        return None, "incomplete"
    items = frame.get("receipts")
    if type(items) is not list or type(frame.get("count")) is not int or frame["count"] != len(items):
        return None, "incomplete"
    if len(items) != 1:
        return None, "ambiguous" if items else "no_receipt"
    rec = items[0]
    if type(rec) is not dict or encode(rec.get("plan")) != encode(intent):
        return None, "conditions"
    job = rec.get("job")
    if type(job) is not str or not JOB_ID.fullmatch(job) or bound not in (None, job):
        return None, "identity"
    return job, None


class Watch:
    """Single-writer reducer. Every observation and restart is local to the drill."""

    def __init__(self, plan):
        self.plan = deepcopy(plan)
        self.bound = plan["known"]
        self.observed = self.previous = None
        self.reads = self.due = self.now = self.pulse = self.beats = 0
        self.history = []
        self.settled = None
        self.alerts = set()
        self.gap = 0
        self.check_budget()

    def funds(self):
        # A previous entry dates to day -4. This request was made at day 0.
        prior = self.plan["prior"] if self.now < WINDOW - 4 * DAY else 0
        current = (self.settled or 0) if self.now < WINDOW else 0
        held = RESERVE if self.settled is None else 0
        return dict(window_confirmed=prior + current, estimate=ESTIMATE, held=held, final=self.settled)

    def check_budget(self):
        usage = self.funds()
        if usage["window_confirmed"] + usage["held"] >= LIMIT:
            self.alerts.add("cap")
        if self.settled is not None and self.settled > RESERVE:
            self.alerts.add("above_reserve")

    def matches(self, item):
        return (type(item) is dict and item.get("job") == self.bound
                and item.get("request") == self.plan["intent"]["request"])

    def charge(self, meter):
        if "conflicting_meter" in self.alerts or not self.matches(meter):
            return
        reported = meter.get("reported_s")
        if type(reported) is not int or not 0 <= reported <= self.now:
            return
        amount = meter.get("amount")
        if meter.get("final") is not True or type(amount) is not int or amount <= 0:
            return
        if self.settled not in (None, amount):
            self.alerts.add("conflicting_meter")
            self.settled = None
            return
        self.settled = amount

    def evaluate(self, frame):
        job, why = identity(self.plan["intent"], self.bound, frame)
        if why:
            if why in ("ambiguous", "identity", "conditions"):
                self.alerts.add("identity_conflict")
            return "UNKNOWN", "REVIEW", why
        if "identity_conflict" in self.alerts:
            return "UNKNOWN", "REVIEW", "prior_conflict"
        self.bound = job
        request = self.plan["intent"]["request"]
        for source in ("queue", "result", "meter"):
            item = frame.get(source)
            if type(item) is dict and (item.get("job", job) != job or item.get("request", request) != request):
                self.alerts.add("identity_conflict")
                return "UNKNOWN", "REVIEW", source + "_identity"
        queue = frame.get("queue")
        if not self.matches(queue):
            if type(queue) is dict and "job" in queue:
                self.alerts.add("identity_conflict")
            return "UNKNOWN", "REVIEW", "queue_identity"
        at, state = queue.get("at"), queue.get("state")
        if type(at) is not int or not 0 <= at <= self.now:
            return "UNKNOWN", "REVIEW", "time"
        if self.previous in ("FAILED", "COMPLETED") and self.previous != state and at >= self.observed:
            self.alerts.add("terminal_conflict")
        if self.observed is not None and (at < self.observed or
                                         at == self.observed and state != self.previous):
            return "UNKNOWN", "REVIEW", "out_of_order"
        if "terminal_conflict" in self.alerts:
            return "UNKNOWN", "REVIEW", "terminal_conflict"
        if self.previous == "RUNNING" and state == "QUEUED":
            return "UNKNOWN", "REVIEW", "phase_regression"
        when = stamp(at)
        row, = reconcile(
            [{"id": job, "event": "TIMEOUT"}],
            [{"id": job, "status": state, "observed_at": when.isoformat(), "error": queue.get("error")}],
            now=stamp(self.now),
        )
        if row["status"] == "UNKNOWN":
            return "UNKNOWN", "REVIEW", "stale" if stamp(self.now) - when > MAX_AGE else "state"
        self.observed, self.previous = at, state
        self.charge(frame.get("meter"))
        if row["status"] == "COMPLETED":
            required = {"job": job, "request": request,
                        "shots": self.plan["intent"]["shots"], "available": True}
            if encode(frame.get("result")) != encode(required):
                return "UNKNOWN", "REVIEW", "missing_result"
        return row["status"], row["action"], "linked"

    def apply(self, event):
        t, kind, data = event
        if type(t) is not int or not self.now <= t <= HORIZON:
            raise ValueError("Invalid clock")
        beat = kind == "pulse" and data is None and t > self.pulse
        if not beat and (kind != "read" or t < self.due or self.reads >= MAX_READS):
            raise ValueError("Unexpected read or event")
        self.now = t
        self.gap = max(self.gap, t - self.pulse)
        if self.gap > HOUR:
            self.alerts.add("missed_heartbeat")
        if beat:
            self.pulse, self.beats = t, self.beats + 1
            return
        status, action, reason = self.evaluate(data)
        self.check_budget()
        if self.reads + 1 == MAX_READS and (status == "UNKNOWN" or self.settled is None):
            self.alerts.add("read_limit")
        accepted = self.observed if status != "UNKNOWN" else None
        self.history.append(dict(second=t, job=self.bound, status=status, action=action,
                                 observed_s=accepted, reason=reason, budget=self.funds(),
                                 alerts=sorted(self.alerts)))
        self.due = t + min(60 * 2 ** self.reads, 6 * HOUR)
        self.reads += 1


def append(path, previous, event):
    """Append one durable record. The digest detects accidents in trusted local storage."""
    key = sha256(previous.encode() + encode(event)).hexdigest()
    head = path.with_suffix(".head")
    if (head.read_bytes() if head.exists() else b"") != previous.encode("ascii"):
        raise ValueError("Unexpected checkpoint")
    with path.open("r+b" if previous else "xb") as f:
        f.seek(0, os.SEEK_END)
        f.write(encode([key, event]) + b"\n")
        f.flush()
        os.fsync(f.fileno())
    marker = path.with_suffix(".next")
    with marker.open("xb") as f:
        f.write(key.encode("ascii"))
        f.flush()
        os.fsync(f.fileno())
    marker.replace(head)
    return key


def resume(path, plan):
    """A separate checkpoint pins the journal, including its length and plan."""
    expected_head = path.with_suffix(".head").read_bytes().decode("ascii")
    watch = Watch(plan)
    previous = ""
    with path.open("rb") as f:
        for index, line in enumerate(f):
            key, event = json.loads(line)
            wanted = sha256(previous.encode() + encode(event)).hexdigest()
            if line != encode([key, event]) + b"\n" or key != wanted:
                raise ValueError("Broken journal")
            if index == 0:
                if encode(event) != encode(plan):
                    raise ValueError("Different investigation")
            else:
                watch.apply(event)
            previous = key
    if not previous or previous != expected_head:
        raise ValueError("Missing checkpoint")
    return watch, previous
