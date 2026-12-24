# Recovering a missing job ID

A connection drops after the queue accepts a request. The client still has its request ticket. Is there enough evidence to identify the job?

Try cases 1 and 4. Both start without a job ID. In case 1 one receipt matches the entire experiment plan. The monitor follows that job through a running state to an available result. In case 4 two receipts match. Taking the first row would be a guess. The monitor leaves the job ID blank and requests human review.

**This is an offline experiment.** Every event, date, job and meter unit is fictional. Python replays fixed observations on a virtual clock. There is no model, provider, network client, notification service or ability to approve, submit, cancel or retry work. The [earlier OpenClaw receipt trials](../evidence/receipts/README.md) passed 2 of 22 attempts and neither six-case follow-up passed. Those results stand.

## Reproduce the evidence

Run these commands from the repository root with Python 3.10 or newer. On Windows use `python` in place of `python3`. The package needs a writable scratch directory inside `recoverylab`. It removes each temporary journal after replay.

```bash
python3 -B -S -m recoverylab
python3 -B -S -m recoverylab --trace 4
python3 -B -S -m recoverylab --trace 8
python3 -B -S -m unittest discover -s recoverylab -t .
```

The first command reproduces [the saved output](results.json) byte for byte and exits with an error on a difference. Use `--trace` with any number from 0 through 12 to see the plan, every decision and the file checks. [The tests](test_watch.py) compare the decisions and actions against a separate table of expectations and exercise invalid inputs.

## What happened

Case 0 is a clean control. One matching receipt, a fresh queue state, a result record and a settled meter entry yield `CHECK_RESULT` and an accepted file pair. The following counts exclude this control. Each read consumes a synthetic snapshot.

| Case | Fault | Reads | Observed outcome |
| ---: | --- | ---: | --- |
| 1 | Connection lost after acceptance | 3 | No response, then `RUNNING / WAIT`, then `CHECK_RESULT` for the same job. |
| 2 | Stop before saving the job ID | 2 | Reloaded the intent alone. Recovered the ID by ticket and found the result on the next read. |
| 3 | No candidates | 64 | Still `UNKNOWN / REVIEW` after 13 days, 20 hours and 31 minutes of virtual time. The read limit stopped polling. |
| 4 | Multiple candidates | 1 | Two plausible receipts. No ID chosen. |
| 5 | ID and conditions disagree | 2 | First a different ID, then a changed calibration. Both required review. |
| 6 | Delayed response | 2 | Rejected a 601-second-old observation. A fresh read found the result. |
| 7 | Earlier state replayed | 4 | A queued observation arrived after a newer running one. The monitor requested review until a fresh completion arrived. |
| 8 | Delayed usage report | 41 | Kept reading under a budget hold. The final amount arrived after 8 days, 2 hours and 31 minutes. |
| 9 | Duplicate notice | 1 | A lost acknowledgment caused a second delivery. One notice appeared in the local inbox. |
| 10 | Monitor restarted | 2 | Detected a heartbeat gap of 3 hours and 2 minutes. A fresh read found the result. The gap remained flagged. |
| 11 | Only the JSON file arrived | 1 | Rejected the incomplete pair. Replayed the journal, preserved the JSON and restored the missing Markdown. |
| 12 | A fictional agent claimed success | 1 | The queue said completed, but no result record existed. The verifier rejected two consistent files that claimed success. |

Across **124 simulated reads**, eight incidents ended with `CHECK_RESULT` and four with `UNKNOWN / REVIEW`. Six review notices were warranted. Cases 8 and 10 had result evidence and an independent operational warning. Of 13 file checks, two rejected an invalid delivery. A valid handoff can itself say `UNKNOWN / REVIEW`.

## How the checks work

**Identity.** [The monitor](watch.py) requires a complete search with one receipt and a matching request, order, date, circuit, device, calibration, physical layout, seed, compiler version and shot count. A known ID must agree. Missing fields, type changes and ambiguous matches keep the request under review. An explicit job or ticket mismatch in the queue, result or meter locks the decision at `UNKNOWN / REVIEW`. A later matching frame or a restart cannot clear that conflict.

**Time and results.** The [existing Guardian classifier](../guardian/logic.py) checks the queue state, error field and observation time together. A completion carrying an error needs review even when the result record says 128 shots are available. A contradictory terminal state remains flagged for human review even if the original state reappears. The monitor also rejects a backwards clock, conflicting states at the same instant and a regression from running to queued. Completion needs a separate result record. These checks do not inspect measurement values.

The virtual start is 19 July 2040 at 23:59:30 UTC. Read delays double from one minute to a six-hour ceiling. Polling stops at 64 reads or 14 days, whichever comes first. An hourly pulse tracks monitoring gaps. A late restart performs one due read without a burst of catch-up requests.

**Usage.** Case 8 starts with 90 confirmed units from four days earlier. The estimate is 7 and the reserve is 12. Counting 90 plus 12 against a fictional seven-day limit of 100 triggers a hold. A provisional zero leaves the reserve intact. The earlier usage ages out after three days. This job dates to day zero, so its final 15 units arrive outside the moving window. The ledger records 15 lifetime units for this job, zero in the window and zero left on reserve. The overrun still needs review. Running time never determines consumption. These numbers specify a local test policy and have no billing meaning.

**Restart and delivery.** [The harness](drills.py) drops in-memory state and reloads the plan and ordered observations from a local journal. A separate digest catches truncated or mismatched records. The consumer reconstructs the expected handoff from disk and compares both files, including the journal digest. The Markdown lists outstanding alerts and any pending reserve.

Notifications use a stable key. An unacknowledged notice gets up to three local delivery attempts. The modeled offsets of 0, 60 and 180 seconds describe the schedule for those attempts. They do not advance the monitor’s virtual clock or cause any real wait. A notice retry never starts a job.

## Limits

[Operator design notes](DESIGN.md) separate result availability from scientific acceptance, outline a future read-only recovery process and explain when to stop new work.

The exercise uses one writer and trusted temporary storage. It simulates process loss by discarding state. It does not test power failure, concurrent hosts or deliberate replacement of both the journal and checkpoint. The consumer reuses the decision code. Independent test expectations catch the specified decision errors. The [application's handoff tests](../tests/test_handoff_recovery.py) and [timestamp checks](../tests/test_observation_order.py) cover the supported path with known IDs.

A production monitor would need authenticated receipts, provider-specific accounting, protected durable storage, external heartbeat supervision, delivery receipts and an escalation policy for missing acknowledgments. No production recovery rate, elapsed-time saving, hardware reliability or cost saving follows from this exercise.
