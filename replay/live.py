"""Record a fresh WSL2 demo in a dedicated offline browser view at wall-clock speed."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time

from capture import check_tags, ffmpeg, probe, require

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SIZE = dict(width=1920, height=1080)


def monitor(destination, distro, root):
    from playwright.sync_api import sync_playwright

    command = ["wsl.exe", "-d", distro, "--cd", str(REPO), "--exec", "env"]
    if root:
        require(root.startswith("/") and not root.startswith("/mnt/"), "Use a private Linux root.")
        command.append("QJG_ROOT=" + root)
    command.extend(["python3", "-IB", "replay/watch.py"])
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", chromium_sandbox=True)
        context = browser.new_context(viewport=SIZE, record_video_size=SIZE, record_video_dir=destination,
                                      offline=True, service_workers="block", accept_downloads=False,
                                      device_scale_factor=1, locale="en-US", timezone_id="UTC")
        issues = []
        observed = []
        began = time.monotonic()
        try:
            page = context.new_page()
            page.on("pageerror", lambda _: issues.append("script"))
            context.on("request", lambda _: issues.append("network"))
            page.set_content((HERE / "live.html").read_text(encoding="utf-8"))
            page.evaluate("document.fonts.ready")
            video = page.video
            require(video is not None, "No recording.")
            started = None
            # No terminal window is captured. Only watch.py's constrained event stream
            # is displayed. No post-hoc event injection or frame cutting.
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  stdin=subprocess.DEVNULL) as proc:
                for line in proc.stdout:
                    item = json.loads(line)
                    if item["kind"] == "start":
                        started = time.monotonic()
                    require(started is not None, "Monitor did not start.")
                    at = round(time.monotonic() - started, 3)
                    observed.append(dict(elapsed=at, **item))
                    if not page.evaluate("data => window.observe(data)", item):
                        issues.append("overflow at " + str(at))
                    if item["kind"] == "session":
                        require(re.fullmatch("[0-9a-f]{12}", item["run"]), "Wrong run ID.")
                        print("New monitored run", item["run"], flush=True)
                    if item["kind"] == "update":
                        print(at, "s | agent", len(item["calls"]), "| L7", len(item["events"]), flush=True)
                    if item["kind"] in ("verified", "fail"):
                        page.screenshot(path=destination / "end.png")
                rc = proc.wait(timeout=120)
            page.wait_for_timeout(5000)
            require(len(context.pages) == 1, "Extra page.")
        finally:
            context.close()
            browser.close()
        (destination / "observed.json").write_text(json.dumps(observed, indent=2) + "\n", encoding="utf-8")
        require(rc == 0 and observed[-1]["kind"] == "verified", "Run or cleanup failed.")
        require(not issues, str(issues))
        require(len([x for x in observed if x["kind"] == "update"]) >= 4, "Not enough live observations.")
        raw = Path(video.path())
        elapsed = time.monotonic() - began
        duration = float(probe(raw)["format"]["duration"])
        require(abs(elapsed - duration) < 5 and duration >= observed[-1]["elapsed"],
                "Check the recording clock.")
        return raw


def encode(raw, output):
    # Convert the entire browser video. No cuts, speeding up or editorial audio.
    ffmpeg("-i", raw, "-map", "0:v:0", "-an", "-sn", "-dn",
           "-map_metadata", "-1", "-map_chapters", "-1", "-c:v", "libx264",
           "-threads", 3, "-preset", "medium", "-crf", 15, "-g", 50,
           "-pix_fmt", "yuv420p", "-movflags", "+faststart",
           "-fflags", "+bitexact", "-flags:v", "+bitexact", output)
    info = probe(output)
    check_tags(info)
    require(len(info["streams"]) == 1 and not info["chapters"], "Unexpected stream.")
    require(abs(float(info["format"]["duration"]) - float(probe(raw)["format"]["duration"])) < .09,
            "Recording duration changed.")
    ffmpeg("-i", output, "-f", "null", "-")
    print("Uncut browser view | seconds", info["format"]["duration"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--distro", default="Ubuntu")
    p.add_argument("--root", help="QJG_ROOT of an existing installation in WSL2")
    args = p.parse_args()
    target = args.out.resolve()
    require(not target.is_relative_to(REPO), "Save recordings outside this checkout.")
    target.mkdir(parents=True, exist_ok=False)
    raw = monitor(target, args.distro, args.root)
    encode(raw, target / "session.mp4")


if __name__ == "__main__":
    main()
