"""Run, audit or clean up a private batch of comparator C sessions in WSL."""

import argparse
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import time

from guardian.collect import now, read_json
from guardian.control import DRILL_REQUEST, REPO, dump, load
from guardian.evidence import require, same
from .baseline import design, digest, load_cases, summarize
from .docker_checks import (ERRORS, assess, check_snapshot, registry, snapshot, transcript, workspace)
from .docker_runtime import (VERSION, Session, batch_folder, build_workload, check_private, close_queue,
                             configure, create_mock, down, environment, validate_profile)

SOURCES = (
    "comparison/docker_arm.py", "comparison/docker_checks.py", "comparison/docker_runtime.py",
    "comparison/docker_transport.py", "comparison/score.py", "comparison/baseline.py",
    "guardian/__init__.py", "guardian/control.py", "guardian/collect.py", "guardian/evidence.py",
    "guardian/fixtures.py", "guardian/logic.py", "guardian/mock.py", "guardian/steps.py", "guardian/transport.py",
    "runtime/qjg", "runtime/Runfile", "runtime/Dockerfile", "runtime/transcript.cjs", "skill/drill/SKILL.md",
)
FAILURES = ERRORS + (subprocess.SubprocessError,)


def header(cases):
    return dict(arm="C", synthetic=True, backend="docker", openclaw=VERSION, design=design(cases),
                protocol_sha256=digest((REPO / "comparison/PROTOCOL.md").read_bytes()),
                sources_sha256={key: digest((REPO / key).read_bytes()) for key in SOURCES})


def _terminate(p):
    if p.poll() is None:
        os.killpg(p.pid, signal.SIGTERM)
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait(timeout=10)


def invoke(s, resources):
    """Measure only the same local agent CLI invocation as the OpenShell drill."""
    args = ["openclaw", "agent", "--local", "--session-id", "qjg-" + s.rid, "--json",
            "--thinking", "off", "--timeout", "460", "--message", DRILL_REQUEST]
    env = environment(s)
    with (s.folder / "response.json").open("xb") as out, (s.folder / "response.err").open("xb") as err:
        started, tick = now(), time.perf_counter_ns()
        p = subprocess.Popen(args, cwd=s.folder, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                             start_new_session=True)
        try:
            deadline = time.monotonic() + 540
            while p.poll() is None:
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired("openclaw", 540)
                try:
                    reg = registry(s)
                except sqlite3.OperationalError:  # Database can be opening for the first time.
                    reg = None
                if reg is not None:
                    sample = snapshot(s, reg)
                    dump(s.folder / "before.json", sample)
                    check_snapshot(s, resources, sample)
                    p.wait(timeout=max(0, deadline - time.monotonic()))
                    break
                try:
                    p.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    continue
        finally:
            _terminate(p)
            elapsed = time.perf_counter_ns() - tick
            dump(s.folder / "interval.json", dict(start=started, end=now(), exit=p.returncode, elapsed_ns=elapsed))
    require(p.returncode == 0 and (s.folder / "before.json").exists(), "No completed sandbox invocation.")


def run_once(slot, case, folder):
    s = Session.start(folder, case["scenario"])
    errors, durations = [], {}

    def stage(key, action):
        tick = time.perf_counter_ns()
        try:
            return action()
        except FAILURES as exc:
            errors.append({"stage": key, "type": type(exc).__name__})
        finally:
            durations[key] = round((time.perf_counter_ns() - tick) / 1e9, 3)

    def setup():
        configure(s)
        workspace(s)
        resources = create_mock(s)
        build_workload(s, resources)
        sample = snapshot(s)
        dump(s.folder / "fixture.json", sample)
        check_snapshot(s, resources, sample, fixture=True)
        validate_profile(s)
        return resources

    def collect():
        sample = snapshot(s, registry(s))
        dump(s.folder / "after.json", sample)
        check_snapshot(s, resources, sample)

    def messages():
        workspace(s)
        dump(s.folder / "messages.json", transcript(s))

    try:
        resources = stage("setup", setup)
        if resources:
            stage("invoke", lambda: invoke(s, resources))
            stage("snapshot", collect)
        if (folder / "mock.json").exists():
            stage("receipts", lambda: dump(folder / "receipts.json", close_queue(s)))
        if (folder / "response.json").exists():
            stage("transcript", messages)
    finally:
        stage("cleanup", lambda: down(s))
        dump(folder / "diagnostics.json", {"errors": errors, "seconds": durations})
    result = assess(s, slot)
    dump(folder / "summary.json", result)
    return result


