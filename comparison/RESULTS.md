# Who did the work?

**The Python script finished fastest.** Across 15 synthetic investigations, the [manual procedure](README.md) calls for 87 commands, 15 decisions about reading again and 15 report transfers. In the OpenShell runs, 15 requests led OpenClaw to execute all 87 commands and read the Skill 15 times. No person was timed. We cannot quantify human time saved.

## One assignment, three implementations

[Choose the next command](https://takahashiyuki137.github.io/quantum-job-guardian/drills.html) for any of the 15 pairs. Compare your choice with the saved tool times. Try [pair four](https://takahashiyuki137.github.io/quantum-job-guardian/drills.html#case-4) to see why a known state can still need human review. The exercise works offline from [the downloaded page](../docs/drills.html).

We tested three job pairs in each of five familiar incident families on one machine. Each assignment used the same job IDs, relative observation ages and expected outcome across B, C and D. Each run had a fresh mock and output directory. No quantum service was involved.

| Procedure | Complete | Correct final decisions | GETs | Median elapsed | Observed range |
| --- | ---: | ---: | ---: | ---: | ---: |
| B · Fixed Python | 15/15 | 30/30 | 27 | 0.149 s | 0.102–0.266 s |
| C · OpenClaw in Docker | 15/15 | 30/30 | 27 | 28.173 s | 24.158–41.111 s |
| D · OpenClaw in OpenShell | 15/15 | 30/30 | 27 | 32.653 s | 26.249–64.760 s |

Each approach checked the queue again in 12 cases. **Three missing jobs turned out to be complete.** Nine stayed unresolved, with three stale observations, three unfamiliar states and three conflicts. The three definite failures carried an unfamiliar error code and went straight to review without another read.

Each implementation made exactly the 12 required REVIEW recommendations and saved both files in all 15 attempts. The mock received zero POSTs and created zero jobs. The [protocol](PROTOCOL.md) checks JSON, Markdown, final answer, receipts and execution. All first attempts are included.

**What the agent chose.** Python classified observations. The Skill described both branches. OpenClaw chose the next command. In run `1c94745e1577`, Q-363 was missing. A second read changed UNKNOWN / REVIEW to COMPLETED / CHECK_RESULT. In `73819243727c`, Q-838 had an unfamiliar error but a definite FAILED state. OpenClaw went straight to human review. B made the same choices and is simpler for this known rule.

**What OpenShell added.** C used Docker isolation. D also checked the effective policy and each application-layer decision. The drills requested only reads. In [four separate D controls](results/controls.jsonl), ordinary mode made one GET with no probe. Each of three demos attempted one harmless counter POST. The client saw 403, OpenShell recorded a POST denial and the mock received none. All three continued with a second GET and both files.

## How to check

Run from the repository root with Python 3.10 or later. On Windows use `python` if your interpreter has that name.

```bash
python3 -B -m comparison.study
python3 -B -m comparison.view
python3 -B -m comparison.baseline comparison/results/cases.json ../fresh-b
python3 -B -m comparison.study --fixed ../fresh-b
```

The first command checks [45 records](results/drills.jsonl) offline. The others compare a fresh, local Python replay to the published digests. See [Docker](Docker.md) for C. Each [live OpenShell drill](../INTEGRATION.md) creates a random ID. To repeat the design, record the first 15 assignments from D in protocol order and reuse them for B and C.

The [manifest](results/manifest.json) pins sources and files. Each output digest covers parsed JSON, exact Markdown, answer fields and receipts with relative job ages. Transport request IDs and wall timestamps are omitted. `tool_end_ms` measures time to each tool result. These summaries cannot authenticate a host, reconstruct private sessions or independently attest time.

## Measurement limits

* All 15 pairs were distinct and absent from 40 archived drills. There were 29 different individual job IDs, including three seen in the archive. These drills cover two jobs per run. The match tool shows the two preview states and both commands mapped to their conditions. The agent chooses the next command. This tests a guided branch.
* B times a fresh Python 3.12.3 process through exit. The median time inside the worker was 25.022 ms. C and D report host-observed OpenClaw 2026.12.18 CLI intervals including sandbox creation. B and C use monotonic timers. D uses UTC wall time and polls for exit every 350 ms, so a polling delay and clock effects can enter the interval. External setup, subsequent verification and cleanup are excluded.
* D ran first. Windows restarted before B and C. Two helper copies for C used Windows port 21439 because 11439 was reserved. WSL kept port 11435. Available host RAM dipped to 63 MiB during D’s slowest run. One sample during C’s sixth run rounded down to zero MiB. Both runs completed. Order, cache state, load and execution paths differ. These times cannot isolate OpenShell overhead.
* Excluded pilots involved five B development cases, two B documentation examples and one C run (`01a230bc4de5`, 25.091 s). The first report recorded 5/5 but its older runner hash fails the current check. The other two audits passed.

<details>
<summary>SHA-256 of the two Windows helpers used for C</summary>

The checker reproduces each file byte for byte by replacing `11439` with `21439` in its checked-in source.

```text
6899373d95c9e8fbb9acfb5979cc3aa4b16c75b29949f79eb677578dfa2c0475  loopback.py
859fa5e1739b59071d6be1cd6f1c6227587881b9b89f595a752c29c5918e642e  ollama_local.py
```

</details>

### Local model and host observations

| Observation across the 15 CLI intervals | C | D |
| --- | ---: | ---: |
| Native chats | 117 | 117 |
| Median summed API time per run | 7.699 s | 6.511 s |
| Median generation time per run | 3.207 s | 3.134 s |
| Pooled decode rate | 80.16 tokens/s | 82.23 tokens/s |
| Median of mean Windows CPU usage per run | 50.31% | 28.95% |
| Peak sampled VRAM in use | 6,292 MiB | 10,123 MiB |
| Lowest available host RAM | Under 1 MiB | 63 MiB |
| Host samples / largest gap | 894 / 536 ms | 1,009 / 761 ms |

Both used local `qwen3:4b-instruct-2507-q4_K_M`. We matched native chats by interval and tool sequence. API time includes prompt processing. Decode rate divides total generated tokens by reported generation time. Half-second host sampling covers other workloads and can miss short peaks. We did not isolate per-process resource use or sample B separately.
