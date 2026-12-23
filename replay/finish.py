"""Assemble the synthetic run replay, Blender sequence and original soundtrack."""
from __future__ import annotations

import argparse
from fractions import Fraction
from pathlib import Path
import wave

from capture import check_tags, ffmpeg, probe, require
from soundtrack import marks

# Keep the replay label, source run ID and captions readable throughout the move.
# The left edge reveals the question first. The job cards on the right stay in
# the same screen coordinates when the camera arrives at the flat display.
FILTERS = (
    "[1:v]crop=1920:748:0:126,format=gbrp,split=2[raw][high];"
    "[high]lutrgb=r='max((val-126)*1.95,0)':g='max((val-126)*1.95,0)':"
    "b='max((val-126)*1.95,0)',gblur=sigma=12[glint];"
    "[raw][glint]blend=all_mode=screen:all_opacity=.38,format=yuv444p[field];"
    "nullsrc=size=480x187:rate=25:duration=5,format=gray,"
    "geq=lum='255*clip(min(Y,H-1-Y)/8,0,1)*"
    "clip((4.48+.51*X/W-T)/(.32-.255*clip((X/W-.48)/.16,0,1)),0,1)',"
    "scale=1920:748:flags=bilinear,format=gray[mask];"
    "[field][mask]alphamerge[flight];"
    "[0:v][flight]overlay=x=0:y=126:format=yuv444:eof_action=pass:repeatlast=0,"
    "scale=1920:1080:in_color_matrix=bt601:out_color_matrix=bt709:flags=lanczos,"
    "format=yuv420p[film];"
    "[2:a]volume=-0.55dB[score]"
)


def validate_video(path: Path, seconds: float):
    info = probe(path)
    require(not info["chapters"] and len(info["streams"]) == 2, "Unexpected stream or chapter.")
    video, audio = info["streams"]
    check_tags(info)
    require(set(audio.get("tags", {})) <= {"language", "handler_name", "encoder"},
            "Unexpected audio metadata.")
    require((video["width"], video["height"], video["codec_name"], video["pix_fmt"]) ==
            (1920, 1080, "h264", "yuv420p"), "Video format changed.")
    require(Fraction(video["avg_frame_rate"]) == 25 and
            int(video["nb_frames"]) == round(seconds * 25), "Frame count changed.")
    require((audio["codec_name"], audio["channels"], audio["sample_rate"]) ==
            ("aac", 2, "48000"), "Audio format changed.")
    for stream in (video, audio):
        require(abs(float(stream["duration"]) - seconds) < .04 and
                abs(float(stream["start_time"])) < .025, "Duration or sync error.")
    with path.open("rb") as f:
        head = f.read(1024 * 1024)
    require(0 < head.find(b"moov") < head.find(b"mdat"), "Fast start missing.")
    require(path.stat().st_size < 40 * 1024**2, "Movie exceeds 40 MiB.")
    ffmpeg("-i", path, "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-")
    print(f"Decoded {video['nb_frames']} frames with stereo audio, {seconds:.3f} seconds.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", type=Path, required=True)
    p.add_argument("--orbit", type=Path, required=True)
    p.add_argument("--score", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    movie = args.stage / "demo.mp4"
    vtt = args.stage / "demo.en.vtt"
    marks_s = marks(vtt)
    seconds = float(marks_s[-1])
    streams = probe(movie)["streams"]
    require(len(streams) == 1 and streams[0]["codec_type"] == "video"
            and int(streams[0]["nb_frames"]) == round(seconds * 25), "Unexpected picture.")
    require(len(list(args.orbit.glob("ledger_*.png"))) == 125 and
            all((args.orbit / f"ledger_{i:04d}.png").is_file() for i in range(1, 126)),
            "Expected a five-second 25 fps Blender sequence.")
    with wave.open(str(args.score), "rb") as w:
        require((w.getframerate(), w.getnchannels(), w.getnframes()) ==
                (48000, 2, round(seconds * 48000)), "Expected a matching 48 kHz stereo score.")
    output = args.out.resolve()
    require(not output.is_relative_to(Path(__file__).resolve().parents[1]),
            "Keep recording intermediates outside the repository.")
    output.mkdir(parents=True, exist_ok=False)
    master = output / "demo.mp4"
    ffmpeg("-filter_complex_threads", 3, "-threads", 2, "-i", movie,
           "-framerate", 25, "-start_number", 1, "-i", args.orbit / "ledger_%04d.png",
           "-i", args.score, "-filter_complex", FILTERS, "-map", "[film]", "-map", "[score]",
           "-map_metadata", -1, "-map_chapters", -1, "-sn", "-dn",
           "-c:v", "libx264", "-threads:v", 3, "-preset", "medium", "-crf", 16, "-g", 50,
           "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
           "-color_trc", "bt709", "-c:a", "aac", "-b:a", "192k", "-ar", 48000,
           "-movflags", "+faststart", "-fflags", "+bitexact", "-flags:v", "+bitexact",
           "-flags:a", "+bitexact", master)
    validate_video(master, seconds)
    (output / "demo.en.vtt").write_bytes(vtt.read_bytes().rstrip() + b"\n")
    ffmpeg("-i", args.orbit / "ledger_0069.png", "-frames:v", 1, "-map_metadata", -1,
           "-q:v", 2, "-fflags", "+bitexact", "-flags:v", "+bitexact", output / "poster.jpg")


if __name__ == "__main__":
    main()
