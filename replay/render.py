"""Render the host verifier's public two-timeout export, never raw transcripts."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re

from captions import timeline
from capture import finish, record, require
from labshot import lab_frames


ROOT = Path(__file__).resolve().parent
REQUEST = (
    "Check the two timeouts against the queue. Tell me what needs attention. "
    "Run the mock retry safety check, then verify the queue again."
)
ORDER = ["ledger", "ids", "get1", "match", "retry", "deny", "get2", "handoff"]


def stage() -> str:
    html = (ROOT / "stage.html").read_text(encoding="utf-8")
    css = (ROOT / "stage.css").read_text(encoding="utf-8")
    js = (ROOT / "stage.js").read_text(encoding="utf-8")
    return html.replace("/* STYLES */", css).replace("/* SCRIPT */", js)


def utc(stamp: str) -> datetime:
    require(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", stamp),
            "Expected a UTC timestamp.")
    return datetime.fromisoformat(stamp[:-1] + "+00:00")


def clock(event: dict) -> str:
    return utc(event["at"]).strftime("%H:%M:%S.%f")[:-3]


def project(data: dict) -> dict:
    """Enforce the scope of the captions. The independent host check runs upstream."""
    require(data["synthetic"] is True and data["verified"] is True, "Need a verified synthetic run.")
    run = data["run_id"]
    require(re.fullmatch(r"[a-f0-9]{12}", run), "Unexpected run label.")
    require(data["request"] == REQUEST, "The request changed. Review the captions.")
    require(data["model"] in {"qwen3:4b-instruct-2507-q4_K_M", "gemma4:e4b"}, "Check the model name.")
    agent = data["agent"]
    require(data["mode"] == "demo" and agent["provider"] == "ollama" and
            agent["backend"] == "openshell" and agent["skill"] == "quantum-job-guardian" and
            agent["exec_calls"] == 7 and agent["sessions"] == 1, "Unexpected agent or session.")
    rows = {r["action"]: r for r in data["rows"]}
    require(len(data["rows"]) == 2 and set(rows) == {"WAIT", "REVIEW"}, "Unexpected decisions.")
    wait, review = rows["WAIT"], rows["REVIEW"]
    a, b = wait["id"], review["id"]
    require((a, b) == ("Q-17", "Q-42"), "Unexpected IDs for this recording.")
    require(wait["status"] == "RUNNING" and review["status"] == "FAILED", "Queue states changed.")
    require(wait["reason"] == "Still running. Wait for the result." and
            review["reason"] == "Invalid shot count. Check the shots field before any retry.",
            "The causes changed. Review the captions.")
    require(wait["change"] is None and review["change"] is None, "States changed between reads.")
    mock = data["mock"]
    counts = [mock[k] for k in ("gets", "posts", "new_jobs")]
    require(all(type(c) is int for c in counts) and counts == [2, 0, 0], "Unexpected mock receipts.")

    require([e["code"] for e in data["events"]] == ORDER, "The event sequence changed.")
    events = {e["code"]: e for e in data["events"]}
    start, end = map(utc, data["interval_utc"])
    times = [utc(events[key]["at"]) for key in ORDER]
    require(start <= times[0] and times == sorted(times) and times[-1] <= end and end > start,
            "Events fall outside the run or are out of order.")
    get = f"/runs/{run}/jobs"
    post = f"{get}/{b}/retry-check"
    policy = data["policy"]
    require(policy["allow"] == "GET " + get and policy["binary"] == "/usr/local/bin/python3.12"
            and policy["protocol"] == "rest" and policy["enforcement"] == "enforce"
            and policy["same_after_run"] is True and policy["rule"] == "synthetic_queue"
            and start <= utc(policy["first_observed_utc"]) < utc(events["get1"]["at"]),
            "Expected an enforced read-only queue policy for the run.")
    denial = "L7_REQUEST deny POST"
    expected = {
        "ledger": "qjg ledger", "ids": "qjg ids", "get1": f"GET {get} 200",
        "match": "qjg match", "retry": f"qjg retry-check {b}",
        "deny": f"{denial} {post}", "get2": f"GET {get} 200", "handoff": "qjg handoff",
    }
    for key, detail in expected.items():
        allowed = [detail]
        if key in ("ids", "match", "handoff"):
            allowed.append(f"{detail} {a} {b}")
        require(events[key]["detail"] in allowed, f"Unexpected event detail for {key}.")
    for key in ("get1", "get2"):
        require(events[key]["command"] == f"qjg queue {a} {b}" and
                events[key]["source"] == "OpenShell L7 decision + mock receipt",
                "Unexpected queue command or source.")
    require(events["deny"]["source"] == "OpenShell L7 decision" and
            events["deny"]["client_http"] == 403, "Missing OpenShell decision or response.")
    require(events["handoff"]["source"] == "OpenClaw exec result + both handoff files",
            "Missing handoff.")
    require(data["report"] and a in data["report"].upper() and b in data["report"].upper(),
            "Missing final answer.")

    fields = {
        "mode": "REPLAY", "run": run, "request": REQUEST, "model": data["model"],
        "skill": agent["skill"], "calls": f'{agent["exec_calls"]} separate exec calls',
        "duration": f'Run interval {(end-start).total_seconds():.2f} s',
        "getPath": policy["allow"].split(" ", 1)[1], "binary": policy["binary"],
        "enforcement": f'{policy["protocol"].upper()} / {policy["enforcement"]}',
        "postPath": events["deny"]["detail"].rsplit(" ", 1)[1],
        "denial": events["deny"]["detail"].rsplit(" ", 1)[0],
        "response": f'HTTP {events["deny"]["client_http"]}',
        "denySource": events["deny"]["source"], "queue": events["get1"]["command"],
        "queueAgain": events["get2"]["command"],
        "posts": str(mock["posts"]), "jobs": str(mock["new_jobs"]),
        "counts": f"{counts[0]} GETs, {counts[1]} POSTs, {counts[2]} new jobs",
        "verdict": "VERIFIED", "quickstart": "python3 -m guardian",
    }
    for key in ("ledger", "ids", "match", "retry", "handoff"):
        fields[key] = events[key]["detail"]
    for key in ORDER:
        fields[key + "At"] = clock(events[key]) + " UTC"
    for name, code in (("first", "get1"), ("deny", "deny"), ("second", "get2")):
        fields[name + "Clock"] = clock(events[code])
    for label, row in (("wait", wait), ("review", review)):
        for key in ("id", "status", "action", "reason"):
            fields[label + key.title()] = row[key]
    return {"fields": fields, "cues": timeline(a, b)}


def preview(html: str, story: dict) -> str:
    payload = json.dumps(story, ensure_ascii=True).replace("<", r"\u003c")
    return html.replace("</body>", f"<script>window.replay.preview({payload})</script></body>")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="Reviewed public evidence JSON")
    parser.add_argument("--out", required=True, type=Path, help="New, private directory")
    parser.add_argument("--channel", choices=["msedge", "chrome"], default=None)
    parser.add_argument("--preview-only", action="store_true")
    args = parser.parse_args()
    html = stage()
    story = project(json.loads(args.export.read_text(encoding="utf-8")))
    story["lab"] = lab_frames(args.channel)
    require(not args.out.resolve().is_relative_to(ROOT.parent), "Record outside the source tree.")
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "preview.html").write_text(preview(html, story), encoding="utf-8")
    if not args.preview_only:
        raw = record(html, story, args.out, channel=args.channel)
        finish(raw, story["cues"], args.out)


if __name__ == "__main__":
    main()
