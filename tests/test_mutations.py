"""Continuous CI mutation suite: 20 named single-rule mutants across all 6 script-backed skills.

Each test copies a script to tmp_path, injects ONE surgical defect (asserting the target
line exists first so no mutant can silently become a no-op), and proves the matching
incident check FAILS (100% kill rate).
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from conftest import SKILLS, make_clip, needs_ffmpeg, run


def _mutate(src_path: Path, tmp_path: Path, old: str, new: str) -> Path:
    text = src_path.read_text(encoding="utf-8")
    assert old in text, f"Mutation target not found in {src_path.name}: {old!r}"
    out = tmp_path / src_path.name
    out.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")
    return out


# ---------------- 1-4: media-delivery-gates / gate_deliverable.py ----------------

GATE_DELIV = SKILLS / "media-delivery-gates" / "scripts" / "gate_deliverable.py"


@needs_ffmpeg
def test_mutant_gate_deliverable_true_peak_check_removed(tmp_path: Path):
    m = _mutate(GATE_DELIV, tmp_path, "if float(tp_str) > args.max_tp:", "if False:")
    hot = make_clip(tmp_path / "hot.mp4", amplitude=1.085)
    assert run(sys.executable, m, hot, "--frames", "100", "--lufs", "-3.5", "--lufs-tol", "1.5").returncode == 0


@needs_ffmpeg
def test_mutant_gate_deliverable_decode_check_removed(tmp_path: Path):
    m = _mutate(GATE_DELIV, tmp_path, "if dec.returncode != 0 or derr:", "if False:")
    clip = make_clip(tmp_path / "corrupt.mp4")
    data = bytearray(clip.read_bytes())
    s, e = len(data) * 3 // 10, len(data) * 7 // 10
    data[s:e] = bytes((i * 151 + 7) % 256 for i in range(e - s))
    clip.write_bytes(bytes(data))
    assert run(sys.executable, m, clip, "--frames", "100", "--lufs", "-21", "--lufs-tol", "30").returncode == 0


@needs_ffmpeg
def test_mutant_gate_deliverable_frame_mismatch_removed(tmp_path: Path):
    m = _mutate(GATE_DELIV, tmp_path, 'bad(f"frames {n_val}, want {args.frames}")', "pass")
    clip = make_clip(tmp_path / "clip.mp4")
    assert run(sys.executable, m, clip, "--frames", "120", "--lufs", "-21", "--lufs-tol", "1.5").returncode == 0


@needs_ffmpeg
def test_mutant_gate_deliverable_pkt_span_fallback_removed(tmp_path: Path):
    m = _mutate(GATE_DELIV, tmp_path, "if not is_num(vs) or not is_num(vd):", "if False:")
    mkv = tmp_path / "mismatch.mkv"
    run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=1",
        "-f", "lavfi", "-i", "aevalsrc=0.125*sin(2*PI*997*t):s=48000:d=3",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", mkv)
    r = run(sys.executable, m, mkv, "--lufs", "-21", "--lufs-tol", "1.5")
    assert "differ by more than" not in r.stdout


# ---------------- 5-6: contact_sheet.py & progress_sheet.py ----------------

CONTACT_PY = SKILLS / "media-delivery-gates" / "scripts" / "contact_sheet.py"
PROGRESS_PY = SKILLS / "long-job-updates" / "scripts" / "progress_sheet.py"


@needs_ffmpeg
def test_mutant_contact_sheet_floor_instead_of_ceil(tmp_path: Path):
    m = _mutate(CONTACT_PY, tmp_path, "math.ceil((end_s - start_s) / step_s)", "int((end_s - start_s) / step_s)")
    clip = make_clip(tmp_path / "v.mp4")
    r = run(sys.executable, m, clip, tmp_path / "s.jpg", "0", "1.1", "0.5", "5")
    assert "3 frames" not in r.stdout


def test_mutant_progress_sheet_drive_colon_bug(tmp_path: Path):
    m = _mutate(PROGRESS_PY, tmp_path, r're.compile(r"^(.{2,}):([0-9]+(?:\.[0-9]+)?)$")', 're.compile(r"^([^:]+):(.*)$")')
    spec = importlib.util.spec_from_file_location("mut_ps", m)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    p, _ = mod.parse_spec(r"C:\work\1234.mp4")
    assert str(p) == "C"  # broken regex splits on Windows drive colon!


# ---------------- 7-9: long-job-updates / waitfor.py ----------------

WAITFOR_PY = SKILLS / "long-job-updates" / "scripts" / "waitfor.py"


def test_mutant_waitfor_ancestry_skip_removed(tmp_path: Path):
    m = _mutate(WAITFOR_PY, tmp_path, "skip = _ancestors(table, os.getpid())", "skip = {os.getpid()}")
    name = f"nosuch_{uuid.uuid4().hex[:8]}"
    cmd = f'"{sys.executable}" "{m}" --gone {name} --max 1'
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=15)
    assert r.returncode == 10  # matches its own caller shell!


def test_mutant_waitfor_invalid_regex_not_rejected(tmp_path: Path):
    m = _mutate(WAITFOR_PY, tmp_path, "except re.error as exc:", "except ZeroDivisionError as exc:")
    r = run(sys.executable, m, "--gone", "(unclosed", "--max", "1")
    assert r.returncode != 2


def test_mutant_waitfor_max_exit_10_broken(tmp_path: Path):
    m = _mutate(WAITFOR_PY, tmp_path, 'return 0 if state == "DONE" else 10', "return 0")
    r = run(sys.executable, m, "--file", tmp_path / "never.txt", "--max", "0")
    assert r.returncode == 0


# ---------------- 10-12: daily-retro / mine_transcript.py ----------------

MINE_PY = SKILLS / "daily-retro" / "scripts" / "mine_transcript.py"


def _load_mod(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_mutant_mine_transcript_turn_origin_ignored(tmp_path: Path):
    m = _mutate(MINE_PY, tmp_path, 'return origin != "human"', "return False")
    mod = _load_mod(m, "mut_mine_1")
    p = tmp_path / "s.jsonl"
    p.write_text(json.dumps({"type": "user", "timestamp": "2026-10-25T09:00:00Z", "turnOrigin": "peer",
                             "message": {"content": "Lane 3 finished"}}) + "\n")
    users, *_ = mod.mine([p])
    assert len(users) == 1  # leaked peer prompt!


def test_mutant_mine_transcript_whole_auto_session_kept(tmp_path: Path):
    m = _mutate(MINE_PY, tmp_path, "if f_auto and not f_users and not include_automated:", "if False:")
    mod = _load_mod(m, "mut_mine_2")
    p = tmp_path / "auto.jsonl"
    p.write_text("\n".join([
        json.dumps({"type": "user", "timestamp": "2026-10-25T10:00:00Z", "turnOrigin": "sdk", "message": {"content": "x"}}),
        json.dumps({"type": "assistant", "timestamp": "2026-10-25T10:00:01Z",
                    "message": {"content": [{"type": "tool_use", "id": "1", "name": "Bash", "input": {}}]}}),
        json.dumps({"type": "user", "timestamp": "2026-10-25T10:00:02Z",
                    "message": {"content": [{"type": "tool_result", "tool_use_id": "1", "is_error": True, "content": "err"}]}}),
    ]) + "\n")
    _, errors, *_ = mod.mine([p])
    assert len(errors) == 1  # leaked automated session errors!


def test_mutant_mine_transcript_codex_subagent_kept(tmp_path: Path):
    m = _mutate(MINE_PY, tmp_path, "if is_subagent and not include_automated:", "if False:")
    mod = _load_mod(m, "mut_mine_3")
    p = tmp_path / "rollout-sub.jsonl"
    p.write_text("\n".join([
        json.dumps({"type": "session_meta", "timestamp": "2026-12-01T10:00:00Z", "payload": {"parent_thread_id": "m1"}}),
        json.dumps({"type": "response_item", "timestamp": "2026-12-01T10:00:01Z",
                    "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Fix anything wrong"}]}}),
    ]) + "\n")
    users, *_ = mod.mine([p])
    assert len(users) == 1


# ---------------- 13-15: codex-delegate / review_loop.py ----------------

LOOP_PY = SKILLS / "codex-delegate" / "scripts" / "review_loop.py"


def test_mutant_review_loop_missing_verdict_accepted(tmp_path: Path):
    m = _mutate(LOOP_PY, tmp_path, "return m.group(1).lower() if m else None", 'return m.group(1).lower() if m else "ship"')
    out = tmp_path / "empty.md"
    out.write_text("Looks fine overall.\n")
    r = run(sys.executable, m, "record", "--ledger", tmp_path / "l.jsonl", "--output", out)
    assert r.returncode == 0  # should be 2!


def test_mutant_review_loop_pin_exit_3_disabled(tmp_path: Path):
    m = _mutate(LOOP_PY, tmp_path, 'if entry["round"] + 1 >= PIN_FROM:', "if False:")
    for i, new in enumerate(("1", "1", "0")):
        out = tmp_path / f"r{i}.md"
        out.write_text("- P2: finding\nVERDICT: fix first\n")
        r = run(sys.executable, m, "record", "--ledger", tmp_path / "l.jsonl", "--output", out, "--new", new)
    assert r.returncode == 1  # should be 3!


def test_mutant_review_loop_stop_exit_4_disabled(tmp_path: Path):
    m = _mutate(LOOP_PY, tmp_path, 'if len(last) == STOP_AFTER and all(r["verdict"] == "fix first" and r["new"] > 0 for r in last):', "if False:")
    for i in range(3):
        out = tmp_path / f"r{i}.md"
        out.write_text("- P2: new\nVERDICT: fix first\n")
        r = run(sys.executable, m, "record", "--ledger", tmp_path / "l.jsonl", "--output", out)
    assert r.returncode != 4


# ---------------- 16-18: parallel-lanes ----------------

OVERLAP_PY = SKILLS / "parallel-lanes" / "scripts" / "lane_overlap.py"
PREFLIGHT_PY = SKILLS / "parallel-lanes" / "scripts" / "lane_preflight.py"
REMOVE_PY = SKILLS / "parallel-lanes" / "scripts" / "worktree_safe_remove.py"


def _init_repo(d: Path) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    run("git", "-C", d, "init", "-q", "-b", "main")
    run("git", "-C", d, "config", "user.email", "t@example.com")
    run("git", "-C", d, "config", "user.name", "t")
    (d / "a.txt").write_text("ok\n")
    run("git", "-C", d, "add", "-A")
    run("git", "-C", d, "commit", "-qm", "base")
    return d


def test_mutant_lane_overlap_reserved_slot_ignored(tmp_path: Path):
    m = _mutate(OVERLAP_PY, tmp_path, 'for slot in lane.get("reserve", []):', "for slot in []:")
    repo = _init_repo(tmp_path / "repo")
    plan = tmp_path / "lanes.json"
    plan.write_text(json.dumps({"lanes": [
        {"name": "a", "files": ["a/**"], "reserve": ["bit-7"]},
        {"name": "b", "files": ["b/**"], "reserve": ["bit-7"]},
    ]}))
    assert run(sys.executable, m, "plan", "--repo", repo, "--plan", plan).returncode == 0


def test_mutant_lane_preflight_gitignore_check_disabled(tmp_path: Path):
    m = _mutate(PREFLIGHT_PY, tmp_path, 'if r.returncode != 0:\n        problems.append("git (add it to .gitignore)")', 'if False:\n        problems.append("git (add it to .gitignore)")')
    repo = _init_repo(tmp_path / "repo")
    r = run(sys.executable, m, "--repo", repo, "--lanes", "1", "--min-free-gb", "0", "--per-lane-gb", "0", "--ram-per-lane-gb", "0")
    assert r.returncode == 0


def test_mutant_worktree_safe_remove_untracked_refusal_disabled(tmp_path: Path):
    m = _mutate(REMOVE_PY, tmp_path, "elif extra:", "elif False:")
    repo = _init_repo(tmp_path / "repo")
    wt = tmp_path / "wt"
    run("git", "-C", repo, "worktree", "add", "-q", "-b", "lane-a", wt)
    (wt / ".env").write_text("SECRET=1\n")
    r = run(sys.executable, m, "--repo", repo, "--worktree", wt, "--dry-run", "--windows-processes-checked")
    assert "untracked or ignored file(s)" not in r.stdout


# ---------------- 19-20: page-delivery-gates / gate_page.py ----------------

GATE_PAGE_PY = SKILLS / "page-delivery-gates" / "scripts" / "gate_page.py"
HAS_PLAYWRIGHT = importlib.util.find_spec("playwright") is not None and importlib.util.find_spec("PIL") is not None


@pytest.mark.skipif(not HAS_PLAYWRIGHT, reason="playwright and pillow not installed")
def test_mutant_gate_page_scroll_overflow_missed_at_top_only(tmp_path: Path):
    m = _mutate(GATE_PAGE_PY, tmp_path, "while y is not None:", "while y == 0:")
    html = tmp_path / "overflow.html"
    html.write_text(
        "<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<style>body{margin:0}section{height:120vh}.stamp{display:none;position:absolute;top:130vh;width:430px;height:30px}.stamp.on{display:block}</style>"
        "</head><body><section>hi</section><div class='stamp'></div>"
        "<script>addEventListener('scroll',()=>{if(scrollY>200)document.querySelector('.stamp').classList.add('on')});</script>"
        "</body></html>"
    )
    r = run(sys.executable, m, html, "--viewport", "390x844", "--settle-ms", "100")
    assert r.returncode == 0


@pytest.mark.skipif(not HAS_PLAYWRIGHT, reason="playwright and pillow not installed")
def test_mutant_gate_page_offscreen_canvas_not_refused(tmp_path: Path):
    m = _mutate(
        GATE_PAGE_PY,
        tmp_path,
        "for (const proto of [HTMLCanvasElement.prototype, window.OffscreenCanvas && OffscreenCanvas.prototype]) {",
        "for (const proto of [HTMLCanvasElement.prototype]) {",
    )
    html = tmp_path / "offscreen.html"
    html.write_text(
        "<!doctype html><html><body><p>text</p>"
        "<script>const off = new OffscreenCanvas(10,10); const gl = off.getContext('webgl'); if (!gl) throw new Error('blocked');</script>"
        "</body></html>"
    )
    r = run(sys.executable, m, html, "--viewport", "1440x900", "--settle-ms", "50")
    assert r.returncode == 0
