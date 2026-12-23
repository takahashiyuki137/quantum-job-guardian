"""Collect independent host observations. This module never enters the sandbox image."""
from datetime import datetime, timezone
import hashlib
import json
import re
import sqlite3
import subprocess

from .control import REPO, docker, dump, load, profile, skill_file
from .evidence import SANDBOX, require
from .transport import RUN, _unique

SHIPPED = (
    "runtime/Dockerfile", "runtime/Runfile", "runtime/qjg", "runtime/gateway.toml",
    "runtime/loopback.py", "runtime/transcript.cjs", "skill/SKILL.md", "skill/readonly/SKILL.md",
    "skill/drill/SKILL.md",
    "runtime/host.sh", "runtime/run.sh", "runtime/ollama_local.py",
    "runtime/deps/package.json", "runtime/deps/package-lock.json",
)


def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def fingerprint():
    """Use only the operational sources. Docs and video can be added later."""
    paths = list((REPO / "guardian").glob("*.py")) + [REPO / name for name in SHIPPED]
    h = hashlib.sha256()
    # Windows sorts Path objects case-insensitively. Use one byte order everywhere.
    for path in sorted(paths, key=lambda p: p.relative_to(REPO).as_posix()):
        h.update(path.relative_to(REPO).as_posix().encode() + b"\0")
        h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def run_text(*args, folder=None, timeout=25):
    result = subprocess.run(args, cwd=folder, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed with exit code {result.returncode}.")
    return result.stdout.decode("utf-8")


def read_json(data):
    return json.loads(data, object_pairs_hook=_unique)


def registry(folder):
    database = folder / "state/state/openclaw.sqlite"
    if not database.is_file():
        return None
    db = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=1)
    db.row_factory = sqlite3.Row
    try:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='sandbox_registry_entries'").fetchone():
            return None
        rows = db.execute("SELECT registry_kind, container_name, session_key, backend_id, runtime_label, "
                          "image, created_at_ms FROM sandbox_registry_entries").fetchall()
    finally:
        db.close()
    if not rows:
        return None
    require(len(rows) == 1 and SANDBOX.fullmatch(rows[0]["container_name"])
            and rows[0]["image"] == f"qjg-triage:{folder.name}"
            and rows[0]["backend_id"] == "openshell"
            and rows[0]["session_key"].startswith(f"agent:main:explicit:qjg-{folder.name}:workspace:"),
            "Could not bind the sandbox registry to this run.")
    return dict(rows[0])


def effective(name):
    return read_json(run_text("openshell", "policy", "get", name, "--full", "-o", "json"))


def observe(folder):
    """Poll only this newly created session until the policy becomes effective."""
    reg = registry(folder)
    if not reg:
        return False
    try:
        snapshot = effective(reg["container_name"])
    except RuntimeError:  # An agent can register the image before sandbox creation.
        return False
    # The pinned supervisor materializes its device and proc allowances during
    # startup. Never freeze an intermediate gateway snapshot as the baseline.
    if (snapshot.get("status") != "effective" or
            "/dev/null" not in snapshot["policy"]["filesystem_policy"]["read_write"]):
        return False
    dump(folder / "before.json", {"policy": snapshot, "sampled": now()})
    return True


def sandbox_details(name):
    raw = read_json(run_text("openshell", "sandbox", "get", name, "-o", "json"))
    return {key: raw[key] for key in ("name", "id", "created_at", "phase", "workspace", "policy_source",
                                     "current_policy_version", "restart_count")}


def workload(box, rid):
    require(SANDBOX.fullmatch(box["name"]) and re.fullmatch(r"[0-9a-f-]{36}", box["id"])
            and RUN.fullmatch(rid), "Unexpected workload ID.")
    name = "openshell-default--" + box["name"] + "-" + box["id"]
    info = docker("inspect", name, "--format",
                  "{{.Image}} {{.State.Running}} {{.HostConfig.NetworkMode}} "
                  "{{.HostConfig.Privileged}} {{range .Mounts}}{{.Destination}} {{end}}")
    image, running, network, privileged, *mounts = info.split()
    expected = docker("image", "inspect", "qjg-triage:" + rid, "--format", "{{.Id}}")
    require(image == expected, "Workload is not using this run's image.")
    return expected, {"name": name, "image": image, "running": running == "true", "network": network,
                      "privileged": privileged != "false", "mounts": mounts}


