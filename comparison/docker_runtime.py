"""Operator-only Docker lifecycle for comparator C. No OpenShell commands."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time

from guardian import fixtures
from guardian.collect import now, read_json
from guardian.control import BASE, DRILL_REQUEST, MODEL, REPO, build, docker, dump, load, modules, state_dir
from guardian.evidence import HEX, require, same
from guardian.transport import RUN, endpoint

QUEUE = "qjg-queue:1"
VERSION = "2026.12.18"
GATEWAY_MODE = "com.docker.network.bridge.gateway_mode_ipv4"
LABEL = "qjg.comparison.owner"
SKILL = Path("skills/quantum-job-guardian/SKILL.md")
INSTRUCTIONS = (
    "Your first response must be a skills_read tool call with name quantum-job-guardian. "
    "Start with that tool immediately and silently. No acknowledgements or status messages. "
    "Follow the skill using one exec tool call per command. "
    "Keep calling tools until qjg handoff returns both saved files. "
    "Your only text response is the final report in the skill's format. "
    "All records are synthetic. No provider, channel, or external tool is authorized.\n"
)
TMPFS = [f"{p}:noexec,nosuid,nodev,size=16m" for p in ("/tmp", "/var/tmp", "/run")]


def check_root():
    root = state_dir()
    require(sys.platform == "linux" and os.getuid() == os.getgid() == 1000
            and root != Path("/") and not root.is_relative_to("/mnt")
            and root == Path(os.environ["QJG_ROOT"]) and Path.home() == root / "v12/home"
            and root.stat().st_uid == os.getuid() and (root.stat().st_mode & 0o077) == 0
            and (root / ".qjg-runtime").read_text().strip() == "qjg-v1", "Invalid private runtime.")
    require(os.environ.get("WDOCKER", "/usr/bin/docker") == "/usr/bin/docker"
            and shutil.which("docker") == "/usr/bin/docker"
            and not any(k.startswith("DOCKER_") for k in os.environ), "Use the isolated Docker CLI.")
    return root


def batch_folder(batch, *, create=False):
    require(re.fullmatch("[a-z0-9][a-z0-9_-]{0,39}", batch), "Invalid batch name.")
    base = check_root() / "comparison-c"
    if create:
        base.mkdir(mode=0o700, exist_ok=True)
    check_private(base)
    folder = base / batch
    if create:
        folder.mkdir(mode=0o700)
    check_private(folder)
    return folder


def check_private(folder):
    require(folder.resolve(strict=True) == folder and folder.is_dir()
            and folder.stat().st_uid == os.getuid() and (folder.stat().st_mode & 0o777) == 0o700,
            "Expected an owned private folder.")


def _short_hash(text):
    return hashlib.sha256(text.encode()).hexdigest()[:32]


@dataclass(frozen=True)
class Session:
    folder: Path
    scenario: str
    owner: str

    def __post_init__(self):
        require(RUN.fullmatch(self.folder.name) and self.scenario in fixtures.DRILLS
                and re.fullmatch("[0-9a-f]{24}", self.owner), "Invalid session.")

    @property
    def rid(self):
        return self.folder.name

    @property
    def workspace(self):
        return self.folder / "workspace"

    @property
    def key(self):
        return "agent:main:explicit:qjg-" + self.rid

    @property
    def scope(self):
        return self.key + ":workspace:" + _short_hash(str(self.workspace))

    @property
    def prefix(self):
        return "qjgc-" + self.owner[:12] + "-"

    @property
    def sandbox(self):
        return self.prefix + "workspace-" + _short_hash(self.scope)

    @property
    def network(self):
        return "qjg-c-net-" + self.rid + "-" + self.owner

    @property
    def mock(self):
        return "qjg-c-mock-" + self.rid + "-" + self.owner

    @property
    def image(self):
        return "qjg-c:" + self.rid + "-" + self.owner

    @property
    def run(self):
        return dict(scenario=self.scenario, run_id=self.rid, owner=self.owner, request=DRILL_REQUEST,
                    demo=False, model=MODEL, backend="docker")

    @classmethod
    def start(cls, folder, scenario):
        session = cls(folder, scenario, secrets.token_hex(12))
        folder.mkdir(mode=0o700)
        check_private(folder)
        dump(folder / "run.json", session.run)
        return session

    @classmethod
    def saved(cls, folder):
        check_private(folder)
        data = load(folder / "run.json")
        session = cls(folder, data["scenario"], data["owner"])
        require(same(session.run, data), "Unexpected run metadata.")
        return session


def profile(s):
    """Match the drill's inference and tool settings without loading any OpenShell plugin."""
    tools = ["exec", "skills_read"]
    return {
        "gateway": {"mode": "local", "bind": "loopback"},
        "models": {"mode": "replace", "providers": {"ollama": {
            "baseUrl": "http://127.0.0.1:11435", "api": "ollama",
            "models": [{"id": MODEL, "name": MODEL, "contextWindow": 16384, "maxTokens": 1024,
                        "input": ["text"], "reasoning": False,
                        "params": {"num_ctx": 16384, "temperature": 0, "think": False, "keep_alive": "4m"}}],
        }}},
        "agents": {"defaults": {
            "workspace": str(s.workspace), "skipBootstrap": True,
            "model": {"primary": f"ollama/{MODEL}", "fallbacks": []},
            "thinkingDefault": "off", "timeoutSeconds": 480, "maxConcurrent": 1,
            "sandbox": {"mode": "all", "backend": "docker", "scope": "session", "workspaceAccess": "rw",
                        "docker": {"image": s.image, "containerPrefix": s.prefix, "workdir": "/sandbox",
                                   "network": s.network, "user": "1000:1000", "readOnlyRoot": True,
                                   "capDrop": ["ALL"], "tmpfs": TMPFS, "pidsLimit": 32,
                                   "memory": "96m", "memorySwap": "96m", "cpus": 1}},
        }},
        "plugins": {"allow": ["ollama"], "slots": {"memory": "none"},
                    "entries": {"ollama": {"enabled": True}}},
        "skills": {"allowBundled": [], "load": {"watch": False}},
        "tools": {"toolSearch": False, "allow": tools, "sandbox": {"tools": {"allow": tools}},
                  "fs": {"workspaceOnly": True}, "exec": {"host": "sandbox"},
                  "elevated": {"enabled": False},
                  "web": {"search": {"enabled": False}, "fetch": {"enabled": False}}},
        "browser": {"enabled": False},
    }


