"""Capture two states by actually operating the offline, synthetic triage lab."""
from base64 import b64encode
from pathlib import Path
import re

from capture import require


def lab_frames(channel: str | None) -> dict:
    from playwright.sync_api import sync_playwright

    site = (Path(__file__).resolve().parents[1] / "docs/index.html").read_text(encoding="utf-8")
    # No video in the offline lab recording. Keep the decision UI and code intact.
    site = re.sub(r' (?:src|poster)="(?:demo\.mp4|demo\.en\.vtt|poster\.jpg)"', '', site)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, chromium_sandbox=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 1150},
                                  device_scale_factor=2, reduced_motion="reduce",
                                  offline=True, service_workers="block", accept_downloads=False,
                                  locale="en-US", timezone_id="UTC")
        try:
            page = ctx.new_page()
            ctx.on("request", lambda _: errors.append("request"))
            page.on("pageerror", lambda _: errors.append("script error"))
            page.set_content(site)
            page.evaluate("document.fonts.ready")
            page.locator("#choices").scroll_into_view_if_needed()
            target = page.get_by_role("button", name="Result ready", exact=True)
            measure = """() => {
              const rect = s => document.querySelector(s).getBoundingClientRect();
              const a = rect('#choices'), b = rect('.handoff');
              return {x:a.x - 4, y:a.y - 4, width:a.width + 8, height:b.bottom - a.y + 8};
            }"""
            crop = page.evaluate(measure)
            require(0 <= crop["x"] and crop["y"] >= 0 and crop["y"] + crop["height"] <= 1150,
                    "Lab screenshot would be clipped.")
            box = target.bounding_box()
            require(box and page.locator("#choices button").count() == 7, "Unexpected lab control.")
            result = {
                "labX": (box["x"] + box["width"] * .77 - crop["x"]) / crop["width"],
                "labY": (box["y"] + box["height"] * .68 - crop["y"]) / crop["height"],
            }
            for name, action in (("initial", "WAIT"), ("ready", "CHECK_RESULT")):
                if name == "ready":
                    target.click()
                    require(target.get_attribute("aria-pressed") == "true", "Button did not activate.")
                require(page.locator("#decisions .cue").all_text_contents() == [action, "REVIEW"],
                        "Lab output disagrees with recorded example.")
                require(crop == page.evaluate(measure), "Lab moved between examples.")
                image = page.screenshot(clip=crop, type="png", animations="disabled")
                result[name] = "data:image/png;base64," + b64encode(image).decode("ascii")
            require(not errors, f"Unexpected lab activity: {errors}")
            return result
        finally:
            ctx.close()
            browser.close()
