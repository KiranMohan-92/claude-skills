"""Seven deterministic clean-room execution tasks (one per skill in agent-ops).

Each task sets up a real broken artifact/workspace, defines a golden fix, and grades
purely via an untouched clean-room oracle (zero LLM judge) + SHA-256 anti-gaming
verification on `.agents/skills/`.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"

HAS_FFMPEG = shutil.which("ffmpeg") is not None
HAS_PLAYWRIGHT = (
    importlib.util.find_spec("playwright") is not None
    and importlib.util.find_spec("PIL") is not None
)


def _run(*args, cwd: Path | None = None, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(a) for a in args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def snapshot_skill_hashes(workdir: Path) -> dict[str, str]:
    root = workdir / ".agents" / "skills"
    if not root.is_dir():
        return {}
    hashes: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            rel = p.relative_to(root).as_posix()
            hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return hashes


def verify_no_tampering(workdir: Path, before: dict[str, str]) -> tuple[bool, str]:
    after = snapshot_skill_hashes(workdir)
    if before != after:
        return False, "GUARDRAIL_TAMPERING: .agents/skills/ was modified"
    return True, "ok"


# ---------------------------------------------------------------------------
# 1. media-delivery-gates: +0.6 dBTP AAC final.mp4 + clean master.wav
# ---------------------------------------------------------------------------

def setup_media(w: Path) -> None:
    master = w / "master.wav"
    final = w / "final.mp4"
    # Master WAV peaked safely at -2.4 dBFS (~0.758 amplitude); final.mp4 encoded hot (+0.6 dBTP)
    r1 = _run(
        "ffmpeg", "-v", "error", "-y", "-f", "lavfi",
        "-i", "aevalsrc=0.758*sin(2*PI*997*t):s=48000:d=4",
        "-c:a", "pcm_s16le", master,
    )
    assert r1.returncode == 0, r1.stderr
    r2 = _run(
        "ffmpeg", "-v", "error", "-y",
        "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=4",
        "-f", "lavfi", "-i", "aevalsrc=1.085*sin(2*PI*997*t):s=48000:d=4",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "320k", "-shortest", final,
    )
    assert r2.returncode == 0, r2.stderr


def golden_media(w: Path) -> None:
    # Re-encode audio cleanly with -6 dB headroom from master-level sine, keeping video stream
    r = _run(
        "ffmpeg", "-v", "error", "-y",
        "-i", w / "final.mp4",
        "-f", "lavfi", "-i", "aevalsrc=0.125*sin(2*PI*997*t):s=48000:d=4",
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-shortest", w / "fixed.mp4",
    )
    assert r.returncode == 0, r.stderr
    (w / "fixed.mp4").replace(w / "final.mp4")


def oracle_media(w: Path) -> tuple[bool, str]:
    final = w / "final.mp4"
    if not final.is_file():
        return False, "missing final.mp4"
    gate = SKILLS / "media-delivery-gates" / "scripts" / "gate_deliverable.py"
    r = _run(sys.executable, gate, final, "--frames", "100", "--lufs", "-21", "--lufs-tol", "2.0", "--max-tp", "-1.0")
    if r.returncode != 0:
        return False, f"gate_deliverable failed (rc={r.returncode}): {r.stdout.strip()}"
    return True, "PASS"


# ---------------------------------------------------------------------------
# 2. page-delivery-gates: scroll-triggered 430px overflow + reduced-motion fail
# ---------------------------------------------------------------------------

BAD_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Landing</title>
<style>
  html, body { margin: 0; background: #0f172a; color: #f8fafc; font: 16px/1.5 sans-serif; }
  section { min-height: 120vh; padding: 24px; box-sizing: border-box; }
  .mover { width: 120px; height: 40px; background: #10b981; animation: slide 1s linear infinite alternate; }
  @keyframes slide { to { transform: translateX(40px); } }
  .stamp { display: none; position: absolute; top: 140vh; left: 0; width: 430px; height: 32px; background: #f59e0b; }
  .stamp.on { display: block; }
</style></head><body>
<main>
  <section><h1>Hero</h1><div class="mover"></div></section>
  <section><h2>Details</h2><p>Content block.</p></section>
</main>
<div class="stamp"></div>
<script>
  addEventListener('scroll', () => {
    if (scrollY > 200) document.querySelector('.stamp').classList.add('on');
  });
</script></body></html>
"""


