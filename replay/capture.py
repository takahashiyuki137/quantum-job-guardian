"""Capture only the offline replay page. Keep intermediate files out of the site."""
from __future__ import annotations

import json
import subprocess
from fractions import Fraction
from pathlib import Path

SIZE = {"width": 1920, "height": 1120}
END = 63

# A 32-pixel synchronization track below the 1080p picture encodes one cue number
# per frame. This accounts for page startup and variable capture delays. Neither
# the preroll nor the track is in the delivered video.
PLAY = """
async ({cues}) => {
  const strip = document.createElement('div');
  strip.style.cssText = 'position:fixed;bottom:0;left:0;width:1920px;height:32px;'
    + 'display:flex;pointer-events:none;z-index:1000;';
  for (let i = 0; i < 6; i++) {
    const cell = document.createElement('i');
    cell.style.width = '320px';
    strip.append(cell);
  }
  document.body.append(strip);
  function mark(code) {
    [...strip.children].forEach((cell, bit) => {
      cell.style.background = (code & (1 << bit)) ? 'white' : 'black';
    });
  }
  mark(0);
  await document.fonts.ready;
  await new Promise(resolve => setTimeout(resolve, 600));
  const next = () => new Promise(resolve => requestAnimationFrame(resolve));
  let due = await next();
  for (let i = 0; i < cues.length; i++) {
    window.replay.show(i);
    mark(i + 1);
    due += cues[i].seconds * 1000;
    while (await next() < due) {}
  }
  mark(63);
  await new Promise(resolve => setTimeout(resolve, 500));
}
"""


def require(ok: object, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def record(html: str, story: dict, output: Path, *, channel: str | None = None) -> Path:
    """Use an ephemeral browser context with no network or stored identity."""
    from playwright.sync_api import sync_playwright

    issues: list[str] = []
    require(0 < len(story["cues"]) < END, "Invalid cue count.")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, chromium_sandbox=True)
        context = browser.new_context(
            viewport=SIZE, record_video_size=SIZE, record_video_dir=output,
            locale="en-US", timezone_id="UTC", device_scale_factor=1,
            offline=True, service_workers="block", accept_downloads=False,
        )
        try:
            context.on("request", lambda _: issues.append("network request"))
            page = context.new_page()
            page.on("pageerror", lambda _: issues.append("page error"))
            page.on("dialog", lambda dialog: (issues.append("dialog"), dialog.dismiss()))
            page.set_content(html)
            page.evaluate("data => window.replay.load(data)", story)
            page.evaluate(PLAY, {"cues": story["cues"]})
            require(len(context.pages) == 1, "Unexpected additional page.")
            require(not issues, "Replay attempted network access or raised an error.")
            video = page.video
            require(video is not None, "No capture.")
        finally:
            context.close()
            browser.close()
        return Path(video.path())


def ffmpeg(*args: object) -> bytes:
    return subprocess.check_output(
        ["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-n", *map(str, args)]
    )


def probe(path: Path) -> dict:
    return json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_format", "-show_streams",
        "-show_chapters", "-of", "json", str(path),
    ]))


def frame_marks(raw: Path, cues: list[dict]) -> tuple[Fraction, list[int]]:
    """Fail closed on missing, reordered or severely mistimed captions."""
    streams = probe(raw)["streams"]
    require(len(streams) == 1 and streams[0]["codec_type"] == "video", "Unexpected input.")
    stream = streams[0]
    require((stream["width"], stream["height"]) == (1920, 1120), "Wrong recording size.")
    fps = Fraction(stream["r_frame_rate"])
    bits = ffmpeg(
        "-i", raw, "-vf", "crop=1920:32:0:1088,scale=6:2:flags=area,format=gray",
        "-fps_mode", "passthrough", "-f", "rawvideo", "-",
    )
    require(len(bits) % 12 == 0, "Partial synchronization sample.")
    frames = []
    previous = 0
    for offset in range(0, len(bits), 12):
        value = sum(1 << n for n in range(6) if bits[offset + n] > 127)
        if not frames and value in (0, END):
            continue  # Page setup can include an initial blank white frame.
        if value == previous:
            continue
        expected = END if len(frames) == len(cues) else len(frames) + 1
        require(value == expected, f"Unexpected cue {value}, expected {expected}.")
        frames.append(offset // 12)
        if value == END:
            break
        previous = value
    require(len(frames) == len(cues) + 1, "Recording ended early.")
    for i, cue in enumerate(cues):
        actual = (frames[i + 1] - frames[i]) / fps
        require(abs(actual - cue["seconds"]) < 0.4, f"Cue {i + 1} timing drift.")
    return fps, frames


def timestamp(seconds: Fraction) -> str:
    minutes, millis = divmod(round(seconds * 1000), 60000)
    return f"00:{minutes:02d}:{millis // 1000:02d}.{millis % 1000:03d}"


def check_tags(info: dict) -> None:
    complete = info["format"].get("tags", {})
    require(set(complete) <= {"major_brand", "minor_version", "compatible_brands"},
            "Unexpected container metadata.")
    standard = {"language": "und", "handler_name": "VideoHandler", "encoder": "Lavc libx264"}
    for k, v in info["streams"][0].get("tags", {}).items():
        require(standard.get(k) == v, "Unexpected video metadata.")


def finish(raw: Path, cues: list[dict], output: Path) -> tuple[Path, Path]:
    """Trim at actual cue boundaries, crop out the sync track, encode and verify."""
    fps, frames = frame_marks(raw, cues)
    times = [(frame - frames[0]) / fps for frame in frames]
    mp4, vtt = output / "demo.mp4", output / "demo.en.vtt"
    require(not (mp4.exists() or vtt.exists()), "Use a new output directory.")
    ffmpeg(
        "-i", raw, "-map", "0:v:0", "-an", "-sn", "-dn",
        "-vf", f"trim=start_frame={frames[0]}:end_frame={frames[-1]},"
        "crop=1920:1080:0:0,setpts=PTS-STARTPTS",
        "-map_metadata", "-1", "-map_chapters", "-1",
        "-c:v", "libx264", "-threads", 3, "-preset", "medium", "-crf", 16,
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-fflags", "+bitexact", "-flags:v", "+bitexact", mp4,
    )
    info = probe(mp4)
    require(len(info["streams"]) == 1 and not info["chapters"], "Unexpected media streams.")
    check_tags(info)
    video = info["streams"][0]
    require(video["codec_name"] == "h264" and video["pix_fmt"] == "yuv420p", "Wrong codec.")
    require(Fraction(video["avg_frame_rate"]) == fps, "Frame rate changed.")
    require((video["width"], video["height"]) == (1920, 1080), "Wrong output dimensions.")
    require(int(video["nb_frames"]) == frames[-1] - frames[0], "Frame count changed.")
    require(abs(float(video["duration"]) - float(times[-1])) < 0.05, "Duration mismatch.")
    require(mp4.stat().st_size < 40 * 1024**2, "MP4 exceeds 40 MiB.")
    with mp4.open("rb") as media:
        start = media.read(1024 * 1024)
    require(0 < start.find(b"moov") < start.find(b"mdat"), "Fast start missing.")
    ffmpeg("-i", mp4, "-map", "0:v:0", "-f", "null", "-")
    with vtt.open("x", encoding="utf-8", newline="\n") as out:
        out.write("WEBVTT\n\n")
        for i, cue in enumerate(cues):
            out.write(f"{timestamp(times[i])} --> {timestamp(times[i+1])}\n")
            out.write(cue["caption"] + "\n\n")
    return mp4, vtt
