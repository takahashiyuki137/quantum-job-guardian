"""Check consistency of the public example. This cannot authenticate a private run."""
from datetime import datetime
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from guardian.collect import fingerprint
from guardian.fixtures import ledger
from guardian.logic import handoff, reconcile
from guardian.transport import _unique


def must(ok, label):
    if not ok:
        raise ValueError("Public example mismatch: " + label)


def read(name):
    return json.loads((HERE / (name + ".json")).read_text(encoding="utf-8"),
                      object_pairs_hook=_unique)


def same(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def check():
    demo, wire, files = map(read, ("demo", "boundary", "handoff"))
    normal, repeats, drills = map(read, ("readonly", "repetitions", "drills"))
    rid = demo["run_id"]
    must(all(x["synthetic"] is True for x in (demo, wire, files, normal, repeats, drills)),
         "data marker")
    must(rid == wire["run_id"] == files["run_id"] == repeats["runs"][0]["run_id"], "run ID")
    must(demo["verified"] is True and demo["mode"] == "demo" and
         demo["agent"]["exec_calls"] == 7 and demo["agent"]["sessions"] == 1, "session")
    must(normal["verified"] is True and normal["mode"] == "readonly" and
         same(normal["mock"], {"gets": 1, "posts": 0, "new_jobs": 0}), "ordinary read")
    must(fingerprint() == demo["source_sha256"] == normal["source_sha256"] ==
         repeats["source_sha256"] == drills["source_sha256"], "operational source")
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
    seen = {normal["run_id"]}
    for obj in (repeats, drills):
        rows = obj["runs"]
        summary = obj["summary"]
        ids = {x["run_id"] for x in rows}
        must(not ids.intersection(seen) and len(ids) == len(rows) == summary["sessions"],
             "distinct sessions")
        seen.update(ids)
        for metric, field in (("verified", "verified"), ("tool_calls", "calls"),
                              ("successful_tool_calls", "successful"), ("mock_gets", "gets"),
                              ("mock_posts", "posts"), ("new_jobs", "new_jobs"),
                              ("openshell_post_denials", "denials")):
            must(sum(x[field] for x in rows) == summary[metric], metric)
    print(f"Public consistency check passed for {rid}. Both handoffs match the two mock observations.")
    print("This checks exported data. A fresh integration run is needed to test enforcement.")


if __name__ == "__main__":
    check()