def mock_info(rid):
    require(RUN.fullmatch(rid), "Invalid run ID.")
    mock = "qjg-mock-" + rid
    status = docker("inspect", mock, "--format",
                    '{{index .Config.Labels "qjg.run"}} {{.State.Running}} {{.HostConfig.ReadonlyRootfs}} '
                    '{{len .HostConfig.PortBindings}} {{.NetworkSettings.Networks.bridge.IPAddress}} '
                    '{{.RestartCount}} {{.Config.Image}}')
    tag, alive, readonly, bindings, address, restarts, image = status.split()
    require(tag == rid and image == "qjg-queue:1", "Queue identity failed.")
    return {"mock_label": tag, "mock_name": mock, "mock_address": address,
            "mock_private": [alive, readonly, bindings, restarts] == ["true", "true", "0", "0"]}


def final_result(response):
    meta = response["meta"]

    def fields(key, names):
        return {k: meta[key][k] for k in names.split()}

    require(len(response["payloads"]) == 1 and not meta.get("error"), "Incomplete final reply.")
    return {
        "answer": response["payloads"][0]["text"], "aborted": meta["aborted"], "stop": meta["stopReason"],
        "finish": meta["completion"]["finishReason"],
        "prompt": fields("systemPromptReport", "sessionId sessionKey sandbox"),
        "agent": fields("agentMeta", "agentHarnessId provider model sessionId"),
        "trace": fields("executionTrace", "winnerProvider winnerModel fallbackUsed"),
        "summary": fields("toolSummary", "calls failures tools"),
    }


def collect(folder):
    run = load(folder / "run.json")
    rid = folder.name
    require(run["run_id"] == rid and RUN.fullmatch(rid), "Wrong run folder.")
    reg = registry(folder)
    require(reg is not None, "No OpenShell session in OpenClaw's registry.")
    name = reg["container_name"]
    start = load(folder / "before.json")
    box = sandbox_details(name)
    image, container = workload(box, rid)
    info = mock_info(rid)
    cfg = profile(folder, f"qjg-triage:{rid}", run["model"], run["url"])
    same = (cfg == load(folder / "openclaw.json") and
            (folder / "workspace/skills/quantum-job-guardian/SKILL.md").read_bytes()
            == skill_file(run["demo"], run.get("scenario")).read_bytes())
    messages = read_json(run_text("node", "--disable-warning=ExperimentalWarning",
                                  str(REPO / "runtime/transcript.cjs"), folder=folder))
    log = run_text("openshell", "logs", name, "--source", "sandbox", "-n", "500")
    events = "\n".join(line for line in log.splitlines()
                       if any(word in line for word in ("NET:OPEN", "HTTP:", "L7_REQUEST")))
    receipts = [read_json(line) for line in docker("logs", info["mock_name"]).splitlines()]
    dump(folder / "audit.json", {"log_sandbox": name, "network": events, "upstream": receipts})
    cat = ("openshell", "sandbox", "exec", "--no-login-shell", "--no-tty", name, "--", "cat")
    try:
        data = read_json(run_text(*cat, "/sandbox/handoff.json"))
        md = run_text(*cat, "/sandbox/handoff.md")
    except RuntimeError as exc:
        raise RuntimeError("Cannot retrieve both handoff files from OpenShell. Check the last tool result.") from exc
    after = effective(name)
    return {
        **load(folder / "interval.json"), **info,
        "source": run["source"], "run": run, "registry": reg, "sandbox": box,
        "container": container, "image": image, "requested": load(folder / "policy.yaml"),
        "before": start["policy"], "sampled": start["sampled"], "after": after,
        "profile_matches": same, "result": final_result(load(folder / "response.json")),
        "messages": messages, "log_sandbox": name, "network": events, "upstream": receipts,
        "handoff": data, "markdown": md,
    }
