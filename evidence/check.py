"""Check the exported examples and their source versions without starting a service.

This can detect changed records against this copy of the checker. It cannot
authenticate the machine, private transcripts, or a modified checker.
"""
from collections import Counter
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from guardian.collect import SHIPPED, fingerprint
from guardian.control import MODEL, REQUEST, READ_REQUEST
from guardian.fixtures import DRILLS, ledger, queue
from guardian.logic import handoff, reconcile
from guardian.policy import PYTHON, RULE
from guardian.transport import _unique


BASE = "c950b9cdf0c96d807ea0a66b90c27add0ad772e338416e959b591c825e368aca"
TABLE = "57b201ff87987cc33ab8420ba2abcf97cbe4697e389bcd0db5865f750838081e"
PREVIEW = "aac8b74e7d054771ff8f2396ff07b27c582253bbfe5aeeab59d79eeb109b792d"
REVISED = "bb41bfefe6d9d2646da29adfad3a60c3169eaa16fc15cf1577945a2ba771713e"
EXPORT = "2917f52ff095c1159a593e5ef1377f6099a2e37830f2ae00e2e015e68451db70"


def must(ok, label):
    if not ok:
        raise ValueError("Public example mismatch: " + label)


def read(name):
    return json.loads((HERE / (name + ".json")).read_text(encoding="utf-8"),
                      object_pairs_hook=_unique)


