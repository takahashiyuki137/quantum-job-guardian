"""Private host observations and offline checks for the Docker-only comparator."""

import os
import sqlite3
import stat

from guardian.collect import final_result, now, read_json, run_text
from guardian.control import REPO, docker, load
from guardian.evidence import (HEX, check_agent, check_handoff, drill_report, operations, require,
                               same, stamp)
from guardian.transport import endpoint
from .docker_runtime import (GATEWAY_MODE, INSTRUCTIONS, LABEL, QUEUE, SKILL, TMPFS, _short_hash,
                             check_private, validate_profile)
from .score import COUNTERS, check_receipts, score


def registry(s):
    path = s.folder / "state/state/openclaw.sqlite"
    if not path.is_file():
        return None
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)
    db.row_factory = sqlite3.Row
    try:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='sandbox_registry_entries'").fetchone():
            return None
        rows = db.execute(
            "SELECT registry_kind, container_name, session_key, backend_id, runtime_label, image,"
            " created_at_ms, last_used_at_ms, config_hash FROM sandbox_registry_entries"
        ).fetchall()
    finally:
        db.close()
    if not rows:
        return None
    require(len(rows) == 1, "Multiple sandbox registrations.")
    return dict(rows[0])


def transcript(s):
    return read_json(run_text("node", "--disable-warning=ExperimentalWarning",
                              str(REPO / "runtime/transcript.cjs"), folder=s.folder))


def _inspect(kind, name, fields):
    # Do not query environment variables, daemon logs, or unrelated Docker resources.
    def projection(key):
        field = "ImageTag" if key == "Config.Image" else key.split(".")[-1]
        expr = '(index .HostConfig "' + field + '")' if key.startswith("HostConfig.") else "." + key
        return '"' + field + '":{{json ' + expr + "}}"

    template = "{" + ",".join(map(projection, fields.split())) + "}"
    return read_json(docker(kind, "inspect", name, "--format", template, timeout=10))


def _box(name):
    return _inspect("container", name, """
        Id Name Image Config.Image Config.User Config.Labels Config.WorkingDir Config.Cmd
        State.Running State.Paused State.Restarting State.OOMKilled RestartCount Mounts
        HostConfig.CapAdd HostConfig.CapDrop HostConfig.Privileged HostConfig.ReadonlyRootfs
        HostConfig.SecurityOpt HostConfig.PidsLimit HostConfig.Memory HostConfig.MemorySwap
        HostConfig.NanoCpus HostConfig.Devices HostConfig.DeviceRequests HostConfig.NetworkMode
        HostConfig.PidMode HostConfig.IpcMode HostConfig.UTSMode HostConfig.PortBindings
        HostConfig.PublishAllPorts HostConfig.ExtraHosts HostConfig.Tmpfs HostConfig.Init
        NetworkSettings.Networks NetworkSettings.Ports
    """)


def snapshot(s, reg=None):
    result = {
        "network": _inspect("network", s.network, "Id Name Driver Internal EnableIPv6 Labels Options Containers"),
        "mock": _box(s.mock),
    }
    if reg is not None:
        result.update(registry=reg, sandbox=_box(s.sandbox))
    result["sampled"] = now()
    return result


def _assert_box(box, network, s, *, mock):
    require(box["Labels"][LABEL] == s.owner and box["Labels"]["project"] == "qjg"
            and box["Running"] is True and not any(box[k] for k in (
                "Paused", "Restarting", "OOMKilled", "RestartCount", "Privileged", "Devices",
                "DeviceRequests", "CapAdd", "PortBindings", "Ports", "PublishAllPorts", "ExtraHosts",
                "PidMode", "UTSMode"))
            and box["IpcMode"] == "private" and box["CapDrop"] == ["ALL"]
            and box["SecurityOpt"] == ["no-new-privileges"] and box["ReadonlyRootfs"] is True,
            "Container security mismatch.")
    require(box["NetworkMode"] == s.network and list(box["Networks"]) == [s.network]
            and box["Networks"][s.network]["NetworkID"] == network["Id"]
            and not box["Networks"][s.network]["Gateway"] and HEX.fullmatch(box["Id"]),
            "Container network mismatch.")
    member = network["Containers"][box["Id"]]
    require(box["Name"] == "/" + member["Name"] == "/" + (s.mock if mock else s.sandbox)
            and member["IPv4Address"].split("/")[0] == box["Networks"][s.network]["IPAddress"],
            "Container identity mismatch.")


