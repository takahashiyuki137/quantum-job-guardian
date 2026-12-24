# If the client never received a job ID

**Keep this investigation experimental.** The main workflow starts with two known job IDs. It can handle a *missing queue row* for one of them. Losing the ID itself creates a different problem. The request might have reached the service even when its response never came back.

In this local experiment, one synthetic timeout carried only a client request ID. The other had a job ID. OpenClaw received a sanitized snapshot through one permitted GET in an OpenShell sandbox. It could inspect the snapshot with different read-only tools. A receipt lookup was local to the snapshot. Further lookups did not send additional network requests.

| Evidence for the first request | Required next step |
| --- | --- |
| Exactly one receipt | Check the queue entry for the linked job. |
| No receipt | Keep UNKNOWN / REVIEW. Never assume the request failed. |
| Conflicting or duplicate receipts | Preserve the ambiguity and require review. |

The known job posed a separate choice. Check the result record for a fresh completion, or inspect execution history for a stale reading. A missing result record still needs review. The language model supplied both status/action pairs. Python counted receipts, validated arguments and wrote the selected handoff. The independent host compared the lookup sequence, decisions, both files and policy observations against the fixture.

## First series

**2 of 22 attempts** passed the run and a separate verification across eight development builds. That counts two attempted investigations, each checked twice. Ten stopped before a successful handoff, seven failed transcript checks and three saved incorrect decisions. The test kept all 20 failures.

* In P02.01 the agent read the incident, receipt, queue and result. It correctly reported RUNNING / WAIT and COMPLETED / CHECK_RESULT.
* In P08.02 it read the incident, receipt and result. With no receipt, it skipped the unbound queue lookup and reported UNKNOWN / REVIEW for that request. It found the known job’s completion.
* No conflicting-receipt case passed this series. The presence of an output file is insufficient evidence for using it.

[Breakdown by build](trials.md) · [All attempted cases](trials.json)

## Two follow-ups

Could the agent keep track of two decisions if it committed the first one before working on the second? We tried the same six synthetic cases in the same order with two presentations. Both required the agent to repeat the first decision exactly in the handoff. Each pass required a correct lookup sequence, both files, the exact final answer, the network checks and a successful second verification. The cases were known during development.

| Presentation | Recorded one first decision | Saved a handoff | Verified end to end |
| --- | ---: | ---: | ---: |
| [Staged commands](staged.md) · [6 attempts](staged.json) | 1/6 | 0/6 | 0/6 |
| [Complete commands to choose from](literal.md) · [6 attempts](literal.json) | 6/6 | 3/6 | 0/6 |

The second presentation supplied complete commands with the visible IDs. The tools, cases and scorer were unchanged. A recorded decision could still be wrong. In L01.01 the model saved RUNNING / WAIT without reading the linked queue entry. In L01.02 and L02.01 the host rejected the final answer even though files were saved. The other three attempts lacked a successful save. The `issues` list in each JSON row covers parsed tool activity. An empty list cannot certify the final answer.

We kept the follow-ups separate from the first series because the required steps changed. We left all three experiments out of the supported workflow. If there is no reliable job ID, preserve the client request ID for a person to reconcile before any retry.

## Limits

The read sequences distinguish tool choices from network calls. The examples are small development batches. No provider, paid inference, real job submission or actual recovery was involved. These results are separate from the [15 paired read-only drills](../../comparison/RESULTS.md). The public projections omit the experimental runtime, private transcripts and host records. They support checking the counts. They cannot replay the original live checks or certify provider acceptance.
