"""WSL operator. All records, credentials and service controls stay on the host."""
import argparse
import http.client
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import secrets
import subprocess
import sys
import time

from .collect import collect, fingerprint, now, observe, read_json, registry, run_text, sandbox_details, workload
from .control import MODEL, build_base, docker, dump, load, setup_run, state_dir
from .evidence import Mismatch, drill_report, require, verify
from .fixtures import DRILLS
from .transport import RUN

URL = "http://127.0.0.1:11435"


def check_context():
    root = state_dir()
    require(sys.platform == "linux" and Path.home().resolve() == root / "v12/home",
            "Launch with bash runtime/run.sh from WSL2.")
    require(Path(shutil.which("openshell") or "").resolve() == root / "v12/bin/openshell"
            and Path(shutil.which("openclaw") or "").resolve().is_relative_to(root / "oc/node_modules"),
            "Use the isolated OpenShell and OpenClaw binaries.")
    return root


def doctor():
    root = check_context()
    for name in ("openclaw", "@openclaw/openshell-sandbox"):
        require(load(root / "oc/node_modules" / name / "package.json")["version"] == "2026.12.18",
                "Wrong OpenClaw release.")
    require(run_text("node", "-v").strip() == "v24.24.0", "Use the tested Node release.")
    require("0.1.12" in run_text("openshell", "--version"), "Use the pinned OpenShell CLI.")
    require(docker("info", "--format", "{{.OSType}}") == "linux", "Linux containers required.")
    require(docker("inspect", "qjg-gateway12", "--format", '{{index .Config.Labels "project"}} {{.State.Running}}')
            == "qjg true", "The dedicated Docker gateway is not running.")
    run_text("openshell", "status")
    print("OpenClaw + plugin 2026.12.18 | Node 24.24.0 | OpenShell 0.1.12 | Docker Linux", flush=True)
    body = {
        "model": MODEL, "stream": False, "think": False, "keep_alive": "4m",
        "messages": [{"role": "user", "content": "Call the queue_status tool for synthetic job Q-17."}],
        "tools": [{"type": "function", "function": {
            "name": "queue_status", "description": "Read a synthetic job status.",
            "parameters": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
        }}],
        "options": {"temperature": 0, "num_ctx": 16384, "num_predict": 100},
    }
    connection = http.client.HTTPConnection("127.0.0.1", 11435, timeout=300)
    try:
        connection.request("POST", "/api/chat", json.dumps(body), {"Content-Type": "application/json"})
        response = connection.getresponse()
        require(response.status == 200, "Cannot reach local Ollama.")
        result = json.loads(response.read(65536))
        (tool,) = result["message"]["tool_calls"]
        require(tool["function"]["name"] == "queue_status" and tool["function"]["arguments"] == {"id": "Q-17"},
                "Local model failed the native tool-call check.")
    finally:
        connection.close()
    print(f"Ollama {MODEL} | native tool selection PASS")


def latest(rid=None):
    directory = state_dir() / "runs"
    rid = rid or load(directory / "latest.json")["run_id"]
    require(RUN.fullmatch(rid), "Use a twelve-digit lowercase hex run ID.")
    folder = directory / rid
    require(folder.resolve() == folder and load(folder / "run.json")["run_id"] == rid, "Run folder mismatch.")
    return folder


def down(folder):
    """Refuse to delete anything that cannot be traced to this run's registry."""
    rid = folder.name
    reg = registry(folder)
    if reg:
        name = reg["container_name"]
        listing = read_json(run_text("openshell", "sandbox", "list", "-o", "json"))
        require(not listing["next_page_token"], "Incomplete sandbox listing.")
        if any(box["name"] == name for box in listing["sandboxes"]):
            box = sandbox_details(name)
            require(box["name"] == name and box["workspace"] == "default", "Sandbox mismatch.")
            workload(box, rid)
            run_text("openshell", "sandbox", "delete", name, timeout=90)
    mock = "qjg-mock-" + rid
    found = docker("ps", "-a", "--filter", "label=qjg.run=" + rid, "--format", "{{.Names}}")
    if mock in found.splitlines():
        require(docker("inspect", mock, "--format", '{{index .Config.Labels "qjg.run"}} {{.Config.Image}}')
                == rid + " qjg-queue:1", "Queue mismatch.")
        docker("stop", "-t", "3", mock)
        docker("rm", mock)
    print(f"Stopped run {rid}. Private records and shared runtime retained.")


