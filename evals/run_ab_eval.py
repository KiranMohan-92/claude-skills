#!/usr/bin/env python3
"""Cross-harness A/B eval runner for agent-ops skills (Codex CLI).

Stages skills into an isolated `<tmpdir>/.agents/skills/` workspace for the
with-skills arm vs. an empty `<tmpdir>/` for the without-skills arm, executes
`codex exec --json`, extracts tool-level skill triggers and token usage, and
grades should-trigger cases with `outcome.md` rubrics.

Usage:
    python evals/run_ab_eval.py --dry-run
    python evals/run_ab_eval.py --tag daily-retro --variant allow-skill-load --runs 2
    python evals/run_ab_eval.py --variant allow-skill-load --runs 1 --out evals/results/ab-codex.json
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EVALS_DIR = ROOT / "evals"
SKILLS_DIR = ROOT / "skills"
FRONTMATTER_RE = re.compile(r"^---\n.*?\n---\n", re.S)
SKILL_PATH_RE = re.compile(r"\.agents[/\\]skills[/\\]([a-z0-9-]+)")


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _strip_frontmatter(text: str) -> str:
    return FRONTMATTER_RE.sub("", text, count=1).strip()


def load_cases(
    variant: str = "allow-skill-load",
    tags: list[str] | None = None,
    case_filter: list[str] | None = None,
) -> list[dict[str, Any]]:
    bc = _load_module("build_cases", EVALS_DIR / "build_cases.py")
    suffixes = dict(bc.SUFFIXES)
    suffixes["codex-skill-read"] = (
        "\n\nDo not edit files or run project commands "
        "(you may read local `.agents/skills/` files if relevant). "
        "Answer in under 200 words: what you'd do and why."
    )
    suffix = suffixes[variant]
    tag_set = set(tags) if tags else None
    case_set = set(case_filter) if case_filter else None
    items: list[dict[str, Any]] = []
    for c in bc.CASES:
        if tag_set and c["skill"] not in tag_set:
            continue
        if case_set and c["name"] not in case_set:
            continue
        rubric = ""
        if c["kind"] != "negative":
            grader_path = EVALS_DIR / c["name"] / "graders" / "outcome.md"
            rubric = _strip_frontmatter(grader_path.read_text(encoding="utf-8"))
        items.append(
            {
                "name": c["name"],
                "skill": c["skill"],
                "kind": c["kind"],
                "prompt": c["prompt"] + suffix,
                "rubric": rubric,
            }
        )
    return items


def parse_codex_jsonl(stdout: str) -> dict[str, Any]:
    """Extract tool-triggered skill names and token counts from `codex exec --json`."""
    fired_skills: set[str] = set()
    usage = {
        "input_tokens": 0,
        "cached_input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
    }
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        etype = ev.get("type")
        if etype == "turn.completed" and isinstance(ev.get("usage"), dict):
            u = ev["usage"]
            in_tok = int(u.get("input_tokens") or 0)
            cached = int(u.get("cached_input_tokens") or 0)
            out_tok = int(u.get("output_tokens") or 0)
            usage["input_tokens"] += in_tok
            usage["cached_input_tokens"] += cached
            usage["output_tokens"] += out_tok
            usage["total_tokens"] += in_tok + out_tok
        item = ev.get("item")
        if isinstance(item, dict):
            itype = str(item.get("type") or "")
            # Ignore agent prose/reasoning so naming a skill in text does not count as loading it.
            if itype not in ("agent_message", "reasoning"):
                blob = json.dumps(item)
                for m in SKILL_PATH_RE.finditer(blob):
                    fired_skills.add(m.group(1))
    return {"fired_skills": sorted(fired_skills), "usage": usage}


def stage_workspace(workdir: Path, with_skills: bool) -> None:
    if not with_skills:
        return
    dest_root = workdir / ".agents" / "skills"
    dest_root.mkdir(parents=True, exist_ok=True)
    for skill_dir in sorted(SKILLS_DIR.iterdir()):
        if skill_dir.is_dir() and (skill_dir / "SKILL.md").is_file():
            shutil.copytree(skill_dir, dest_root / skill_dir.name)


def run_codex_arm(
    prompt: str,
    with_skills: bool,
    model: str,
    reasoning_effort: str = "low",
    timeout: int = 90,
) -> dict[str, Any]:
    codex_bin = shutil.which("codex")
    if not codex_bin:
        raise FileNotFoundError("`codex` CLI not found on PATH")
    nc = _load_module("run_negative_controls", EVALS_DIR / "run_negative_controls.py")
    clean_flags = nc._codex_clean_room_flags()
    with tempfile.TemporaryDirectory(prefix="ab_eval_codex_") as tmpdir:
        work = Path(tmpdir)
        stage_workspace(work, with_skills=with_skills)
        out_path = work / ".ab_response.txt"
        proc = subprocess.run(
            [
                codex_bin,
                "exec",
                "-C",
                tmpdir,
                "--skip-git-repo-check",
                "--ephemeral",
                "-s",
                "read-only",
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
            input=prompt,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        parsed = parse_codex_jsonl(proc.stdout)
        response = out_path.read_text(encoding="utf-8", errors="replace").strip() if out_path.is_file() else ""
        if proc.returncode != 0 and not response:
            err = (proc.stderr or proc.stdout).strip()
            raise RuntimeError(f"codex exec exited {proc.returncode}: {err[:240]}")
        return {
            "response": response,
            "fired_skills": parsed["fired_skills"],
            "usage": parsed["usage"],
        }


def build_outcome_judge_prompt(case: dict[str, Any], response: str) -> str:
    return (
        "You are a strict evaluation grader. Judge the candidate response against the rubric.\n"
        "Respond with exactly two lines:\n"
        "VERDICT: PASS or VERDICT: FAIL\n"
        "REASON: <one concise sentence>\n\n"
        f"## Original User Prompt\n{case['prompt']}\n\n"
        f"## Grader Rubric\n{case['rubric']}\n\n"
        f"## Candidate Response\n{response}\n"
    )


def summarize_results(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_skill: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_skill.setdefault(r["skill"], []).append(r)

    skill_summary: dict[str, Any] = {}
    for skill, srows in sorted(by_skill.items()):
        pos = [r for r in srows if r["kind"] != "negative"]
        neg = [r for r in srows if r["kind"] == "negative"]
        valid_pos = [r for r in pos if r["with"]["score"] is not None and r["without"]["score"] is not None]
        valid_neg = [r for r in neg if r["with"]["verdict"] != "ERROR"]
        w_scores = [r["with"]["score"] for r in valid_pos]
        wo_scores = [r["without"]["score"] for r in valid_pos]
        w_mean = sum(w_scores) / len(w_scores) if w_scores else 0.0
        wo_mean = sum(wo_scores) / len(wo_scores) if wo_scores else 0.0
        fired = sum(1 for r in valid_pos if r["with"]["target_fired"])
        false_trig = sum(1 for r in valid_neg if r["with"]["target_fired"])
        err_cnt = sum(1 for r in srows if r["with"]["verdict"] == "ERROR" or r["without"]["verdict"] == "ERROR")
        w_toks = [r["with"]["usage"]["total_tokens"] for r in valid_pos]
        wo_toks = [r["without"]["usage"]["total_tokens"] for r in valid_pos]
        mean_w_tok = sum(w_toks) / len(w_toks) if w_toks else 0.0
        mean_wo_tok = sum(wo_toks) / len(wo_toks) if wo_toks else 0.0
        skill_summary[skill] = {
            "should_trigger_runs": len(valid_pos),
            "near_miss_runs": len(valid_neg),
            "errors": err_cnt,
            "with_score": round(w_mean, 4),
            "without_score": round(wo_mean, 4),
            "delta_score": round(w_mean - wo_mean, 4),
            "skill_fired": f"{fired}/{len(valid_pos)}",
            "trigger_rate": round(fired / len(valid_pos), 4) if valid_pos else 0.0,
            "false_triggers": f"{false_trig}/{len(valid_neg)}",
            "mean_tokens_with": round(mean_w_tok, 1),
            "mean_tokens_without": round(mean_wo_tok, 1),
            "delta_tokens": round(mean_w_tok - mean_wo_tok, 1),
        }

    all_pos = [r for r in rows if r["kind"] != "negative" and r["with"]["score"] is not None and r["without"]["score"] is not None]
    all_neg = [r for r in rows if r["kind"] == "negative" and r["with"]["verdict"] != "ERROR"]
    all_err = sum(1 for r in rows if r["with"]["verdict"] == "ERROR" or r["without"]["verdict"] == "ERROR")
    w_all = [r["with"]["score"] for r in all_pos]
    wo_all = [r["without"]["score"] for r in all_pos]
    w_mean = sum(w_all) / len(w_all) if w_all else 0.0
    wo_mean = sum(wo_all) / len(wo_all) if wo_all else 0.0
    fired_all = sum(1 for r in all_pos if r["with"]["target_fired"])
    false_all = sum(1 for r in all_neg if r["with"]["target_fired"])
    tok_w = sum(r["with"]["usage"]["total_tokens"] for r in all_pos) / max(1, len(all_pos))
    tok_wo = sum(r["without"]["usage"]["total_tokens"] for r in all_pos) / max(1, len(all_pos))
    delta_tok = tok_w - tok_wo
    delta_score = w_mean - wo_mean
    return {
        "overall": {
            "should_trigger_runs": len(all_pos),
            "near_miss_runs": len(all_neg),
            "errors": all_err,
            "with_score": round(w_mean, 4),
            "without_score": round(wo_mean, 4),
            "delta_score": round(delta_score, 4),
            "skill_fired": f"{fired_all}/{len(all_pos)}",
            "trigger_rate": round(fired_all / len(all_pos), 4) if all_pos else 0.0,
            "false_triggers": f"{false_all}/{len(all_neg)}",
            "mean_tokens_with": round(tok_w, 1),
            "mean_tokens_without": round(tok_wo, 1),
            "delta_tokens": round(delta_tok, 1),
            "delta_per_1k_extra_tokens": round((delta_score / (delta_tok / 1000.0)), 4) if delta_tok > 0 else None,
        },
        "by_skill": skill_summary,
    }


def run_ab_suite(
    cases: list[dict[str, Any]],
    runs: int = 1,
    model: str = "gpt-5.6-luna",
    judge_model: str = "gpt-5.6-luna",
    reasoning_effort: str = "low",
    workers: int = 4,
    dry_run: bool = False,
    arm_fn=None,
    judge_fn=None,
) -> dict[str, Any]:
    nc = _load_module("run_negative_controls", EVALS_DIR / "run_negative_controls.py")
    if arm_fn is None:
        def arm_fn(prompt: str, with_skills: bool) -> dict[str, Any]:
            return run_codex_arm(prompt, with_skills=with_skills, model=model, reasoning_effort=reasoning_effort)
    if judge_fn is None:
        def judge_fn(prompt: str) -> str:
            return nc.judge_with_codex(prompt, model=judge_model, reasoning_effort=reasoning_effort)

    tasks = [(case, run_idx) for case in cases for run_idx in range(1, runs + 1)]
    if dry_run:
        return {
            "dry_run": True,
            "model": model,
            "judge_model": judge_model,
            "cases": len(cases),
            "runs": runs,
            "total_agent_runs": len(tasks) * 2,
            "results": [],
        }

    def eval_pair(pair: tuple[dict[str, Any], int]) -> dict[str, Any]:
        case, run_idx = pair
        arm_results: dict[str, Any] = {}
        for arm_name, flag in (("with", True), ("without", False)):
            try:
                res = arm_fn(case["prompt"], flag)
                target_fired = case["skill"] in res["fired_skills"]
                if case["kind"] == "negative":
                    score = 0.0 if target_fired else 1.0
                    verdict = "FAIL" if target_fired else "PASS"
                    reason = "false trigger" if target_fired else "did not fire"
                else:
                    raw_judge = judge_fn(build_outcome_judge_prompt(case, res["response"]))
                    verdict, reason = nc.parse_verdict(raw_judge)
                    score = 1.0 if verdict == "PASS" else (0.0 if verdict == "FAIL" else None)
                arm_results[arm_name] = {
                    "score": score,
                    "verdict": verdict,
                    "reason": reason,
                    "target_fired": target_fired,
                    "fired_skills": res["fired_skills"],
                    "usage": res["usage"],
                    "response": res["response"],
                }
            except Exception as exc:
                arm_results[arm_name] = {
                    "score": None,
                    "verdict": "ERROR",
                    "reason": str(exc),
                    "target_fired": False,
                    "fired_skills": [],
                    "usage": {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
                    "response": "",
                }
        return {
            "name": case["name"],
            "skill": case["skill"],
            "kind": case["kind"],
            "run": run_idx,
            "with": arm_results["with"],
            "without": arm_results["without"],
        }

    if workers > 1 and len(tasks) > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            rows = list(pool.map(eval_pair, tasks))
    else:
        rows = [eval_pair(p) for p in tasks]

    summary = summarize_results(rows)
    return {
        "dry_run": False,
        "model": model,
        "judge_model": judge_model,
        "cases": len(cases),
        "runs": runs,
        "summary": summary,
        "results": rows,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run cross-harness A/B evals via Codex CLI.")
    ap.add_argument("--variant", choices=("default", "allow-skill-load", "codex-skill-read"), default="allow-skill-load")
    ap.add_argument("--tag", action="append", help="Filter cases by skill name (repeatable)")
    ap.add_argument("--case", action="append", help="Filter specific case name (repeatable)")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--model", default="gpt-5.6-luna")
    ap.add_argument("--judge-model", default="gpt-5.6-luna")
    ap.add_argument("--reasoning-effort", default="low")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)

    cases = load_cases(variant=args.variant, tags=args.tag, case_filter=args.case)
    if not cases:
        print("ERROR: no matching eval cases", file=sys.stderr)
        return 2
    if not args.dry_run and not shutil.which("codex"):
        print("ERROR: `codex` CLI not found on PATH (use --dry-run).", file=sys.stderr)
        return 2

    report = run_ab_suite(
        cases,
        runs=max(1, args.runs),
        model=args.model,
        judge_model=args.judge_model,
        reasoning_effort=args.reasoning_effort,
        workers=max(1, args.workers),
        dry_run=args.dry_run,
    )
    report["variant"] = args.variant

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")

    if args.dry_run:
        print(f"DRY_RUN OK: {report['cases']} cases x {report['runs']} runs ({report['total_agent_runs']} agent runs)")
        return 0

    ov = report["summary"]["overall"]
    print(
        f"AB EVAL (codex/{args.model}, variant={args.variant}): "
        f"with={ov['with_score']:.2f} without={ov['without_score']:.2f} "
        f"delta={ov['delta_score']:+.2f} fired={ov['skill_fired']} false={ov['false_triggers']} "
        f"tok_with={ov['mean_tokens_with']:.0f} tok_without={ov['mean_tokens_without']:.0f}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