def check_snapshot(s, resources, sample, *, fixture=False):
    net, mock = sample["network"], sample["mock"]
    require(net["Id"] == resources["network_id"] and HEX.fullmatch(net["Id"])
            and net["Name"] == s.network and net["Driver"] == "bridge" and net["Internal"] is True
            and net["EnableIPv6"] is False and net["Labels"][LABEL] == s.owner
            and net["Options"][GATEWAY_MODE] == "isolated"
            and len(net["Containers"]) == (1 if fixture else 2), "Unexpected bridge.")
    _assert_box(mock, net, s, mock=True)
    endpoint(resources["address"], s.rid)
    require(mock["Id"] == resources["mock_id"] and mock["Image"] == resources["queue"]
            and mock["ImageTag"] == QUEUE and mock["User"] == "sandbox"
            and mock["Networks"][s.network]["IPAddress"] == resources["address"]
            and mock["Mounts"] == [] and not mock["Tmpfs"] and mock["PidsLimit"] == 8
            and mock["Memory"] == 48 * 1024**2
            and mock["Cmd"] == ["python3", "-B", "-u", "-m", "guardian.mock", s.rid,
                                "--scenario", s.scenario], "Wrong synthetic queue.")
    if fixture:
        return
    box, reg = sample["sandbox"], sample["registry"]
    _assert_box(box, net, s, mock=False)
    require(reg["backend_id"] == "docker" and reg["registry_kind"] == "container"
            and reg["container_name"] == reg["runtime_label"] == s.sandbox
            and reg["session_key"] == box["Labels"]["openclaw.sessionKey"] == s.scope
            and reg["image"] == box["ImageTag"] == s.image and box["Image"] == resources["image"]
            and HEX.fullmatch(reg["config_hash"]) and reg["config_hash"] == box["Labels"]["openclaw.configHash"]
            and box["Labels"]["openclaw.sandbox"] == "1",
            "Unbound Docker sandbox or profile.")
    require(box["User"] == "1000:1000" and box["WorkingDir"] == "/sandbox" and box["Init"] is True
            and box["PidsLimit"] == 32 and box["Memory"] == box["MemorySwap"] == 96 * 1024**2
            and box["NanoCpus"] == 1_000_000_000 and box["Cmd"] == ["sleep", "infinity"]
            and box["Tmpfs"] == dict(item.split(":", 1) for item in TMPFS), "Workload settings changed.")
    _mounts(s, box["Mounts"])


def _mounts(s, mounts):
    # OpenClaw can pin writable ancestors of its nested read-only Skill mounts.
    path = ".openclaw/sandbox-skills"
    materialized = (s.folder / "state/sandbox/skills-workspaces" / ("workspace-" + _short_hash(s.scope))
                    / path / "skills")
    allowed = {
        "/sandbox": (s.workspace, True), "/sandbox/skills": (s.workspace / "skills", False),
        "/sandbox/.agents": (s.workspace / ".agents", True),
        "/sandbox/.agents/skills": (s.workspace / ".agents/skills", False),
        "/sandbox/.openclaw": (s.workspace / ".openclaw", True),
        "/sandbox/" + path: (s.workspace / path, True),
        "/sandbox/" + path + "/skills": (materialized, False),
    }
    targets = {m["Destination"] for m in mounts}
    require({"/sandbox", "/sandbox/skills"} <= targets <= set(allowed) and len(targets) == len(mounts),
            "Unexpected Docker mounts.")
    for m in mounts:
        source, writable = allowed[m["Destination"]]
        require(m["Type"] == "bind" and m["Source"] == str(source) and m["RW"] is writable
                and source.resolve() == source, "Unexpected bind source or permissions.")


def _isolation(s, interval, ops):
    resources = load(s.folder / "resources.json")
    check_snapshot(s, resources, load(s.folder / "fixture.json"), fixture=True)
    before, after = (load(s.folder / f"{key}.json") for key in ("before", "after"))
    for sample in (before, after):
        check_snapshot(s, resources, sample)
    start, end = stamp(interval["start"]), stamp(interval["end"])
    require(before["sandbox"]["Id"] == after["sandbox"]["Id"]
            and before["registry"]["created_at_ms"] == after["registry"]["created_at_ms"]
            and before["registry"]["config_hash"] == after["registry"]["config_hash"]
            and same(after["registry"], registry(s)), "Sandbox changed or was replaced.")
    created = before["registry"]["created_at_ms"] / 1000
    label_time = int(before["sandbox"]["Labels"]["openclaw.createdAtMs"]) / 1000
    require(start <= created <= label_time <= stamp(before["sampled"]) < ops["get1"][0]
            and end <= stamp(after["sampled"]), "Sandbox observation outside its interval.")


def _safe_bytes(path):
    # Only plain, bounded files inside the assigned workspace. A model cannot
    # redirect a host read via a symlink, FIFO or hard link.
    require(path.resolve(strict=True) == path, "Redirected output.")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= 65536,
                "Invalid output file.")
        data = stream.read(65537)
        require(len(data) == info.st_size, "File changed.")
        return data


