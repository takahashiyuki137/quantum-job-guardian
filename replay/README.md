# Rebuilding the film

This is an illustrated replay of a verified synthetic run. The job field is a procedural Blender scene. It illustrates why two client timeouts are easy to miss. Its module count is decorative. The overlay retains the run ID and edited-timing label. The final lab sequence uses two snapshots taken by operating the actual offline page. The captions carry the whole explanation, including the refusal.

## Build

From the repository root, use a new output directory outside the checkout. The example uses a POSIX shell and a local Chromium browser. On Windows the recording used Microsoft Edge with `--channel msedge` on the frames command. See [software and licenses](../CREDITS.md). Have Blender, FFmpeg and ffprobe on PATH and use an isolated Python environment. This film was produced with Python 3.10, Playwright 1.60.0, NumPy 2.2.6, SciPy 1.15.3, Blender 5.2.2 and FFmpeg 8.1.1.

```bash
python3 -m pip install playwright==1.60.0 numpy==2.2.6 scipy==1.15.3
python3 -m playwright install chromium
out="$(mktemp -d)"
python3 evidence/check.py
blender -b --factory-startup -t 3 --python-exit-code 1 --python replay/orbit.py -- \
  --out "$out/field" --fps 25 --samples 12 --width 1920 --frames 1:125:1
python3 replay/frames.py evidence/demo.json --out "$out/stage"
python3 replay/soundtrack.py "$out/score.wav" --vtt "$out/stage/demo.en.vtt"
python3 replay/finish.py --stage "$out/stage" --orbit "$out/field" \
  --score "$out/score.wav" --out "$out/film"
```

The result contains `demo.mp4`, `demo.en.vtt` and `poster.jpg`. Keep generated frames and working files outside the repository. Allow several GB of scratch space. To check only the screen layout, give `frames.py` a different output directory and add `--inspect`. A full render requires the layout check to pass. Font metrics and browser versions can affect placement. The build checks scope, expected decisions and event order. It cannot attest to the source of an export. Use the [host verification procedure](../INTEGRATION.md) for a new investigation.

## Timing and sound

The 88-second timeline uses 2,200 frames at 25 fps. At 00:46 the OpenShell decision is paired with a percussive impact. The queue read returns at 00:58. At 01:16 the header switches to a local test while the lab changes Q-17 to a completed result. The original stereo score uses synthetic tones, filtered noise, procedural percussion and a generated room response. No dialogue, stock tracks, third-party recordings or desktop capture are required.

The [stage](stage.js) is driven by cue data. [frames.py](frames.py) steps its animation clock at exact frame intervals. The alternative [real-time recorder](render.py) can also create a silent preview using a temporary browser context. The finished film uses the frame-by-frame path. The [compositor](finish.py) combines that output, the Blender frames and stereo score, then verifies stream layout, duration, frame count, fast start and full decoding.

## Record a new integration run

The [uncut player](https://takahashiyuki137.github.io/quantum-job-guardian/session.html) uses a still from 50 seconds into the original `session.mp4`. The recording retains the two opening frames while the monitor initialized. To extract the same poster from a local copy, use `ffmpeg -ss 50 -i session.mp4 -frames:v 1 -q:v 2 -map_metadata -1 -update 1 session-poster.jpg`.

The separate [session monitor](live.html) uses actual events as they arrive. It has no playback mode. After [setting up the isolated integration](../INTEGRATION.md), leave the bridge, model and gateway running. Close previous runs first. In Windows PowerShell with Playwright and Edge available, run the following from the checkout.

```powershell
python -B replay/live.py --out ..\new-session-recording
```

Pass `--root` with the Linux path if you set a custom `QJG_ROOT`. This launches one fresh demo with the mock safety check. The [observer](watch.py) reads only that run's transcript and policy log, verifies the run and shuts down the matching sandbox and mock. The [recorder](live.py) captures the entire offline browser view and transcodes it without cuts or audio. Keep the output private until you have checked it. A capture failure is separate from a failed integration. If interrupted, check the run ID and follow the cleanup instructions in the integration guide.
