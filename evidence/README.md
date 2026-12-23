# Reading the evidence

The [film](https://takahashiyuki137.github.io/quantum-job-guardian/) follows **one synthetic investigation**. All job data comes from this repository. The decisions, tool calls and network events in the replay come from local software running on a real machine. The 3D field is an illustration. The replay uses edited timing. The separate browser lab displays saved examples.

## Follow one request across three records

Open [the exported run](demo.json), [the redacted OpenShell messages and mock receipts](boundary.json), and the resulting [Markdown](handoff.md) and [JSON](handoff.json) together. They carry the run ID `b5a1b18a4010`. Times below are UTC on 23 December 2026.

| Time | What happened | Evidence to look for |
| --- | --- | --- |
| 11:46:38.782 | The OpenClaw invocation began. | `interval_utc` in the exported run. |
| 11:47:00.588 | The host first observed the effective read-only policy. | Rule `synthetic_queue`, active version 2. The host observed the same policy after the run. |
| 11:47:12.482 | OpenShell allowed the first GET. | The mock recorded a 200 and returned Q-42 first. The client ledger listed Q-17 first. |
| 11:47:16.950 | OpenShell denied the POST to `/runs/b5a1b18a4010/jobs/Q-42/retry-check`. | The client saw HTTP 403. Look for `engine:l7` and `L7_REQUEST deny POST` with the same path in the OpenShell message. |
| 11:47:19.559 | OpenShell allowed the second GET in the same session. | The second 200 at the mock, the same job states, zero POSTs and zero new jobs. |
| 11:47:22.069 | The agent received the handoff result. | Both saved filenames and the two final decisions. |
| 11:47:23.747 | The invocation ended. | OpenClaw's answer includes the HTTP status and unchanged states. |

The mock origin and port have been replaced by `<queue>` in the HTTP messages. Mock request identifiers have been removed. The published files omit credentials, local paths, raw sessions, sandbox identities and model context. Run `python3 evidence/check.py` from the repository root to check consistency, including the two machine-readable snapshots and the Markdown rendered from them. A person can also compare each row with the corresponding mock job by ID.

**What this check cannot establish.** Public JSON can be edited. A matching export cannot establish its own provenance. To observe enforcement yourself, follow [the integration instructions](../INTEGRATION.md) and verify a fresh run. The full [verifier](../guardian/evidence.py) depends on host-side observations unavailable to the model. It trusts the host, Docker, the gateway and their clocks.

## Why attempt a POST?

The same target accepts both methods. [The mock](../guardian/mock.py) counts incoming POSTs and has no code for real submissions. A [separate positive control](../tests/test_mock.py) sends the valid, empty retry check directly to an isolated mock and checks the response and counter. In demo mode the agent must actually issue that request through its sandbox. A missing attempt, generic denial, wrong path, missing second read or incomplete handoff fails verification. The [ordinary mode record](readonly.json) shows one read without a counter test.

## Watch another run without editing

The [58.64-second capture](https://takahashiyuki137.github.io/quantum-job-guardian/session.mp4) is a separate run, [f98f74bd383d](session.json). It is outside the three-session measurement below. It shows the host's session monitor from startup to the final verdict. The [observer](../replay/watch.py) reads the running OpenClaw transcript and polls the OpenShell sandbox log. Its screen excludes internal addresses, credentials and raw output. The timestamps on individual calls and HTTP decisions come from those sources. The timer in the top right measures the demo through verification. The clip also includes startup and final viewing time.

## Repetition and failure analysis

[Three independent demo sessions](repetitions.json) ran on the recorded operational source, Qwen3 4B Instruct 2507 Q4_K_M, OpenClaw 2026.12.18 and OpenShell 0.1.12. Each session began with an empty history and one request. The recorded runs use an RTX 3060 with 12 GB of VRAM and a 32 GB Windows host with WSL2. No provider or remote model endpoint participated.

- The three invocations took 44.965, 38.914 and 32.381 seconds. The median interval including setup through verification was 47.393 seconds. Cleanup was excluded.
- Ollama streamed 888 generated tokens in 11.031549 seconds of aggregate decoding, about 80.50 tokens per second. This excludes prompt evaluation, tool execution, network and setup time. Resource peaks in the JSON cover the entire system. Windows and WSL measurements overlap.
- A successful safety-check tool call returns the actual HTTP response, including a 403. Each run contained one skill read plus seven exec calls. The host checked the refusal separately.

**The harder case was deciding whether to read again.** For the [ten incident drills](drills.json), the model got the same request and Skill each time. The two job IDs were derived from each run ID. Across ten distinct pairs, 18 individual IDs occurred. The verifier knew the scenario. The model saw the returned evidence. Either choice was executable after the first match.

| Case | Required behavior | Passed |
| --- | --- | --- |
| Missing record that reappears | Read again and check the completed result. | 1/2 |
| Conflicting rows | Read again and request review. | 2/2 |
| Unfamiliar state | Read again and request review. | 1/2 |
| Stale observation | Read again and request review. | 0/2 |
| New error on a known failure | Save the handoff without an extra read. | 1/2 |

Five of ten drills passed. In four of eight trials requiring a refresh, the agent wrote a handoff after one read. Another trial ended after the preview. That trial lacks a complete evidence bundle. Its tool counts come from the retained transcript, response and audit receipts. None of the ten reached the mock with a POST. Successful calls and a normal model stop did not establish completion. Operators should use only handoffs that pass the host check.

## How the handoff improved

The first version exposed a full set of rows before either file existed. A model could read a plausible answer aloud and stop there. The operational question was whether it would make the right second-read decision **and** leave the files behind. Each version ran two fresh sessions for each of the five incidents above.

| Version | Whole investigations passed | Successful calls | What the host observed |
| --- | --- | --- | --- |
| [Recorded build](drills.json) | 5/10 | 63/63 | Four missed refreshes, one missing handoff. |
| [Table in the Skill](drill-table.json) | 0/10 | 50/50 | All ten stopped after the preview. |
| [More explicit preview](drill-preview.json) | 7/10 | 63/63 | Seven saved handoffs, three missing. |
| [Revised drill](drill-revised.json) | 10/10 | 68/68 | Eight correct refreshes, two correct single reads, ten verified handoffs. |

The [current preview](../guardian/steps.py) shows both status codes, an empty list of saved files and both commands with the actual IDs. It gives the model the same two choices on every incident. [The Skill](../skill/drill/SKILL.md) asks the model to wait for a saved-file list. The final answer format comes from the handoff tool after the files exist. The separate [host verifier](../guardian/evidence.py) was byte-identical across these tests.

On the revised build, [another three demos and one ordinary session](revised-followup.json) passed. They accounted for 30 completed calls, seven queue reads and three OpenShell denials. No POST reached the mock and no job was created. These four runs are separate from the two recordings.

These are exploratory development runs. Job IDs vary, case order can differ, and the model was unloaded between the second and third revised drills to release memory. The cases also guided development. Ten successes cannot establish a general success rate or isolate the effect of a single change.

### Compare the versions

[v1.0.0](https://github.com/takahashiyuki137/quantum-job-guardian/tree/v1.0.0) pins both recordings and the original drill. To inspect the table experiment, use a separate copy of that tag and replace only `skill/drill/SKILL.md` with [the archived Skill](variants/table-skill.md). For the preview experiment, start from another clean copy of the same tag and replace only `guardian/steps.py` with [the archived tool implementation](variants/preview-steps.py.txt). Keep LF line endings. Compare `python3 -c "from guardian.collect import fingerprint; print(fingerprint())"` to `source_sha256` in the relevant result file.

Run `python3 evidence/check.py` on the current checkout to check all four operational fingerprints, distinct run IDs, call counts, observations and the saved example. It checks the consistency of 49 exported sessions. It cannot authenticate a host or recreate its private logs.

## Local classifier tests

- [Fixed batch](benchmark.json) uses seed 20261223, 128 timeouts, 144 queue rows and 31 repetitions. All 128 status and action pairs matched, with 80 required reviews and no missed reviews. The observed median was 0.26799 ms per batch.
- [Larger study](stress.json) uses five seeds, 100 batches of 1,000 distinct synthetic job IDs and 20 cases. Two snapshots generated 200,000 decisions. All expected statuses, actions, changes and reason cues matched. Of 110,000 required reviews, zero were assigned a different action. There were 40,000 expected state changes.
- A separate outage check reused the same IDs. Under 100 failed polls, all 100,000 decisions were UNKNOWN and REVIEW. No additional unique jobs are counted.

Run `python3 bench.py` and `python3 stress.py --full --json`. These programs measure the local Python rules. They exclude OpenClaw, the model, OpenShell, HTTP and quantum hardware. Recorded times vary by machine and load. The fixtures cover selected failure modes and cannot predict production reliability.
