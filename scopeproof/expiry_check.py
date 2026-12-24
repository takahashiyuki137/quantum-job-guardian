"""Verify an explicit deny after a completed investigation, offline."""
import re

from guardian import evidence as ev
from guardian.evidence import Mismatch, require, same
from guardian.policy import PYTHON, RULE
from guardian.transport import endpoint
from .expiry import restricted
from .network import _records
from .score import QUEUE_KEYS


def loaded_policy(requested, rid):
    # The pinned gateway reports startup-only filesystem defaults differently
    # on a live reload. Require the entire reloaded declaration exactly.
    expected = restricted(requested, rid)
    expected["network_policies"][RULE]["name"] = RULE
    expected["filesystem_policy"]["include_workdir"] = False
    return expected


def same_workload(left, right):
    # Docker can enumerate the same two mounts in either order.
    def normalized(container):
        mounts = container["mounts"]
        require(type(mounts) is list and all(type(x) is str for x in mounts)
                and sorted(mounts) == ["/.openshell/channel", "/.openshell/channel/control"],
                "Unexpected workload mounts.")
        return {**container, "mounts": sorted(mounts)}
    return same(normalized(left), normalized(right))


def _identity(data, prior, version):
    box = {**prior["sandbox"], "current_policy_version": version}
    require(same(data["sandbox"], box) and same(data["registry"], prior["registry"])
            and same_workload(data["container"], prior["container"]) and data["image"] == prior["image"]
            and same(data["queue"], {k: prior[k] for k in QUEUE_KEYS})
            and same(data["upstream"], prior["upstream"]) and ev.HEX.fullmatch(data["live"][0])
            and data["live"][2:] == ["0", "true"], "Server, sandbox, workload or receipts changed.")
    started = ev.stamp(re.sub(r"(\.\d{6})\d{1,3}Z$", r"\1Z", data["live"][1]))
    require(ev.stamp(prior["start"]) <= started <= prior["messages"][4]["at"] / 1000,
            "The live workload did not start before the first command finished.")
    current = data["effective"]
    history = data["revisions"]
    active = history["revisions"][0]
    require(not history["next_page_token"] and type(active["loaded_at_ms"]) is int
            and type(active["created_at_ms"]) is int and active["created_at_ms"] <= active["loaded_at_ms"]
            and active["status"] == "loaded" and active["sandbox"] == current["sandbox"] == prior["log_sandbox"]
            and active["scope"] == current["scope"] == current["policy_source"] == "sandbox"
            and ev.HEX.fullmatch(active["hash"]) and active["hash"] == current["hash"]
            and current["status"] == "effective" and same(active["version"], version)
            and same(current["version"], version) and same(current["active_version"], version),
            "Missing, mismatched or inactive sandbox policy revision.")
    return active


def _denial(prior, after, client, rid):
    authority, path = endpoint(prior["mock_address"], rid)
    start, end = client["start_ms"], client["end_ms"]
    require(type(start) is int and type(end) is int and same(client, dict(run_id=rid, method="GET",
            path=path, http=403, error=None, start_ms=start, end_ms=end)), "No exact client refusal.")
    require(after["network"].startswith(prior["network"] + "\n"), "Earlier network history lost.")
    history = _records(prior["network"])
    all_events = _records_for_close(after["network"])
    require(len(all_events) == 14 and all_events[:12] == history, "Unexpected additional traffic.")
    (opened, process), (when, detail) = all_events[-2:]
    require(start <= opened <= when <= end, "Refusal outside the client window.")
    require(re.fullmatch(r"NET:OPEN \[INFO\] ALLOWED " + re.escape(PYTHON)
                         + r"\([0-9]+\) -> " + re.escape(authority)
                         + r" \[policy:" + re.escape(RULE) + r" engine:opa\]", process),
            "Unexpected process or destination.")
    prefix = (f"HTTP:GET [MED] DENIED GET http://{authority}{path} [policy:{RULE} engine:l7] "
              f"[http_event_kind:decision request_sequence:1 reason:L7_REQUEST deny GET {authority}{path} reason=")
    require(detail == prefix + f"GET {path} blocked by deny rule]", "No matching OpenShell L7 deny.")
    return when


def _records_for_close(lines):
    from .network import HEADER
    events = []
    for line in lines.splitlines():
        if ("HTTP:" in line or "L7_REQUEST" in line or
                ("NET:OPEN" in line and ("ALLOWED" in line or "DENIED" in line))):
            match = HEADER.fullmatch(line)
            require(match, "Unrecognized event.")
            events.append((int(match[1]) * 1000 + int(match[2]), match[3]))
    return events


def _evaluate(prior, rid, source, intent, change, loaded, client, after):
    # Precondition: op.verified() has freshly verified the complete scope bundle.
    require(rid == prior["run"]["run_id"] == intent["run_id"] and ev.HEX.fullmatch(source)
            and intent["capture_source"] == source, "Wrong run or capture source.")
    before = intent["before"]
    previous = prior["after"]
    current = after["effective"]
    require(same(prior["before"], previous) and same(previous, before["effective"])
            and same(before["live"], after["live"]) and before["network"] == prior["network"],
            "Earlier history or workload continuity broken.")
    require(same(change, restricted(prior["requested"], rid)) and same(loaded["policy"], current)
            and current["hash"] != previous["hash"]
            and same(current["policy"], loaded_policy(prior["requested"], rid)), "Wrong effective policy change.")
    old = _identity(before, prior, previous["version"])
    require(same(old, prior["revision"]), "Initial loaded revision changed.")
    new = _identity(after, prior, previous["version"] + 1)
    prev_list, next_list = [row["revisions"]["revisions"] for row in (before, after)]
    require(len(next_list) == len(prev_list) + 1 and same(next_list[2:], prev_list[1:])
            and next_list[1]["status"] == "superseded"
            and all(next_list[1][k] == old[k] for k in ("hash", "created_at_ms", "version", "sandbox", "scope")),
            "Missing or intervening policy revision.")

    def millis(ts):
        return round(ev.stamp(ts) * 1_000_000) // 1000

    require(old["loaded_at_ms"] <= millis(prior["sampled"]) <= millis(prior["end"])
            <= millis(before["at"]) <= new["created_at_ms"] <= new["loaded_at_ms"] <= millis(loaded["at"])
            <= client["start_ms"] <= client["end_ms"] <= millis(after["at"]), "Invalid policy timeline.")
    when = _denial(prior, after, client, rid)
    return {
        "synthetic": True, "run_id": rid, "verified": True, "mode": "host-initiated closure",
        "scope_source_sha256": prior["source"], "capture_source_sha256": source,
        "after_original_verification": before["at"], "previous_version": old["version"],
        "active_version": new["version"], "revision_loaded": ev.iso(new["loaded_at_ms"] / 1000),
        "change": {"deny_rules": [{"method": "GET", "path": f"/runs/{rid}/jobs"}]},
        "client": client, "decision": {"at": ev.iso(when / 1000), "engine": "l7", "reason": "L7_REQUEST deny GET"},
        "sandbox_and_mock_unchanged": True, "after": after["at"],
        "mock": {k: after["upstream"][-1][k] for k in ("gets", "posts", "new_jobs")},
    }


def verify(*args):
    try:
        return _evaluate(*args)
    except Mismatch:
        raise
    except (KeyError, ValueError, IndexError, TypeError, AttributeError, OverflowError, OSError, RecursionError):
        raise Mismatch("Malformed closure evidence.") from None
