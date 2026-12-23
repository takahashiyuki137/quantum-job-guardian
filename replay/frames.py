"""Render the offline replay frame by frame, without a browser profile or a network."""
import argparse
import json
import math
from fractions import Fraction
from pathlib import Path

from capture import ffmpeg, probe, require, timestamp
from labshot import lab_frames
from render import ROOT, project, stage

FPS = 25
SET_TIME = """
async ([index, start, time]) => {
  window.replay.show(index);
  await document.fonts.ready;
  await Promise.all([...document.images].map(im => im.decode()));
  const seen = window.animationStarts ??= new WeakMap();
  for (const animation of document.getAnimations()) {
    if (!seen.has(animation)) seen.set(animation, start);
    animation.pause();
    animation.currentTime = time - seen.get(animation);
  }
}
"""
MEASURE = """
() => {
  const problems = [];
  const inside = document.querySelector('main').getBoundingClientRect();
  for (const child of document.querySelectorAll('main :is(p,div,strong,b,h2,time,code,blockquote,img,span), header, #caption')) {
    const box = child.getBoundingClientRect();
    if (!box.width || !box.height || child.closest('.point')) continue;
    const inMain = child.closest('main');
    if (box.left < -1 || box.right > 1921 || box.top < -1 || box.bottom > 1081 ||
        (inMain && (box.bottom > inside.bottom + 1 || box.top < inside.top - 1)) ||
        child.scrollWidth > child.clientWidth + 4 && child.clientWidth > 0) {
      problems.push([child.className || child.tagName, Math.round(box.left), Math.round(box.top),
                    Math.round(box.right), Math.round(box.bottom), child.scrollWidth - child.clientWidth]);
    }
  }
  return problems;
}
"""


def main():
    from playwright.sync_api import sync_playwright
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--channel", choices=["msedge", "chrome"])
    parser.add_argument("--inspect", action="store_true", help="One still per cue and layout checks")
    args = parser.parse_args()
    out = args.out.resolve()
    require(not out.is_relative_to(ROOT.parent), "Save frames outside the source tree.")
    out.mkdir(parents=True, exist_ok=False)
    story = project(json.loads(args.export.read_text(encoding="utf-8")))
    story["lab"] = lab_frames(args.channel)
    issues, layout, n = [], [], 0
    with sync_playwright() as pw, (out / "demo.en.vtt").open("x", encoding="utf-8", newline="\n") as vtt:
        vtt.write("WEBVTT\n\n")
        browser = pw.chromium.launch(channel=args.channel, chromium_sandbox=True)
        context = browser.new_context(viewport={"width": 1920, "height": 1080},
                                      locale="en-US", timezone_id="UTC", offline=True, service_workers="block",
                                      device_scale_factor=1, accept_downloads=False)
        try:
            context.on("request", lambda req: issues.append("network") if not req.url.startswith("data:") else None)
            page = context.new_page()
            page.on("pageerror", lambda _: issues.append("render"))
            page.set_content(stage())
            page.evaluate("data => window.replay.load(data)", story)
            for i, cue in enumerate(story["cues"]):
                begin = n
                length = round(cue["seconds"] * FPS)
                middle = math.floor(length * .63)
                for f in ([middle] if args.inspect else range(length)):
                    at = begin + f
                    page.evaluate(SET_TIME, [i, begin * 1000 / FPS, at * 1000 / FPS])
                    if f == middle:
                        layout += [(cue["key"], x) for x in page.evaluate(MEASURE)]
                    require(not issues and len(context.pages) == 1, "Unexpected page activity.")
                    name = f"review_{i:02d}.png" if args.inspect else f"screen_{at:04d}.png"
                    page.screenshot(path=out / name, type="png", animations="allow")
                n += length
                vtt.write(f"{timestamp(Fraction(begin,FPS))} --> {timestamp(Fraction(n,FPS))}\n")
                vtt.write(cue["caption"] + "\n\n")
                print(cue["key"], n, flush=True)
        finally:
            context.close()
            browser.close()
    if layout:
        print("Inspect geometry", layout)
    if not args.inspect:
        require(not layout, "Resolve geometry before encoding.")
        clip = out / "demo.mp4"
        ffmpeg("-framerate", FPS, "-i", out / "screen_%04d.png", "-map", "0:v:0",
               "-c:v", "libx264", "-threads", 3, "-crf", 12, "-preset", "fast",
               "-pix_fmt", "yuv444p", "-an", "-map_metadata", "-1", "-fflags", "+bitexact", clip)
        require(int(probe(clip)["streams"][0]["nb_frames"]) == n, "Unexpected frame count.")


if __name__ == "__main__":
    main()
