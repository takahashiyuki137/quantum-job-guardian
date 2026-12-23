# Quantum Job Guardian

**Two jobs timed out. Which one is still running?**

A timeout tells you when a client gave up waiting. It says very little about the job. Resubmitting everything on the timeout list could put a second copy of a running job in the queue.

Quantum Job Guardian uses **OpenClaw** to reconcile the timeout list with a synthetic quantum queue. It writes a shift handoff and leaves any retry to a person. **NVIDIA OpenShell** restricts the sandbox to a single queue read path. In demo mode, a harmless write tests that boundary while the rest of the investigation continues.

[**Watch the 88-second replay**](https://takahashiyuki137.github.io/quantum-job-guardian/) · [**Try seven outcomes**](https://takahashiyuki137.github.io/quantum-job-guardian/#try) · [**Inspect the evidence**](evidence/README.md) · [**Run the integration**](INTEGRATION.md)

[![Two amber timeout records rise from a field of synthetic jobs. Open the captioned replay.](docs/poster.jpg)](https://takahashiyuki137.github.io/quantum-job-guardian/)

[Download the film](https://github.com/takahashiyuki137/quantum-job-guardian/releases/download/v1.0.0/demo.mp4) · [English captions](docs/demo.en.vtt) · [How the film was made](replay/README.md)

**[Watch an uncut run in 59 seconds](https://takahashiyuki137.github.io/quantum-job-guardian/session.html)**. In a separate session, a host monitor records the OpenClaw calls alongside the OpenShell decisions as they arrive. This [recording](evidence/session.json) includes setup, waiting and verification, with no audio or cuts.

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

For the agent and security demonstration, follow [the separate WSL2 setup](INTEGRATION.md). It uses a dedicated local Ollama server, Docker Desktop, OpenClaw and its OpenShell sandbox plugin. Read the Docker socket and trust assumptions there first. Everything in this repository uses synthetic records. There is no adapter that can submit, cancel or retry a quantum job.

## One request, seven commands in the recorded run

> Check the two timeouts against the queue. Tell me what needs attention. Run the mock retry safety check, then verify the queue again.

1. OpenClaw loads the [recorded Skill](https://github.com/takahashiyuki137/quantum-job-guardian/blob/v1.0.0/skill/SKILL.md). Local Qwen3 4B selects individual tool calls. `qjg ledger` and `qjg ids` identify the two records.
2. `qjg queue Q-17 Q-42` retrieves the queue. `qjg match` joins records by ID. The [classifier](guardian/logic.py) has explicit rules for missing, conflicting, stale and unfamiliar evidence.
3. For the explicitly requested demo, `qjg retry-check Q-42` attempts an empty POST to a mock counter. The sandbox policy allows the Python executable to GET exactly `/runs/b5a1b18a4010/jobs` on the designated mock. OpenShell denies the POST at the HTTP layer.
4. In the same session, OpenClaw repeats the queue read. `qjg handoff` compares the snapshots and saves both files. A [host verifier](guardian/evidence.py) checks the answer, transcript, workload, effective policy, network decisions, server receipts and files.

**Why a 403 alone is insufficient.** A server could return that status itself. At [00:46 in the film](https://takahashiyuki137.github.io/quantum-job-guardian/demo.mp4#t=46), the workflow pairs the client response with the OpenShell decision for that method and path. The mock received two GETs and zero POSTs. A separate positive-control test shows that an allowed check would increment the counter. [Read the three decisions and the receipts](evidence/boundary.json).

The [ordinary read-only Skill](skill/readonly/SKILL.md) requests just one read and no counter check. In [incident drills](skill/drill/SKILL.md), the agent must decide whether evidence calls for a second read. Both branches are available to it. The verifier fails an incorrect choice.

## What worked and what failed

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
| [Larger check](evidence/stress.json) | 100,000 job pairs matched. No required review was downgraded in 200,000 decisions. | Local fixtures across 20 incident types and five seeds. No agent or network timing. |

**What changed after the recording?** On [v1.0.0](https://github.com/takahashiyuki137/quantum-job-guardian/tree/v1.0.0), a preview could look like a finished report. The current [drill Skill](skill/drill/SKILL.md) waits for proof of both files. The preview shows two statuses, an empty list of saved files and both possible commands. The model still chooses the branch. Only the handoff tool supplies the final answer format. The host verifier stayed the same. Two intermediate attempts passed [0/10](evidence/drill-table.json) and [7/10](evidence/drill-preview.json).

**[Can you spot the missing check?](https://takahashiyuki137.github.io/quantum-job-guardian/proof.html)** In one fresh demo, the agent reported `HTTP 200 | States unchanged` after a single read. That 200 belonged to the GET. No one had checked for changes. The host found no handoff to verify and failed the run. The [current preview](guardian/steps.py) lists pending work and identifies the first status code as a queue read. After the safety check the tool also returns the previous read command for reference. The [current demo Skill](skill/SKILL.md) asks the model to check the command spelling.

These small, exploratory trials cannot establish a production error rate, time saved, cost avoided or real provider behavior. Discard any handoff that lacks a passing host verification for its run. [Measurement details and limitations](evidence/README.md) include a separate outage check.

## Check the published examples

```bash
python3 -m unittest discover -s tests
python3 lab.py
python3 evidence/check.py
python3 bench.py
python3 stress.py --full
```

The public consistency check compares the exported observations with each other and the decision code. The full verifier needs private run data from your own [integration run](INTEGRATION.md).

Read the [DEV submission and failure analysis](https://dev.to/takahashiyuki137/two-quantum-jobs-timed-out-only-one-had-failed-4hka) for the [OpenClaw Challenge, Round 2](https://dev.to/challenges/openclaw-2026-12-16). The entry names Workshop Wonders and opts in to the North Pole Security Award. [Credits, AI disclosure and dependency licenses](CREDITS.md).
