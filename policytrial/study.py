"""Recompute the public table and both file digests without a network or a model."""
import json
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from guardian import logic
from guardian.control import load
from guardian.evidence import require, same, stamp
from guardian.transport import RUN
from . import verify

HERE = Path(__file__).resolve().parent
PILOT = "81927072a2973245167fba559d19debf561e1bd5265591d91e20e9e4fe7d814b"
TOKEN = '<script type="application/json" id="observations">'


def positive(n):
    return type(n) is int and n > 0


def verify_files(entry):
    rid = entry["run"]
    original = dict(id="Q-17", request_key=rid+"-Q-17", shots=16, counts={"0": 8, "1": 8})
    # The exported field names a synthetic ticket, not a credential.
    public_result = dict(original)
    public_result["synthetic_request"] = public_result.pop("request_key")
    require(same(entry["result"], public_result) and same(entry["decisions"], ["WAIT", "CHECK_RESULT"]),
            "Missing original or incorrect action.")
    def replay(i, status, last=None):
        event = entry["calls"][i]
        point = datetime.fromtimestamp((event["client_ms"][1]+1)/1000, timezone.utc)
        return logic.reconcile([{"id": "Q-17", "event": "TIMEOUT"}],
                               [{"id": "Q-17", "status": status, "observed_at": event["receipt_utc"]}],
                               now=point, previous=last)
    first = replay(0, "RUNNING")
    rows = replay(3, "COMPLETED", first)
    report = dict(run_id=rid, synthetic=True, first=first, rows=rows, result=original)
    attested = entry["handoff"]
    files = {"handoff.json": json.dumps(report, indent=2)+"\n", "handoff.md": logic.handoff(rows, rid)}
    require(attested["run"] == rid and same(verify.digests(files), attested["files"]),
            "File digests do not match the two synthetic observations.")


def validate(row):
    rid, other, arm = row["run"], row["other"], row["arm"]
    require(RUN.fullmatch(rid) and RUN.fullmatch(other) and rid != other and row["verified"] is True
            and row["same_workload"] is row["same_mock"] is row["synthetic"] is True
            and row["client"] == "fixed" and row["same_sandbox"] is (None if arm == "A" else True),
            "Mismatched experiment.")
    statuses = verify.PLAN["expected"][arm]
    require(same(row["http"], statuses) and len(row["calls"]) == 5
            and same(row["arrivals"], [int(c == 200) for c in statuses])
            and same([row[x] for x in ("original", "attempts", "duplicates", "recovered", "new_jobs")],
                     [1, 1, int(arm == "A"), 1, 0]), "Unexplained totals.")
    hand, sample = row["handoff"]["at"], row["final_policy_sample_ms"]
    opened, start, intent = row["created_ms"], row["first_policy_sample_ms"], row["change_requested_ms"]
    require(all(positive(t) for t in (opened, hand, sample)) and opened < hand <= sample,
            "Invalid experiment times.")
    versions, history = row["policy"], row["revisions"]
    if arm == "A":
        require(versions is history is start is intent is None, "Direct control used a sandbox claim.")
        start = opened
    else:
        require(positive(start) and len(history) == 2 and same([x["version"] for x in history], versions),
                "Missing policy identity.")
        for rev in history:
            size = (rev["version"], rev["created_at_ms"], rev["loaded_at_ms"])
            require(all(positive(v) for v in size) and opened <= size[1] <= size[2] <= sample,
                    "Revision missing or out of order.")
        require(history[0]["loaded_at_ms"] <= start, "Unconfirmed initial rule.")
        if arm == "B":
            require(same(history[0], history[1]) and intent is None, "Static rule changed.")
        else:
            require(versions[1] == versions[0]+1 and positive(intent)
                    and hand <= intent <= history[1]["created_at_ms"], "Unverified or premature change.")
    last = start
    for i, ((method, path), event) in enumerate(zip(verify.ordered(rid, other), row["calls"])):
        code = statuses[i]
        lo, hi = event["client_ms"]
        at = event["decision_ms"]
        require(positive(lo) and positive(hi) and last <= lo <= hi
                and same([event["method"], event["path"], event["http"]], [method, path, code]),
                "Wrong time, operation or run.")
        if arm == "A":
            require(at is event["l7"] is None, "Invented policy event.")
        else:
            verdict = "ALLOWED" if code == 200 else "L7_REQUEST deny "+method
            require(positive(at) and lo <= at <= hi and event["l7"] == verdict, "Missing L7 evidence.")
        receipt = event["receipt_utc"]
        if code == 200:
            require((at or lo) <= stamp(receipt)*1000 < hi+1, "Receipt outside the request.")
        else:
            require(receipt is None, "Denied request reached the mock.")
        if i == 3:
            require(hi <= hand, "Handoff preceded the recovery.")
        if i == 4:
            require(sample <= lo, "Final GET preceded the effective-policy check.")
        last = hi
    check = row["health"]
    require(positive(check["at"]) and check["at"] >= last and same(check["http"], 200),
            "No post-read mock health signal.")
    verify_files(row)
    return check["at"]


