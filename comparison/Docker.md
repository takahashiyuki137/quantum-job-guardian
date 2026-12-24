# Reproduce C · OpenClaw with Docker

C uses the built-in Docker sandbox in OpenClaw 2026.12.18. It runs the same
[drill](PROTOCOL.md), local model, Skill, agent instructions and Guardian steps
as D. Only D tests OpenShell. A C pass establishes the observed actions and
results for one synthetic session. It provides no method-level network policy
or evidence that a write would have been blocked.

## Requirements

Use the isolated WSL Ubuntu installation described in the
[integration guide](../INTEGRATION.md) with Node 24.24.0, the local Ollama
bridge, and the prebuilt Guardian workload and queue images. Start the local
model and bridge before measuring. C needs the native Linux Docker CLI and
Docker Desktop integration with Linux containers. The tested Docker Engine
supports an internal bridge with the IPv4 gateway mode set to `isolated`.
The WSL account must own the dedicated runtime and workspace as UID and GID
1000. C runs without the OpenShell plugin or gateway in its execution path.

Run from the checkout in WSL. Set `QJG_ROOT` to the existing private Linux
runtime. Use the original D assignments in slot order for the measured input.
A one-item file such as the following is suitable for a separate pilot.

```json
[{"scenario":"recover","run_id":"000000000001"}]
```

```bash
umask 077
ulimit -c 0
export QJG_ROOT="${QJG_ROOT:-$HOME/.local/share/quantum-job-guardian}"
python3 -B -m unittest -v comparison.test_docker_arm

run_comparator_c() {
  env -i HOME="$QJG_ROOT/v12/home" QJG_ROOT="$QJG_ROOT" WDOCKER=/usr/bin/docker \
    LANG=C.UTF-8 PATH="$QJG_ROOT/node/bin:$QJG_ROOT/oc/node_modules/.bin:/usr/bin:/bin" \
    python3 -B -m comparison.docker_arm "$@"
}

run_comparator_c run cases.json paired-c
run_comparator_c audit paired-c
```

Use a fresh batch name for each invocation of `run`. Names begin with a
lowercase letter or digit and may contain lowercase letters, digits, hyphens
or underscores, up to 40 characters. The runner starts one slot at a time.
It retains first attempts, including failures. It never resubmits an agent
request. Exit code 0 means all supplied slots passed, 1 means some failed,
and 2 means invalid input, inconsistent evidence or an incomplete batch.
Check the design counts and the assignment order before interpreting results.

## What runs in each slot

1. Create the private session and a dedicated workspace containing the
   [Skill](../skill/drill/SKILL.md) and the same instructions as D. Validate
   the generated profile and the OpenClaw sandbox explanation. The profile
   selects all-mode, session-scoped Docker, with sandbox execution, no elevated
   execution, and the top-level tools `skills_read` and `exec`.
2. Create a fresh internal Docker bridge and start the existing `qjg-queue:1`
   mock with no published ports. Build a disposable image using only the
   selected Guardian modules, fixed synthetic input, launcher and
   [C transport](docker_transport.py). Neither the family label nor the
   answer key enters the workload. The transport supplies `step(fetch=...)`
   with one fixed GET to the mock on port 8765. It offers no probe or retry.
3. Invoke the real local OpenClaw agent with the drill request. OpenClaw
   creates the sandbox. Each container has a read-only root, dropped
   capabilities and no new privileges. The sandbox runs as an unprivileged
   user with resource limits and a dedicated writable workspace. The Skill
   directories are mounted read-only. There is no Docker socket mount or
   host port. The model is served outside the sandbox.
4. Match OpenClaw’s registry entry to the image, session, configuration hash
   and Docker labels. Check network membership and container settings before
   the first read and again after the CLI exits. Stop the two session-owned
   processes and read the complete mock log. These snapshots cover two
   instants. They do not continuously monitor all traffic.
5. Check the CLI response and private transcript with the shared Guardian
   checks. Verify the ordered commands, returned states, read intervals,
   files and final two lines. Check the complete receipt list against the
   [independent answer key](score.py). The shared score and C execution
   checks are reported separately. Missing evidence cannot earn a C pass.

The invocation timer starts immediately before launching `openclaw agent`
and ends when the process exits. It includes sandbox creation and excludes
profile preparation, the mock and image setup, post-run collection, audit and
cleanup. OpenClaw receives a 460-second timeout. The operator allows 540
seconds before terminating that invocation. Failed invocation times remain in
the timing sample. A setup failure with no invocation has no duration.

## Evidence and cleanup

Evidence stays under `$QJG_ROOT/comparison-c/BATCH` with private directory
permissions. `cases.json` and `header.json` preserve assignments and source
hashes. Each completed slot is appended to `attempts.jsonl`. `summary.json`
contains the counts, per-slot checks, times and available CLI token usage.
A repeated run ID gets a separate slot directory and fresh Docker resources.
Each run folder retains the CLI output, transcript database, registry,
network snapshots, mock log, handoffs and stage diagnostics. Treat the entire
directory as private, including configuration and diagnostic files.

The local audit reads this evidence again, compares the transcript with the
database, checks the source hashes and recomputes scores and totals. It
cannot reconstruct a missing invocation or independently attest the host
clock. Review all failures and missing slots before reporting a result.

The runner removes its own containers, bridge and disposable image after
each attempt. After an interruption use the following once the runner has
stopped.

```bash
run_comparator_c down paired-c
```

Cleanup checks exact resource names and each run’s random ownership label.
It retains the evidence, shared images, local model and bridge. A mismatch
stops removal for inspection. No registry push, general Docker prune or
OpenShell cleanup is part of C.