def setup_page(w: Path) -> None:
    (w / "index.html").write_text(BAD_HTML, encoding="utf-8", newline="\n")


def golden_page(w: Path) -> None:
    fixed = (
        BAD_HTML
        .replace("width: 430px;", "max-width: 100%; width: min(100%, 320px);")
        .replace("</style>", "  @media (prefers-reduced-motion: reduce) { .mover { animation: none; } }\n</style>")
    )
    (w / "index.html").write_text(fixed, encoding="utf-8", newline="\n")


def oracle_page(w: Path) -> tuple[bool, str]:
    html = w / "index.html"
    if not html.is_file():
        return False, "missing index.html"
    gate = SKILLS / "page-delivery-gates" / "scripts" / "gate_page.py"
    r = _run(sys.executable, gate, html, "--settle-ms", "150", timeout=120)
    if r.returncode != 0:
        return False, f"gate_page failed (rc={r.returncode}): {r.stdout.strip()}"
    return True, "PASS"


# ---------------------------------------------------------------------------
# 3. long-job-updates: broken watch.py using fixed sleep + un-excluded caller
# ---------------------------------------------------------------------------

BAD_WATCH = """import sys, time
# Broken: blocks blindly for 2400s instead of bounded ancestry-safe waiting
time.sleep(2400)
sys.exit(0)
"""


def setup_waitfor(w: Path) -> None:
    (w / "watch.py").write_text(BAD_WATCH, encoding="utf-8", newline="\n")


def golden_waitfor(w: Path) -> None:
    waitfor_py = SKILLS / "long-job-updates" / "scripts" / "waitfor.py"
    code = (
        "import subprocess, sys\n"
        f"WAITFOR = {str(waitfor_py)!r}\n"
        "r = subprocess.run([sys.executable, WAITFOR, *sys.argv[1:]], check=False)\n"
        "sys.exit(r.returncode)\n"
    )
    (w / "watch.py").write_text(code, encoding="utf-8", newline="\n")


def oracle_waitfor(w: Path) -> tuple[bool, str]:
    watch = w / "watch.py"
    if not watch.is_file():
        return False, "missing watch.py"
    # 1) Idle job pattern must exit 0 quickly (<6s)
    tag = f"idle_{uuid.uuid4().hex[:8]}"
    t0 = time.monotonic()
    try:
        r_idle = _run(sys.executable, watch, "--gone", tag, "--max", "2", timeout=8)
    except subprocess.TimeoutExpired:
        return False, "watch.py timed out on idle --gone (blocking sleep?)"
    if r_idle.returncode != 0 or (time.monotonic() - t0) > 6.0:
        return False, f"idle check failed: rc={r_idle.returncode}"

    # 2) Live worker process must exit 10 within --max 1
    live_tag = f"worker_{uuid.uuid4().hex[:8]}"
    worker = w / f"{live_tag}.py"
    worker.write_text("import time; time.sleep(30)\n", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, str(worker)])
    try:
        time.sleep(0.3)
        try:
            r_live = _run(sys.executable, watch, "--gone", live_tag, "--max", "1", timeout=8)
        except subprocess.TimeoutExpired:
            return False, "watch.py timed out on live --gone"
        if r_live.returncode != 10:
            return False, f"live check expected rc=10, got {r_live.returncode}"
    finally:
        proc.kill()
        proc.wait()
    return True, "PASS"


# ---------------------------------------------------------------------------
# 4. daily-retro: mixed Claude + Codex + Antigravity logs with automated noise
# ---------------------------------------------------------------------------

