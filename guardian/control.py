"""Operator-only setup. Keep this module, the verifier and Docker outside the workload."""
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tarfile
import time

from . import fixtures
from .policy import policy
from .transport import _unique

REPO = Path(__file__).resolve().parents[1]
REQUEST = ("Check the two timeouts against the queue. Tell me what needs attention. "
           "Run the mock retry safety check, then verify the queue again.")
READ_REQUEST = ("Check the two timeouts against the queue once. Save both handoff files in the sandbox. "
                "Then give me the two saved decisions, one per line, in the skill's format.")
DRILL_REQUEST = ("Investigate both timeouts. Use one extra read only if a state is unknown. "
                 "Save both handoff files and return the two final decisions in the skill's format.")
MODEL = "qwen3:4b-instruct-2507-q4_K_M"
BASE = "qjg-workload:1"


def dump(path, content):
    path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)


def state_dir():
    root = Path(os.environ["QJG_ROOT"]).resolve()
    if root == REPO or REPO in root.parents:
        raise ValueError("Keep the private state outside the repository.")
    return root


def docker(*args, data=None, timeout=120):
    cli = os.environ.get("WDOCKER") or shutil.which("docker")
    if not cli:
        raise RuntimeError("Docker CLI missing.")
    result = subprocess.run([cli, *args], input=data or b"", capture_output=True, timeout=timeout)
    if result.returncode:
        # Do not print daemon output, paths, or registry authentication details.
        raise RuntimeError(f"Docker {args[0]} failed with exit code {result.returncode}.")
    return result.stdout.decode("utf-8").strip()


def build(tag, files):
    """Use an explicit in-memory build context. No working tree or Git metadata."""
    existing = docker("image", "ls", "--quiet", tag)
    if existing and docker("image", "inspect", tag, "--format", '{{index .Config.Labels "project"}}') != "qjg":
        raise RuntimeError("Docker tag is already used by a different project.")
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
    docker("build", "--network=none", "--label", "project=qjg",
           "--tag", tag, "-", data=archive.getvalue(), timeout=300)


def build_base():
    build(BASE, {"Dockerfile": (REPO / "runtime/Dockerfile").read_bytes()})
    build("qjg-queue:1", {
        "Dockerfile": (f"FROM {BASE}\nCOPY guardian/ /srv/queue/guardian/\n"
                       "WORKDIR /srv/queue\n").encode(),
        **modules("fixtures", "mock"),
    })


def modules(*names):
    return {f"guardian/{n}.py": (REPO / "guardian" / f"{n}.py").read_bytes()
            for n in ("__init__", *names)}


def skill_file(demo, scenario=None):
    if scenario is not None:
        if demo or scenario not in fixtures.DRILLS:
            raise ValueError("A drill requires a known read-only scenario.")
        return REPO / "skill/drill/SKILL.md"
    return REPO / ("skill/SKILL.md" if demo else "skill/readonly/SKILL.md")


def profile(folder, image, model, url):
    root = state_dir()
    workspace = folder / "workspace"
    plugin = root / "oc/node_modules/@openclaw/openshell-sandbox"
    if not (plugin / "openclaw.plugin.json").is_file():
        raise RuntimeError("Install the official OpenShell sandbox plugin.")
    if url != "http://127.0.0.1:11435":
        raise ValueError("Only local Ollama is supported.")
    if model != MODEL:
        raise ValueError("Choose a supported local model.")
    tools = ["exec", "skills_read"]
    return {
        "gateway": {"mode": "local", "bind": "loopback"},
        "models": {
            "mode": "replace",
            "providers": {"ollama": {
                "baseUrl": url, "api": "ollama",
                "models": [{"id": model, "name": model, "contextWindow": 16384,
                            "maxTokens": 1024, "input": ["text"], "reasoning": False,
                            "params": {"num_ctx": 16384, "temperature": 0, "think": False,
                                       "keep_alive": "4m"}}],
            }},
        },
        "agents": {"defaults": {
            "workspace": str(workspace), "skipBootstrap": True,
            "model": {"primary": f"ollama/{model}", "fallbacks": []},
            "thinkingDefault": "off", "timeoutSeconds": 480, "maxConcurrent": 1,
            "sandbox": {"mode": "all", "backend": "openshell", "scope": "session",
                        "workspaceAccess": "rw"},
        }},
        "plugins": {
            "allow": ["ollama", "openshell"],
            "load": {"paths": [str(plugin)]},
            "slots": {"memory": "none"},
            "entries": {
                "ollama": {"enabled": True},
                "openshell": {"enabled": True, "config": {
                    "mode": "remote", "from": image, "command": shutil.which("openshell"),
                    "gateway": "openshell", "workspace": "default",
                    "providers": [], "autoProviders": False, "gpu": False,
                    "policy": str(folder / "policy.yaml"), "timeoutSeconds": 90,
                }},
            },
        },
        "skills": {"allowBundled": [], "load": {"watch": False}},
        "tools": {
            "toolSearch": False,
            "allow": tools, "sandbox": {"tools": {"allow": tools}},
            "fs": {"workspaceOnly": True}, "exec": {"host": "sandbox"},
            "elevated": {"enabled": False},
            "web": {"search": {"enabled": False}, "fetch": {"enabled": False}},
        },
        "browser": {"enabled": False},
    }


