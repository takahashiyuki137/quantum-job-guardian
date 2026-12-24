# Literal command pilots L01 and L02

## Pilot results

**0 of 6 attempts passed twice.** Each case was scheduled once.

| Batch | Source SHA-256 prefix | Passed twice | Passed twice by case |
| --- | --- | ---: | --- |
| L01 | `4bb4f7f911c5de0b` | 0/3 | linked 0/1, missing 0/1, conflict 0/1 |
| L02 | `4bb4f7f911c5de0b` | 0/3 | duplicate 0/1, failed 0/1, unlisted 0/1 |

Exactly one first decision was recorded in 6 of 6 attempted trials. A recorded decision alone does not establish correctness.

- **Stopped before a successful handoff (3)** — L01.03 conflict, L02.02 failed, L02.03 unlisted.
- **Other run failure (3)** — L01.01 linked, L01.02 missing, L02.01 duplicate.

## How to read the counts

A pass requires a successful run and a separate successful offline verification of the same evidence. Both commands must report `OPENSHELL PASS` and `TRACE PASS` for the same trial. The two summaries must agree. The model must commit the first decision before inspecting the second job and repeat it in the handoff. Each passing trial records one GET, zero POSTs and zero new mock jobs.

A saved handoff can still contain a wrong decision. Failure labels describe the available observations. The ledger summarizes the original checks and keeps the private evidence local. These small synthetic batches cannot establish a production success rate or provider acceptance.
