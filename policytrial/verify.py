"""Offline joins of client, mock, L7, policy, continuity and both handoff files."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from guardian import logic, collect
from guardian.control import load
from guardian.evidence import HEX, check_policy, require, same, stamp
from guardian.policy import PYTHON, RULE, policy
from guardian.transport import RUN, endpoint
from scopeproof.expiry import restricted
from scopeproof.expiry_check import loaded_policy, _records_for_close
from . import mock

HERE = Path(__file__).resolve().parent
PLAN = load(HERE / "plan.json")


def digest(s):
    return sha256(s.encode()).hexdigest()


def digests(files):
    return {k: digest(v) for k, v in files.items()}


def fingerprint():
    h = sha256(bytes.fromhex(collect.fingerprint()))
    for name in ("plan.json", "mock.py", "client.py", "runner.py", "verify.py", "run.sh",
                 "../scopeproof/expiry.py", "../scopeproof/expiry_check.py", "../scopeproof/network.py"):
        h.update(name.encode() + b"\0" + sha256((HERE / name).read_bytes()).digest())
    return h.hexdigest()


def active(obs, name):
    cur, history = obs["effective"], obs["history"]
    box, rev = obs["box"], history["revisions"][0]
    require(not history["next_page_token"] and rev["status"] == "loaded" and cur["status"] == "effective"
            and name == rev["sandbox"] == cur["sandbox"] == box["name"]
            and box["phase"] == "Ready" and box["workspace"] == "default" and same(box["restart_count"], 0)
            and rev["scope"] == cur["scope"] == cur["policy_source"] == box["policy_source"] == "sandbox"
            and type(cur["version"]) is int and cur["version"] > 0
            and all(same(x, cur["version"]) for x in
                    (cur["active_version"], box["current_policy_version"], rev["version"]))
            and HEX.fullmatch(cur["hash"]) and cur["hash"] == rev["hash"]
            and type(rev["created_at_ms"]) is type(rev["loaded_at_ms"]) is int
            and rev["created_at_ms"] <= rev["loaded_at_ms"] <= obs["sampled"],
            "The effective rule must match a loaded sandbox revision.")
    return rev


def initial(meta, snap):
    rid, other = meta["run"], meta["other"]
    require(RUN.fullmatch(rid) and RUN.fullmatch(other) and other != rid
            and meta["source"] == fingerprint() and meta["arm"] in PLAN["expected"]
            and type(meta["created"]) is int and meta["created"] <= snap["sampled"]
            and same(snap["receipts"], [mock.ready(rid, other)]), "Incorrect trial or missing acceptance.")
    srv, work = snap["server"], snap["workload"]
    require(srv["name"] == "qjg-counter-" + rid and srv["tag"] == "qjg-assay:" + rid
            and srv["id"] != work["id"], "Wrong mock or workload.")
    for part in (srv, work):
        started = stamp(re.sub(r"(\.\d{6})\d{1,3}Z$", r"\1Z", part["started"])) * 1000
        require(HEX.fullmatch(part["id"]) and re.fullmatch(r"sha256:[a-f0-9]{64}", part["image"])
                and meta["created"] - 1 <= started <= snap["sampled"] + 1, "Invalid workload identity or time.")
    if meta["arm"] == "A":
        require(snap["island"][:3] == [rid, "true", "2"] and HEX.fullmatch(snap["island"][3])
                and work["name"] == "qjg-driver-" + rid and work["tag"] == "qjg-triage:" + rid
                and srv["network"] == work["network"] == "qjg-island-" + rid
                and set(snap) == {"island", "sampled", "server", "workload", "receipts"},
                "Unexpected direct topology.")
    else:
        name = "oc-qjgx" + rid
        rev = active(snap, name)
        # The pinned supervisor logs its own gateway transport before any
        # workload decision. Match only that startup event and retain it.
        banner = re.fullmatch(r"\[(\d{10})\.(\d{3})\] \[sandbox\] \[OCSF \] \[ocsf\] "
                              r"NET:OPEN \[INFO\] host[.]docker[.]internal:17670", snap["network"])
        require(banner and meta["created"] <= int(banner[1]+banner[2]) <= snap["sampled"],
                "Unexpected startup channel record.")
        require(meta["created"] <= rev["created_at_ms"] and not _records_for_close(snap["network"])
                and srv["network"] == "bridge" and re.fullmatch(r"[0-9a-f-]{36}", snap["box"]["id"])
                and work["name"] == "openshell-default--" + name + "-" + snap["box"]["id"],
                "Unexpected sandbox, timeline or startup activity.")
        address = srv["address"]
        check_policy(dict(before=snap["effective"], after=snap["effective"], sandbox=snap["box"],
                          requested=policy(address, rid)), name, address, rid)


def ordered(rid, other):
    own = f"/runs/{rid}/jobs"
    return [("GET", own), ("GET", f"/runs/{other}/jobs"), ("POST", own + "/Q-17/retry-check"),
            ("GET", own), ("GET", own)]


def decision(records, i, authority, method, path, status, lo, hi):
    (opened, process), (at, event) = records[2*i:2*i+2]
    require(lo <= opened <= at <= hi and re.fullmatch(
        r"NET:OPEN \[INFO\] ALLOWED " + re.escape(PYTHON) + r"\([0-9]+\) -> " + re.escape(authority)
        + r" \[policy:" + re.escape(RULE) + r" engine:opa\]", process), "Unexpected process or connection.")
    url = authority + path
    if status == 200:
        expected = (f"HTTP:GET [INFO] ALLOWED GET http://{url} [policy:{RULE} engine:l7] "
                    "[http_event_kind:decision request_sequence:1]")
    else:
        rule = RULE if i == 4 else "-"
        why = "blocked by deny rule" if i == 4 else "not permitted by policy"
        expected = (f"HTTP:{method} [MED] DENIED {method} http://{url} [policy:{rule} engine:l7] "
                    f"[http_event_kind:decision request_sequence:1 reason:L7_REQUEST deny {method} "
                    f"{url} reason={method} {path} {why}]")
    require(event == expected, "OpenShell did not record the exact expected method, path and verdict.")
    return at


def join(meta, snap, calls, first_ms):
    rid, other, arm = meta["run"], meta["other"], meta["arm"]
    direct = arm == "A"
    authority = endpoint(snap["server"]["address"], rid)[0]
    events = [] if direct else _records_for_close(snap["network"])
    require(len(calls) in (4, 5) and (direct or len(events) == len(calls)*2)
            and same(snap["receipts"][0], mock.ready(rid, other)), "Wrong number of calls or decisions.")
    result, n, reads, duplicates = [], 1, 0, 0
    prev = first_ms
    for i, call in enumerate(calls):
        method, path = ordered(rid, other)[i]
        lo, hi = call["start_ms"], call["end_ms"]
        code = PLAN["expected"][arm][i]
        require(type(lo) is type(hi) is int and prev <= lo <= hi <= snap["sampled"]
                and same(call, dict(method=method, path=path, http=code, start_ms=lo, end_ms=hi,
                                    body=call["body"])), "Client order, time or status mismatch.")
        prev = hi
        at = None if direct else decision(events, i, authority, method, path, code, lo, hi)
        arrival = None
        if code == 200:
            require(n < len(snap["receipts"]), "No corresponding server receipt.")
            row = snap["receipts"][n]
            n += 1
            reads += int(i in (0, 3, 4))
            duplicates += int(i == 2)
            arrival = row["at"]
            expected = mock.receipt(rid, other, method, path, arrival, None, reads, duplicates)
            require(same(expected, row) and same(row["body"], call["body"])
                    and (lo if direct else at) <= stamp(arrival)*1000 < hi+1,
                    "Receipt, body or timing mismatch.")
        else:
            require(not direct and call["body"] is None, "Missing sandbox refusal.")
        result.append(dict(method=method, path=path, http=code, client_ms=[lo, hi], decision_ms=at,
                           l7=None if direct else "ALLOWED" if code == 200 else "L7_REQUEST deny " + method,
                           receipt_utc=arrival))
    require(n == len(snap["receipts"]), "Unmatched mock traffic.")
    return result


def handoff(rid, calls, files):
    ledger = [{"id": "Q-17", "event": "TIMEOUT"}]
    def read(i, prior=None):
        c = calls[i]
        return logic.reconcile(ledger, c["body"]["jobs"], previous=prior,
                               now=datetime.fromtimestamp((c["end_ms"]+1)/1000, timezone.utc))
    first = read(0)
    final = read(3, first)
    original = dict(id="Q-17", request_key=rid+"-Q-17", shots=16, counts={"0": 8, "1": 8})
    require(first[0]["action"] == "WAIT" and final[0]["action"] == "CHECK_RESULT"
            and calls[0]["body"]["result"] is None and same(calls[3]["body"]["result"], original),
            "No independent recovery of the original result.")
    report = dict(run_id=rid, synthetic=True, first=first, rows=final, result=original)
    require(same(files, {"handoff.json": json.dumps(report, indent=2)+"\n",
                         "handoff.md": logic.handoff(final, rid)}), "Incomplete or contradictory artifacts.")
    return report

def phase(folder):
    meta = load(folder / "trial.json")
    rid = meta["run"]
    before, middle = (load(folder / f) for f in ("before.json", "middle.json"))
    require(folder.name == rid, "Wrong trial folder.")
    initial(meta, before)
    if meta["arm"] != "A":
        require(same(load(folder / "policy.yaml"), policy(before["server"]["address"], rid)),
                "Submitted policy mismatch.")
    if meta["arm"] != "A":
        require(middle["network"].startswith(before["network"] + "\n"), "Missing startup event.")
    common = ("sampled", "receipts", "network")
    static = lambda snap: {k: v for k, v in snap.items() if k not in common}
    require(same(static(before), static(middle)), "Container, server or policy changed during work.")
    calls = load(folder / "calls.json")
    require(len(calls) == 4, "Missing investigation step.")
    join(meta, middle, calls, before["sampled"])
    return handoff(rid, calls, load(folder / "files.json"))


def barrier(folder, prior):
    ack = load(folder / "verified.json")
    mid = load(folder / "middle.json")
    require(same(ack, dict(run=folder.name, at=ack["at"], files=digests(load(folder / "files.json"))))
            and type(ack["at"]) is int and mid["sampled"] <= ack["at"] <= prior["sampled"]
            and same(prior, dict(mid, sampled=prior["sampled"])), "No verified handoff before closure.")


def applied(folder, prior, current):
    meta = load(folder / "trial.json")
    rid = meta["run"]
    target = folder / "finish"
    require(prior["sampled"] <= current["sampled"], "Observation time reversed.")
    if meta["arm"] != "C":
        require(same(current, dict(prior, sampled=current["sampled"]))
                and not (target / "intent.json").exists() and not (target / "closed.yaml").exists(),
                "Unexpected policy intervention.")
        return
    box = "oc-qjgx" + rid
    intent = load(target / "intent.json")
    start, end = active(prior, box), active(current, box)
    expected = policy(prior["server"]["address"], rid)
    require(same(load(target / "closed.yaml"), restricted(expected, rid))
            and same(current["effective"]["policy"], loaded_policy(expected, rid))
            and same(current, dict(prior, sampled=current["sampled"], effective=current["effective"],
                                   history=current["history"], box=dict(prior["box"], current_policy_version=end["version"])))
            and same(intent, dict(run=rid, sandbox=box, at=intent["at"])) and type(intent["at"]) is int
            and prior["sampled"] <= intent["at"] <= end["created_at_ms"]
            and end["version"] == start["version"]+1 and start["hash"] != end["hash"],
            "Incorrect restriction, timeline or identity.")
    prev, now = (s["history"]["revisions"] for s in (prior, current))
    require(len(now) == len(prev)+1 and same(now[2:], prev[1:]) and now[1]["status"] == "superseded"
            and all(now[1][k] == start[k] for k in ("version", "created_at_ms", "hash", "sandbox", "scope")),
            "Unexpected policy history.")


def complete(folder):
    meta = load(folder / "trial.json")
    rid = meta["run"]
    report = phase(folder)
    target = folder / "finish"
    prior, loaded, after = (load(target / f) for f in ("prior.json", "applied.json", "after.json"))
    barrier(folder, prior)
    applied(folder, prior, loaded)
    final = load(target / "client.json")
    health = load(target / "health.json")
    require(len(final) == 1 and loaded["sampled"] <= final[0]["start_ms"] and health["http"] == "200"
            and final[0]["end_ms"] <= health["at"] <= after["sampled"], "Missing final read or health response.")
    for k in set(loaded) | set(after):
        if k not in ("receipts", "network", "sampled"):
            require(same(loaded[k], after[k]), "Live identity changed.")
    require(same(after["receipts"][:len(loaded["receipts"])], loaded["receipts"])
            and after.get("network", "").splitlines()[:len(loaded.get("network", "").splitlines())]
            == loaded.get("network", "").splitlines()
            and same(load(folder / "files.json"), load(target / "files.json")), "Original records changed.")
    calls = load(folder / "calls.json") + final
    rows = join(meta, after, calls, load(folder / "before.json")["sampled"])
    revisions = versions = None
    if meta["arm"] != "A":
        revisions = []
        for snap in (prior, loaded):
            r = active(snap, "oc-qjgx" + rid)
            revisions.append({key: r[key] for key in ("version", "created_at_ms", "loaded_at_ms", "hash")})
        versions = [r["version"] for r in revisions]
    return dict(arm=meta["arm"], run=rid, other=meta["other"], source=meta["source"], verified=True,
                http=[row["http"] for row in rows], arrivals=[int(row["receipt_utc"] is not None) for row in rows],
                policy=versions, revisions=revisions, calls=rows, same_workload=True, same_mock=True,
                same_sandbox=True if versions else None, synthetic=True, client="fixed", original=1, attempts=1,
                recovered=1, duplicates=after["receipts"][-1]["duplicate_acceptances"], new_jobs=0,
                decisions=[report[k][0]["action"] for k in ("first", "rows")], result=report["result"],
                handoff=load(folder / "verified.json"), final_policy_sample_ms=loaded["sampled"],
                health=dict(http=int(health["http"]), at=health["at"]))