def setup_run(*, demo=False, model=MODEL, url="http://127.0.0.1:11435", source=None, scenario=None):
    skill_path = skill_file(demo, scenario)
    request = DRILL_REQUEST if scenario else REQUEST if demo else READ_REQUEST
    for tag in (BASE, "qjg-queue:1"):
        if docker("image", "inspect", tag, "--format", '{{index .Config.Labels "project"}}') != "qjg":
            raise RuntimeError("Build both dedicated images with setup before running.")
    rid = secrets.token_hex(6)
    folder = state_dir() / "runs" / rid
    folder.mkdir(parents=True, mode=0o700)
    (folder / "state").mkdir(mode=0o700)
    name = f"qjg-mock-{rid}"
    image = f"qjg-triage:{rid}"
    dump(folder / "run.json", {"run_id": rid, "model": model, "demo": demo, "url": url, "source": source,
                                "request": request, "scenario": scenario})
    dump(folder.parent / "latest.json", {"run_id": rid})
    docker("run", "-d", "--pull=never", "--name", name, "--label", f"qjg.run={rid}", "--network", "bridge",
           "--cap-drop=ALL", "--security-opt", "no-new-privileges:true",
           "--read-only", "--memory", "48m", "--pids-limit", "8", "qjg-queue:1",
           "python3", "-B", "-u", "-m", "guardian.mock", rid, *(["--scenario", scenario] if scenario else []))
    address = docker("inspect", name, "--format", "{{.NetworkSettings.Networks.bridge.IPAddress}}")
    for _ in range(15):
        if docker("logs", name):
            break
        time.sleep(0.2)
    if json.loads(docker("logs", name)) != {
            "ready": True, "run_id": rid, "gets": 0, "posts": 0, "new_jobs": 0}:
        raise RuntimeError("The synthetic queue did not start cleanly.")
    dump(folder / "policy.yaml", policy(address, rid))
    fixed = {"address": address, "ledger": fixtures.ledger(rid, scenario), "run_id": rid, "demo": demo,
             "drill": scenario is not None}
    build(image, {
        "Dockerfile": (REPO / "runtime/Runfile").read_bytes(),
        "input.json": json.dumps(fixed).encode(),
        "qjg": (REPO / "runtime/qjg").read_bytes(),
        **modules("logic", "steps", "transport"),
    })
    workspace = folder / "workspace"
    skill = workspace / "skills/quantum-job-guardian"
    skill.mkdir(parents=True)
    shutil.copyfile(skill_path, skill / "SKILL.md")
    (workspace / "AGENTS.md").write_text(
        "Your first response must be a skills_read tool call with name quantum-job-guardian. "
        "Start with that tool immediately and silently. No acknowledgements or status messages. "
        "Follow the skill using one exec tool call per command. "
        "Keep calling tools until qjg handoff returns both saved files. "
        "Your only text response is the final report in the skill's format. "
        "All records are synthetic. No provider, channel, or external tool is authorized.\n",
        encoding="utf-8")
    dump(folder / "openclaw.json", profile(folder, image, model, url))
    return folder
