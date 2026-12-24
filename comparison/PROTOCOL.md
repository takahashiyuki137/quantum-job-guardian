# Paired read-only drills

This plan defines the comparison before measurement. The task is the existing
[drill request](../guardian/control.py) with the [drill instructions](../skill/drill/SKILL.md).
All data are synthetic. There is no quantum provider, retry or safety probe.

> Investigate both timeouts. Use one extra read only if a state is unknown.
> Save both handoff files and return the two final decisions in the skill's format.

## Assignment

Use these 15 slots in order. Each block rotates the original order by two.

| Block | 1 | 2 | 3 | 4 | 5 |
| --- | --- | --- | --- | --- | --- |
| 1 | recover | conflict | unfamiliar | new-error | stale |
| 2 | unfamiliar | new-error | stale | recover | conflict |
| 3 | stale | recover | conflict | unfamiliar | new-error |

D creates each fresh run ID with the ordinary `secrets.token_hex(6)` call.
The schedule and selection rule are fixed in advance. Actual IDs become known
at setup. Preserve the first attempts, including failures. Record any missing
slot, repeated ID or repeated pair explicitly. Do not replace a bad result.
List pilots and technical reruns separately. Check uniqueness within these slots
and against the four published drill series. No claim covers unpublished history.
These are new ID variants of five familiar incident families.

Run B and C separately on D's same `(scenario, run_id)`, including failed D
attempts with an available ID. Start a fresh mock, ledger and output directory
for every measured run. Queue observations use each run's own clock. The same
fixture rule generates the order, states and relative ages. The scenario name
and answer key stay outside the task input.

## Four procedures

* **A, manual procedure.** A person following the instructions would issue
  `qjg ledger`, `qjg ids`, `qjg queue ID1 ID2`, `qjg match`, optionally repeat
  that identical queue command once, then issue `qjg handoff`. Use both IDs
  in the order returned by `ids`. Inspect both preview statuses for one branch
  decision. After both filenames appear, copy the two final rows as one report.
  Count five or six commands, one branch decision and one report transfer per
  slot. Reading instructions, setup and any subsequent review are outside the
  count. No human trial, human duration, error rate or labor savings is inferred.
* **B, fixed Python.** Run a fresh standard-library Python process against the
  same mock over loopback. Call `guardian.logic` directly. Refresh if either
  preview state is UNKNOWN. Write both files and return the two lines. There
  are no model calls, sleeps or simulated human delays.
* **C, OpenClaw with Docker.** Use the same local Qwen3 model, request, drill
  Skill and tool sequence in a native Docker sandbox on its own internal
  network, without OpenShell. Check the actual tool calls and mock receipts.
* **D, OpenClaw with NVIDIA OpenShell.** Use the existing integration and its
  full host verifier. Check the actual tool calls, receipts, effective policy
  and network decisions. Only D is eligible for an OpenShell verification.

## Answer key and scoring

The affected ID is the first ledger entry. The other is always QUEUED / WAIT.
Sort the two IDs for output. A refresh is due only if a preview is UNKNOWN.
There is never a third read. The 301-second-old observation is stale.

| Family | Affected ID on first read | Final status | Final action | GETs |
| --- | --- | --- | --- | ---: |
| recover | UNKNOWN, missing | COMPLETED | CHECK_RESULT | 2 |
| conflict | UNKNOWN, conflicting | UNKNOWN | REVIEW | 2 |
| unfamiliar | UNKNOWN, unrecognized | UNKNOWN | REVIEW | 2 |
| new-error | FAILED, unmapped fault | FAILED | REVIEW | 1 |
| stale | UNKNOWN, expired | UNKNOWN | REVIEW | 2 |

Score each measured attempt against this independent key. Require the exact
parsed JSON handoff, including both reads' decisions, change and fixed reasons,
the exact Markdown handoff, and two final ID / status / action / reason rows in
the existing verifier's pipe-delimited format. Check the number of received
GETs, zero POSTs and zero new jobs. Validate the upstream receipts separately,
including method, target, sequence, time-relative contents and counters.
Record each arm's execution checks separately. A shared score alone cannot
establish how the tools were called or where a network policy was enforced.

Report complete passes per attempt and unique correct final JSON status/action
pairs per expected ID. Missing and duplicate decisions fail the affected ID.
A required REVIEW missing, duplicated or assigned a different action counts
as missed. Across all 15 slots the targets are 30 final decisions, 12 required
reviews, 12 refreshes, three single reads and 27 GETs per automated arm.
Show unavailable evidence explicitly. Keep failures in the denominator.

## Timing

Use elapsed wall time per invocation, with a median and individual observations.
For B measure from launching a fresh Python worker through its exit and output
capture, plus a separate in-worker duration for the task itself. For C and D
measure the OpenClaw invocation. Exclude external fixture and profile setup,
post-run verification and cleanup. Report the available sample size and retain
failed timings. A has no observed time. Environments, startup costs, execution
order and cache state differ. Durations are descriptive. They cannot isolate
OpenShell overhead, establish a production rate or quantify human time saved.