def environment(s):
    root = state_dir()
    return dict(HOME=str(root / "v12/home"), OPENCLAW_HOME=str(s.folder),
                OPENCLAW_STATE_DIR=str(s.folder / "state"), OPENCLAW_CONFIG_PATH=str(s.folder / "openclaw.json"),
                OPENCLAW_NO_RESPAWN="1", OPENCLAW_SKIP_CHANNELS="1", LANG="C.UTF-8",
                PATH=f"{root}/node/bin:{root}/oc/node_modules/.bin:/usr/bin:/bin",
                NODE_OPTIONS="--max-old-space-size=768 --max-semi-space-size=8")


def cli(s, name, *args):
    with (s.folder / name).open("xb") as out, (s.folder / (name + ".err")).open("xb") as err:
        result = subprocess.run(["openclaw", *args], cwd=s.folder, env=environment(s), timeout=60,
                                stdin=subprocess.DEVNULL, stdout=out, stderr=err)
    require(result.returncode == 0, "OpenClaw preflight failed.")


def validate_profile(s):
    cfg = load(s.folder / "openclaw.json")
    require(same(cfg, profile(s)), "Unexpected Docker profile.")
    explanation = load(s.folder / "explain.json")
    box = explanation["sandbox"]
    require(explanation["sessionKey"] == s.key and box["backend"] == "docker"
            and box["mode"] == "all" and box["scope"] == "session" and box["sessionIsSandboxed"] is True
            and box["effectiveHostWorkspaceRoot"] == str(s.workspace) and box["runtimeWorkdir"] == "/sandbox"
            and box["workspaceAccess"] == "rw" and box["refusedBinds"] == []
            # 2026.12.18 expands the inner allowlist with view_image. The top-level
            # profile and the transcript checks both require exec and skills_read only.
            and sorted(box["tools"]["allow"]) == ["exec", "skills_read", "view_image"]
            and box["workspaceMounts"] == [
                dict(hostRoot=str(s.workspace), containerRoot="/sandbox", writable=True, source="workspace"),
                dict(hostRoot=str(s.workspace / "skills"), containerRoot="/sandbox/skills",
                     writable=False, source="protectedSkill"),
            ]
            and explanation["elevated"]["enabled"] is False, "Unexpected effective sandbox.")


def configure(s):
    root = check_root()
    path = root / "oc/node_modules/openclaw"
    require(load(path / "package.json")["version"] == VERSION
            and Path(shutil.which("openclaw", path=environment(s)["PATH"]) or "").resolve().is_relative_to(path)
            and subprocess.check_output(["node", "-v"], env=environment(s), timeout=10).strip() == b"v24.24.0",
            "Unexpected OpenClaw or Node release.")
    (s.folder / "state").mkdir(mode=0o700)
    (s.workspace / SKILL.parent).mkdir(mode=0o700, parents=True)
    shutil.copyfile(REPO / "skill/drill/SKILL.md", s.workspace / SKILL)
    (s.workspace / "AGENTS.md").write_text(INSTRUCTIONS, encoding="utf-8")
    dump(s.folder / "openclaw.json", profile(s))
    cli(s, "validation.txt", "config", "validate")
    cli(s, "explain.json", "sandbox", "explain", "--session", s.key, "--json")
    validate_profile(s)


def image_id(tag):
    value = docker("image", "inspect", tag, "--format", '{{index .Config.Labels "project"}} {{.Id}}')
    project, image = value.split()
    require(project == "qjg" and re.fullmatch("sha256:[a-f0-9]{64}", image), "Unexpected image.")
    return image