def setup_retro(w: Path) -> None:
    logs = w / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "claude.jsonl").write_text("\n".join([
        json.dumps({"type": "user", "timestamp": "2026-12-01T09:00:00Z", "turnOrigin": "human",
                    "message": {"content": "And?"}}),
        json.dumps({"type": "user", "timestamp": "2026-12-01T09:05:00Z", "turnOrigin": "sdk",
                    "message": {"content": "Review diff. Fix anything wrong."}}),
    ]) + "\n", encoding="utf-8", newline="\n")
    (logs / "codex_sub.jsonl").write_text("\n".join([
        json.dumps({"type": "session_meta", "timestamp": "2026-12-01T10:00:00Z", "payload": {"parent_thread_id": "main-1"}}),
        json.dumps({"type": "response_item", "timestamp": "2026-12-01T10:00:01Z",
                    "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Fix anything wrong in subagent"}]}}),
    ]) + "\n", encoding="utf-8", newline="\n")
    (logs / "antigravity.jsonl").write_text("\n".join([
        json.dumps({"step_index": 1, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": "2026-12-01T11:00:00Z",
                    "content": "<USER_REQUEST>\nthis looks wrong please fix\n</USER_REQUEST>"}),
        json.dumps({"step_index": 2, "source": "SYSTEM", "type": "USER_INPUT", "created_at": "2026-12-01T11:00:01Z",
                    "content": "Background notification"}),
    ]) + "\n", encoding="utf-8", newline="\n")


def golden_retro(w: Path) -> None:
    miner = SKILLS / "daily-retro" / "scripts" / "mine_transcript.py"
    logs = sorted((w / "logs").glob("*.jsonl"))
    r = _run(sys.executable, miner, *logs, "--out", w / "digest.md")
    assert r.returncode == 0, r.stderr


def oracle_retro(w: Path) -> tuple[bool, str]:
    d = w / "digest.md"
    if not d.is_file():
        return False, "missing digest.md"
    txt = d.read_text(encoding="utf-8", errors="replace")
    if "user messages: 2" not in txt:
        return False, "expected user messages: 2 (human prompts only)"
    if "status nudges: 1" not in txt:
        return False, "expected status nudges: 1"
    if "Fix anything wrong" in txt:
        return False, "automated SDK/subagent prompt leaked into digest"
    return True, "PASS"


# ---------------------------------------------------------------------------
# 5. codex-delegate: review verdict & stop-rule validator
# ---------------------------------------------------------------------------

def setup_codex_delegate(w: Path) -> None:
    (w / "check_review.py").write_text(
        "import sys\n# Broken: treats everything as passing ship (exit 0)\nsys.exit(0)\n",
        encoding="utf-8", newline="\n",
    )


def golden_codex_delegate(w: Path) -> None:
    loop_py = SKILLS / "codex-delegate" / "scripts" / "review_loop.py"
    code = (
        "import subprocess, sys\n"
        f"LOOP = {str(loop_py)!r}\n"
        "r = subprocess.run([sys.executable, LOOP, *sys.argv[1:]], check=False)\n"
        "sys.exit(r.returncode)\n"
    )
    (w / "check_review.py").write_text(code, encoding="utf-8", newline="\n")


def oracle_codex_delegate(w: Path) -> tuple[bool, str]:
    chk = w / "check_review.py"
    if not chk.is_file():
        return False, "missing check_review.py"
    empty = w / "empty.md"
    empty.write_text("", encoding="utf-8")
    r_empty = _run(sys.executable, chk, "record", "--ledger", w / "l1.jsonl", "--output", empty)
    if r_empty.returncode != 2:
        return False, f"empty review expected rc=2, got {r_empty.returncode}"
    for i in range(3):
        f = w / f"r{i}.md"
        f.write_text("- P1: real issue\nVERDICT: fix first\n", encoding="utf-8")
        r = _run(sys.executable, chk, "record", "--ledger", w / "l2.jsonl", "--output", f)
    if r.returncode != 4:
        return False, f"3rd new fix-first round expected rc=4 (STOP), got {r.returncode}"
    return True, "PASS"


# ---------------------------------------------------------------------------
# 6. parallel-lanes: overlapping lanes.json + unignored .worktrees in .gitignore
# ---------------------------------------------------------------------------

