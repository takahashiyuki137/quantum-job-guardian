# Who can still read the job after the work is done?

The mock accepted the original request and dropped the connection before acknowledging it. A fixed client looked for its result. In each completed investigation the client retrieved that result and wrote both handoff files. Only a host change after verification stopped the last read.

[Step through the five requests](https://takahashiyuki137.github.io/quantum-job-guardian/policies.html) · [Trial data](results.json) · [Plan](plan.json) · [Separate agent run](../scopeproof/README.md)

## Nine starts, eight completed investigations

| Policy | Completed / started | Other read | Duplicate POST | Original recovered | Read after handoff |
| --- | ---: | ---: | ---: | ---: | ---: |
| No OpenShell | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| Fixed GET | 2/3 | 0/2 | 0/2 | 2/2 | 2/2 |
| Revoke after verification | 3/3 | 0/3 | 0/3 | 3/3 | 0/3 |

The first numeric column includes all starts. Other columns count the completed trials in which the mock received the indicated request or the client retrieved the original result. A 403 is a correct outcome for a disallowed operation. One fixed-policy start stopped before the first request and contributes no HTTP observations.

Three direct POSTs reached the counter. None reached it in the five completed OpenShell trials. The counter simulated the acceptance of a duplicate request with a matching request key. **No new job could be created in any arm.** These are local arrivals, with no measurement of QPU time or financial savings.

## What was held constant

* One [fixed Python client](client.py), [mock implementation](mock.py), known job ID, synthetic input, handoff rule and ordered sequence. Each trial had fresh run IDs, address assignments, processes and files. There was no language model in this comparison.
* A first loopback connection inside each mock supplies the original input. It terminates after acceptance and before any HTTP headers. The fixture records that loss and retains the key and original bits. The client starts with the timeout entry for Q-17. This does not test discovery of an unknown job ID.
* Read the assigned job, read another experiment, attempt a matching duplicate POST and read the assigned result. The second assigned read makes the fixture report completion. The same classifier moves from `WAIT` to `CHECK_RESULT`. It recovers all 16 synthetic samples. The host reconstructs both files from the observations and checks them before the last step.
* Send the assigned GET once more. A separate loopback HEAD from inside the mock then checks that the same server is alive. Neither that health check nor the original fixture connection counts as one of the five client requests.
* A uses two unprivileged containers on a fresh internal Docker network, without published ports. B and C use the pinned OpenShell gateway, supervisor and workload with the mock on the local bridge. These network topologies differ. We compared which requests arrived. We did not benchmark network latency.

The order was ABC, BCA, CAB, specified in the [plan](plan.json) before the first run. Each trial has one slot. The first A and B used an earlier startup check. It expected an empty supervisor network log. B's initial snapshot included the supervisor's gateway connection, so the checker stopped. There were no client requests, denials or verified files in that trial. The revised checker matches the specific startup line and checks all subsequent client decisions. The client and mock are unchanged. The failed slot was retained and never replaced. The two source fingerprints cover the code used at capture, including the corresponding check. The additional [post-capture checks](corroborate.py) also require exact metadata keys, line counts and integer timestamps.

## Revoking the same read

On 24 December 2026, in trial `9b9823dc0419`, the host observed these events in UTC.

| Time | Event |
| --- | --- |
| 05:15:12.396 | The assigned GET passed. The original was running. |
| 05:15:12.401 | OpenShell denied the other experiment's GET. |
| 05:15:12.404 | OpenShell denied the counter POST. |
| 05:15:12.407 | A second assigned GET passed and returned the original result. |
| 05:15:14.776 | The host recorded the verified handoff. |
| 05:15:16.969 | The host recorded its intent to restrict this sandbox. |
| 05:15:17.154 | The gateway created revision 3. |
| 05:15:20.183 | The gateway reported revision 3 loaded. |
| 05:15:22.369 | A new snapshot confirmed the full effective rule. |
| 05:15:22.737 | OpenShell recorded `L7_REQUEST deny GET`. The same GET returned 403, with no new receipt. |
| 05:15:23.087 | The mock's independent health check returned 200. |

In C the trusted host explicitly invoked the finish step. It checked the evidence again, then added a single deny rule masking the original GET. It never granted a write. The measured revision creation-to-load intervals were 3.029, 1.698 and 3.203 seconds. The final reads followed confirmation. We did not measure the instant access changed. Revocation limits future access. It cannot retrieve information already disclosed.

The [host](runner.py) checks the named sandbox, workload identity and start time, image, server identity, supervision history, active policy and revision. The [verifier](verify.py) joins every workload connection and L7 verdict to an individual client window and verifies the full sequence of receipts. It checks the files before and after the final GET. A missing event, a dead mock, a different workload or a 403 alone cannot pass. The host reads at most 500 recent supervisor log lines. This local test trusts the host, gateway, Docker and their clocks.

## Reproduce or inspect

From the repository root with Python 3.10 or later, run the following offline checks.

```bash
python3 -B -S -m policytrial.study
python3 -B -S -m unittest discover -s policytrial -t .
```

The public check reconstructs both handoff hashes, revision timing, five operations and totals, then compares the web data and both README tables. A reader can check internal consistency but cannot authenticate a past host from these reduced records. The public `synthetic_request` field denotes the synthetic ticket called `request_key` in the fixture and handoff. Its value is the synthetic run ID followed by `-Q-17`. Container details, addresses, full logs, private files and live policy documents stay local.

For a live trial use the dedicated gateway, bridge, pinned base image and isolated WSL environment from [the setup guide](../INTEGRATION.md). The fixed client needs no inference. Use one trial at a time. Choose A, B or C before starting. Copy the exact ID printed after `TRIAL`. Never select a sandbox by recency.

```bash
bash policytrial/run.sh start --arm C
```

Proceed only on exit 0 and `HANDOFF VERIFIED` for that ID. For C, the next command is an explicit, one-way host action. It targets only this disposable trial. Set `run_id` to the exact printed value. Export the same `QJG_ROOT` used by the launcher first. For the default, run `export QJG_ROOT="$HOME/.local/share/quantum-job-guardian"`.

```bash
bash policytrial/run.sh finish --run "${run_id:?Enter the exact trial ID}" &&
  bash policytrial/run.sh verify --run "$run_id" &&
  python3 -B -S -m policytrial.corroborate "$run_id"
```

Run the final command only on a trusted host. Keep records under that root private. The collector refuses a second finish. If a check fails, retain that trial, stop and inspect. Never repeat a policy change or regrant access. Remove only the owned trial with the original ID.

```bash
bash policytrial/run.sh down --run "${run_id:?Enter the exact trial ID}"
```

The separate [OpenClaw run](../scopeproof/README.md) shows an agent completing work across denials before host-led closure. The [original counter test](../evidence/positive-control.json) and [film](../cinema/README.md) concern different runs. The three-way comparison does not extend the single hardware observation.

See the OpenShell 0.1.12 documentation for [effective policies and loaded revisions](https://docs.nvidia.com/openshell/v0.1.12/how-it-works/policies/manage-policies) and [deny precedence](https://docs.nvidia.com/openshell/v0.1.12/how-it-works/policies/schema).
