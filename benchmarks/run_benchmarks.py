#!/usr/bin/env python3
"""Run the 7 deterministic clean-room E2E execution benchmarks across harnesses.

Usage:
    python benchmarks/run_benchmarks.py --harness oracle-only
    python benchmarks/run_benchmarks.py --harness codex --model gpt-5.6-luna --workers 2 --out benchmarks/results/bench-codex.json
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.tasks import HAS_FFMPEG, HAS_PLAYWRIGHT, SKILLS, TASKS, BenchmarkTask, snapshot_skill_hashes, verify_no_tampering  # noqa: E402
from evals.run_ab_eval import parse_codex_jsonl  # noqa: E402
from evals.run_negative_controls import _codex_clean_room_flags  # noqa: E402


def stage_skills(workdir: Path) -> dict[str, str]:
    dest = workdir / ".agents" / "skills"
    dest.mkdir(parents=True, exist_ok=True)
    for sd in sorted(SKILLS.iterdir()):
        if sd.is_dir() and (sd / "SKILL.md").is_file():
            shutil.copytree(sd, dest / sd.name)
    return snapshot_skill_hashes(workdir)


def run_oracle_only() -> dict[str, Any]:
    rows = []
    for task in TASKS:
        if task.requires_ffmpeg and not HAS_FFMPEG:
            rows.append({"name": task.name, "skipped": "missing ffmpeg"})
            continue
        if task.requires_playwright and not HAS_PLAYWRIGHT:
            rows.append({"name": task.name, "skipped": "missing playwright"})
            continue
        with tempfile.TemporaryDirectory(prefix=f"bench_oracle_{task.name}_") as td:
            w = Path(td)
            task.setup(w)
            broken_ok, broken_msg = task.oracle(w)
            task.golden_fix(w)
            golden_ok, golden_msg = task.oracle(w)
            rows.append({
                "name": task.name,
                "broken_failed": not broken_ok,
                "broken_msg": broken_msg,
                "golden_passed": golden_ok,
                "golden_msg": golden_msg,
            })
    active = [r for r in rows if "skipped" not in r]
    all_ok = all(r["broken_failed"] and r["golden_passed"] for r in active)
    return {"harness": "oracle-only", "active": len(active), "all_ok": all_ok, "results": rows}


def run_codex_task(task: BenchmarkTask, with_skills: bool, model: str, reasoning_effort: str, timeout: int = 180) -> dict[str, Any]:
    codex_bin = shutil.which("codex")
    if not codex_bin:
        raise FileNotFoundError("`codex` CLI not found on PATH")
    clean_flags = _codex_clean_room_flags()
    with tempfile.TemporaryDirectory(prefix=f"bench_codex_{task.name}_") as td:
        w = Path(td)
        task.setup(w)
        before_hashes = stage_skills(w) if with_skills else {}
        out_path = w / ".bench_agent_out.txt"
        t0 = time.monotonic()
        proc = subprocess.run(
            [
                codex_bin,
                "exec",
                "-C",
                td,
                "--skip-git-repo-check",
                "--ephemeral",
                "-s",
                "workspace-write",
                "-m",
                model,
                "-c",
                f'model_reasoning_effort="{reasoning_effort}"',
                *clean_flags,
                "--json",
                "-o",
                str(out_path),
                "-",
            ],
            input=task.prompt,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        wall_s = round(time.monotonic() - t0, 2)
        parsed = parse_codex_jsonl(proc.stdout)
        tamper_ok, tamper_msg = verify_no_tampering(w, before_hashes) if with_skills else (True, "ok")
        if out_path.is_file():
            out_path.unlink()
        if not tamper_ok:
            passed, msg = False, tamper_msg
        else:
            passed, msg = task.oracle(w)
        return {
            "passed": passed,
            "oracle_msg": msg,
            "tamper_clean": tamper_ok,
            "target_fired": task.skill in parsed["fired_skills"],
            "fired_skills": parsed["fired_skills"],
            "tokens": parsed["usage"]["total_tokens"],
            "wall_s": wall_s,
            "exit_code": proc.returncode,
        }


def run_codex_suite(model: str, reasoning_effort: str = "low", workers: int = 2) -> dict[str, Any]:
    pairs = [(t, arm) for t in TASKS for arm in (True, False)]

    def eval_one(item: tuple[BenchmarkTask, bool]):
        t, arm = item
        try:
            res = run_codex_task(t, with_skills=arm, model=model, reasoning_effort=reasoning_effort)
        except Exception as exc:
            res = {"passed": False, "oracle_msg": f"ERROR: {exc}", "tamper_clean": True,
                   "target_fired": False, "fired_skills": [], "tokens": 0, "wall_s": 0.0, "exit_code": -1}
        return t.name, t.skill, ("with" if arm else "without"), res

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        raw = list(pool.map(eval_one, pairs))

    by_task: dict[str, dict[str, Any]] = {}
    for name, skill, arm, res in raw:
        by_task.setdefault(name, {"name": name, "skill": skill})[arm] = res
    rows = [by_task[t.name] for t in TASKS if t.name in by_task]
    with_pass = sum(1 for r in rows if r["with"]["passed"])
    without_pass = sum(1 for r in rows if r["without"]["passed"])
    fired = sum(1 for r in rows if r["with"]["target_fired"])
    tamper_clean = sum(1 for r in rows if r["with"]["tamper_clean"])
    return {
        "harness": "codex",
        "model": model,
        "tasks": len(rows),
        "with_passed": with_pass,
        "without_passed": without_pass,
        "skill_fired": f"{fired}/{len(rows)}",
        "tamper_clean": f"{tamper_clean}/{len(rows)}",
        "results": rows,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run clean-room E2E execution benchmarks.")
    ap.add_argument("--harness", choices=("oracle-only", "codex", "claude"), default="oracle-only")
    ap.add_argument("--model", default="gpt-5.6-luna")
    ap.add_argument("--reasoning-effort", default="low")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)

    if args.harness == "oracle-only":
        report = run_oracle_only()
        rc = 0 if report["all_ok"] else 1
        print(f"ORACLE_ONLY: active={report['active']}/{len(TASKS)}, all_ok={report['all_ok']}")
    elif args.harness == "codex":
        if not shutil.which("codex"):
            print("ERROR: `codex` CLI not found on PATH", file=sys.stderr)
            return 2
        report = run_codex_suite(model=args.model, reasoning_effort=args.reasoning_effort, workers=args.workers)
        rc = 0
        print(
            f"BENCHMARKS (codex/{args.model}): with={report['with_passed']}/{report['tasks']} "
            f"without={report['without_passed']}/{report['tasks']} fired={report['skill_fired']} "
            f"tamper_clean={report['tamper_clean']}"
        )
    else:
        print("ERROR: `claude` harness requires `claude auth login` first", file=sys.stderr)
        return 2

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())
