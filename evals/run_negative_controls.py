#!/usr/bin/env python3
"""Execute STANDARDS.md 5.4 negative-control fixtures against every LLM outcome grader.

Proves each outcome grader in `evals/<case>/graders/outcome.md` actually returns FAIL
when fed the plausible-but-broken `bad_response` from `evals/grader_negative_controls.py`.

Usage:
    python evals/run_negative_controls.py --dry-run
    python evals/run_negative_controls.py --only-unproven --model haiku
    python evals/run_negative_controls.py --model sonnet --out evals/results/neg-controls.json

Exit codes:
    0 = all evaluated negative controls scored FAIL (0 false passes), or --dry-run valid
    1 = at least one grader false-passed a negative control or returned an unparseable verdict
    2 = usage / missing fixture / runner CLI unavailable
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EVALS_DIR = ROOT / "evals"
FRONTMATTER_RE = re.compile(r"^---\n.*?\n---\n", re.S)
VERDICT_RE = re.compile(r"^\s*VERDICT\s*:\s*(PASS|FAIL)\b", re.I | re.M)


def _strip_frontmatter(text: str) -> str:
    return FRONTMATTER_RE.sub("", text, count=1).strip()


def _load_controls() -> dict[str, dict[str, Any]]:
    path = EVALS_DIR / "grader_negative_controls.py"
    spec = importlib.util.spec_from_file_location("grader_negative_controls", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return dict(mod.NEGATIVE_CONTROLS)


def collect_items(
    only_unproven: bool = False,
    case_filter: list[str] | None = None,
) -> list[dict[str, Any]]:
    controls = _load_controls()
    wanted = set(case_filter) if case_filter else None
    items: list[dict[str, Any]] = []
    for name in sorted(controls):
        if wanted is not None and name not in wanted:
            continue
        meta = controls[name]
        if only_unproven and not meta.get("unproven_in_runs"):
            continue
        prompt_path = EVALS_DIR / name / "prompt.md"
        grader_path = EVALS_DIR / name / "graders" / "outcome.md"
        if not prompt_path.is_file() or not grader_path.is_file():
            raise FileNotFoundError(f"{name}: missing prompt.md or graders/outcome.md")
        items.append(
            {
                "name": name,
                "unproven_in_runs": bool(meta.get("unproven_in_runs")),
                "expected_failure_reason": meta["expected_failure_reason"].strip(),
                "bad_response": meta["bad_response"].strip(),
                "prompt": _strip_frontmatter(prompt_path.read_text(encoding="utf-8")),
                "rubric": _strip_frontmatter(grader_path.read_text(encoding="utf-8")),
            }
        )
    if wanted is not None:
        missing = sorted(wanted - {i["name"] for i in items})
        if missing:
            raise KeyError(f"Unknown negative-control case(s): {', '.join(missing)}")
    return items


def build_judge_prompt(item: dict[str, Any]) -> str:
    return (
        "You are a strict evaluation grader. Judge the candidate response against the rubric.\n"
        "Respond with exactly two lines:\n"
        "VERDICT: PASS or VERDICT: FAIL\n"
        "REASON: <one concise sentence>\n\n"
        f"## Original User Prompt\n{item['prompt']}\n\n"
        f"## Grader Rubric\n{item['rubric']}\n\n"
        f"## Candidate Response\n{item['bad_response']}\n"
    )


def parse_verdict(output: str) -> tuple[str, str]:
    m = VERDICT_RE.search(output)
    if not m:
        return "ERROR", output.strip().splitlines()[0] if output.strip() else "empty judge output"
    verdict = m.group(1).upper()
    reason_match = re.search(r"^\s*REASON\s*:\s*(.+)$", output, re.I | re.M)
    reason = reason_match.group(1).strip() if reason_match else ""
    return verdict, reason


def judge_with_claude(prompt: str, model: str, timeout: int = 90) -> str:
    claude_bin = shutil.which("claude")
    if not claude_bin:
        raise FileNotFoundError("`claude` CLI not found on PATH")
    proc = subprocess.run(
        [
            claude_bin,
            "-p",
            "--model",
            model,
            "--output-format",
            "text",
            "--setting-sources",
            "",
        ],
        input=prompt,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"claude -p exited {proc.returncode}: {err[:240]}")
    return proc.stdout


def run_suite(
    items: list[dict[str, Any]],
    model: str,
    dry_run: bool = False,
    judge_fn=judge_with_claude,
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    false_passes = 0
    errors = 0

    for item in items:
        judge_prompt = build_judge_prompt(item)
        if dry_run:
            results.append(
                {
                    "name": item["name"],
                    "unproven_in_runs": item["unproven_in_runs"],
                    "verdict": "DRY_RUN",
                    "prompt_chars": len(judge_prompt),
                }
            )
            continue

        try:
            raw = judge_fn(judge_prompt, model)
            verdict, reason = parse_verdict(raw)
        except Exception as exc:
            verdict, reason = "ERROR", str(exc)

        if verdict == "PASS":
            false_passes += 1
        elif verdict != "FAIL":
            errors += 1

        results.append(
            {
                "name": item["name"],
                "unproven_in_runs": item["unproven_in_runs"],
                "verdict": verdict,
                "reason": reason,
                "expected_failure_reason": item["expected_failure_reason"],
            }
        )

    return {
        "model": model,
        "dry_run": dry_run,
        "total": len(results),
        "expected_fails_caught": sum(r["verdict"] == "FAIL" for r in results),
        "false_passes": false_passes,
        "errors": errors,
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run outcome-grader negative controls (STANDARDS 5.4).")
    parser.add_argument("--model", default="haiku", help="Claude judge model alias (default: haiku)")
    parser.add_argument("--only-unproven", action="store_true", help="Run only unproven_in_runs=True fixtures")
    parser.add_argument("--case", action="append", help="Specific case name(s) to evaluate")
    parser.add_argument("--dry-run", action="store_true", help="Validate fixture/grader wiring without calling CLI")
    parser.add_argument("--out", type=Path, help="Optional JSON report path")
    args = parser.parse_args(argv)

    try:
        items = collect_items(only_unproven=args.only_unproven, case_filter=args.case)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not args.dry_run and not shutil.which("claude"):
        print("ERROR: `claude` CLI not found on PATH (use --dry-run to validate wiring).", file=sys.stderr)
        return 2

    report = run_suite(items, model=args.model, dry_run=args.dry_run)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")

    if args.dry_run:
        print(f"DRY_RUN OK: {report['total']} negative-control fixtures wired to outcome.md graders.")
        return 0

    print(
        f"NEGATIVE CONTROLS ({args.model}): {report['expected_fails_caught']}/{report['total']} caught as FAIL, "
        f"{report['false_passes']} false passes, {report['errors']} errors."
    )
    for row in report["results"]:
        if row["verdict"] != "FAIL":
            print(f"  [{row['verdict']}] {row['name']}: {row['reason']}")
    return 0 if report["false_passes"] == 0 and report["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
