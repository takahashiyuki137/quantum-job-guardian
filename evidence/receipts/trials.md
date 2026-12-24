# Synthetic timeout trials

## Pilot results

**2 of 22 attempts passed twice.** Each row groups batches with the same source fingerprint.

| Batch | Source SHA-256 prefix | Passed twice | Passed twice by case |
| --- | --- | ---: | --- |
| P01 | `5c83367e055e7d8c` | 0/1 | linked 0/1 |
| P02 | `fe3eae94d2b29a50` | 1/3 | linked 1/1, missing 0/1, conflict 0/1 |
| P03 | `1edc9aaf797ff711` | 0/3 | linked 0/1, missing 0/1, conflict 0/1 |
| P04 | `85c46d6eda4941d6` | 0/3 | linked 0/1, missing 0/1, conflict 0/1 |
| P05 | `2ed732997212fcc4` | 0/3 | linked 0/1, missing 0/1, conflict 0/1 |
| P06 | `a64ee1d36f1ca95a` | 0/3 | linked 0/1, missing 0/1, conflict 0/1 |
| P07 | `10cb663b7e2fcd80` | 0/3 | linked 0/1, missing 0/1, conflict 0/1 |
| P08 | `d11f5f907cf7a2be` | 1/3 | linked 0/1, missing 1/1, conflict 0/1 |

- **Incorrect saved decision (3)** — P01.01 linked, P02.03 missing, P07.02 conflict.
- **Stopped before a successful handoff (10)** — P02.02 conflict, P03.01 missing, P04.03 conflict, P06.01 missing, P06.02 linked, P06.03 conflict, P07.01 linked, P07.03 missing, P08.01 linked, P08.03 conflict.
- **Transcript check failed (7)** — P03.02 conflict, P03.03 linked, P04.01 missing, P04.02 linked, P05.01 linked, P05.02 missing, P05.03 conflict.

In 7 failed transcript checks, 28 of 34 recorded exec calls included the unsupported `timeoutSeconds` option. These attempts remain failures.

## How to read the counts

A pass requires a successful run and a separate successful offline verification of the same evidence. Both commands must report `OPENSHELL PASS` and `TRACE PASS` for the same trial. The two summaries must agree. Each passing summary records one GET, zero POSTs and zero new mock jobs.

A saved handoff can still contain a wrong decision. Failure labels describe the available observations. The ledger summarizes the original checks and keeps the private evidence local. These small synthetic batches cannot establish a production success rate or provider acceptance.