def _exists(kind, name):
    if kind == "image":
        return bool(docker("image", "ls", "--quiet", name))
    args = ["ps", "-a"] if kind == "container" else ["network", "ls"]
    return name in docker(*args, "--filter", "name=" + name, "--format",
                          "{{.Names}}" if kind == "container" else "{{.Name}}").splitlines()


def create_mock(s):
    require(not any(_exists(k, n) for k, n in (("image", s.image), ("network", s.network),
                                               ("container", s.mock), ("container", s.sandbox))),
            "Resource already exists.")
    data = {"base": image_id(BASE), "queue": image_id(QUEUE)}
    label = LABEL + "=" + s.owner
    data["network_id"] = docker("network", "create", "--driver", "bridge", "--internal", "--ipv6=false",
                                "--opt", GATEWAY_MODE + "=isolated", "--label", label, s.network)
    data["mock_id"] = docker("run", "-d", "--pull=never", "--name", s.mock, "--label", label,
                             "--network", s.network, "--cap-drop=ALL", "--security-opt", "no-new-privileges",
                             "--read-only", "--memory", "48m", "--pids-limit", "8", QUEUE,
                             "python3", "-B", "-u", "-m", "guardian.mock", s.rid, "--scenario", s.scenario)
    require(HEX.fullmatch(data["network_id"]) and HEX.fullmatch(data["mock_id"]), "Unexpected Docker IDs.")
    data["address"] = docker("inspect", data["mock_id"], "--format",
                             '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')
    endpoint(data["address"], s.rid)
    for _ in range(30):
        log = docker("logs", data["mock_id"])
        if log:
            break
        time.sleep(0.2)
    require(same(read_json(log), dict(ready=True, run_id=s.rid, gets=0, posts=0, new_jobs=0)),
            "Synthetic queue failed to start.")
    dump(s.folder / "mock.json", data)
    return data


def build_workload(s, data):
    fixed = dict(run_id=s.rid, ledger=fixtures.ledger(s.rid, s.scenario), address=data["address"],
                 drill=True, demo=False)
    launcher = (REPO / "runtime/qjg").read_bytes().replace(b"from guardian.steps import main",
                                                          b"from guardian.docker_transport import main")
    require(b"from guardian.docker_transport import main" in launcher, "Missing dedicated launcher.")
    build(s.image, {
        "Dockerfile": (REPO / "runtime/Runfile").read_bytes() + f"\nLABEL {LABEL}={s.owner}\n".encode(),
        "qjg": launcher, "input.json": json.dumps(fixed).encode(),
        "guardian/docker_transport.py": (REPO / "comparison/docker_transport.py").read_bytes(),
        **modules("logic", "steps", "transport"),
    })
    data["image"] = image_id(s.image)
    dump(s.folder / "resources.json", data)


def _owned(s, name, image):
    if not _exists("container", name):
        return None
    expected = f'{{{{index .Config.Labels "{LABEL}"}}}} '
    raw = docker("inspect", "--type", "container", name, "--format",
                 expected + "{{.Config.Image}} {{.HostConfig.NetworkMode}} {{.Id}}")
    owner, actual, network, cid = raw.split()
    require(owner == s.owner and actual == image and network == s.network and HEX.fullmatch(cid),
            "Container ownership mismatch.")
    return cid


def close_queue(s):
    """Stop both dedicated processes before reading the mock's complete output."""
    workload = _owned(s, s.sandbox, s.image)
    if workload:
        docker("stop", "-t", "1", workload)
    queue = _owned(s, s.mock, QUEUE)
    require(queue and queue == load(s.folder / "mock.json")["mock_id"], "Lost the mock.")
    docker("stop", "-t", "1", queue)
    log = docker("logs", queue)
    (s.folder / "receipts.jsonl").write_text(log + "\n", encoding="utf-8")
    return [read_json(line) for line in log.splitlines()]


def down(s):
    """Remove only objects bearing this private run's random owner label and expected identity."""
    for name, image in ((s.sandbox, s.image), (s.mock, QUEUE)):
        cid = _owned(s, name, image)
        if cid:
            docker("rm", "-f", cid)
    if _exists("network", s.network):
        raw = docker("network", "inspect", s.network, "--format",
                     f'{{{{index .Labels "{LABEL}"}}}} ' + "{{.Internal}} {{len .Containers}} {{.Id}}")
        owner, internal, count, nid = raw.split()
        require(owner == s.owner and internal == "true" and count == "0" and HEX.fullmatch(nid),
                "Network ownership mismatch.")
        docker("network", "rm", nid)
    if _exists("image", s.image):
        owner = docker("image", "inspect", s.image, "--format", f'{{{{index .Config.Labels "{LABEL}"}}}}')
        require(owner == s.owner, "Image ownership mismatch.")
        docker("image", "rm", s.image)
    require(not any(_exists(k, n) for k, n in (("image", s.image), ("network", s.network),
                                               ("container", s.mock), ("container", s.sandbox))),
            "Incomplete dedicated cleanup.")
    if not (s.folder / "cleanup.json").exists():
        dump(s.folder / "cleanup.json", {"removed": True, "checked": now()})
