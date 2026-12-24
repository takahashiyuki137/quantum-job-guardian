# Staged synthetic timeout pilots

## Pilot results

**0 of 6 attempts passed twice.** Each row groups batches with the same source fingerprint.

| Batch | Source SHA-256 prefix | Passed twice | Passed twice by case |
| --- | --- | ---: | --- |
| N01, N02 | `e647a10110f66eb0` | 0/6 | linked 0/1, missing 0/1, conflict 0/1, duplicate 0/1, failed 0/1, unlisted 0/1 |

Exactly one first decision was recorded in 1 of 6 parsed or attempted trials. A recorded decision alone does not establish correctness.

- **Stopped before a successful handoff (6)** — N01.01 linked, N01.02 missing, N01.03 conflict, N02.01 duplicate, N02.02 failed, N02.03 unlisted.

## How to read the counts

A pass requires a successful run and a separate successful offline verification of the same evidence. Both commands must report `OPENSHELL PASS` and `TRACE PASS` for the same trial. The two summaries must agree. The model must commit the first decision before inspecting the second job and repeat it in the handoff. Each passing trial records one GET, zero POSTs and zero new mock jobs.

A saved handoff can still contain a wrong decision. Failure labels describe the available observations. The ledger summarizes the original checks and keeps the private evidence local. These small synthetic batches cannot establish a production success rate or provider acceptance.
