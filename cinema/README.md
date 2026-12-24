# Making two zeroes mean different things

[Play the 99-second film](https://takahashiyuki137.github.io/quantum-job-guardian/director.html) · [Jump to the comparison](https://takahashiyuki137.github.io/quantum-job-guardian/director.html#t=50) · [Open the two records](https://takahashiyuki137.github.io/quantum-job-guardian/proof.html)

The two mechanical counters count **POSTs received by the mock**. They stay at zero. Watch what moves underneath. On the left, the agent stops after one read. On the right, a write hits the stop, a second read crosses the gate and a handoff arrives. A missing attempt and an enforced refusal have the same count.

## What you are watching

| Film time | Picture | Basis |
| --- | --- | --- |
| 0:00–0:18 | Two tickets rise and separate from a field of jobs. The client times out while the queue continues. | Illustration of the [two observations](../evidence/boundary.json). The striped copy of Q-17 illustrates the risk of a duplicate. No second job was submitted. |
| 0:18–0:31 | OpenClaw reads the ledger. The queue reverses the order. The jobs line up by ID. | Browser capture of the [interactive evidence replay](../docs/ledger.html) with editorial headlines. The quoted sentence comes from the original operator request. The request, commands and statuses come from run `b5a1b18a4010` on [v1.0.0](https://github.com/takahashiyuki137/quantum-job-guardian/tree/v1.0.0). |
| 0:31–0:45 | The gate allows a read, catches the test write and opens for another read. | Mechanical illustration. The real [policy events](../evidence/boundary.json) specify the executable, method and run path. The POST targets a mock counter. |
| 0:45–0:50 | A slip pairs the log entry with the client’s HTTP status and the mock’s count. The replay zooms in on the next GET. | The L7 decision occurred at 11:47:16.950 UTC. The POST command began at 11:47:15.995. The client status and server counts come from their own records. |
| 0:50–1:08 | Two empty counters, two different histories. | Left [`165eb1849216`](../evidence/restore.json), operational source `bb41bfef…`. Right [`b5a1b18a4010`](../evidence/demo.json), source `c950b9cd…`. The early stop occurred later. This comparison cannot identify the effect of a build change. |
| 1:08–1:16 | WAIT and REVIEW. | The replay displays the recorded [handoff](../evidence/handoff.json). A human decides on any retry. |
| 1:16–1:22 | The command, policy decision and mock counters line up under a stamp. | Illustration of selected host checks. The verifier also checks the actual policy, sandbox, transcript and files. |
| 1:22–1:32 | Fifteen job pairs fill the register, five down each column. | Separate [read-only comparison](../comparison/RESULTS.md), OpenShell arm. Five blue pins represent the five common commands. The extra orange pin means a recheck. A blue DONE mark identifies each recheck that found a completed job. In the recorded order these were investigations 1, 9 and 12. These 87 commands exclude the 15 Skill reads. |
| 1:32–1:39 | The tickets return with their recommendations. | Closing illustration, including a two-second hold. |

**Timing is edited throughout.** The event slips summarize selected records. The machine and its movements are original illustrations. The interface footage shows a real browser running the saved data offline. For elapsed time, [play the uncut monitor](https://takahashiyuki137.github.io/quantum-job-guardian/session.html) of a different session. The [original 88-second replay](../replay/README.md) remains available.

## How the camera follows the tickets

The two red tickets reach the same size and spacing as their counterparts in the browser. The edit then holds both job IDs on one axis as the queue returns them in reverse order. At 0:18–0:31, 0:48–0:50 and 1:08–1:16 the film shows the browser running the saved replay. Those 23 seconds have edited timing. The gate, counters, printed records and final register are illustrations.

This cut reuses 2,165 of the original 2,220 Cycles frames. The last 55 frames of the second shot use the revised camera. The first 215 projection maps for that shot matched the earlier take. We captured the browser again from the published HTML, reworked the printed layers and edited the sound. The previous [99-second film](../docs/director.mp4), [captions](../docs/director.en.vtt) and [production source](https://github.com/takahashiyuki137/quantum-job-guardian/tree/66df4bf3892eec41d285ce3906955b160118fc23/cinema) remain available.

## Reproduce the pictures

From the repository root, run `python -B cinema/facts.py .` to check story facts against the records. This step uses only Python's standard library. The [study check](../comparison/RESULTS.md#how-to-check) separately checks the full comparison.

The original render used Blender 5.2.2 LTS in background mode, Cycles on a 12 GB RTX 3060 with OptiX and GPU Open Image Denoise, 48 samples per pixel, two bounces and a 0.44-frame shutter. Each shot exports a camera projection for printing labels on the moving surfaces. The gate uses a 480 Hz trajectory check for contact and clearance. The edit uses 2,220 full-resolution 3D exposures, 690 frames of interface playback and 60 frames of end hold.

The following example uses a separate Windows virtual environment with Python 3.10, the Blender executable on PATH or set in `BLENDER_BIN`, and FFmpeg with libx264 on PATH. Install free tools only if you want to render. The main application uses none of these production packages. Keep generated folders out of commits. Budget several GB of free space and time for a full render. Stop any competing local GPU inference first.

```powershell
python -m pip install Pillow==12.3.0 numpy==2.2.6 playwright==1.60.0
python -m playwright install chromium
Set-Location cinema
python -B capture_ledger.py ui
python -I -B shoot.py take --device OPTIX --gpu-denoise --threads 8 --shots opening,boundary,return --frames all --width 1920 --samples 48 --bounces 2 --motion .44
python -I -B shoot.py take --device OPTIX --gpu-denoise --threads 8 --insert --shots signal,decision,fork,witness,batch --frames all --width 1920 --samples 48 --bounces 2 --motion .44
```

Use `--frames study` with a different take name for quick camera tests. A CPU render is possible with `--device CPU` and no `--gpu-denoise`. Rerunning an identical take resumes skipped frames. Change the take directory when changing options, source files or Blender versions. Use the command line with the checkout trusted. The script starts a new empty Blender session. Optional `QJG_DEVICE_SAMPLING=1` records whole-device readings via `nvidia-smi`. Keep machine-specific logs, traces, paths and temporary browser data private.

The released MP4 includes the finished stereo mix. To reproduce the edit using this existing audio, decode that mix once. The commands below expect a fresh output filename. From `cinema` run the following.

```powershell
ffmpeg -nostdin -n -i ../docs/investigation.mp4 -map 0:a:0 -t 99 -ar 48000 -ac 2 -c:a pcm_s24le mix.wav
python -B movie.py export/investigation.mp4 --plates take --ledger ui --audio mix.wav --width 1920 --threads 5
```

The file includes 2,970 frames at 30 fps. The encoder writes H.264 High, 4:2:0, BT.709 with AAC audio and moves the MP4 index to the front. The adjacent English WebVTT has 34 cues. The export checks for missing exposures and decodes the output before committing its final filename. Browser text, available fonts, drivers, encoders and re-encoding the AAC mix can change the result. A repeat render is not expected to match the binary hash.

## Production files

* [mill.py](mill.py), [inserts.py](inserts.py), [action.py](action.py) and [witness.py](witness.py) construct the sets and move the camera and objects. These four Blender scene modules are licensed under the [GNU General Public License, version 3 or any later version](GPL-3.0-or-later.txt), without warranty.
* [shoot.py](shoot.py) isolates Blender’s resources and logs. [capture_ledger.py](capture_ledger.py) advances a real Chromium page through the eight steps with network access disabled.
* [movie.py](movie.py) assembles the shots. [ink.py](ink.py) and [printwork.py](printwork.py) project the text using the camera transforms. The Windows render uses Segoe UI, Bahnschrift and Consolas. No font binaries are included.
* [facts.py](facts.py) checks the selected observations. [captions.py](captions.py) writes the cue sheet. [mix.py](mix.py) documents the edit of the three original Sound recordings, with 90 timed effects and two-pass loudness adjustment. It uses SciPy 1.15.3. The separate input recordings are not distributed. The reproduction steps use the released mix.

See [credits](../CREDITS.md) for sources and tools.