def run_agent(folder):
    rid = folder.name
    message = load(folder / "run.json")["request"]
    env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "XDG_RUNTIME_DIR", "WSL_INTEROP") if k in os.environ}
    env.update(OPENCLAW_HOME=str(folder), OPENCLAW_STATE_DIR=str(folder / "state"),
               OPENCLAW_CONFIG_PATH=str(folder / "openclaw.json"), OPENCLAW_NO_RESPAWN="1",
               OPENCLAW_SKIP_CHANNELS="1", NODE_OPTIONS="--max-old-space-size=768 --max-semi-space-size=8")
    config = subprocess.run(["openclaw", "config", "validate"], cwd=folder, env=env, capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=60)
    require(config.returncode == 0, "OpenClaw configuration validation failed.")
    args = ["openclaw", "agent", "--local", "--session-id", "qjg-" + rid, "--json",
            "--thinking", "off", "--timeout", "460", "--message", message]
    start = now()
    deadline = time.monotonic() + 540
    with (folder / "response.json").open("xb") as output, (folder / "response.err").open("xb") as errors:
        p = subprocess.Popen(args, cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=output, stderr=errors,
                             start_new_session=True)
        observed = False
        try:
            while p.poll() is None:
                if time.monotonic() >= deadline:
                    raise Mismatch("OpenClaw did not finish within nine minutes.")
                if not observed:
                    observed = observe(folder)
                    if observed:
                        print("Host captured the effective policy.", flush=True)
                time.sleep(0.35)
        finally:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGTERM)
                try:
                    p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait(timeout=10)
        dump(folder / "interval.json", {"start": start, "end": now(), "exit": p.returncode})
    require(p.returncode == 0 and observed, "Agent failed or no policy snapshot was available.")


def check_briefing(summary):
    """Bind new briefings to the rows, after the full historical verifier.

    In the two-job demo the host has already established the 403 and
    unchanged states. No other line is authorized by the Skill.
    """
    if summary["mode"] == "drill":
        return  # verify already calls drill_report for this mode
    text = summary["report"].strip().splitlines()
    if summary["mode"] == "demo":
        require(len(text) == 3 and text.pop().strip() == "HTTP 403 | States unchanged",
                "Unverified safety-check briefing.")
    require(len(text) == 2, "Unexpected text outside the two decisions.")
    drill_report("\n".join(text), summary["rows"])


def review(folder):
    # Invalidate the derived projection first. A failed recheck must not leave
    # a stale success at the path consumed by reviewers.
    projection = folder / "summary.json"
    if projection.exists() or projection.is_symlink():
        projection.rename(folder / f"previous-{time.time_ns()}.json")
    bundle = load(folder / "private-evidence.json")
    require(bundle["source"] == fingerprint(), "Source changed. Re-run the integration.")
    require(bundle["run"] == load(folder / "run.json"), "Run metadata changed.")
    summary = verify(bundle, folder.name)
    check_briefing(summary)
    staged = folder / f"projection-{time.time_ns()}.tmp"
    with staged.open("x", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
        handle.write("\n")
    staged.replace(projection)
    print(f"OPENSHELL PASS | E2E PASS | {folder.name} | {summary['mode']}")
    print("Queue receipts:", json.dumps(summary["mock"]))
    for event in summary["events"]:
        print(event["at"], event["source"], event["detail"])
    for row in summary["rows"]:
        print(row["id"], row["status"], row["action"], row["reason"])
    print("Verified Markdown + JSON. The host summary is in the private run directory.")


def execute(demo, scenario=None):
    print("Starting a fresh synthetic run. Only demo mode requests the counter test.", flush=True)
    folder = setup_run(demo=demo, url=URL, source=fingerprint(), scenario=scenario)
    print(f"Run {folder.name}. Starting OpenClaw.", flush=True)
    run_agent(folder)
    time.sleep(1)  # Flush the last supervisor events before inspecting the run.
    dump(folder / "private-evidence.json", collect(folder))
    review(folder)


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("doctor", "setup", "demo", "readonly", "drill", "verify", "down"))
    parser.add_argument("--scenario", choices=DRILLS, help="Drill only. Omit for a random incident.")
    parser.add_argument("--run", help="Use with verify or down. Defaults to the latest run.")
    args = parser.parse_args(argv)
    try:
        if args.scenario and args.action != "drill":
            raise Mismatch("Only drill takes a scenario.")
        if args.run and args.action not in {"verify", "down"}:
            raise Mismatch("Only verify and down take a run ID.")
        if args.action == "verify":
            review(latest(args.run))
            return 0
        check_context()
        if args.action == "doctor":
            doctor()
        elif args.action == "setup":
            doctor()
            build_base()
            print("Built the isolated workload and queue images.")
        elif args.action == "down":
            down(latest(args.run))
        elif args.action == "drill":
            execute(False, args.scenario or secrets.choice(DRILLS))
        else:
            execute(args.action == "demo")
        return 0
    except (Mismatch, RuntimeError) as exc:
        print(f"FAIL | {args.action} | {exc}", file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, subprocess.SubprocessError,
            sqlite3.Error, http.client.HTTPException, RecursionError) as exc:
        print(f"FAIL | {args.action} | {type(exc).__name__}. Check prerequisites and private evidence.",
              file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
