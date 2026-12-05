#!/usr/bin/env python3
"""Gate an ENCODED video deliverable (Linux, macOS or Windows; needs ffmpeg/ffprobe).

Usage:
  python gate_deliverable.py <file> [--frames N] [--lufs -14] [--lufs-tol 1.0] [--max-tp -1.0] [--sync-tol 0.1]

Checks: one video and one audio stream that both decode without errors; frame count (N, or N-1 because
-shortest may trim the final frame); both streams start at 0 and their durations agree within --sync-tol s;
integrated loudness within --lufs-tol of --lufs; true peak <= --max-tp.
A measurement that can't be made (e.g. a container without stream durations) is computed from the packets;
if it still can't be made, the gate fails rather than assuming a value.
Exit 0 = PASS, 1 = FAIL (each failure printed), 2 = usage.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?$")


def is_num(val: str) -> bool:
    return bool(val and NUM_RE.match(val.strip()))


def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)


def probe(path: Path, stream: str, entries: str) -> dict[str, str]:
    r = run_cmd([
        "ffprobe", "-v", "error", "-select_streams", stream,
        "-show_entries", f"stream={entries}", "-of", "default=nw=1", str(path),
    ])
    out: dict[str, str] = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def pkt_span(path: Path, stream: str) -> tuple[str, str]:
    r = run_cmd([
        "ffprobe", "-v", "error", "-select_streams", stream,
        "-show_entries", "packet=pts_time,duration_time", "-of", "csv=p=0", str(path),
    ])
    lo = None
    hi = None
    for line in r.stdout.splitlines():
        parts = line.strip().split(",")
        if not parts or parts[0] in ("", "N/A"):
            continue
        try:
            s = float(parts[0])
            d = 0.0 if len(parts) < 2 or parts[1] in ("", "N/A") else float(parts[1])
        except ValueError:
            continue
        e = s + d
        lo = s if lo is None or s < lo else lo
        hi = e if hi is None or e > hi else hi
    if lo is None or hi is None:
        return "", ""
    return f"{lo:.6f}", f"{(hi - lo):.6f}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("file", nargs="?")
    ap.add_argument("--frames", type=int, default=None)
    ap.add_argument("--lufs", type=float, default=-14.0)
    ap.add_argument("--lufs-tol", type=float, default=1.0)
    ap.add_argument("--max-tp", type=float, default=-1.0)
    ap.add_argument("--sync-tol", type=float, default=0.1)
    try:
        args, unknown = ap.parse_known_args(argv)
    except SystemExit:
        print("usage: gate_deliverable.py <file> [--frames N] [--lufs L] [--lufs-tol T] [--max-tp P] [--sync-tol S]", file=sys.stderr)
        return 2
    if unknown or not args.file:
        if unknown:
            print(f"unknown option {unknown[0]}", file=sys.stderr)
        print("usage: gate_deliverable.py <file> [--frames N] [--lufs L] [--lufs-tol T] [--max-tp P] [--sync-tol S]", file=sys.stderr)
        return 2

    path = Path(args.file)
    if not path.is_file():
        print(f"missing {path}", file=sys.stderr)
        return 2

    fail = 0

    def bad(msg: str) -> None:
        nonlocal fail
        print(f"FAIL: {msg}")
        fail = 1

    v = probe(path, "v:0", "codec_type,width,height,r_frame_rate,nb_frames,start_time,duration")
    a = probe(path, "a:0", "codec_type,codec_name,start_time,duration")
    if not v:
        bad("no video stream")
    if not a:
        bad("no audio stream")

    if v and a:
        w = v.get("width", "")
        h = v.get("height", "")
        r = v.get("r_frame_rate", "")
        n_str = v.get("nb_frames", "")
        vs = v.get("start_time", "")
        vd = v.get("duration", "")
        ac = a.get("codec_name", "")
        as_ = a.get("start_time", "")
        ad = a.get("duration", "")

        if not is_num(vs) or not is_num(vd):
            vs, vd = pkt_span(path, "v:0")
        if not is_num(as_) or not is_num(ad):
            as_, ad = pkt_span(path, "a:0")
        if not is_num(n_str):
            rp = run_cmd([
                "ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
                "-show_entries", "stream=nb_read_packets", "-of", "default=nw=1:nk=1", str(path),
            ])
            n_str = rp.stdout.strip()

        print(f"video: {w}x{h} @ {r}, {n_str} frames, start {vs}, {vd}s")
        print(f"audio: {ac}, start {as_}, {ad}s")

        dec = run_cmd([
            "ffmpeg", "-hide_banner", "-nostats", "-v", "error", "-xerror",
            "-i", str(path), "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-",
        ])
        derr = (dec.stderr or "").strip()
        if dec.returncode != 0 or derr:
            snippet = derr[:300].replace("\n", " ")
            bad(f"decode errors (exit {dec.returncode}): {snippet}")

        if args.frames is not None:
            if not is_num(n_str):
                bad("frame count unavailable")
            else:
                n_val = int(float(n_str))
                if n_val == args.frames:
                    pass
                elif n_val == args.frames - 1:
                    print(f"note: {n_val} frames = {args.frames} - 1 (-shortest trimmed the last frame)")
                else:
                    bad(f"frames {n_val}, want {args.frames}")

        if is_num(vs) and is_num(as_):
            if not (abs(float(vs)) < 0.05 and abs(float(as_)) < 0.05):
                bad(f"stream start video={vs} audio={as_} (want 0)")
        else:
            bad(f"stream start unavailable (video={vs} audio={as_})")

        if is_num(vd) and is_num(ad):
            if abs(float(vd) - float(ad)) > args.sync_tol:
                bad(f"duration video={vd} audio={ad} differ by more than {args.sync_tol} s")
        else:
            bad(f"stream duration unavailable (video={vd} audio={ad})")

        eb = run_cmd([
            "ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
            "-map", "0:a:0", "-af", "ebur128=peak=true", "-f", "null", "-",
        ])
        combined = (eb.stdout or "") + "\n" + (eb.stderr or "")
        summary_idx = combined.rfind("Summary:")
        tail = combined[summary_idx:] if summary_idx != -1 else combined
        m_i = re.search(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", tail)
        m_tp = re.search(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS", tail)
        i_str = m_i.group(1) if m_i else ""
        tp_str = m_tp.group(1) if m_tp else ""
        print(f"loudness: I={i_str} LUFS  true-peak={tp_str} dBTP")
        if is_num(i_str) and is_num(tp_str):
            if abs(float(i_str) - args.lufs) > args.lufs_tol:
                bad(f"loudness {i_str} LUFS, want {args.lufs} +-{args.lufs_tol}")
            if float(tp_str) > args.max_tp:
                bad(f"true peak {tp_str} dBTP > {args.max_tp} (re-master with a lower ceiling, remux -c:v copy)")
        else:
            bad(f"loudness measurement failed (I={i_str}, true peak={tp_str})")

    print(f"PASS {path}" if fail == 0 else f"GATE FAILED {path}")
    return fail


if __name__ == "__main__":
    sys.exit(main())