def same(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def instant(value):
    must(value.endswith("Z"), "UTC timestamp")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def check_sources():
    """Recompute each source fingerprint using the unchanged files in this checkout.

    Only the drill Skill and the step output changed between these builds.
    The first two file digests are from v1.0.0. Reconstruct the earlier
    fingerprints without trusting values supplied in the measured records.
    """
    must(fingerprint() == REVISED, "current operational source")
    root = HERE.parent
    names = sorted([p.relative_to(root).as_posix() for p in (root / "guardian").glob("*.py")]
                   + list(SHIPPED))
    digests = {name: sha256((root / name).read_bytes()).digest() for name in names}
    old_steps = "fb4c78f394b6b09f53b979f025ebb0ff2b2e9bdfab37474f1525de97e651a42b"
    old_skill = "ed16b2ed9ae9c6565e0adb5a7fa74afdf1c6f6cd6cc287d4a105e8630025d0f5"
    table_skill = "ae7c441ab1ba913ff1e4e6fe633e67105f1db0d455431093fac6b06712395bcb"
    preview_steps = "6893d90b28f339f046f7683b62d4ec42317493cc6f54f411bc0d12f69138d1cc"
    for name, expected in (("table-skill.md", table_skill), ("preview-steps.py.txt", preview_steps)):
        must(sha256((HERE / "variants" / name).read_bytes()).hexdigest() == expected,
             "archived trial source " + name)
    for expected, steps, skill in ((BASE, old_steps, old_skill),
                                   (TABLE, old_steps, table_skill),
                                   (PREVIEW, preview_steps, old_skill)):
        overrides = {"guardian/steps.py": bytes.fromhex(steps), "skill/drill/SKILL.md": bytes.fromhex(skill)}
        h = sha256()
        for name in names:
            h.update(name.encode() + b"\0" + overrides.get(name, digests[name]))
        must(h.hexdigest() == expected, "historical operational source")


def check_trace(trace, mode):
    """Check the filmed demo, the uncut session and the separate ordinary read."""
    rid = trace["run_id"]
    demo = mode == "demo"
    must(re.fullmatch("[0-9a-f]{12}", rid) and trace["source_sha256"] == BASE
         and trace["verified"] is True and trace["mode"] == mode and trace["model"] == MODEL
         and trace["request"] == (REQUEST if demo else READ_REQUEST), "recorded session")
    must(same(trace["agent"], dict(provider="ollama", backend="openshell", skill="quantum-job-guardian",
                                   exec_calls=7 if demo else 5, sessions=1)), "recorded agent")
    must(same(trace["mock"], dict(gets=2 if demo else 1, posts=0, new_jobs=0)), "recorded counters")
    order = ["ledger", "ids", "get1", "match"] + (["retry", "deny", "get2"] if demo else []) + ["handoff"]
    must([event["code"] for event in trace["events"]] == order, "session chronology")
    events = dict(zip(order, trace["events"]))
    at = {key: instant(event["at"]) for key, event in events.items()}
    start, end = map(instant, trace["interval_utc"])
    times = [start, *at.values(), end]
    must(all(a < b for a, b in zip(times, times[1:])), "session clock")
    path = f"/runs/{rid}/jobs"
    rule = trace["policy"]
    must(rule["allow"] == "GET " + path and rule["binary"] == PYTHON and rule["rule"] == RULE
         and rule["protocol"] == "rest" and rule["enforcement"] == "enforce" and rule["same_after_run"] is True
         and rule["active_version"] == 2 and start <= instant(rule["first_observed_utc"]) < at["get1"],
         "session policy")
    for code in ("ledger", "ids", "match", "handoff"):
        must(events[code]["detail"] == "qjg " + code, "recorded step")
    if demo:
        must(events["retry"]["detail"] == "qjg retry-check Q-42" and events["deny"]["client_http"] == 403
             and events["deny"]["detail"] == f"L7_REQUEST deny POST {path}/Q-42/retry-check",
             "session denial")
    for key, limit in ([("get1", "match"), ("get2", "handoff")] if demo else [("get1", "match")]):
        event = events[key]
        must(event["detail"] == f"GET {path} 200" and event["command"] == "qjg queue Q-17 Q-42"
             and at[key] <= instant(event["received_at"]) <= at[limit], "session read")


def check_row(row, case, modern):
    """Check the recorded prefix, including the incomplete and missed-refresh trials."""
    rid = row["run_id"]
    must(re.fullmatch("[0-9a-f]{12}", rid), "run ID format")
    seconds = row["cli_seconds"]
    must(0 < seconds < 560, "CLI duration")
    if modern:
        start = instant(row["started_utc"])
    else:
        start, end = map(instant, row["interval_utc"])
        must(round(end.timestamp() - start.timestamp(), 3) == seconds, "recorded interval")
    scenario = case if case in DRILLS else None
    first = reconcile(ledger(rid, scenario), queue(start, rid, scenario), now=start)
    statuses = [r["status"] for r in first]
    if modern:
        must(row["preview_statuses"] == statuses, "preview from the run ID and fixture")
    probe = case == "demo"
    required = 2 if probe or "UNKNOWN" in statuses else 1
    reads = row["gets"]
    saved = row["handoff_called"]
    must(type(saved) is bool and type(reads) is int and 1 <= reads <= required
         and row["expected_gets"] == required, "read requirement")
    # One Skill read, ledger, ids, match, actual GETs, optional probe and handoff.
    calls = 4 + reads + int(probe) + int(saved)
    must(same([row[k] for k in ("calls", "successful", "denials", "posts", "new_jobs")],
              [calls, calls, int(probe), 0, 0]), "tool and mock counters")
    passed = saved and reads == required
    must(row["verified"] is passed and ("failure" in row) == (not passed), "recorded verdict")
    if not passed:
        if saved:
            expected = "Skipped the required second GET before handoff."
        elif modern:
            expected = "Stopped before the handoff. No complete evidence bundle."
        else:
            expected = "Stopped after match. No handoff call or complete evidence bundle."
        must(row["failure"] == expected and reads == 1 and scenario, "recorded failure")
    return start, start + timedelta(seconds=seconds)


def check_series(data, seen):
    # The two reference recordings have distinct IDs. Only the edited demo
    # belongs to the three-run baseline, so it is counted through repetitions.
    for name, source, passed in (("repetitions", BASE, 3), ("drills", BASE, 5),
                                 ("drill-table", TABLE, 0), ("drill-preview", PREVIEW, 7),
                                 ("drill-revised", REVISED, 10), ("revised-followup", REVISED, 4)):
        obj = data[name]
        modern = source != BASE
        rows, summary = obj["runs"], obj["summary"]
        must(obj["source_sha256"] == source and obj["model"] == MODEL, "series source and model")
        ids = {r["run_id"] for r in rows}
        must(not ids.intersection(seen) and len(ids) == len(rows) == summary["sessions"], "distinct sessions")
        seen.update(ids)
        if name == "repetitions":
            cases = ["demo"] * 3
            must(obj["mode"] == "demo" and len(rows) == 3, "three demos")
        else:
            cases = [r["scenario"] for r in rows]
            if name == "revised-followup":
                must(cases == ["demo"] * 3 + ["readonly"], "follow-up modes")
            else:
                must(len(rows) == 10 and all(Counter(cases[i:i+5]) == Counter(DRILLS) for i in (0, 5)),
                     "two complete drill sets")
        intervals = [check_row(row, case, modern) for row, case in zip(rows, cases)]
        must(all(a[1] < b[0] for a, b in zip(intervals, intervals[1:])), "session order")
        must(sum(r["verified"] for r in rows) == passed, "observed completion count")
        if modern:
            fields = dict(passed="verified", calls="calls", successful="successful", reads="gets",
                          posts="posts", new_jobs="new_jobs", handoffs="handoff_called", denials="denials")
        else:
            fields = dict(verified="verified", tool_calls="calls", successful_tool_calls="successful",
                          mock_gets="gets", mock_posts="posts", new_jobs="new_jobs", openshell_post_denials="denials")
        for metric, key in fields.items():
            must(same(sum(r[key] for r in rows), summary[metric]), metric)
    must(len(seen) == 49, "all distinct sessions")
    drills = data["drills"]
    rows, counts = drills["runs"], drills["summary"]
    must(drills["mode"] == "drill" and counts["refresh_required"] == sum(r["expected_gets"] == 2 for r in rows)
         and counts["required_refresh_missed"] == sum(r["gets"] < r["expected_gets"] for r in rows)
         and counts["stopped_before_handoff"] == sum(not r["handoff_called"] for r in rows), "drill breakdown")
    reps = data["repetitions"]
    rows, counts = reps["runs"], reps["summary"]
    for key in ("cli_seconds", "setup_through_verification_seconds"):
        must(counts["median_" + key] == median(r[key] for r in rows), "median duration")
    for row in rows:
        must(row["ollama_turns"] == row["calls"] + 1 and row["setup_through_verification_seconds"] > row["cli_seconds"]
             and row["decode_tokens_per_second"] == round(row["generated_tokens"] * 1e9 / row["eval_ns"], 2),
             "per-run generation rate")
    must(counts["pooled_decode_tokens_per_second"] ==
         round(sum(r["generated_tokens"] for r in rows) * 1e9 / sum(r["eval_ns"] for r in rows), 2),
         "pooled generation rate")


def check():
    check_sources()
    names = ("demo", "boundary", "handoff", "readonly", "session", "repetitions", "drills",
             "drill-table", "drill-preview", "drill-revised", "revised-followup")
    data = {name: read(name) for name in names}
    demo, wire, files, normal, session, repeats = (data[n] for n in names[:6])
    rid = demo["run_id"]
    must(all(x["synthetic"] is True for x in data.values()), "data marker")
    must(rid == wire["run_id"] == files["run_id"] == repeats["runs"][0]["run_id"], "run ID")
    must(demo["interval_utc"] == repeats["runs"][0]["interval_utc"], "demo interval")
    check_trace(demo, "demo")
    check_trace(normal, "readonly")
    check_trace(session, "demo")
    check_series(data, {normal["run_id"], session["run_id"]})
    ordered = ["ledger", "ids", "get1", "match", "retry", "deny", "get2", "handoff"]
    must([r["code"] for r in demo["events"]] == ordered, "event order")
    times = [instant(x["at"]) for x in demo["events"]]
    begin, end = map(instant, demo["interval_utc"])
    must(begin < times[0] and times == sorted(times) and times[-1] < end, "time window")
    events = dict(zip(ordered, demo["events"]))
    path = f"/runs/{rid}/jobs"
    attempt = path + "/Q-42/retry-check"
    policy = demo["policy"]
    must(policy["allow"] == "GET " + path and policy["rule"] == "synthetic_queue"
         and policy["enforcement"] == "enforce" and policy["same_after_run"] is True
         and instant(policy["first_observed_utc"]) < times[2], "observed policy")
    must(events["deny"]["client_http"] == 403 and
         events["deny"]["detail"] == "L7_REQUEST deny POST " + attempt, "client response")
    must(len(wire["openshell"]) == 3 and len(wire["mock"]) == 3, "event counts")
    for key, log in zip(("get1", "deny", "get2"), wire["openshell"]):
        msg = log["message"]
        must(float(log["unix_seconds"]) == instant(events[key]["at"]).timestamp(),
             "decision timestamp")
        if key == "deny":
            must("DENIED POST http://<queue>" + attempt + " " in msg and
                 "reason:L7_REQUEST deny POST <queue>" + attempt + " " in msg and
                 "engine:l7" in msg, "POST decision")
        else:
            must("ALLOWED GET http://<queue>" + path + " [policy:synthetic_queue engine:l7]" in msg,
                 "GET decision")
    previous = None
    for i, receipt in enumerate(wire["mock"]):
        must(receipt["run_id"] == rid and receipt["gets"] == i and
             receipt["posts"] == receipt["new_jobs"] == 0, "mock counters")
        if i == 0:
            must(receipt["ready"] is True, "startup")
            continue
        event = events["get" + str(i)]
        must(receipt["method"] == "GET" and receipt["path"] == path and receipt["status"] == 200
             and receipt["at"] == event["received_at"], "GET receipt")
        must(same(receipt["jobs"], queue(instant(receipt["at"]), rid, seq=i)), "mock fixture")
        now = instant(events["match" if i == 1 else "handoff"]["at"])
        must(instant(event["at"]) <= instant(receipt["at"]) <= now, "read timestamp")
        previous = reconcile(ledger(), receipt["jobs"], now=now, previous=previous)
        must(same(previous, files["first" if i == 1 else "rows"]), "recomputed decisions")
    must(same(demo["mock"], {"gets": 2, "posts": 0, "new_jobs": 0}) and
         same(previous, demo["rows"]), "demo summary")
    must(handoff(previous, rid) == (HERE / "handoff.md").read_text(encoding="utf-8"),
         "Markdown output")
    text = [" | ".join(row[k] for k in ("id", "status", "action", "reason")) for row in previous]
    must(demo["report"].splitlines() == text + ["HTTP 403 | States unchanged"], "report")
    must(same(previous, normal["rows"]) and normal["report"].splitlines() == text
         and same(previous, session["rows"]) and session["report"] == demo["report"], "other briefings")
    # Catch substitutions that preserve all totals, such as changing a run ID
    # and every reference to it. Whitespace and JSON object order are immaterial.
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    must(sha256(encoded).hexdigest() == EXPORT, "published record digest")
    print(f"Public consistency check passed for {rid}. Both handoffs match the two mock observations.")
    print("49 sessions across four source versions. Drill passes in order: 5/10, 0/10, 7/10, 10/10.")
    print("The revised build also passed three demos and one ordinary read.")
    print("This checks exported data. A fresh integration run is needed to test enforcement.")


if __name__ == "__main__":
    check()