def _slots(batch, cases, *, create=False):
    seen = set()
    for i, case in enumerate(cases, 1):
        rid = case["run_id"]
        base = batch
        if rid in seen:  # Preserve even a repeated assignment in a fresh session.
            base = batch / f"repeat-{i}"
            if create:
                base.mkdir(mode=0o700)
            check_private(base)
        seen.add(rid)
        yield i, case, base / rid


def run_batch(cases, batch):
    report = header(cases)
    base = batch_folder(batch, create=True)
    dump(base / "cases.json", cases)
    dump(base / "header.json", report)
    runs = []
    with (base / "attempts.jsonl").open("x", encoding="utf-8") as journal:
        for slot, case, folder in _slots(base, cases, create=True):
            print(json.dumps(dict(slot=slot, **case, stage="start")), flush=True)
            result = run_once(slot, case, folder)
            journal.write(json.dumps(result, separators=(",", ":")) + "\n")
            journal.flush()
            os.fsync(journal.fileno())
            runs.append(result)
            print(json.dumps(result, separators=(",", ":")), flush=True)
            require(result["checks"]["cleanup"], "Cleanup needs attention before another slot.")
    report.update(summary=summarize(runs), runs=runs)
    dump(base / "summary.json", report)
    return report


def audit(batch):
    base = batch_folder(batch)
    cases = load_cases(base / "cases.json")
    report = header(cases)
    require(same(load(base / "header.json"), report), "Sources changed.")
    runs = []
    for slot, case, folder in _slots(base, cases):
        s = Session.saved(folder)
        require(s.scenario == case["scenario"], "Assignment changed.")
        if (folder / "messages.json").exists():
            workspace(s)
            require(same(transcript(s), load(folder / "messages.json")), "Session transcript changed.")
        if (folder / "receipts.json").exists():
            lines = (folder / "receipts.jsonl").read_bytes().splitlines()
            require(same([read_json(x) for x in lines], load(folder / "receipts.json")), "Receipts changed.")
        result = assess(s, slot)
        require(same(result, load(folder / "summary.json")), "Slot differs from retained evidence.")
        runs.append(result)
    journal = [read_json(x) for x in (base / "attempts.jsonl").read_bytes().splitlines()]
    require(same(journal, runs), "Journal changed.")
    report.update(summary=summarize(runs), runs=runs)
    require(same(report, load(base / "summary.json")), "Batch summary changed.")
    return report


def cleanup(batch):
    base = batch_folder(batch)
    cases = load_cases(base / "cases.json")
    for _, case, folder in _slots(base, cases):
        if not folder.exists():
            break
        s = Session.saved(folder)
        require(s.scenario == case["scenario"], "Assignment changed.")
        down(s)


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    run = actions.add_parser("run")
    run.add_argument("cases", type=Path)
    run.add_argument("batch")
    for op in ("audit", "down"):
        actions.add_parser(op).add_argument("batch")
    args = parser.parse_args(argv)
    try:
        if args.action == "down":
            cleanup(args.batch)
            print("C cleanup checked. Private evidence retained.")
            return 0
        report = (run_batch(load_cases(args.cases), args.batch) if args.action == "run" else audit(args.batch))
    except FAILURES as exc:
        print(f"C {args.action} incomplete ({type(exc).__name__}). Check private evidence.", file=sys.stderr)
        return 2
    print(json.dumps({k: report[k] for k in ("design", "summary")}, indent=2), flush=True)
    return 0 if report["summary"]["passed"] == len(report["runs"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
