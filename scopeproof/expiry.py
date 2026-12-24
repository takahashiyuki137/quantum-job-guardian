"""Optional, host-initiated closure. Never runs in the agent or updates a global policy."""
import argparse
from copy import deepcopy
import hashlib
import os
import sqlite3
import subprocess
import sys
import time

from guardian import collect as host, operator as base
from guardian.control import docker, dump, load
from guardian.evidence import Mismatch, require, same
from guardian.policy import PYTHON, RULE
from . import operator as op

# No URL or HTTP method from a user or the agent. Use the exact workload
# executable, immutable input and transport of the two successful reads.
CLIENT = """import json, sys, time
sys.path.insert(0, '/opt/guardian')
from guardian import steps, transport
cfg = json.loads(steps.INPUT.read_text(), object_pairs_hook=transport._unique)
rid, address = cfg["run_id"], cfg["address"]
_, path = transport.endpoint(address, rid)
start = time.time_ns() // 1000000
try:
    code, _ = transport.request(address, rid)
    failure = None
except steps.NETWORK_ERROR as error:
    code, failure = None, type(error).__name__
print(json.dumps(dict(run_id=rid, method="GET", path=path, http=code, error=failure,
                      start_ms=start, end_ms=time.time_ns() // 1000000)))
"""


def source():
    h = hashlib.sha256(bytes.fromhex(op.fingerprint()))
    for filename in ("expiry.py", "expiry_check.py", "close.sh"):
        h.update(filename.encode() + b"\0" + hashlib.sha256((op.HERE / filename).read_bytes()).digest())
    return h.hexdigest()


def restricted(policy, rid):
    # The sole change masks the exact sole allowed read. The original
    # write prohibition and the rest of the policy stay in place.
    out = deepcopy(policy)
    route = out["network_policies"][RULE]["endpoints"][0]
    allow = dict(method="GET", path=f"/runs/{rid}/jobs")
    require(same(route["rules"], [{"allow": allow}]) and "deny_rules" not in route
            and route["protocol"] == "rest" and route["enforcement"] == "enforce",
            "Unexpected starting endpoint.")
    route["deny_rules"] = [allow]
    return out


def snapshot(folder, prior):
    name = prior["log_sandbox"]
    box = host.sandbox_details(name)
    image, container = host.workload(box, folder.name)
    live = docker("inspect", container["name"], "--format",
                  "{{.Id}} {{.State.StartedAt}} {{.RestartCount}} {{.State.Running}}").split()
    queue = op.queue_status(folder.name)
    records = [host.read_json(row) for row in docker("logs", queue["mock_name"]).splitlines()]
    history = host.read_json(host.run_text("openshell", "policy", "list", name, "-o", "json"))
    logs = host.run_text("openshell", "logs", name, "--source", "sandbox", "-n", "500")
    network = "\n".join(line for line in logs.splitlines()
                        if any(word in line for word in ("NET:OPEN", "HTTP:", "L7_REQUEST")))
    return dict(sandbox=box, live=live, registry=host.registry(folder), image=image, container=container,
                queue=queue, upstream=records, revisions=history, network=network,
                effective=host.effective(name), at=host.now())


def preflight(folder, prior, snap):
    from .expiry_check import same_workload
    require(same(snap["effective"], prior["after"]) and same(snap["sandbox"], prior["sandbox"])
            and snap["live"][2:] == ["0", "true"] and same(snap["registry"], prior["registry"])
            and same_workload(snap["container"], prior["container"]) and same(snap["image"], prior["image"])
            and same(snap["queue"], load(folder / "queue.json"))
            and same(snap["upstream"], prior["upstream"]) and snap["network"] == prior["network"],
            "Sandbox, mock, evidence or current policy changed. Do not continue.")
    active = snap["revisions"]["revisions"][0]
    require(not snap["revisions"]["next_page_token"] and active["status"] == "loaded"
            and active["version"] == prior["after"]["version"] and active["hash"] == prior["after"]["hash"]
            and active["sandbox"] == prior["log_sandbox"] and active["scope"] == "sandbox",
            "Cannot bind the active revision to the completed investigation.")


def close(folder):
    from .expiry_check import loaded_policy
    target = folder / "closure"
    # First reverify *the private evidence*, including both files, not the summary.
    prior, _ = op.verified(folder)
    require(host.run_text("openshell", "--version").strip() == "openshell 0.1.12", "Use the pinned OpenShell version.")
    name = prior["log_sandbox"]
    snap = snapshot(folder, prior)
    preflight(folder, prior, snap)
    change = restricted(prior["requested"], folder.name)
    target.mkdir(mode=0o700)  # exclusive one-shot reservation, even on interruption
    dump(target / "intent.json", dict(run_id=folder.name, capture_source=source(), before=snap))
    dump(target / "closed.yaml", change)
    require(same(load(target / "closed.yaml"), change), "Unexpected policy file.")
    print(f"Verified handoff for {folder.name}. Restricting this sandbox only.", flush=True)
    host.run_text("openshell", "policy", "set", name, "--policy", str(target / "closed.yaml"),
                  "--wait", "--timeout", "60", timeout=85)
    applied = host.effective(name)
    dump(target / "applied.json", dict(policy=applied, at=host.now()))
    require(applied["sandbox"] == name and applied["scope"] == applied["policy_source"] == "sandbox"
            and applied["status"] == "effective" and applied["version"] == applied["active_version"]
            == prior["after"]["version"] + 1 and applied["hash"] != prior["after"]["hash"]
            and same(applied["policy"], loaded_policy(prior["requested"], folder.name)),
            "Stop. No matching effective restriction.")
    client = host.read_json(host.run_text("openshell", "sandbox", "exec", "--no-login-shell", "--no-tty",
                                          name, "--", PYTHON, "-IB", "-c", CLIENT))
    dump(target / "client.json", client)
    time.sleep(1)
    dump(target / "after.json", snapshot(folder, prior))


def review(folder):
    from .expiry_check import verify
    target = folder / "closure"
    prior, _ = op.verified(folder)
    evidence = [load(target / f) for f in ("intent.json", "closed.yaml", "applied.json", "client.json", "after.json")]
    summary = verify(prior, folder.name, source(), *evidence)
    report = target / "summary.json"
    if report.exists() or report.is_symlink():
        require(same(load(report), summary), "Saved projection differs. Keep both records private.")
    else:
        staged = target / f"summary-{time.time_ns()}.tmp"
        dump(staged, summary)
        staged.replace(report)
    print(f"OPENSHELL PASS | READ CLOSED | {folder.name} | same GET denied | receipts unchanged")


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("close", "verify"))
    parser.add_argument("--run", required=True)
    args = parser.parse_args(argv)
    try:
        folder = op.existing(args.run)
        if args.action == "close":
            base.check_context()
            close(folder)
        review(folder)
        return 0
    except (Mismatch, RuntimeError) as exc:
        print(f"FAIL | {args.action} | {exc}", file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, subprocess.SubprocessError,
            sqlite3.Error, RecursionError) as exc:
        print(f"FAIL | {args.action} | {type(exc).__name__}. Inspect private records.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
