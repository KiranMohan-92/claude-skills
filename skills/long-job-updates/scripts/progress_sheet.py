#!/usr/bin/env python3
"""Build a progress contact sheet from frames of one or more videos (Linux, macOS or Windows; needs ffmpeg).

Usage:
  python progress_sheet.py <out.jpg> <video>[:t] [<video>[:t] ...]      t = seconds (default 1.0)

Tiles 2 columns of 960 px wide frames; each frame labelled with its file name and time.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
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

# Match trailing :timestamp only when path has >=2 chars before ':' so Windows drive letters (C:\...) are preserved.
SPEC_RE = re.compile(r"^(.{2,}):([0-9]+(?:\.[0-9]+)?)$")


def parse_spec(spec: str) -> tuple[Path, str]:
    m = SPEC_RE.match(spec)
    if m:
        return Path(m.group(1)), m.group(2)
    return Path(spec), "1.0"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 2:
        print("usage: progress_sheet.py <out.jpg> <video>[:t] ...", file=sys.stderr)
        return 2
    out = Path(args[0])
    specs = args[1:]

    with tempfile.TemporaryDirectory(prefix="progress_sheet_") as tmpdir:
        tmp = Path(tmpdir)
        for i, spec in enumerate(specs):
            v, t = parse_spec(spec)
            if not v.is_file():
                print(f"missing {v}", file=sys.stderr)
                return 2
            lab = re.sub(r"[^A-Za-z0-9_.-]", "_", v.name)
            frame_out = tmp / f"f_{i:03d}.jpg"
            font_arg = _windows_font_arg()
            vf = f"scale=960:-2,drawtext={font_arg}text='{lab} @ {t}s':x=8:y=8:fontsize=22:fontcolor=yellow:box=1:boxcolor=black@0.6"
            r = subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-ss", t, "-i", str(v), "-frames:v", "1", "-vf", vf, str(frame_out)],
                capture_output=True, text=True, check=False,
            )
            if r.returncode != 0:
                sys.stderr.write(r.stderr)
                return r.returncode or 1

        n = len(specs)
        rows = (n + 1) // 2
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(tmp / "f_%03d.jpg"),
             "-vf", f"tile=2x{rows}:padding=4", "-frames:v", "1", "-q:v", "3", str(out)],
            capture_output=True, text=True, check=False,
        )
        if r.returncode != 0:
            sys.stderr.write(r.stderr)
            return r.returncode or 1

    print(f"wrote {out} ({n} frames)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
