"""WSL2 observer for a fresh demo. Emit only a narrow projection of ongoing events."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from guardian.collect import fingerprint, read_json, registry, run_text
from guardian.control import load
from guardian.evidence import verify
from guardian.operator import latest
from guardian.policy import RULE

COMMANDS = re.compile(
    r"qjg (?:ledger|ids|match|handoff|(?:ids|queue|match|handoff) Q-17 Q-42|retry-check Q-42)"
)


def emit(kind, **fields):
    print(json.dumps(dict(kind=kind, **fields)), flush=True)


def clock(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%H:%M:%S.%f")[:-3]


def commands(folder, node):
    script = REPO / "runtime/transcript.cjs"
    transcript = read_json(run_text(str(node), "--disable-warning=ExperimentalWarning", str(script),
                                    folder=folder, timeout=4))
    result = []
    for msg in transcript:
        if msg["role"] == "assistant" and msg.get("session") == "qjg-" + folder.name:
            if msg.get("tool") == "skills_read" and msg.get("skill") == "quantum-job-guardian":
                title = "skills_read quantum-job-guardian"
            elif msg.get("tool") == "exec" and COMMANDS.fullmatch(msg.get("command", "")):
                title = msg["command"]
            else:
                continue
            result.append(dict(at=clock(msg["at"] / 1000), command=title))
    return result


def decisions(folder, openshell, name):
    raw = run_text(str(openshell), "logs", name, "--source", "sandbox", "-n", "500", timeout=4)
    result = []
    for row in raw.splitlines():
        m = re.fullmatch(r"\[(\d{10}\.\d{3})\] \[sandbox\] \[OCSF \] \[ocsf\] "
                         r"HTTP:(GET|POST) \[(?:INFO|MED)\] (ALLOWED|DENIED) \2 http://[^ /]+"
                         r"(/runs/" + folder.name + r"/jobs(?:/Q-42/retry-check)?) "
                         r"\[policy:[^ ]+ engine:l7\] \[http_event_kind:decision .+\]", row)
        if m:
            result.append(dict(at=clock(float(m[1])), method=m[2], decision=m[3], path=m[4]))
    return result


def run():
    root = Path(os.environ.get("QJG_ROOT", Path.home() / ".local/share/quantum-job-guardian"))
    if not root.is_absolute() or root.resolve() != root or (root / ".qjg-runtime").read_text() != "qjg-v1\n":
        raise ValueError("Use an existing dedicated runtime.")
    os.environ["QJG_ROOT"] = str(root)
    node, openshell = root / "node/bin/node", root / "v12/bin/openshell"
    if not (node.is_file() and openshell.is_file()):
        raise ValueError("Run setup before recording.")
    # Match OpenShell's isolated CLI profile without changing the host's settings.
    os.environ["HOME"] = str(root / "v12/home")
    os.environ["PATH"] = f"{node.parent}:{openshell.parent}:" + os.environ["PATH"]
    os.chdir(REPO)
    emit("start")
    cli = ["bash", "runtime/run.sh"]
    child = subprocess.Popen([*cli, "demo"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, text=True)
    folder = None
    last = None
    try:
        for line in child.stdout:
            m = re.fullmatch(r"Run ([0-9a-f]{12})\. Starting OpenClaw\.", line.strip())
            if m:
                folder = latest(m[1])
                emit("session", run=folder.name)
                break
        if folder is None:
            raise ValueError("No fresh demo.")
        name = None
        policy = False
        calls, events = [], []
        while True:
            ended = child.poll() is not None
            try:
                if not name:
                    reg = registry(folder)
                    if reg:
                        name = reg["container_name"]
                if not policy and (folder / "before.json").is_file():
                    observed = load(folder / "before.json")["policy"]
                    endpoint, = observed["policy"]["network_policies"][RULE]["endpoints"]
                    policy = (observed["status"] == "effective" and endpoint["enforcement"] == "enforce"
                              and endpoint["rules"] == [{"allow": {"method": "GET",
                                          "path": f"/runs/{folder.name}/jobs"}}])
                if (folder / "state/agents/main/agent/openclaw-agent.sqlite").is_file():
                    calls = commands(folder, node)
                if policy and name:
                    events = decisions(folder, openshell, name)
            except (RuntimeError, sqlite3.Error, subprocess.TimeoutExpired, json.JSONDecodeError):
                if ended:
                    raise
            current = {"policy": policy, "calls": calls, "events": events}
            if current != last:
                emit("update", **current)
                last = current
            if ended:
                break
            time.sleep(.42)
        if child.returncode:
            raise ValueError("Operator did not pass.")
        bundle = load(folder / "private-evidence.json")
        proof = verify(bundle, folder.name)
        if (bundle["source"] != fingerprint() or proof != load(folder / "summary.json") or
                not policy or len(calls) != 8 or len(events) != 3 or proof["mode"] != "demo"):
            raise ValueError("Incomplete capture.")
        if [x["decision"] for x in events] != ["ALLOWED", "DENIED", "ALLOWED"]:
            raise ValueError("Unexpected decisions.")
        emit("verified", http=next(e["client_http"] for e in proof["events"] if e["code"] == "deny"),
             gets=proof["mock"]["gets"], posts=proof["mock"]["posts"], jobs=proof["mock"]["new_jobs"],
             rows=[{k: row[k] for k in ("id", "status", "action")} for row in proof["rows"]])
    finally:
        child.wait(timeout=650)
        if folder:
            subprocess.run([*cli, "down", "--run", folder.name], check=True, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        run()
    except Exception:
        emit("fail")
        raise SystemExit(1) from None
