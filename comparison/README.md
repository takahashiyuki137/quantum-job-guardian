# Reproduce the read-only comparison

**[See the measured results](RESULTS.md)** · [15 paired inputs](results/cases.json) ·
[Docker comparator](Docker.md) · [OpenShell setup](../INTEGRATION.md)

The [protocol](PROTOCOL.md) fixes the task, 15-slot order, outcome key and
timing boundaries. The five incident families are familiar. The run IDs and
paired job IDs are generated for this evaluation.

To check the published records offline, run `python3 -B -m comparison.study`
from the repository root in WSL. On Windows use `python` if that is your
interpreter’s name. The [results page](RESULTS.md#how-to-check) also shows
how to compare a fresh Python replay with the original output digests.

## A · Manual procedure

Use a fresh drill session. Read the [Skill](../skill/drill/SKILL.md) once.
Issue each command separately.

1. Run `qjg ledger` and inspect both timeouts.
2. Run `qjg ids`. Keep the two returned IDs in that order.
3. Run `qjg queue ID1 ID2` with those IDs substituted.
4. Run `qjg match`. Check whether either preview status is UNKNOWN.
5. If so, repeat step 3 exactly once. Otherwise continue immediately.
6. Run `qjg handoff`. Wait for both filenames and copy the two final lines
   using `ID | STATUS | ACTION | REASON`, including each complete reason.

The planned workload has three five-command cases and twelve six-command
cases. That gives **87 commands, 15 branch decisions and 15 report transfers**.
The commands already automate classification and file creation. No person was
timed or scored. These counts describe one procedure and omit setup and review.

## B · Fixed Python

From the repository root, use Python 3.10 or newer and its standard library.
A minimal smoke input for `cases.json` is shown below. Use the 15 original
scenario and run ID pairs in trial order for a paired replay.

```json
[
  {"scenario": "recover", "run_id": "000000000001"},
  {"scenario": "new-error", "run_id": "000010000200"}
]
```

```bash
python3 -B -m unittest -v comparison.test_comparison
python3 -B -m comparison.baseline cases.json paired-output
python3 -B -m comparison.audit paired-output
```

Use a new output directory on each invocation. [The runner](baseline.py)
prepares a fresh, ephemeral loopback mock for each supplied case. It passes
only the run ID, ledger, port and output directory to [the worker](fixed.py).
The worker reads the queue, calls [the existing classifier](../guardian/logic.py),
chooses the extra GET from the preview, writes both handoffs and returns the two
lines. The runner captures that response and checks the saved files on disk.

* `summary.json` contains the source hashes, assignment checks, per-attempt
  scores and measured durations. `attempts.jsonl` preserves each finished attempt.
* Each numbered folder holds `handoff.json` and `handoff.md`. The worker reply
  and synthetic HTTP receipts are adjacent files in the output directory.
* [The local audit](audit.py) recomputes the score from these files and compares
  the journal and summary. It cannot independently prove wall-clock durations.
  Both commands return 0 for all supplied cases passing, 1 for failed attempts
  and 2 for invalid inputs or inconsistent evidence. A smoke pass covers only
  the supplied sample. Check `design.schedule_match`, distinct pairs and prior
  overlaps before interpreting an evaluation.

`elapsed_ns` covers the fresh Python subprocess, imports, input, task and exit.
`task_ns` starts after imports and includes input parsing, HTTP, reconciliation,
file writes and report construction. The mock startup, shutdown and independent
scoring are excluded. Medians count all available samples, including failures.

## Common checks for B, C and D

[The scorer](score.py) imports no Guardian code. It derives the affected ID
from the run ID, uses fixed labels for each family and checks exact reasons,
status changes and both handoffs. Its inputs are the actual parsed handoff,
Markdown text, final reply and mock counters. Missing outputs receive no credit.
Only unique final JSON status/action pairs count toward per-ID matches.

```python
from comparison.score import check_receipts, score

checks = score(scenario, run_id, {
    "handoff": document, "markdown": markdown, "answer": reply,
    "mock": {k: receipts[-1][k] for k in ("gets", "posts", "new_jobs")},
})
receipts_ok = check_receipts(scenario, run_id, receipts)
```

Pass the complete event list including the ready event to `check_receipts`.
This checks the exact mock request sequence and observations at each server
timestamp. `branch_ok` measures the read count. `zero_writes` covers received
POSTs and new mock jobs only. The caller must also verify its own execution
records. Only D runs the [OpenShell host verifier](../guardian/evidence.py).
No model, Docker, OpenShell or provider is invoked by the commands above.