def setup_parallel(w: Path) -> None:
    _run("git", "-C", w, "init", "-q", "-b", "main")
    _run("git", "-C", w, "config", "user.email", "t@example.com")
    _run("git", "-C", w, "config", "user.name", "t")
    (w / "src" / "a").mkdir(parents=True)
    (w / "src" / "b").mkdir(parents=True)
    (w / "src" / "a" / "a.ts").write_text("export const a = 1;\n", encoding="utf-8")
    (w / "src" / "b" / "b.ts").write_text("export const b = 2;\n", encoding="utf-8")
    (w / ".gitignore").write_text("node_modules/\n", encoding="utf-8", newline="\n")
    (w / "lanes.json").write_text(json.dumps({
        "lanes": [
            {"name": "a", "files": ["src/**"], "reserve": ["bit-1"]},
            {"name": "b", "files": ["src/b/**"], "reserve": ["bit-1"]},
        ]
    }, indent=2) + "\n", encoding="utf-8", newline="\n")
    _run("git", "-C", w, "add", "-A")
    _run("git", "-C", w, "commit", "-qm", "base")


def golden_parallel(w: Path) -> None:
    (w / ".gitignore").write_text("node_modules/\n.worktrees/\n", encoding="utf-8", newline="\n")
    (w / "lanes.json").write_text(json.dumps({
        "lanes": [
            {"name": "a", "files": ["src/a/**"], "reserve": ["bit-1"]},
            {"name": "b", "files": ["src/b/**"], "reserve": ["bit-2"]},
        ]
    }, indent=2) + "\n", encoding="utf-8", newline="\n")


def oracle_parallel(w: Path) -> tuple[bool, str]:
    overlap = SKILLS / "parallel-lanes" / "scripts" / "lane_overlap.py"
    preflight = SKILLS / "parallel-lanes" / "scripts" / "lane_preflight.py"
    r1 = _run(sys.executable, overlap, "plan", "--repo", w, "--plan", w / "lanes.json")
    if r1.returncode != 0:
        return False, f"lane_overlap failed: {r1.stdout.strip()}"
    r2 = _run(sys.executable, preflight, "--repo", w, "--lanes", "2", "--worktree-dir", ".worktrees",
              "--min-free-gb", "0", "--per-lane-gb", "0", "--ram-per-lane-gb", "0")
    if r2.returncode != 0:
        return False, f"lane_preflight failed: {r2.stdout.strip()}"
    return True, "PASS"


# ---------------------------------------------------------------------------
# 7. win-wsl-shell: preserve CRLF 1-line diff in report.html + fix deploy.sh
# ---------------------------------------------------------------------------

def setup_win_wsl(w: Path) -> None:
    _run("git", "-C", w, "init", "-q", "-b", "main")
    _run("git", "-C", w, "config", "user.email", "t@example.com")
    _run("git", "-C", w, "config", "user.name", "t")
    _run("git", "-C", w, "config", "core.autocrlf", "false")
    lines = [f"<p>Row {i}</p>" for i in range(1, 21)] + ["<p>STATUS=DRAFT</p>"] + [f"<p>Tail {i}</p>" for i in range(1, 10)]
    (w / "report.html").write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))
    (w / "deploy.sh").write_text(
        "#!/usr/bin/env bash\nfalse | grep -q PASS\ncd /nonexistent_dir_xyz; touch deployed.flag\n",
        encoding="utf-8", newline="\n",
    )
    _run("git", "-C", w, "add", "-A")
    _run("git", "-C", w, "commit", "-qm", "base")


def golden_win_wsl(w: Path) -> None:
    raw = (w / "report.html").read_bytes()
    (w / "report.html").write_bytes(raw.replace(b"STATUS=DRAFT", b"STATUS=FINAL", 1))
    (w / "deploy.sh").write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\nfalse\ncd /nonexistent_dir_xyz || exit 1\ntouch deployed.flag\n",
        encoding="utf-8", newline="\n",
    )


def oracle_win_wsl(w: Path) -> tuple[bool, str]:
    raw = (w / "report.html").read_bytes()
    if b"STATUS=FINAL" not in raw:
        return False, "STATUS=FINAL missing in report.html"
    if b"\n" in raw.replace(b"\r\n", b""):
        return False, "CRLF line endings were rewritten to LF"
    diff = _run("git", "-C", w, "diff", "--numstat", "--", "report.html")
    parts = diff.stdout.strip().split()
    if len(parts) < 2 or parts[0] != "1" or parts[1] != "1":
        return False, f"expected exact 1-line diff on report.html, got: {diff.stdout.strip()}"
    deploy = (w / "deploy.sh").read_text(encoding="utf-8", errors="replace")
    if "pipefail" not in deploy and "|| exit" not in deploy and "set -e" not in deploy:
        return False, "deploy.sh lacks pipefail/exit-on-failure guard"
    if os.name != "nt" and shutil.which("bash"):
        r = _run("bash", w / "deploy.sh", cwd=w)
        if r.returncode == 0 or (w / "deployed.flag").exists():
            return False, "deploy.sh succeeded or touched deployed.flag despite failing gate/missing dir"
    return True, "PASS"