def check(data):
    for src, key in (("client.py", "client"), ("mock.py", "mock"), ("plan.json", "design")):
        require(data[key+"_sha256"] == sha256((HERE/src).read_bytes()).hexdigest(), "Study source changed.")
    order = "".join(verify.PLAN["orders"])
    all_rows = sorted(data["trials"]+data["failures"], key=lambda r: r["slot"])
    require(same([r["slot"] for r in all_rows], list(range(1, len(order)+1)))
            and "".join(r["arm"] for r in all_rows) == order
            and len({r["run"] for r in all_rows}) == len(order)
            and same([f["slot"] for f in data["failures"]], [2]), "Missing, repeated or replaced trial.")
    last = 0
    current = verify.fingerprint()
    for r in all_rows:
        require(positive(r["created_ms"]) and r["created_ms"] >= last
                and r["source"] == (PILOT if r["slot"] < 3 else current), "Build or chronology changed.")
        if r["slot"] == 2:
            require(r in data["failures"] and RUN.fullmatch(r["run"])
                    and r["stage"] == "Startup check stopped before the first request"
                    and same(r["normal_requests"], 0) and "http" not in r, "Unexplained startup failure.")
            last = r["created_ms"]
        else:
            last = validate(r)
    totals = {}
    for arm in "ABC":
        items = [r for r in data["trials"] if r["arm"] == arm]
        totals[arm] = dict(started=order.count(arm), completed=len(items),
                           stopped=order.count(arm)-len(items),
                           arrivals=[sum(t["arrivals"][i] for t in items) for i in range(5)],
                           duplicates=sum(t["duplicates"] for t in items),
                           recovered=sum(t["recovered"] for t in items), new_jobs=sum(t["new_jobs"] for t in items))
    require(same(totals, data["totals"]), "Published totals differ.")
    return totals


def table(totals):
    lines = ["| Policy | Completed / started | Other read | Duplicate POST | Original recovered | Read after handoff |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for a, name in zip("ABC", ("No OpenShell", "Fixed GET", "Revoke after verification")):
        t = totals[a]
        n = t["completed"]
        hits = t["arrivals"]
        lines.append(f"| {name} | {n}/{t['started']} | {hits[1]}/{n} | {hits[2]}/{n} | {t['recovered']}/{n} | {hits[4]}/{n} |")
    return "\n".join(lines)


def main():
    data = load(HERE/"results.json")
    summary = table(check(data))
    html = (HERE.parent/"docs/policies.html").read_text(encoding="utf8")
    require(html.count(TOKEN) == 1 and same(json.loads(html.split(TOKEN)[1].split("</script>")[0]), data),
            "The browser is presenting different data.")
    for path in (HERE, HERE.parent):
        require(summary in (path/"README.md").read_text(encoding="utf8"), "README table differs.")
    print(summary)
    print("Public consistency only. Eight complete records, one startup failure. No live service contacted.")


if __name__ == "__main__":
    main()
