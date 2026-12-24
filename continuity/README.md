# Can the monitor keep collecting evidence while new work is on hold?

One fictional job returns **128 shots**. Its execution record lacks a seed. The previous observation in the series is missing, and the next one belongs to another calibration period. The monitor saves the available counts and rejects a report claiming that all conditions match.

This is one deterministic, offline scenario. Fourteen days pass on a virtual clock. The [twelve individual fault drills](../recoverylab/README.md) are separate. This scenario combines failures across two monitor restarts and tests whether a hold survives while safe reads, local storage and notification delivery continue. No agent, network, quantum hardware, real usage meter or wall-clock endurance test participates.

## Reproduce it

Run from the repository root with Python 3.10 or newer. The standard library is sufficient. The program creates and removes a scratch directory under this package.

```sh
python -B -S -m continuity
python -B -S -m unittest discover -s continuity -t .
python -B -S -m continuity --trace
python -B -S -m continuity --hour-percent 21
```

The default compares the [saved summary](results.json) byte for byte and fails on a difference. The [tests](test_study.py) independently specify the expected times, states, amounts and rejection cases. Use `--trace` for all 62 reads. An alternative hourly percentage prints a new calculation and leaves the reference file untouched. Values from 1 through 100 are supported.

## What survives the interruption

| Virtual time from the start | Observation and decision |
| --- | --- |
| 0 | Q-802 is running. Both usage limits trigger. The local inbox records one review notice. Its acknowledgment is lost. |
| 60 and 180 seconds | The first restart recovers the next due time. Two reads have no response. Both yield `UNKNOWN / REVIEW`. The second delivery at 60 seconds is acknowledged without creating another inbox entry. |
| 420 seconds | The existing result arrives. The monitor saves the sample once. Later reads must match it byte for byte. A provisional zero keeps 12 units reserved. |
| 1 day | The second restart restores nine reads. A read due at second 30,660 runs once at second 86,400. The 20-hour gap between heartbeats remains flagged. |
| 3 days | The older 68 units leave the seven-day window. The recent 20 units remain. |
| 603,000 seconds to 7 days | The recent 20 units leave the seven-day window at second 603,000. The first read after that boundary is at second 604,800 (day 7). The hold remains. |
| 14 days | A final 15 units replace the reserve of 12. The overrun needs review. The queue still says `COMPLETED / CHECK_RESULT`. The time series stays under review. |

There were 317 simulated heartbeats. At every read the policy evaluates two hypothetical proposals. All 62 repeat probes return `DUPLICATE` and all 62 fresh probes return `HOLD`. These are policy decisions. The code has no command to submit, cancel, approve or retry a job. A clean proposal can reach only `HUMAN_REVIEW`.

## Reading the two limits

Both windows use execution time in `(now - duration, now]`. All quantities are fictional. The example uses two independent policies.

* **Hourly rate.** A prior job consumed 20 units 30 minutes before the start. The threshold is 20% of an assumed hourly allocation of 100 units. The policy holds when confirmed use reaches or exceeds the threshold. The prior job leaves the window at second 1,800. The next read is at second 1,860. With `--hour-percent 21` this rate flag never appears, and the weekly limit still holds new work.
* **Seven-day budget.** The opening balance contains 68 confirmed units from four days earlier and the recent 20. The new job has an estimate of 7 and a reserve of 12. Confirmed usage plus the reserve reaches the 100-unit limit. The late settlement belongs to second zero. At day 14 the job has a final charge of 15 and contributes zero to both current windows. Neither running duration nor an estimate counts as a charge.

`active` lists the current threshold crossings. `flags` retains unresolved risks across restarts. An operator would need to review them before any new request.

## What the evidence proves

The [scenario](study.py) uses the [existing journal and receipt checks](../recoverylab/watch.py), [queue classifier](../guardian/logic.py) and [local inbox](../recoverylab/drills.py). The checkpoint binds the plan and ordered observations. The consumer replays them, compares each accepted capture with the saved sample and checks the complete report. It accepts the evidence-based report and rejects a second one that conceals the missing seed and predecessor.

The ticket requested seed 37. The execution record retains `null`. The comparison also covers calibration, initial state, shots, circuit, device, compiler and runtime versions, physical layout, request, sequence and sampling time. Sample 1 was due at second −60. A later sample at second 60 cannot fill that slot, even if it has 128 shots. A result can be available for inspection without establishing scientific acceptance.

## Separate trials still needed before deployment

| Area | Proposed trial and acceptance condition |
| --- | --- |
| Monitoring | Run a supervised multi-week test in real time. Independently record outages, missed heartbeats and recovery latency. |
| Checkpoints | Interrupt storage writes and fence competing writers. Require recovery from protected records or an explicit stop on ambiguity. |
| Notifications | Against a test receiver, lose acknowledgments and exhaust retries. Require a stable delivery ID and escalation for an unacknowledged alert. |
| Identity and duplicates | Exercise authenticated, paginated receipt searches with concurrent requests. Require one complete match and reject conflicting identities or conditions. |
| Accounting | Replay independently reconciled charges, late corrections and changing allocations. Require agreement with the authoritative statement and every boundary decision. |
| Holds and reporting | Test an independently enforced write restriction, authorized reads and a separate report verifier. Require evidence of each allowed read and each rejected write or false claim. |
| Scientific provenance | Check original timestamped records across calibrations, missing metadata and dependent samples. Require explicit gaps and independent scientific review. |

The local exercise assumes one writer and trusted storage. Restart means discarding monitor state and replaying the files. The verifier shares the decision code. These results establish no production uptime, delivery guarantee, external enforcement, billing accuracy or hardware reproducibility.
