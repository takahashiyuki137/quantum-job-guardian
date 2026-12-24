# Deciding whether a recovered result belongs in an experiment

**Design notes for a future operator.** The [offline experiment](README.md) exercises a subset with fictional observations. The published workflow has no provider credentials, submission command, background service or live budget controller.

A queue can prove that work finished. A researcher still needs to decide whether the result belongs to the intended experiment. Record that decision separately. A missing receipt, a fresh completion with missing output and a valid result from a different calibration period need different follow-up.

## Preserve the intended experiment

Before a request leaves a trusted host, durably store its experiment ID, client request ID, creation time and immutable plan. Keep the circuit and compiled representation, requested shots, seed, initial state, compiler and runtime versions, target, physical layout, planned order and permitted calibration window. Keep the source of each field and mark unavailable values explicitly. Do not fill a missing observed value from the plan.

Append receipt, provider job ID, remote state, results, accounting and review decisions as separate records. Retain the original observation time and the local retrieval time. A replay has its own clock. A delayed response cannot replace a newer observation. An operator correcting an error appends a correction with its reason and a reference to the earlier record.

| Evidence after reconnection | Next safe read or action |
| --- | --- |
| Intent exists but no acknowledgment survived | Search only the assigned request and time range. A local send marker cannot prove remote acceptance. |
| Search is incomplete or has no candidate | Keep the original request under review. Read again within a bounded schedule. Never infer failure from silence. |
| One receipt matches the request, target and conditions | Bind the job ID once and recheck that job. Preserve the receipt and the response. |
| Multiple receipts, identity mismatch or contradictory terminal states | Stop new work and escalate. Do not pick a winner by row order or by the most recent timestamp. |
| Completed with no result, wrong shot count or conflicting error | Hold the result. Retrieve only the original output and check its provenance. |
| Result and execution record agree | Mark the artifact available for scientific review. Billing and monitoring warnings can still be open. |

Compare experimental conditions across days and calibration periods. Report seed and layout variation, execution order, drift and missing data. Keep simulator output separate from hardware measurements. Repeated shots in one run do not establish stability across days. When observations share a device or time window, examine temporal dependence before treating them as independent replicates.

## Keep reads available during a hold

A trusted host would own an append-only journal, a protected checkpoint and a single active writer. After a restart it would replay the journal, check its integrity, renew the read lease and fetch a fresh observation. Retry transient **reads** with capped exponential backoff and jitter. Record the attempt count and next due time. Escalate after repeated failures. For longer gaps, issue one due read and check freshness before resuming a schedule. No timer authorizes a new submission.

The host would track the last monitor heartbeat independently of job state. Queue notifications locally with stable delivery IDs and acknowledge them separately. Retry unacknowledged notifications within a limit. If delivery still fails, preserve that failure for an independent supervisor. Neither a sent notification nor the model’s answer proves a handoff. Reconcile the saved files, receipt set, policy, tool trace and original result before accepting a report.

## Account for work that has not settled

Keep the allocation, estimate, outstanding reserve, provider-confirmed usage and publication delay distinct. For each configured rolling window, compute remaining capacity from the allocation minus confirmed in-window usage and unresolved reservations. Replace a reservation with the matching settled amount atomically. Account by execution window even when the report arrives late. Preserve the correction in the historical ledger. A provisional zero leaves the reservation open. Time spent in `RUNNING` is a status duration and cannot establish usage.

An optional hourly target can limit how much work an operator may propose. Pause new work when the recent consumption rate is unexpectedly high, a reserve cannot be covered, identity is uncertain, authentication fails or a result conflicts. Continue authorized reads, result collection, metering and logging where safe. A person must resolve the hold and explicitly approve any new request with its own recorded intent.

Python enforces identity, accounting and the stop conditions. OpenClaw can choose among permitted evidence sources, explain uncertainty and prepare a handoff. OpenShell restricts the available operations. Neither a model nor a timeout can change shots, circuit, layout or backend and try again.

## What remains untested

The local replay exercises process restart, bounded polling, delayed metering, a simulated inbox and verification of saved outputs. It cannot establish endurance over weeks, the correctness of a provider’s accounting, resistance to tampering with trusted storage, exactly-once delivery across systems or scientific reproducibility on real hardware. Those require independent trials before deployment.
