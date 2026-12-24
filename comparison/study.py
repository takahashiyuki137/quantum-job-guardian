"""Offline consistency check for the published comparison. No subprocess or network calls."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from statistics import median
import sys

from guardian.collect import fingerprint, read_json
from guardian.control import MODEL
from .audit import audit as audit_fixed
from .baseline import ARCHIVES, ROOT, SOURCES, design, digest, load_cases, manual_counts
from .docker_arm import SOURCES as DOCKER_SOURCES
from .score import COUNTERS, SCHEDULE, _queue, _same, expected, pair


RESULTS = Path(__file__).with_name("results")
PROTOCOL = "a87b47aaf58fcc298ed0eeb3dd40aad24bba1e8608b45d36bec2e6ee8a97596f"
CASES = "9510f81c9b8215f5a88299d1c5281b59cfa3a180529264af2f88bfb8028b0c7a"
MANIFEST = "80d3373b0015dfda292f0a739cbf8d262864e3a06377f2364fa010ac0e36ae75"
CURRENT = "48e9d26d3c1ffcd4f3832ffda2352c373bdb56bb7c74a35e56a63064b12fc9b0"
FIELDS = ("slot", "arm", "run_id", "scenario", "elapsed_ns", "output_sha256", "preview", "final",
          "receipt_check", "execution_check", *COUNTERS)
MODEL_FIELDS = ("tools", "chats", "api_us", "generated_tokens", "generation_ns",
                "samples", "max_gap_ms", "vram_peak_mib", "win_free_min_mib",
                "win_cpu_mean_pct", "gpu_peak_pct")


def require(condition, label):
    if not condition:
        raise ValueError("Comparison mismatch in " + label)


def number(value, maximum, minimum=0):
    return type(value) is int and minimum <= value <= maximum


def compact_hash(value):
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def normalized_receipts(records):
    """Preserve the content and relative ages. Strip wall times and request IDs."""
    rows = []
    for item in records:
        row = {k: v for k, v in item.items() if k not in ("request_id", "at", "jobs")}
        if "jobs" in item:
            at = datetime.fromisoformat(item["at"].replace("Z", "+00:00"))
            row["jobs"] = []
            for job in item["jobs"]:
                event = {k: v for k, v in job.items() if k != "observed_at"}
                instant = datetime.fromisoformat(job["observed_at"].replace("Z", "+00:00"))
                event["age_us"] = round((at - instant).total_seconds() * 1e6)
                row["jobs"].append(event)
        rows.append(row)
    return rows


def output_hash(observed, records):
    """Hash actual outputs in a portable form. The scorer checks raw inputs separately."""
    answer = observed["answer"]
    lines = [[field.strip() for field in line.strip().strip("|").split("|")]
             for line in answer.strip().splitlines() if line.strip()]
    return compact_hash([observed["handoff"], observed["markdown"], lines, normalized_receipts(records)])


def expected_hash(case):
    """Rebuild a reference digest from the independent family key. The date cancels out."""
    rid, family = case["run_id"], case["scenario"]
    reference = expected(family, rid)
    origin = datetime(2000, 1, 1, tzinfo=timezone.utc)
    records = [dict(ready=True, run_id=rid, gets=0, posts=0, new_jobs=0)]
    for i in range(1, 1 + reference["mock"]["gets"]):
        records.append(dict(run_id=rid, method="GET", path=f"/runs/{rid}/jobs", status=200,
                            gets=i, posts=0, new_jobs=0, at=origin.isoformat(),
                            jobs=_queue(family, rid, origin, i)))
    return output_hash(reference, records)


def inputs():
    """B and C hash their source inventories. D uses the Guardian operational fingerprint."""
    def source_hash(names):
        return compact_hash({name: digest((ROOT / name).read_bytes()) for name in names})

    variants = {}
    for name in ("loopback.py", "ollama_local.py"):
        data = (ROOT / "runtime" / name).read_bytes()
        variants[name] = digest(data.replace(b"11439", b"21439"))
    return {
        "protocol_sha256": digest((ROOT / "comparison/PROTOCOL.md").read_bytes()),
        "B_sources_sha256": source_hash(SOURCES), "C_sources_sha256": source_hash(DOCKER_SOURCES),
        "D_source_sha256": fingerprint(), "C_windows_variant_sha256": variants,
        "synthetic": True, "model": MODEL, "python_B": "3.12.3", "openclaw": "2026.12.18",
    }


def telemetry(row):
    """Check units and interval bounds. Raw telemetry stays private."""
    require(number(row["tools"], 20, 1) and row["chats"] == row["tools"] + 1
            and type(row["chats"]) is int, "turn count")
    require(number(row["api_us"], row["elapsed_ns"] // 1000 + 1, 1)
            and number(row["generation_ns"], row["api_us"] * 1000, 1)
            and number(row["generated_tokens"], row["chats"] * 1024, 1), "model duration")
    require(number(row["samples"], 1200, 1) and number(row["max_gap_ms"], 560000, 1)
            and (row["samples"] + 1) * row["max_gap_ms"] * 1_000_000 >= row["elapsed_ns"] - 10_000_000
            and number(row["vram_peak_mib"], 12288, 1) and number(row["win_free_min_mib"], 32768)
            and type(row["win_cpu_mean_pct"]) in (int, float) and 0 <= row["win_cpu_mean_pct"] <= 100
            and number(row["gpu_peak_pct"], 100), "host samples")


def decisions(rows):
    return [[r["id"], r["status"], r["action"]] for r in rows]


def check_drill(item, arm, slot, case):
    fields = ("task_ns",) if arm == "B" else (*MODEL_FIELDS, "tool_end_ms")
    require(set(item) == set(FIELDS + fields), "field allowlist")
    require(_same(dict(slot=slot, arm=arm, **case),
                  {k: item[k] for k in ("slot", "arm", "run_id", "scenario")}), "slot or pair")
    require(number(item["elapsed_ns"], 560_000_000_000, 1), "time")
    target = expected(**case)
    require(_same(item["preview"], decisions(target["handoff"]["first"])), "preview")
    require(_same(item["final"], decisions(target["handoff"]["rows"])), "decisions")
    require(_same({k: item[k] for k in COUNTERS}, target["mock"]), "queue totals")
    require(item["output_sha256"] == expected_hash(case), "handoffs, report or receipts")
    require(item["execution_check"] is True and item["receipt_check"] is True, "operator checks")
    if arm == "B":
        require(number(item["task_ns"], item["elapsed_ns"], 1), "worker time")
    else:
        telemetry(item)
        require(item["tools"] == 5 + item["gets"], "tool count")
        names = ["skills_read", "ledger", "ids", "queue", "match"]
        if item["gets"] == 2:
            names.append("queue")
        names.append("handoff")
        require([name for name, _ in item["tool_end_ms"]] == names, "tool sequence")
        ends = [t for _, t in item["tool_end_ms"]]
        require(all(number(t, item["elapsed_ns"] // 1_000_000) for t in ends)
                and all(a < b for a, b in zip(ends, ends[1:])), "tool timing")


def check_control(item, mode):
    fields = ("mode", "run_id", "elapsed_ns", "events_ms", "final", "client_http",
              "l7_deny_post", "handoffs", "execution_check", *COUNTERS, *MODEL_FIELDS)
    require(set(item) == set(fields) and item["mode"] == mode, "control schema")
    require(re.fullmatch("[0-9a-f]{12}", item["run_id"])
            and number(item["elapsed_ns"], 560_000_000_000, 1), "control run")
    demo = mode == "demo"
    names = ["ledger", "ids", "get1", "match"] + (["retry", "deny", "get2"] if demo else []) + ["handoff"]
    require([k for k, _ in item["events_ms"]] == names, "control event order")
    times = [t for _, t in item["events_ms"]]
    require(all(number(t, item["elapsed_ns"] // 1_000_000) for t in times)
            and all(a < b for a, b in zip(times, times[1:])), "control event time")
    require(_same([item[k] for k in COUNTERS], [2 if demo else 1, 0, 0])
            and _same(item["client_http"], 403 if demo else None)
            and item["l7_deny_post"] is demo and item["execution_check"] is True,
            "control network or operator verdict")
    require(item["handoffs"] == ["handoff.md", "handoff.json"]
            and item["final"] == [["Q-17", "RUNNING", "WAIT"], ["Q-42", "FAILED", "REVIEW"]],
            "control files or decisions")
    telemetry(item)
    require(item["tools"] == (8 if demo else 6), "control tool count")


def rows(path):
    return [read_json(line) for line in path.read_bytes().splitlines()]


def id_coverage(cases):
    old = {key for name in ARCHIVES
           for r in read_json((ROOT / "evidence" / (name + ".json")).read_bytes())["runs"]
           for key in pair(r["run_id"])}
    jobs = {key for item in cases for key in pair(item["run_id"])}
    return len(jobs), len(jobs & old)


def audit(directory=RESULTS):
    cases = load_cases(directory / "cases.json")
    require(len(cases) == len(SCHEDULE) and design(cases) == {
        "schedule_match": True, "distinct_run_ids": 15, "distinct_pairs": 15,
        "prior_runs_checked": 40, "reused_run_ids": 0, "reused_pairs": 0,
    }, "assignment design")
    require(digest((directory / "cases.json").read_bytes()) == CASES, "assignment bytes")
    require(id_coverage(cases) == (29, 3), "individual job reuse")
    manifest = (directory / "manifest.json").read_bytes()
    require(digest(manifest) == MANIFEST, "published manifest bytes")
    meta = read_json(manifest)
    require(set(meta) == {"inputs", "files"} and _same(meta["inputs"], inputs())
            and meta["inputs"]["protocol_sha256"] == PROTOCOL
            and meta["inputs"]["D_source_sha256"] == CURRENT, "protocol or source")
    drills = rows(directory / "drills.jsonl")
    controls = rows(directory / "controls.jsonl")
    require(len(drills) == len(cases) * 3 and len(controls) == 4, "omitted or extra attempt")
    for slot, case in enumerate(cases, 1):
        for offset, arm in enumerate("BCD"):
            check_drill(drills[(slot - 1) * 3 + offset], arm, slot, case)
    ids = {case["run_id"] for case in cases}
    for item, mode in zip(controls, ("readonly", "demo", "demo", "demo")):
        check_control(item, mode)
        require(item["run_id"] not in ids, "reused control")
        ids.add(item["run_id"])
    require(meta["files"] == {name: digest((directory / name).read_bytes())
                              for name in ("cases.json", "drills.jsonl", "controls.jsonl")}, "file bytes")
    return manual_counts(cases), drills, controls


def describe(drills):
    """Summaries of the validated records in this specific study."""
    result = {}
    for arm in "BCD":
        group = [r for r in drills if r["arm"] == arm]
        times = [r["elapsed_ns"] / 1e6 for r in group]
        final = [decision for row in group for decision in row["final"]]
        uncertain = [after for r in group for before, after in zip(r["preview"], r["final"])
                     if before[1] == "UNKNOWN"]
        facts = dict(complete=len(group), decisions=len(final), reviews=sum(t[2] == "REVIEW" for t in final),
                     gets=sum(r["gets"] for r in group), refreshes=sum(r["gets"] == 2 for r in group),
                     found_completed=sum(t[1] == "COMPLETED" for t in uncertain),
                     still_unknown=sum(t[1] == "UNKNOWN" for t in uncertain),
                     posts=sum(r["posts"] for r in group), new_jobs=sum(r["new_jobs"] for r in group),
                     elapsed_ms=[round(f(times), 3) for f in (min, median, max)])
        if arm == "B":
            facts["median_task_ms"] = round(median(r["task_ns"] for r in group) / 1e6, 3)
        else:
            facts.update(
                commands=sum(r["tools"] - 1 for r in group), chats=sum(r["chats"] for r in group),
                median_api_ms=round(median(r["api_us"] for r in group) / 1e3, 3),
                median_generation_ms=round(median(r["generation_ns"] for r in group) / 1e6, 3),
                decode_tokens_s=round(1e9 * sum(r["generated_tokens"] for r in group)
                                      / sum(r["generation_ns"] for r in group), 2),
                samples=sum(r["samples"] for r in group), max_gap_ms=max(r["max_gap_ms"] for r in group),
                peak_vram_mib=max(r["vram_peak_mib"] for r in group),
                min_win_free_mib=min(r["win_free_min_mib"] for r in group),
                median_win_cpu_pct=round(median(r["win_cpu_mean_pct"] for r in group), 2),
            )
        result[arm] = facts
    return result


def compare_fixed(output, drills):
    """Recompute hashes from a fresh B batch. Its timings never replace the published ones."""
    actual = audit_fixed(output)["runs"]
    reference = [item for item in drills if item["arm"] == "B"]
    require(len(actual) == len(reference) == len(SCHEDULE), "replay size")
    for index, (trial, original) in enumerate(zip(actual, reference), 1):
        require(trial["pass"] is True and trial["scenario"] == original["scenario"]
                and trial["run_id"] == original["run_id"], "replay checks or order")
        tag = f"{index:02d}"
        observed = {
            "handoff": read_json((output / tag / "handoff.json").read_bytes()),
            "markdown": (output / tag / "handoff.md").read_bytes().decode("utf-8"),
            "answer": read_json((output / f"{tag}-reply.json").read_bytes())["answer"],
        }
        records = rows(output / f"{tag}-receipts.jsonl")
        require(output_hash(observed, records) == original["output_sha256"], "replay content")
    return len(actual)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixed", type=Path, help="Also compare a local B output directory")
    args = parser.parse_args(argv)
    try:
        manual, drills, controls = audit()
        if args.fixed is not None:
            print(f"{compare_fixed(args.fixed, drills)} fixed-script outputs matched the published records.")
    except (OSError, KeyError, ValueError, TypeError, RecursionError, OverflowError) as exc:
        print("Cannot validate the comparison.", type(exc).__name__, file=sys.stderr)
        return 1
    print(json.dumps(dict(A=manual, **describe(drills)), indent=2))
    print(f'{len(controls)} control runs included {sum(x["l7_deny_post"] for x in controls)} verified refusals.')
    print("Offline consistency only. Live enforcement and elapsed times require independent observation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
