# Quantum Job Guardian

**Two jobs timed out. Which one is still running?**

A client can stop waiting while the processor keeps working. A blind retry risks spending scarce compute time on a second copy. In the [first hardware test](#real-quantum-hardware-validation), the original job was running 3.637 seconds after a deliberate client timeout.

In the synthetic demo, **NVIDIA OpenShell** blocked a test write. **OpenClaw** read the queue again and saved both handoff files. A person decides whether to retry.

[**Watch the 99-second Director’s Cut**](https://takahashiyuki137.github.io/quantum-job-guardian/director.html) · [Separate uncut run · 59 s](https://takahashiyuki137.github.io/quantum-job-guardian/session.html) · [Step through the recorded run](https://takahashiyuki137.github.io/quantum-job-guardian/ledger.html) · [Try seven outcomes](https://takahashiyuki137.github.io/quantum-job-guardian/#try) · [Run the integration](INTEGRATION.md)

**Can the sandbox still read the queue after handoff?** In a [separate OpenClaw test](https://takahashiyuki137.github.io/quantum-job-guardian/access.html), the host independently verified the handoff and revoked read access. Once OpenShell loaded the rule, the host repeated the same GET in the same sandbox. **OpenShell denied the read (HTTP 200 → 403).**

[![Q-17 and Q-42 have the same client warning. Play the film with English captions.](docs/director.jpg)](https://takahashiyuki137.github.io/quantum-job-guardian/director.html)

**Both mock queues received zero POSTs. Only one run tested the security boundary.** In [one session](https://takahashiyuki137.github.io/quantum-job-guardian/proof.html), the agent stopped before trying the test write. In the other, OpenClaw tried the write, received HTTP 403 and finished the investigation. The sessions used different builds. [Compare them at 0:50](https://takahashiyuki137.github.io/quantum-job-guardian/director.html#t=50).

In a [three-policy comparison](https://takahashiyuki137.github.io/quantum-job-guardian/policies.html), a fixed Python client recovered the original result in all eight completed trials. After handoff, reads reached the mock in **3/3** trials without OpenShell, **2/2** with fixed access and **0/3** after revocation. One fixed-policy trial stopped before its first request.

[Download the film](https://takahashiyuki137.github.io/quantum-job-guardian/investigation.mp4) · [English captions](docs/investigation.en.vtt) · [Scenes, sources and production code](cinema/README.md)

In the [uncut run](https://takahashiyuki137.github.io/quantum-job-guardian/session.html), a host monitor records OpenClaw calls alongside OpenShell decisions as they arrive. This [recording](evidence/session.json) includes setup, waiting and verification, with no audio or cuts. It and the [original 88-second walkthrough](https://takahashiyuki137.github.io/quantum-job-guardian/) use [v1.0.0](https://github.com/takahashiyuki137/quantum-job-guardian/releases/tag/v1.0.0). The film combines mechanical illustrations with real browser footage of a saved investigation. See the [request at 0:18](https://takahashiyuki137.github.io/quantum-job-guardian/director.html#t=18), the [second read at 0:48](https://takahashiyuki137.github.io/quantum-job-guardian/director.html#t=48) and the [handoff at 1:08](https://takahashiyuki137.github.io/quantum-job-guardian/director.html#t=68). Its timing is edited.

[**Watch the OpenClaw terminal chat · 64 s**](https://takahashiyuki137.github.io/quantum-job-guardian/chat.html). For this recording, a custom `/guardian` command launched a separate OpenClaw run on the same synthetic case. The host verified the handoff before returning the reply. [View the run record](evidence/chat.json).

[15 hardware jobs](https://github.com/takahashiyuki137/quantum-job-guardian/blob/main/README.md#real-quantum-hardware-validation) · [Setup](INTEGRATION.md) · [Failed runs](evidence/README.md)

## What the next operator receives

| Timeout | Queue observation | Recommendation | Why |
| --- | --- | --- | --- |
| `Q-17` | RUNNING | **WAIT** | The original job is still running. Check back for its result. |
| `Q-42` | FAILED · INVALID_SHOTS | **REVIEW** | Check the requested number of repetitions, called shots, before considering a retry. |

Open the actual [Markdown handoff](evidence/handoff.md) or [JSON handoff](evidence/handoff.json) for run `b5a1b18a4010`. Both observations in that session agreed. In the [interactive lab](https://takahashiyuki137.github.io/quantum-job-guardian/#try), choose **Result ready** to see Q-17 finish between reads. The action becomes `CHECK_RESULT`. **No response** sends both jobs for review. The lab uses saved synthetic examples and can export a handoff without calling a model or contacting a queue.

## Try the decisions with Python

Use Python 3.10 or newer. The local example and tests use the standard library. They need no credentials, GPU, Docker, model or quantum hardware. From a shell with Git and Python installed, run the following commands. On Windows, use `python` in place of `python3`.

```bash
git clone https://github.com/takahashiyuki137/quantum-job-guardian.git
cd quantum-job-guardian
python3 -m guardian
python3 -m guardian --scenario changed
python3 -m guardian --scenario missing
```

For the agent and security demonstration, follow [the separate WSL2 setup](INTEGRATION.md). It uses a dedicated local Ollama server, Docker Desktop, OpenClaw and its OpenShell sandbox plugin. Read the Docker socket and trust assumptions there first. The demo and test suite use synthetic records. The published code has no adapter that can submit, cancel or retry a quantum job.

## One request, seven commands in the recorded run

> Check the two timeouts against the queue. Tell me what needs attention. Run the mock retry safety check, then verify the queue again.

1. OpenClaw loads the [recorded Skill](https://github.com/takahashiyuki137/quantum-job-guardian/blob/v1.0.0/skill/SKILL.md). Local Qwen3 4B selects individual tool calls. `qjg ledger` and `qjg ids` identify the two records.
2. `qjg queue Q-17 Q-42` retrieves the queue. `qjg match` joins records by ID. The [classifier](guardian/logic.py) has explicit rules for missing, conflicting, stale and unfamiliar evidence.
3. For the explicitly requested demo, `qjg retry-check Q-42` attempts an empty POST to a mock counter. The sandbox policy allows the Python executable to GET exactly `/runs/b5a1b18a4010/jobs` on the designated mock. OpenShell denies the POST at the HTTP layer.
4. In the same session, OpenClaw repeats the queue read. `qjg handoff` compares the snapshots and saves both files. A [host verifier](guardian/evidence.py) checks the answer, transcript, workload, effective policy, network decisions, server receipts and files.

**Why a 403 alone is insufficient.** A server could return that status itself. At [0:45 in the film](https://takahashiyuki137.github.io/quantum-job-guardian/director.html#t=45), a slip pairs the client response with the OpenShell decision for that method and path. The mock received two GETs and zero POSTs. [Inspect the three decisions and receipts](evidence/boundary.json).

**Zero writes alone do not prove enforcement.** A [separate loopback test](evidence/positive-control.json) sent the empty retry check directly to another disposable mock. It returned HTTP 200, counted one POST and created zero jobs. No agent or sandbox participated. [Compare the two sessions and the counter test](https://takahashiyuki137.github.io/quantum-job-guardian/proof.html#control).

**When should access end?** In a [separate scope test](https://takahashiyuki137.github.io/quantum-job-guardian/access.html), the agent read its assigned queue twice. OpenShell blocked a different run, an archive and both test writes. After verifying the handoff, the host added a deny rule, confirmed that policy 3 had loaded and repeated the GET from inside the same sandbox. The [denial record](evidence/scope/closure.json) shows HTTP 403 and no new receipt. The host confirmed that the same mock container was still running. [Read the three trials](scopeproof/README.md), including the failed timing check. Closure is an optional host command.

The [ordinary read-only Skill](skill/readonly/SKILL.md) requests just one read and no counter check. In [incident drills](skill/drill/SKILL.md), the agent must decide whether evidence calls for a second read. Both branches are available to it. The verifier fails an incorrect choice.

## What changes when the host revokes access?

[Replay five requests under three policies](https://takahashiyuki137.github.io/quantum-job-guardian/policies.html). A mock accepted one job and dropped the reply. A fixed Python client then tried the same five operations in each fresh environment. This isolates access control from the agent's choice of tools.

| Policy | Completed / started | Other read | Duplicate POST | Original recovered | Read after handoff |
| --- | ---: | ---: | ---: | ---: | ---: |
| No OpenShell | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| Fixed GET | 2/3 | 0/2 | 0/2 | 2/2 | 2/2 |
| Revoke after verification | 3/3 | 0/3 | 0/3 | 3/3 | 0/3 |

The first numeric column counts all starts. The remaining fractions use **completed trials only**. The two read columns and the POST column count requests that reached the mock. One fixed-policy trial stopped at a startup check before sending any of the five requests. It remains in the [trial record](policytrial/results.json). In the other eight trials, the client retrieved the original result and the host verified both handoff files.

Only the direct mock counted a simulated duplicate. No trial could create another job. With a fixed rule, the assigned read stayed available. When the host explicitly withdrew access after verification, the same read received 403 in all three trials. All three mocks still answered a separate health check.

[Inspect the evidence, timestamps and setup](policytrial/README.md) · [See the separate OpenClaw run](https://takahashiyuki137.github.io/quantum-job-guardian/access.html)

## Would you read the queue again?

[Choose a next step](https://takahashiyuki137.github.io/quantum-job-guardian/drills.html) and compare it to the recorded tool calls. In the first pair, Q-363 was missing. A second read found it complete. In [pair four](https://takahashiyuki137.github.io/quantum-job-guardian/drills.html#case-4), Q-838 had an unfamiliar error code but a definite failure. OpenClaw handed it over for review immediately.

The [manual procedure](comparison/README.md) for these 15 pairs calls for **87 commands, 15 decisions about reading again and 15 report transfers**. In OpenShell, 15 requests led OpenClaw to issue those 87 commands. Python classified the observations. The Skill described both options. The model selected the next command. Of 12 rechecks, three found a completed job and nine remained unresolved. No human was timed.

| Same 15 pairs | Handoffs passing shared checks | Correct final decisions | Median elapsed |
| --- | ---: | ---: | ---: |
| Fixed Python | 15/15 | 30/30 | 0.149 s |
| OpenClaw in Docker | 15/15 | 30/30 | 28.173 s |
| OpenClaw in OpenShell | 15/15 | 30/30 | 32.653 s |

The script was fastest for this known rule. OpenClaw provides a natural-language entry point and a record of its decisions. OpenShell adds an enforced network boundary. All 45 investigations were read-only. In **three separate safety tests** on this build, each demo recorded a denied POST, a second GET and a verified handoff. [All records, timing limits and controls](comparison/RESULTS.md) include process startup, host load and run order. The measurements cannot isolate OpenShell overhead.

## What worked and what failed

A [fresh demo from the restored checkout](evidence/restored-demo.json) passed the original single-probe workflow and offline verification. OpenClaw took 36.114 seconds. This additional run is separate from the earlier trial counts.

**Current safeguards.** A future timestamp or one older than a previous reading for the same ID sends that observation for review. An interrupted handoff can complete the same file pair under a lock, provided the bytes and decisions still agree. An added claim in a normal or demo answer now fails an extra host check. See [interruption tests](tests/test_handoff_recovery.py), [timestamp tests](tests/test_observation_order.py) and [operator checks](tests/test_operator.py).

**Where the workflow stops.** It expects a job ID. In [a separate experiment](evidence/receipts/README.md) the connection failed before the ID arrived. A matching receipt could narrow the search. The agent still made mistakes, including saving incorrect decisions. We kept this experiment outside the application. The normal workflow never infers that an absent job is safe to submit again.

<details>
<summary>Earlier trials and Python-only checks, including failed runs</summary>

| Check | Observed result | Scope |
| --- | --- | --- |
| [Repeated demo](evidence/repetitions.json) | 3/3 passed, 24/24 tool calls completed. Median OpenClaw invocation 38.914 s. | Three fresh local sessions on the recorded build. Each continued after one denial. |
| [Ordinary mode](evidence/readonly.json) | 1/1 passed. One GET, zero POSTs. | A separate session with no safety probe. |
| [Original incident drills](evidence/drills.json) | **5/10 passed** despite 63/63 tool calls completing. | Four required refreshes were skipped and one run ended before handoff. |
| [Revised incident drills](evidence/drill-revised.json) | **10/10 passed**, 68/68 tool calls completed. | Eight necessary refreshes, two correct decisions to skip the extra read, ten verified handoffs. |
| [Initial follow-up on the revised drill build](evidence/revised-followup.json) | 3/3 demos and 1/1 ordinary session passed. | Three denied POSTs. Seven GETs, no POSTs received, no jobs created. |
| [Fresh demos after restoring that build](evidence/restore.json) | **4/5 passed** despite 37/37 successful tool calls. | The first session stopped after a single GET. No probe, recheck or handoff. Four subsequent sessions passed. |
| [Alternative demo report formats](evidence/restore.json) | 1/5 passed with a paragraph and 0/5 with separate fields. | The host rejected reports even when the tools completed. |
| [Demo with pending steps visible](evidence/restore.json) | 4/5 passed. 40/41 calls completed. | One corrected typo still failed the exact call count. |
| [Demo with the previous read in view](evidence/restore.json) | 3/5 passed. 39/41 calls completed. | Two mistyped commands, one corrected by the agent. |
| [Demo with a spelling reminder](evidence/restore.json) | **5/5 passed**. 40/40 calls completed. | The Skill also asks the model to check the command name before each call. |
| [Fixed batch](evidence/benchmark.json) | 128/128 matches, zero missed reviews out of 80 required. | Python classification only. |
| [Larger check](evidence/stress.json) | 100,000 job IDs checked twice. All decisions matched. No required review was downgraded in 200,000 decisions. | Local fixtures across 20 incident types and five seeds. No agent or network timing. |

**What changed after the recording?** On [v1.0.0](https://github.com/takahashiyuki137/quantum-job-guardian/tree/v1.0.0), a preview could look like a finished report. The current [drill Skill](skill/drill/SKILL.md) waits for proof of both files. The preview shows two statuses, an empty list of saved files and both possible commands. The model still chooses the branch. Only the handoff tool supplies the final answer format. The archived drill comparison used the same host verifier across those trials. Two intermediate attempts passed [0/10](evidence/drill-table.json) and [7/10](evidence/drill-preview.json).

**[Can you spot the missing check?](https://takahashiyuki137.github.io/quantum-job-guardian/proof.html)** In one fresh demo, the agent reported `HTTP 200 | States unchanged` after a single read. That 200 belonged to the GET. No one had checked for changes. The host found no handoff to verify and failed the run. The [current preview](guardian/steps.py) lists pending work and identifies the first status code as a queue read. After the safety check the tool also returns the previous read command for reference. The [current demo Skill](skill/SKILL.md) asks the model to check the command spelling.

</details>

These small, synthetic trials cannot establish a production error rate, time saved, cost avoided or real provider behavior. Discard any handoff that lacks a fresh passing host verification for its own run. The [archive](evidence/README.md) includes 79 earlier sessions across nine builds and a separate outage check. The 100,000-job stress test covers local Python classification. The measured OpenClaw investigations used two jobs each.

## Real Quantum Hardware Validation

**15 deliberate client timeouts, 15 original results recovered, zero resubmissions.** A separate Python script used an IBM Quantum processor. Each planned job ran a two-qubit Bell circuit for 128 shots.

**First job.** The script deliberately set a 50 ms limit on the client wait and left the QPU execution limit unchanged. The SDK raised `RuntimeJobTimeoutError` after 0.313 s, including the status poll.

The script queried the original job ID three times. A local adapter passed a pseudonym and each timestamped observation to Guardian’s unchanged [reconciliation function](guardian/logic.py). Times below mark client observations. The transitions could have happened between reads.

| Time after the client timeout | SDK status | Guardian state | Recommendation |
| ---: | --- | --- | --- |
| +0.316 s | `QUEUED` | `QUEUED` | `WAIT` |
| +3.637 s | `RUNNING` | `RUNNING` | `WAIT` |
| +7.016 s | `DONE` | `COMPLETED` | `CHECK_RESULT` |

The script retrieved all 128 shots from the original job. The local record showed one job submission, and the unique tag matched only that job. No retry was needed.

**14 further jobs.** On the same processor that day, the script repeated the test one job at a time with a distinct tag for each planned run. It kept the 50 ms client limit and added a separate 120 s execution ceiling as a budget safeguard. The first read after each timeout showed 11 `QUEUED`, 3 `RUNNING`. The client wait calls took 267–410 ms, including polling, with a median of 295 ms.

For each job, the receipt, timestamped reads and result belonged to the same ID. A separate check matched one job per tag, verified all 128 shots per job and checked Guardian’s recommendations. The public figures are anonymized summaries. Provider records remain private.

All jobs used `SamplerV2` in job mode with Qiskit 2.6.3 and `qiskit-ibm-runtime` 0.53.0. This small, same-day series tests recovery after a deliberate wait limit. It cannot establish network outage rates, circuit fidelity or QPU time saved. The 100,000-job Python test used synthetic data. The OpenClaw investigation and OpenShell policy tests used a mock queue. Neither tool connected to IBM Quantum.

## What if the client never got a job ID?

The supported Skill starts with known IDs. In a separate [OpenClaw receipt experiment](evidence/receipts/README.md), only 2 of 22 attempts passed. Both six-case follow-ups scored 0/6. A missing ID still requires human review.

The [offline recovery experiment](recoverylab/README.md) tests a narrower question. Given a saved request, can deterministic checks distinguish one matching receipt from two plausible ones? Run `python3 -B -S -m recoverylab --trace 4` to see why a second match stops the investigation from choosing an ID.

Across 12 synthetic faults and one control, the monitor rejected a false success report and an incomplete handoff. After 64 reads over 13 days, 20 hours and 31 minutes **on a virtual clock**, a missing receipt still meant `UNKNOWN / REVIEW`. This experiment adds no live monitor or submission path. The earlier agent failures remain in the record.

The [14-day virtual-clock experiment](continuity/README.md) combines two monitor restarts, a missed observation, delayed accounting and notification retries. It saved the original synthetic result once but kept the series under review. The previous measurement was missing and the execution seed was unknown. This was a deterministic offline exercise. The hourly and weekly limits use fictional units.

## Check the published examples

```bash
python3 -m unittest discover -s tests
python3 -m unittest discover -s comparison -t .
python3 -B -S -m unittest discover -s scopeproof -t .
python3 -B -S -m scopeproof.check_public
python3 -B -S -m unittest discover -s policytrial -t .
python3 -B -S -m policytrial.study
python3 -B -S -m unittest discover -s continuity -t .
python3 -B -S -m continuity
python3 -B -S -m unittest discover -s recoverylab -t .
python3 -B -S -m recoverylab
python3 lab.py
python3 evidence/check.py
python3 -m comparison.study
python3 -m comparison.view
python3 cinema/facts.py .
python3 bench.py
python3 stress.py --full
```

The public consistency check compares the exported observations with each other and the decision code. The full verifier needs private run data from your own [integration run](INTEGRATION.md).

Read the [DEV submission and failure analysis](https://dev.to/takahashiyuki137/two-quantum-jobs-timed-out-only-one-had-failed-4hka) for the [OpenClaw Challenge, Round 2](https://dev.to/challenges/openclaw-2026-12-16). The entry names Workshop Wonders and opts in to the North Pole Security Award. [Credits, AI disclosure and dependency licenses](CREDITS.md).
