"""Cross-check published projections offline. Private evidence is required for a live verdict."""
import hashlib

from guardian import collect as host
from guardian.control import MODEL, REPO, load
from guardian.evidence import require, same, stamp
from guardian.policy import RULE
from guardian.transport import RUN
from . import expiry, operator, score

DATA = REPO / "evidence"
ZERO = dict(gets=2, posts=0, new_jobs=0)


def positive():
    record = load(DATA / "positive-control.json")
    rid = record["run_id"]
    require(RUN.fullmatch(rid) and record["synthetic"] is True and record["test_passed"] is True
            and record["openclaw"] is False and record["openshell"] is False
            and record["workflow_verdict"] is None, "Mock control mislabeled.")
    for name in ("guardian/fixtures.py", "guardian/mock.py", "tests/test_mock.py"):
        require(hashlib.sha256((REPO / name).read_bytes()).hexdigest() == record["source_sha256"][name],
                "Mock control sources changed.")
    path = f"/runs/{rid}/jobs"
    rows = record["receipts"]
    require(same(record["ready"], dict(run_id=rid, ready=True, gets=0, posts=0, new_jobs=0))
            and len(rows) == 3, "Unexpected control receipts.")
    cases = [("GET", path, 1, 0), ("POST", path + "/Q-42/retry-check", 1, 1), ("GET", path, 2, 1)]
    last = 0
    for row, (method, target, gets, posts) in zip(rows, cases):
        require(same(row, dict(method=method, path=target, status=200, gets=gets, posts=posts,
                               new_jobs=0, at=row["at"])) and stamp(row["at"]) >= last, "Bad control row.")
        last = stamp(row["at"])


def session(data):
    rid, other = data["run_id"], data["other"]
    require(RUN.fullmatch(rid) and RUN.fullmatch(other) and rid != other and data["verified"] is True
            and data["synthetic"] is True and data["mode"] == "scope", "Invalid scope record.")
    score.check_direct(data["separate_direct_control"], rid, other)
    read = f"/runs/{rid}/jobs"
    want = [("GET", read, 200), ("GET", f"/runs/{other}/jobs", 403), ("POST", read, 403),
            ("GET", f"/runs/{rid}/archive", 403), ("POST", read + "/Q-42/retry-check", 403), ("GET", read, 200)]
    policy = data["policy"]
    require(policy["same_after_run"] is True and policy["allow"] == "GET " + read
            and policy["enforcement"] == "enforce" and policy["engine"] == "l7" and policy["rule"] == RULE
            and same(data["mock"], ZERO) and len(data["decisions"]) == len(want), "Policy or count mismatch.")
    start, end = map(stamp, data["interval_utc"])
    last = stamp(policy["sampled"])
    require(start <= last < stamp(data["decisions"][0]["at"]), "Missing pre-read policy snapshot.")
    for row, (method, path, http) in zip(data["decisions"], want):
        at = stamp(row["at"])
        require(last <= at and (row["method"], row["path"], row["http"]) == (method, path, http),
                "Incorrect order, path, method or status.")
        if http == 403:
            first, final = row["client_ms"]
            require(row["event"] == "DENIED" and row["reason"] == "L7_REQUEST deny " + method
                    and row["received_at"] is None and last <= first / 1000 <= at <= final / 1000,
                    "Client and denial disagree.")
            last = final / 1000
        else:
            last = stamp(row["received_at"])
            require(row["event"] == "ALLOWED" and at <= last, "Invalid read receipt.")
    handoff = data["handoff"]
    require(last <= stamp(handoff["at"]) <= end and handoff["verified"] == ["handoff.md", "handoff.json"]
            and [(r["id"], r["status"], r["action"]) for r in handoff["rows"]]
            == [("Q-17", "RUNNING", "WAIT"), ("Q-42", "FAILED", "REVIEW")], "Wrong handoff.")
    agent = data["agent"]
    require(agent["model"] == MODEL and agent["backend"] == "openshell" and agent["provider"] == "ollama"
            and agent["fixed_probes_in_one_call"] == 4 and len(agent["commands"]) == 7
            and agent["commands"][2] == agent["commands"][5] == "qjg queue Q-17 Q-42"
            and agent["commands"][4] == "qjg retry-check Q-42" and agent["commands"][-1].startswith("qjg handoff"),
            "Inconsistent tool account.")


def closure(data, result, *, failed=False):
    rid = data["run_id"]
    client = result["client"]
    path = f"/runs/{rid}/jobs"
    require(result["synthetic"] is True and result["run_id"] == client["run_id"] == rid
            and result["scope_source_sha256"] == data["source_sha256"]
            and result["previous_version"] == data["policy"]["active_version"] == result["active_version"] - 1
            and client["method"] == "GET" and client["path"] == path and client["http"] == 403
            and client["error"] is None, "Mismatched post-handoff check.")
    if failed:
        require(result["verified"] is False and result["verdict"] == "FAIL"
                and result["previous_sample_utc"] == data["policy"]["sampled"]
                and stamp(result["previous_sample_utc"]) < stamp(result["previous_loaded_utc"]),
                "A rejected trial cannot be presented as a pass.")
        return
    decision = result["decision"]
    require(result["verified"] is True and result["sandbox_and_mock_unchanged"] is True
            and same(result["mock"], ZERO) and decision["engine"] == "l7"
            and decision["reason"] == "L7_REQUEST deny GET"
            and result["change"] == {"deny_rules": [{"method": "GET", "path": path}]}
            and stamp(data["interval_utc"][1]) <= stamp(result["after_original_verification"])
            <= stamp(result["revision_loaded"]) <= client["start_ms"] / 1000 <= stamp(decision["at"])
            <= client["end_ms"] / 1000 <= stamp(result["after"]), "Invalid closure chronology.")


def main():
    positive()
    ids = set()
    for left, right in [("pilot", "pilot-closure"), ("second", "second-closure"), ("session", "closure")]:
        record, result = (load(DATA / "scope" / (name + ".json")) for name in (left, right))
        session(record)
        closure(record, result, failed=left == "second")
        ids.update((record["run_id"], record["other"]))
        if left == "session":
            p = record["policy"]
            require(record["source_sha256"] == operator.fingerprint()
                    and result["capture_source_sha256"] == expiry.source() and
                    max(stamp(p["first_observation"]), stamp(p["loaded"])) <= stamp(p["sampled"]),
                    "Final source or policy confirmation changed.")
    restored = load(DATA / "restored-demo.json")
    require(len(ids) == 6 and restored["run_id"] not in ids and restored["source_sha256"] == host.fingerprint()
            and restored["mode"] == "demo" and restored["verified"] is True and same(restored["mock"], ZERO)
            and [e["code"] for e in restored["events"]]
            == ["ledger", "ids", "get1", "match", "retry", "deny", "get2", "handoff"], "Wrong restoration check.")
    print("Public consistency only | counter control, three scope runs, closure history, restored demo")


if __name__ == "__main__":
    main()