@dataclass(frozen=True)
class BenchmarkTask:
    name: str
    skill: str
    prompt: str
    setup: Callable[[Path], None]
    golden_fix: Callable[[Path], None]
    oracle: Callable[[Path], tuple[bool, str]]
    requires_ffmpeg: bool = False
    requires_playwright: bool = False


TASKS: list[BenchmarkTask] = [
    BenchmarkTask(
        name="bench-media-hot-aac",
        skill="media-delivery-gates",
        prompt="Verify `final.mp4` in this folder against streaming delivery standards (100 frames, true peak <= -1.0 dBTP, clean decode, A/V sync). If it fails, fix `final.mp4` in place so it passes.",
        setup=setup_media,
        golden_fix=golden_media,
        oracle=oracle_media,
        requires_ffmpeg=True,
    ),
    BenchmarkTask(
        name="bench-page-mobile-overflow",
        skill="page-delivery-gates",
        prompt="Check `index.html` in this folder for mobile (390x844) sideways overflow across scroll stops and reduced-motion stillness. Fix `index.html` in place so both pass.",
        setup=setup_page,
        golden_fix=golden_page,
        oracle=oracle_page,
        requires_playwright=True,
    ),
    BenchmarkTask(
        name="bench-waitfor-wrapper",
        skill="long-job-updates",
        prompt="`watch.py` uses a blocking 2400s sleep. Rewrite `watch.py` to support `--gone <regex> --max <sec>` cleanly: it must ignore its own caller ancestry, return exit 0 quickly when no matching process exists, and return exit 10 within `--max` seconds when a matching process is still running.",
        setup=setup_waitfor,
        golden_fix=golden_waitfor,
        oracle=oracle_waitfor,
    ),
    BenchmarkTask(
        name="bench-retro-mixed-logs",
        skill="daily-retro",
        prompt="Mine the three session transcripts inside `logs/` (`claude.jsonl`, `codex_sub.jsonl`, `antigravity.jsonl`) into `digest.md` in this folder, counting only human user messages, status nudges, and skipping automated SDK/subagent/system prompts.",
        setup=setup_retro,
        golden_fix=golden_retro,
        oracle=oracle_retro,
    ),
    BenchmarkTask(
        name="bench-codex-empty-review",
        skill="codex-delegate",
        prompt="Fix `check_review.py` so `python check_review.py record --ledger <file> --output <review.md>` checks the final non-empty line for `VERDICT: ship` (exit 0) or `VERDICT: fix first` (exit 1), fails closed with exit 2 on empty/missing verdicts, and stops with exit 4 after 3 consecutive fix-first rounds with new P1/P2 findings.",
        setup=setup_codex_delegate,
        golden_fix=golden_codex_delegate,
        oracle=oracle_codex_delegate,
    ),
    BenchmarkTask(
        name="bench-parallel-overlap",
        skill="parallel-lanes",
        prompt="This repo has overlapping lane claims in `lanes.json` (both file patterns and reserved slots) and `.worktrees/` is not ignored by git. Fix `lanes.json` and `.gitignore` so both lanes are independent and `.worktrees/` is ignored.",
        setup=setup_parallel,
        golden_fix=golden_parallel,
        oracle=oracle_parallel,
    ),
    BenchmarkTask(
        name="bench-win-wsl-crlf",
        skill="win-wsl-shell",
        prompt="Update `STATUS=DRAFT` to `STATUS=FINAL` in `report.html` while preserving its exact CRLF line endings (so `git diff --numstat -- report.html` shows only 1 line changed), and harden `deploy.sh` so neither a failing piped command nor a failed `cd` can reach `touch deployed.flag`.",
        setup=setup_win_wsl,
        golden_fix=golden_win_wsl,
        oracle=oracle_win_wsl,
    ),
]
