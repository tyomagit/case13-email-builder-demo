#!/usr/bin/env python3
"""Assemble the final ~90-second case 13 defense video (cross-platform).

Sources:
  - frontend screencast (P3): docs/defense/video/demo-frontend-1080p-silent.mp4
  - real P1 1C clip:          docs/defense/video/1c/p1-1c.mp4
Output:
  - docs/defense/video/demo.mp4

Layout (target 89.9 s):
  0-65 s    frontend: editor -> clients -> campaign -> journal -> KPI
  65-85 s   real 1C clip (0-20 s), scaled/padded to 1920x1080; NEVER generated
  85-90 s   closing KPI screen (rest of the frontend video)

The 1C screen is never synthesised, replaced or stretched. If the 1C clip is
missing or shorter than 19.5 s, the script stops with a blocker instead of
producing a fake demo.mp4. Audio is dropped: the defense video is silent.

Requirements:
  - Python 3.10+ (stdlib only), FFmpeg with libx264
  - FFmpeg lookup order: --ffmpeg, $FFMPEG, tools/node_modules/ffmpeg-static/ffmpeg(.exe),
    ffmpeg on PATH
Usage (from anywhere):
  python3 docs/defense/video/tools/assemble-demo.py
  python3 docs/defense/video/tools/assemble-demo.py --check-frames /tmp/demo-frames
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
VIDEO_DIR = TOOLS_DIR.parent
REPO_ROOT = VIDEO_DIR.parents[1]
DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):([\d.]+)")


def fail(message: str, code: int = 1) -> "NoReturn":  # type: ignore[name-defined]
    print(f"\nERROR: {message}", file=sys.stderr)
    raise SystemExit(code)


def find_ffmpeg(explicit: str | None) -> str:
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    if os.environ.get("FFMPEG"):
        candidates.append(os.environ["FFMPEG"])
    static = TOOLS_DIR / "node_modules" / "ffmpeg-static"
    for name in ("ffmpeg", "ffmpeg.exe"):
        candidates.append(str(static / name))
    candidates.append("ffmpeg")
    for item in candidates:
        if os.path.sep in item or (os.path.altsep and os.path.altsep in item):
            if Path(item).is_file() and os.access(item, os.X_OK):
                return item
            continue
        found = shutil.which(item)
        if found:
            return found
    fail(
        "FFmpeg not found. Install it, pass --ffmpeg, set FFMPEG, or run "
        "'npm install' in docs/defense/video/tools (ffmpeg-static)."
    )


def probe(ffmpeg: str, path: Path) -> str:
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return (proc.stderr or "") + (proc.stdout or "")


def duration_seconds(ffmpeg: str, path: Path) -> float | None:
    match = DURATION_RE.search(probe(ffmpeg, path))
    if not match:
        return None
    return int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend", default=str(VIDEO_DIR / "demo-frontend-1080p-silent.mp4"))
    parser.add_argument("--clip-1c", default=str(VIDEO_DIR / "1c" / "p1-1c.mp4"))
    parser.add_argument("--output", default=str(VIDEO_DIR / "demo.mp4"))
    parser.add_argument("--ffmpeg", default=None)
    parser.add_argument(
        "--check-frames",
        default=None,
        help="Optional directory: extract verification frames at key timestamps.",
    )
    args = parser.parse_args()

    ffmpeg = find_ffmpeg(args.ffmpeg)
    frontend = Path(args.frontend)
    clip_1c = Path(args.clip_1c)
    output = Path(args.output)

    if not frontend.is_file():
        fail(
            f"Frontend video not found: {frontend}. Build it with tools/record-demo.mjs "
            "or tools/build-video.mjs first."
        )
    if not clip_1c.is_file():
        fail(
            "BLOCKER: real 1C clip not found: "
            f"{clip_1c}. demo.mp4 is NOT created: the 1C screen is never "
            "generated or substituted. See docs/defense/video/1c/README.md."
        )

    frontend_duration = duration_seconds(ffmpeg, frontend)
    clip_duration = duration_seconds(ffmpeg, clip_1c)
    if frontend_duration is None:
        fail("Could not read frontend video duration.")
    if clip_duration is None:
        fail("Could not read 1C clip duration.")
    if abs(frontend_duration - 70.0) > 0.6:
        fail(
            f"Frontend video must be ~70 s (got {frontend_duration:.2f} s). "
            "Rebuild it with tools/build-video.mjs."
        )
    if clip_duration < 19.5:
        fail(
            f"1C clip is too short: {clip_duration:.2f} s. A real fragment of at "
            "least 20 s is required; slowing down or repeating the 1C screen is "
            "not allowed."
        )
    if clip_duration > 20.5:
        print(f"1C clip: {clip_duration:.2f} s -> using fragment 0-20 s.")
    if output.exists():
        output.unlink()

    print("Assembling demo.mp4...")
    print(f"  frontend: {frontend} ({frontend_duration:.2f} s)")
    print(f"  1C:       {clip_1c} ({clip_duration:.2f} s, using 0-20 s)")
    print(f"  output:   {output}")

    # A: 0-65 s frontend; B: real 1C 0-20 s scaled/padded to 1080p;
    # C: closing frontend from 65 s (~5 s). Audio is intentionally dropped.
    filter_complex = (
        "[0:v]trim=start=0:end=65,setpts=PTS-STARTPTS,fps=30,"
        "scale=1920:1080:flags=lanczos,setsar=1[a];"
        "[1:v]trim=start=0:end=20,setpts=PTS-STARTPTS,fps=30,"
        "scale=1920:1080:flags=lanczos:force_original_aspect_ratio=decrease,"
        "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1[b];"
        "[0:v]trim=start=65,setpts=PTS-STARTPTS,fps=30,"
        "scale=1920:1080:flags=lanczos,setsar=1[c];"
        "[a][b][c]concat=n=3:v=1:a=0[v]"
    )
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(frontend), "-i", str(clip_1c),
        "-filter_complex", filter_complex,
        "-map", "[v]", "-an",
        "-c:v", "libx264", "-preset", "slow", "-crf", "21",
        "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", "-r", "30", str(output),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        print(proc.stderr)
        fail("ffmpeg failed.")

    out_duration = duration_seconds(ffmpeg, output)
    out_probe = probe(ffmpeg, output)
    if out_duration is None or out_duration < 88.5 or out_duration > 90.8:
        fail(f"Resulting demo.mp4 duration is {out_duration} s; expected 88.5-90.8 s (target 89.9 s).")
    if "Video: h264" not in out_probe or "1920x1080" not in out_probe:
        fail("Resulting file is not H.264 1920x1080.")
    if "Audio:" in out_probe:
        fail("Resulting file contains an audio stream; the defense video must be silent.")
    if "30 fps" not in out_probe:
        fail("Resulting file is not 30 fps.")

    print("")
    print(f"READY: {output}")
    print(f"  duration: {out_duration:.2f} s; H.264 High, 1920x1080, 30 fps; no audio.")
    print("  Verify offline playback and that 65-85 s shows the real 1C screen.")

    if args.check_frames:
        frames_dir = Path(args.check_frames)
        frames_dir.mkdir(parents=True, exist_ok=True)
        # 64.5 s = last frontend frame before 1C; 66/70/80/84.5 = 1C; 86/89 = closing KPI.
        for ts in ("0.5", "30.0", "64.5", "66.0", "70.0", "80.0", "84.5", "86.0", "89.0"):
            out_png = frames_dir / f"demo-{float(ts):05.1f}s.png"
            subprocess.run(
                [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                 "-ss", ts, "-i", str(output), "-frames:v", "1", str(out_png)],
                check=True,
            )
        print(f"  verification frames: {frames_dir}")


if __name__ == "__main__":
    main()
