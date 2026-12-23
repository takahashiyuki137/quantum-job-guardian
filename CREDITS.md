# Credits and disclosures

This project was created for the [OpenClaw Challenge, Round 2](https://dev.to/challenges/openclaw-2026-12-16). The entrant supplied the use case and design requirements. OpenAI Codex and parallel Codex subagents developed the software, prepared tests and demo materials, and generated the documentation and submission text.

The entrant selected the problem and set constraints. The AI involvement level is **Fully Autonomous**. Codex (GPT-6) and its subagents handled implementation, testing, troubleshooting, design, the article, original motion graphics and sound, and the release workflow. Early local tool-call diagnostics also used [Qwen2.5-Coder 7B](https://ollama.com/library/qwen2.5-coder:7b) and [Gemma 4 E4B](https://ollama.com/library/gemma4:e4b). The measured demo uses only the Qwen3 model listed below. All incident records are synthetic.

The repository includes the project’s skill, Python tools, synthetic records, configuration and tests. Users obtain the software, container images and model weights below separately. The application needs no paid inference API or quantum computing service. [Docker Desktop licensing](https://docs.docker.com/subscription-billing/desktop-license/) depends on use.

## Runtime

| Component | Role and upstream terms |
| --- | --- |
| [OpenClaw 2026.12.18](https://github.com/openclaw/openclaw/releases/tag/v2026.12.18) and [`@openclaw/openshell-sandbox` 2026.12.18](https://github.com/openclaw/openclaw/blob/v2026.12.18/extensions/openshell/package.json) | Agent and sandbox integration. [MIT](https://github.com/openclaw/openclaw/blob/v2026.12.18/LICENSE). |
| [NVIDIA OpenShell v0.1.12](https://github.com/ai-openshell/openshell/releases/tag/v0.1.12) | Sandbox and policy enforcement. [Apache-2.0](https://github.com/ai-openshell/openshell/blob/v0.1.12/LICENSE). |
| [Ollama 0.31.2](https://github.com/ollama/ollama/tree/v0.31.2) | Local model server. [MIT](https://github.com/ollama/ollama/blob/v0.31.2/LICENSE). |
| [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) from the Qwen team | Local inference with [`qwen3:4b-instruct-2507-q4_K_M`](https://ollama.com/library/qwen3:4b-instruct-2507-q4_K_M). Apache-2.0. |
| [Python 3.12.16 slim Bookworm](https://hub.docker.com/_/python) | The [workload Dockerfile](runtime/Dockerfile) pins the base image by digest. [Python uses PSF License 2.0](https://docs.python.org/3.12/license.html). Other image components retain their own licenses. |

Implementation references include the [OpenClaw integration guide](https://docs.openclaw.ai/gateway/openshell), [OpenShell policy schema](https://docs.nvidia.com/openshell/v0.1.12/how-it-works/policies/schema) and [network policy walkthrough](https://docs.nvidia.com/openshell/v0.1.12/tutorials/first-network-policy).

## Optional video tools

The [film source](replay/README.md) builds the 3D opening procedurally with [Blender 5.2.2 LTS](https://docs.blender.org/manual/en/5.2/getting_started/about/license.html) and renders the remaining scenes from a local HTML stage and the project's lab. The optional [scene script](replay/orbit.py) is the only component that uses Blender’s `bpy` and `mathutils` APIs. Blender’s [GNU GPL terms](https://www.gnu.org/licenses/old-licenses/gpl-2.0.html) for its Python API apply to that component. The Blender manual explains the separate treatment of rendered artwork.

[NumPy 2.2.6](https://numpy.org/doc/stable/license.html) and [SciPy 1.15.3](https://scipy.org/about/) synthesize the original instrumental score and effects from oscillators and noise. No stock footage, external samples, speech or recording of the desktop is included.

[Playwright for Python](https://github.com/microsoft/playwright-python/blob/main/LICENSE) (Apache-2.0) supports [recording](https://playwright.dev/python/docs/videos) with [Microsoft Edge](https://playwright.dev/python/docs/browsers) under [Microsoft’s terms](https://www.microsoft.com/en-us/edge/terms). The Windows [FFmpeg 8.1.1 full build](https://www.gyan.dev/ffmpeg/builds/) reports GPL-3.0-or-later. [FFmpeg licensing varies by build](https://ffmpeg.org/legal.html).

Each upstream license applies to its respective component. This document grants no project-wide license.
