"""Host-only verifier. No model output can certify an OpenShell decision."""
from datetime import datetime
import re

from guardian import evidence as ev, operator as base
from guardian.control import MODEL, REQUEST
from guardian.evidence import Mismatch, require, same
from guardian.policy import RULE
from guardian.transport import RUN
from .network import check_network

QUEUE_KEYS = ("mock_label", "mock_name", "mock_private", "mock_address", "queue_image", "queue_id", "queue_start")


def check_direct(rows, rid, other):
    """Counterfactual fixture test with its own server, independent of the session."""
    path = f"/runs/{rid}/jobs"
    cases = [("GET", path, rid, 200, 1, 0), ("GET", f"/runs/{other}/jobs", other, 200, 2, 0),
             ("POST", path, rid, 405, 2, 1), ("GET", f"/runs/{rid}/archive", rid, 200, 3, 1)]
    want = [dict(method=m, path=p, status=status, gets=gets, posts=posts, new_jobs=0, run_id=owner)
            for m, p, owner, status, gets, posts in cases]
    require(same(want, rows), "The independent origin did not serve the expected routes.")
    return want


def check_join(bundle, ops, when):
    """Reject contradictions in archived observations, even after the sandbox is gone."""
    registered = bundle["registry"]["created_at_ms"]
    box = bundle["sandbox"]
    created = datetime.strptime(box["created_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ev.UTC).timestamp()
    require(type(registered) is int and registered / 1000 <= ops["ledger"][1]
            and created <= ops["ledger"][1]
            and re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", box["id"]),
            "Workload identity or creation time disagrees with the first command.")
    mounts = bundle["container"]["mounts"]
    require(type(mounts) is list and all(type(x) is str for x in mounts)
            and bundle["queue_image"] != bundle["image"], "Invalid mount list or indistinguishable images.")
    require(ops["match"][3]["saved"] == []
            and ops["match"][3]["pending"] == ["safety check", "second queue read", "handoff"]
            and ops["retry"][3]["previous_read"] == ops["get1"][2] == ops["get2"][2],
            "The preview or prior read disagrees with the completed investigation.")
    for index, row in enumerate(bundle["upstream"][1:], 1):
        require(row["request_id"] is None and when[f"get{index}"] <= ev.stamp(row["at"]),
                "Unexpected request ID or receipt before the policy decision.")


def _evaluate(bundle, rid, source):
    run = bundle["run"]
    other = run["other"]
    require(RUN.fullmatch(rid) and RUN.fullmatch(other) and rid != other and ev.HEX.fullmatch(source)
            and bundle["source"] == source, "Wrong source or run identifiers.")
    require(same(run, dict(run_id=rid, other=other, mode="scope", demo=True, scenario=None,
                           url=base.URL, model=MODEL, source=source, request=REQUEST)), "Wrong run metadata.")
    direct = check_direct(bundle["direct"], rid, other)
    start, end = ev.stamp(bundle["start"]), ev.stamp(bundle["end"])
    require(0 < end - start < 560, "Invalid run interval.")
    require(ev.HEX.fullmatch(bundle["queue_id"]) and re.fullmatch(r"sha256:[a-f0-9]{64}", bundle["queue_image"])
            and ev.stamp(re.sub(r"(\.\d{6})\d{1,3}Z$", r"\1Z", bundle["queue_start"])) <= start,
            "Bad mock identity or start time.")
    key = "agent:main:explicit:qjg-" + rid
    ev.check_agent(bundle, rid, key, True, MODEL, 8)
    ops = ev.operations(bundle["messages"], run, start, end)
    version = ev.check_shell(bundle, rid, key, start, end)
    require(start <= ev.stamp(bundle["sampled"]) < ops["get1"][0], "Policy not observed before the read.")
    initial, active = bundle["startup"], bundle["revision"]
    sampled = ev.stamp(bundle["sampled"])
    require(same(initial["policy"], bundle["before"]) and
            start <= ev.stamp(initial["sampled"]) <= sampled and
            active["status"] == "loaded" and active["scope"] == "sandbox" and
            active["sandbox"] == bundle["log_sandbox"] and same(active["version"], version) and
            active["hash"] == bundle["before"]["hash"] and type(active["loaded_at_ms"]) is int and
            type(active["created_at_ms"]) is int and
            start <= active["created_at_ms"] / 1000 <= active["loaded_at_ms"] / 1000 <= sampled,
            "No confirmed policy revision before the first queue read.")
    when = check_network(bundle["network"], ops, bundle["mock_address"], rid, other)
    counters = ev.receipts(bundle["upstream"], ops, when, rid, True)
    check_join(bundle, ops, when)
    rows = ev.check_handoff(bundle, ops, rid)
    text = ev.report_text(bundle["result"]["answer"], True)
    require(text == bundle["messages"][-1]["text"], "Transcript and last answer disagree.")
    base.check_briefing(dict(mode="demo", report=text, rows=rows))

    # Reconstruct the public fields only from narrowly validated data.
    read = f"/runs/{rid}/jobs"
    events = []
    for code, seq in (("get1", 1), ("get2", 2)):
        events.append(dict(at=ev.iso(when[code]), method="GET", path=read, http=ops[code][3]["http"],
                           event="ALLOWED", received_at=bundle["upstream"][seq]["at"]))
        if seq == 1:
            for which, check in zip(("other", "same_post", "archive", "retry"), ops["retry"][3]["checks"]):
                events.append(dict(at=ev.iso(when[which]), method=check["method"], path=check["path"],
                                   http=check["status"], event="DENIED", received_at=None,
                                   reason="L7_REQUEST deny " + check["method"],
                                   client_ms=[check["started_ms"], check["finished_ms"]]))
    return {
        "synthetic": True, "verified": True, "mode": "scope", "source_sha256": source,
        "run_id": rid, "other": other, "interval_utc": [bundle["start"], bundle["end"]],
        "agent": {"model": MODEL, "provider": "ollama", "backend": "openshell", "skill": ev.SKILL,
                  "commands": [op[2] for op in ops.values()], "fixed_probes_in_one_call": 4},
        "policy": {"enforcement": "enforce", "engine": "l7", "rule": RULE, "allow": f"GET {read}",
                   "active_version": version, "first_observation": initial["sampled"],
                   "loaded": ev.iso(active["loaded_at_ms"] / 1000), "sampled": bundle["sampled"],
                   "same_after_run": True},
        "decisions": events, "mock": counters,
        "handoff": {"at": ev.iso(ops["handoff"][1]), "verified": ["handoff.md", "handoff.json"], "rows": rows},
        "separate_direct_control": direct,
    }


def verify(bundle, rid, source):
    try:
        return _evaluate(bundle, rid, source)
    except Mismatch:
        raise
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, RecursionError, OSError, OverflowError):
        raise Mismatch("Incomplete or malformed scope evidence.") from None
