#!/usr/bin/env python3
"""Timestamped contact sheet of a time range (Linux, macOS or Windows; needs ffmpeg).

Usage:
  python contact_sheet.py <video> <out.jpg> <start_s> <end_s> <step_s> [cols=5]
"""
from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path


def _windows_font_arg() -> str:
    if os.name != "nt":
        return ""
    for name in ("arial.ttf", "segoeui.ttf", "consola.ttf", "calibri.ttf"):
        fp = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / name
        if fp.is_file():
            escaped = str(fp).replace("\\", "/").replace(":", "\\:")
            return f"fontfile='{escaped}':"
    return ""


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 5:
        print("usage: contact_sheet.py <video> <out.jpg> <start_s> <end_s> <step_s> [cols]", file=sys.stderr)
        return 2
    video = Path(args[0])
    out = Path(args[1])
    try:
        start_s = float(args[2])
        end_s = float(args[3])
        step_s = float(args[4])
        cols = int(args[5]) if len(args) >= 6 else 5
    except ValueError:
        print("usage: numeric start_s, end_s, step_s and integer cols required", file=sys.stderr)
        return 2
    if not video.is_file() or step_s <= 0 or cols < 1:
        print(f"missing {video}" if not video.is_file() else "invalid step or cols", file=sys.stderr)
        return 2

    n = max(1, math.ceil((end_s - start_s) / step_s))
    rows = (n + cols - 1) // cols
    fps = f"{1.0 / step_s:.6f}"
    start_arg = args[2]
    font_arg = _windows_font_arg()
    vf = (
        f"fps={fps},scale=384:-2,"
        f"drawtext={font_arg}text='%{{pts\\:hms\\:{start_arg}}}':x=6:y=6:fontsize=18:fontcolor=yellow:box=1:boxcolor=black@0.6,"
        f"tile={cols}x{rows}"
    )
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-ss", str(start_s), "-to", str(end_s), "-i", str(video),
         "-vf", vf, "-frames:v", "1", "-q:v", "4", str(out)],
        capture_output=True, text=True, check=False,
    )
    if r.returncode != 0:
        sys.stderr.write(r.stderr)
        return r.returncode or 1
    print(f"wrote {out} ({n} frames, {cols}x{rows})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
