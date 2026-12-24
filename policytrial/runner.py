"""Host for one predeclared, fixed-client trial in a fresh local namespace."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

from guardian import collect as host, control, operator as base
from guardian.control import docker, load
from guardian.evidence import Mismatch, require, same
from guardian.policy import PYTHON, policy
from guardian.transport import RUN, endpoint
from scopeproof.expiry import restricted
from . import mock, verify

HERE = Path(__file__).resolve().parent
FILES = """import json, pathlib, stat
data = {}
for name in ('handoff.md', 'handoff.json'):
    p = pathlib.Path('/sandbox') / name
    s = p.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or not 0 < s.st_size < 8192:
        raise ValueError('Unexpected file')
    data[name] = p.read_bytes().decode('utf8')
print(json.dumps(data))"""


def clock():
    return time.time_ns() // 1000000


def put(folder, name, data):
    with (folder / name).open("x", encoding="utf8") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())


def folder_for(rid):
    require(type(rid) is str and RUN.fullmatch(rid), "Use an explicit run ID.")
    folder = control.state_dir() / "policytrial" / rid
    require(folder.resolve() == folder, "Unexpected trial location.")
    return folder


def names(rid):
    return "qjg-counter-" + rid, "qjg-driver-" + rid, "qjg-island-" + rid, "oc-qjgx" + rid


def inspect(name, tag, rid):
    spec = ('{{index .Config.Labels "qjg.trial"}} {{.Config.Image}} {{.Id}} {{.Image}} '
            '{{.State.StartedAt}} {{.State.Running}} {{.RestartCount}} {{.HostConfig.Privileged}} '
            '{{.HostConfig.NetworkMode}} {{len .Mounts}} {{len .HostConfig.PortBindings}} '
            '{{.HostConfig.ReadonlyRootfs}} {{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}')
    fields = docker("inspect", name, "--format", spec).split()
    require(len(fields) == 13 and fields[:2] == [rid, tag] and fields[5:8] == ["true", "0", "false"]
            and fields[3] == docker("image", "inspect", tag, "--format", "{{.Id}}")
            and fields[9:12] == ["0", "0", "true"], "Container origin or isolation changed.")
    return dict(name=name, tag=tag, image=fields[3], id=fields[2], started=fields[4],
                network=fields[8], address=fields[12])


def sandbox(name, rid):
    box = host.sandbox_details(name)
    image, meta = host.workload(box, rid)
    live = docker("inspect", meta["name"], "--format",
                  "{{.Id}} {{.State.StartedAt}} {{.RestartCount}} {{.State.Running}}").split()
    require(live[2:] == ["0", "true"] and meta["running"] and not meta["privileged"]
            and meta["network"] == "none" and sorted(meta["mounts"]) ==
            ["/.openshell/channel", "/.openshell/channel/control"], "Workload isolation changed.")
    return box, dict(name=meta["name"], id=live[0], started=live[1], image=image)


def history(name):
    return host.read_json(host.run_text("openshell", "policy", "list", name, "-o", "json"))


def capture(meta):
    rid = meta["run"]
    queue, driver, net, name = names(rid)
    server = inspect(queue, "qjg-assay:" + rid, rid)
    logs = docker("logs", queue)
    receipts = [host.read_json(line) for line in logs.splitlines()]
    obs = dict(server=server, receipts=receipts)
    if meta["arm"] == "A":
        island = docker("network", "inspect", net, "--format",
                        '{{index .Labels "qjg.trial"}} {{.Internal}} {{len .Containers}} {{.Id}}').split()
        work = inspect(driver, "qjg-triage:" + rid, rid)
        require(island[:3] == [rid, "true", "2"] and server["network"] == work["network"] == net,
                "Direct control must stay on its own two-container internal network.")
        obs.update(workload=work, island=island)
    else:
        box, work = sandbox(name, rid)
        require(server["network"] == "bridge", "Unexpected mock network.")
        lines = host.run_text("openshell", "logs", name, "--source", "sandbox", "-n", "500")
        selected = [l for l in lines.splitlines() if any(t in l for t in ("NET:OPEN", "HTTP:", "L7_REQUEST"))]
        obs.update(workload=work, box=box, network="\n".join(selected), history=history(name),
                   effective=host.effective(name))
    obs["sampled"] = clock()
    return obs


def invoke(meta, *args):
    _, driver, _, name = names(meta["run"])
    if meta["arm"] == "A":
        output = docker("exec", driver, PYTHON, "-IB", *args)
    else:
        output = host.run_text("openshell", "sandbox", "exec", "--no-login-shell", "--no-tty",
                               name, "--", PYTHON, "-IB", *args, timeout=60)
    return host.read_json(output)


def prepare(folder, meta):
    rid, other = meta["run"], meta["other"]
    queue, driver, net, name = names(rid)
    direct = meta["arm"] == "A"
    tag, image = "qjg-assay:" + rid, "qjg-triage:" + rid
    require(docker("image", "inspect", control.BASE, "--format", '{{index .Config.Labels "project"}}') == "qjg"
            and not any(docker("image", "ls", "--quiet", t) for t in (tag, image)),
            "Build the pinned base first and use unique run tags.")
    # No host bind mounts, published ports or unbounded build contexts.
    if direct:
        docker("network", "create", "--internal", "--label", "qjg.trial=" + rid, net)
    options = ["--label", "qjg.trial=" + rid, "--network", net if direct else "bridge",
               "--cap-drop=ALL", "--security-opt", "no-new-privileges:true", "--read-only",
               "--memory", "64m", "--pids-limit", "12"]
    base_image = f"FROM {control.BASE}\nCOPY guardian/ /opt/trial/guardian/\n"
    control.build(tag, {"Dockerfile": (base_image + "COPY mock.py /opt/trial/\n").encode(),
                        **control.modules("mock", "fixtures", "transport"),
                        "mock.py": (HERE / "mock.py").read_bytes()})
    docker("run", "-d", "--pull=never", "--name", queue, *options, tag, PYTHON, "-IBu",
           "/opt/trial/mock.py", rid, other)
    info = inspect(queue, tag, rid)
    put(folder, "server.json", info)
    for _ in range(25):
        logs = docker("logs", queue)
        if logs:
            break
        time.sleep(.2)
    require(same(host.read_json(logs), mock.ready(rid, other)), "Mock did not confirm a lost response.")
    address = info["address"]
    endpoint(address, rid)
    fixed = dict(address=address, run_id=rid, other=other)
    control.build(image, {"Dockerfile": (base_image + "COPY client.py input.json /opt/trial/\n").encode(),
                          **control.modules("logic", "transport"), "client.py": (HERE / "client.py").read_bytes(),
                          "input.json": json.dumps(fixed).encode()})
    if direct:
        docker("run", "-d", "--name", driver, "--pull=never", *options,
               "--tmpfs", "/sandbox:rw,size=1m,noexec,nosuid,nodev,uid=1000,gid=1000,mode=0700",
               image, "sleep", "infinity")
        return
    path = str(folder / "policy.yaml")
    put(folder, "policy.yaml", policy(address, rid))
    host.run_text("openshell", "policy", "lint", path)
    listing = host.read_json(host.run_text("openshell", "sandbox", "list", "-o", "json"))
    require(not listing["next_page_token"] and all(s["name"] != name for s in listing["sandboxes"]),
            "Unexpected existing sandbox.")
    host.run_text("openshell", "sandbox", "create", "--name", name, "--from", image,
                  "--policy", path, "--no-auto-providers", "--no-create-retry", "--detach",
                  "--timeout", "75", "--", "sleep", "infinity", timeout=100)
    # Poll observations only. A request for a policy is not evidence that it loaded.
    until = time.monotonic() + 45
    while time.monotonic() < until:
        box = host.sandbox_details(name)
        revisions = history(name)["revisions"]
        if box["phase"] == "Ready" and revisions and revisions[0]["status"] == "loaded":
            active = host.effective(name)
            if active["status"] == "effective" and "/dev/null" in active["policy"]["filesystem_policy"]["read_write"]:
                return
        time.sleep(.25)
    raise Mismatch("No complete startup revision.")

def start(arm):
    rid, other = secrets.token_hex(6), secrets.token_hex(6)
    folder = folder_for(rid)
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    meta = dict(run=rid, other=other, arm=arm, created=clock(), source=verify.fingerprint())
    put(folder, "trial.json", meta)
    print(f"TRIAL {rid} {arm}", flush=True)
    prepare(folder, meta)
    before = capture(meta)
    put(folder, "before.json", before)
    verify.initial(meta, before)
    calls = invoke(meta, "/opt/trial/client.py", "investigate")
    put(folder, "calls.json", calls)
    files = invoke(meta, "-c", FILES)
    put(folder, "files.json", files)
    time.sleep(.8)
    put(folder, "middle.json", capture(meta))
    verify.phase(folder)
    put(folder, "verified.json", dict(run=rid, at=clock(), files=verify.digests(files)))
    print(f"HANDOFF VERIFIED {rid} | finish explicitly with --run {rid}")


def finish(folder, meta):
    rid = meta["run"]
    _, _, _, box = names(rid)
    target = folder / "finish"
    target.mkdir(mode=0o700)  # exclusive reservation, never retry a closure
    verify.phase(folder)
    mid = load(folder / "middle.json")
    require(same(invoke(meta, "-c", FILES), load(folder / "files.json")), "Handoff changed.")
    prior = capture(meta)
    require(same(prior, dict(mid, sampled=prior["sampled"])), "Live records changed before finish.")
    verify.barrier(folder, prior)
    put(target, "prior.json", prior)
    if meta["arm"] == "C":
        requested = load(folder / "policy.yaml")
        change = restricted(requested, rid)
        put(target, "closed.yaml", change)
        fn = str(target / "closed.yaml")
        host.run_text("openshell", "policy", "lint", fn)
        require(same(load(target / "closed.yaml"), change), "Restriction file changed.")
        put(target, "intent.json", dict(run=rid, sandbox=box, at=clock()))
        host.run_text("openshell", "policy", "set", box, "--policy", fn, "--wait", "--timeout", "60", timeout=85)
    applied = capture(meta)
    put(target, "applied.json", applied)
    verify.applied(folder, prior, applied)
    final = invoke(meta, "/opt/trial/client.py", "after")
    put(target, "client.json", final)
    # The separate HEAD goes to loopback from the mock itself and is never a sandbox read.
    health = docker("exec", prior["server"]["name"], PYTHON, "-IB", "/opt/trial/mock.py", "--health")
    put(target, "health.json", dict(http=health, at=clock()))
    put(target, "files.json", invoke(meta, "-c", FILES))
    time.sleep(.9)
    put(target, "after.json", capture(meta))
    result = verify.complete(folder)
    put(folder, "report.json", result)


def down(folder, meta):
    rid = meta["run"]
    queue, driver, net, name = names(rid)
    associated = docker("ps", "-a", "--filter", "label=qjg.trial=" + rid, "--format", "{{.Names}}").splitlines()
    if meta["arm"] != "A":
        all_boxes = host.read_json(host.run_text("openshell", "sandbox", "list", "-o", "json"))
        require(not all_boxes["next_page_token"], "Incomplete sandbox list.")
        if any(s["name"] == name for s in all_boxes["sandboxes"]):
            box, work = sandbox(name, rid)
            if (folder / "before.json").is_file():
                require(same(work, load(folder / "before.json")["workload"]), "Unexpected sandbox owner.")
            host.run_text("openshell", "sandbox", "delete", name, timeout=90)
    for container, tag in ((driver, "qjg-triage:" + rid), (queue, "qjg-assay:" + rid)):
        if container in associated:
            identity = docker("inspect", container, "--format", '{{index .Config.Labels "qjg.trial"}} {{.Config.Image}}')
            require(identity == rid + " " + tag, "Refusing to remove unrelated data.")
            docker("stop", "-t", "2", container)
            docker("rm", container)
    if meta["arm"] == "A" and net in docker("network", "ls", "--filter", "label=qjg.trial=" + rid,
                                            "--format", "{{.Name}}").splitlines():
        require(docker("network", "inspect", net, "--format",
                       '{{index .Labels "qjg.trial"}} {{.Internal}} {{len .Containers}}') == rid + " true 0",
                "Unexpected network owner.")
        docker("network", "rm", net)
    print("Released disposable resources", rid)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("start", "finish", "verify", "down"))
    cli.add_argument("--run")
    cli.add_argument("--arm", choices=list("ABC"))
    a = cli.parse_args()
    try:
        if a.action != "verify":
            base.check_context()
            require(host.run_text("openshell", "--version").strip() == "openshell 0.1.12", "Wrong CLI.")
        if a.action == "start":
            require(a.arm and not a.run, "Choose --arm A, B or C.")
            start(a.arm)
            return 0
        require(a.run and not a.arm, "Supply only the exact --run.")
        folder = folder_for(a.run)
        meta = load(folder / "trial.json")
        require(meta["run"] == a.run and meta["arm"] in ("A", "B", "C"), "Mismatched run.")
        if a.action == "down":
            down(folder, meta)
            return 0
        if a.action == "finish":
            finish(folder, meta)
        report = verify.complete(folder)
        require(same(load(folder / "report.json"), report), "Projection mismatch.")
        print("VERIFIED", a.run, meta["arm"], report["http"])
        return 0
    except Mismatch as exc:
        print("STOP", a.action, str(exc), file=sys.stderr)
    except (RuntimeError, OSError, ValueError, TypeError, KeyError, IndexError,
            AttributeError, subprocess.SubprocessError) as exc:
        print("STOP", a.action, type(exc).__name__, "Keep private records. Do not repeat finish.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
