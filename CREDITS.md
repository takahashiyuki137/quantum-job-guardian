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

The [original replay](replay/README.md) builds its opening with Blender and renders the remaining scenes from an HTML stage and the project’s lab. See the [original scene script](replay/orbit.py), [Blender Python API](https://docs.blender.org/api/current/) and [Blender’s license notes on artwork](https://docs.blender.org/manual/en/latest/getting_started/about/license.html).

The earlier film used [NumPy 2.2.6](https://numpy.org/doc/stable/license.html) and [SciPy 1.15.3](https://scipy.org/about/) for its audio. The silent uncut recording shows a purpose-built monitor of a separate session.

The [Director’s Cut](cinema/README.md) uses Blender 5.2.2 LTS, Cycles, NVIDIA OptiX, Open Image Denoise, [Pillow 12.3.0](https://pillow.readthedocs.io/en/stable/about.html#license), NumPy and SciPy. The four new Blender scene scripts in `cinema` are available under [GNU GPL version 3 or later](cinema/GPL-3.0-or-later.txt). The production notes identify those files. The project supplies its own geometry, motion, interface and synthetic incident data. System fonts are used in rendered images. No font files are distributed.

The Sound plugin generated an original instrumental track and two sets of mechanical effects for the new film. The edit uses those recordings. It includes no dialogue or reference-video audio. Video Understanding and independent Codex reviewers assisted with film inspection. [Introducing OpenAI Voyager](https://openai.com/index/voyager/) and the [Astra](https://www.youtube.com/watch?v=DqJv5m-Tr6s) [videos](https://www.youtube.com/watch?v=i-dwTuumiPA) were visual references for camera continuity. The Voyager write-up also informed the timing of mechanical effects. No footage, logo, model, source code or soundtrack was taken from those references.

[Playwright for Python](https://github.com/microsoft/playwright-python/blob/main/LICENSE) (Apache-2.0) supports [recording](https://playwright.dev/python/docs/videos) with [Microsoft Edge](https://playwright.dev/python/docs/browsers) under [Microsoft’s terms](https://www.microsoft.com/en-us/edge/terms). The new replay capture used Playwright 1.60.0 and [Chromium](https://chromium.googlesource.com/chromium/src/+/main/LICENSE) in an offline context. The Windows [FFmpeg 8.1.1 full build](https://www.gyan.dev/ffmpeg/builds/) reports GPL-3.0-or-later. [FFmpeg licensing varies by build](https://ffmpeg.org/legal.html).

The [supplementary chat recording](https://takahashiyuki137.github.io/quantum-job-guardian/chat.html) used [xterm.js 5.5.0 (MIT)](https://github.com/xtermjs/xterm.js/blob/5.5.0/LICENSE) to display two live terminals in Edge. Playwright typed the request into the OpenClaw terminal interface. A local, authenticated command for this recording launched the same synthetic demo and returned its verified report. FFmpeg encoded the capture at real speed. No terminal software is bundled with the video.

Each upstream license applies to its respective component. This document grants no project-wide license.