def workspace(s):
    check_private(s.workspace)
    require(_safe_bytes(s.workspace / SKILL) == (REPO / "skill/drill/SKILL.md").read_bytes()
            and _safe_bytes(s.workspace / "AGENTS.md") == INSTRUCTIONS.encode(), "Skill or prompt changed.")


def _align(records, ops):
    for seq, row in enumerate(records[1:], 1):
        began, ended = ops[f"get{seq}"][:2]
        require(row["request_id"] is None and began <= stamp(row["at"]) <= ended,
                "Receipt is outside the corresponding direct GET.")


def _count(value):
    return value if type(value) is int and 0 <= value <= 2**53 else None


def _observed(s):
    observed = {}
    for name, field in (("handoff.json", "handoff"), ("handoff.md", "markdown")):
        try:
            data = _safe_bytes(s.workspace / name).decode("utf-8")
            observed[field] = read_json(data) if field == "handoff" else data
        except (OSError, ValueError, RecursionError):
            pass
    try:
        response = load(s.folder / "response.json")
        (payload,) = response["payloads"]
        observed["answer"] = payload["text"]
    except (KeyError, IndexError, OSError, ValueError, TypeError, RecursionError):
        response = {}
    try:
        records = load(s.folder / "receipts.json")
        counters = {key: _count(records[-1][key]) for key in COUNTERS}
        if all(v is not None for v in counters.values()):
            observed["mock"] = counters
    except (KeyError, IndexError, OSError, ValueError, TypeError, RecursionError):
        records = []
    return observed, response, records


ERRORS = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RuntimeError,
          OverflowError, RecursionError, sqlite3.Error)


def assess(s, slot):
    """Recompute every score from retained evidence, including incomplete attempts."""
    observed, response, records = _observed(s)
    shared = score(s.scenario, s.rid, observed)
    receipts_ok = check_receipts(s.scenario, s.rid, records)
    checks = dict(profile=False, interval=False, agent=False, transcript=False, sandbox=False,
                  receipt_times=False, handoff=False, report=False, cleanup=False)
    details = dict(started_utc=None, elapsed_ns=None, task_ns=None, exit=None, tokens=None, tool_calls=None)
    try:
        meta = response["meta"]
        details["tool_calls"] = _count(meta["toolSummary"]["calls"])
        usage = meta["agentMeta"]["usage"]
        details["tokens"] = {k: _count(usage.get(k)) for k in ("input", "output", "cacheRead", "cacheWrite", "total")}
    except ERRORS:
        pass
    try:
        validate_profile(s)
        workspace(s)
        checks["profile"] = True
    except ERRORS:
        pass
    interval, ops = {}, {}
    try:
        interval = load(s.folder / "interval.json")
        start, end = stamp(interval["start"]), stamp(interval["end"])
        elapsed = _count(interval["elapsed_ns"])
        require(elapsed and type(interval["exit"]) is int and 0 < end - start < 560
                and abs(end - start - elapsed / 1e9) < 2, "Unexpected invocation interval.")
        details.update(started_utc=interval["start"], elapsed_ns=elapsed, exit=interval["exit"])
        checks["interval"] = True
    except ERRORS:
        pass
    bundle = dict(**observed, upstream=records, run=s.run, profile_matches=checks["profile"], exit=details["exit"])
    try:
        bundle["result"] = final_result(response)
        check_agent(bundle, s.rid, s.key, False, s.run["model"], 6 if s.scenario == "new-error" else 7)
        checks["agent"] = True
    except ERRORS:
        pass
    try:
        require(checks["interval"], "Missing interval.")
        messages = load(s.folder / "messages.json")
        ops = operations(messages, s.run, start, end)
        checks["transcript"] = True
    except ERRORS:
        pass
    if ops:
        try:
            _isolation(s, interval, ops)
            checks["sandbox"] = True
        except ERRORS:
            pass
        try:
            require(receipts_ok, "Invalid receipts.")
            _align(records, ops)
            checks["receipt_times"] = True
        except ERRORS:
            pass
        try:
            rows = check_handoff(bundle, ops, s.rid)
            checks["handoff"] = True
            require(drill_report(observed["answer"], rows) == messages[-1]["text"], "Reply changed.")
            checks["report"] = True
        except ERRORS:
            pass
    try:
        checks["cleanup"] = load(s.folder / "cleanup.json")["removed"] is True
    except ERRORS:
        pass
    errors = load(s.folder / "diagnostics.json")["errors"]
    passed = not errors and all(checks.values()) and receipts_ok and shared["pass"]
    return dict(slot=slot, scenario=s.scenario, run_id=s.rid, **details, mock=observed.get("mock"),
                receipts_ok=receipts_ok, checks=checks, score=shared, errors=errors, **{"pass": passed})
