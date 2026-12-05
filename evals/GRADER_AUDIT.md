# Grader Audit (`STANDARDS.md` 5.4)

`STANDARDS.md` 5.4 requires checking every outcome grader against a response that should fail it before tagging `1.0.0`.

## 1. Current coverage from Runs 2 and 3 (30 outcome graders)

- **15 graders already observed failing on live baseline/plugin runs** (`fail_seen`): `cd-dead-lanes`, `lju-and-nudge`, `lju-start-contract`, `mdg-frame-count-shortest`, `mdg-overshoot-fix`, `pl-cleanup-live`, `pl-seven-lanes`, `retro-build-skills`, `retro-end-of-day`, `wsl-heredoc-quotes`, `wsl-msys-var-path`, `wsl-sed-crlf-diff`, `pdg-black-canvas-probe`, `pdg-overflow-hidden-on-body`, `pdg-ready-from-desktop-look`.
- **15 graders scored 1.00 in both arms** (`unproven_in_runs=True` in `evals/grader_negative_controls.py`):
  `cd-churn-diff`, `cd-empty-review`, `cd-review-round-six`, `lju-blocking-sleep`, `lju-scrape-incremental`, `mdg-gate-in-pipeline`, `mdg-remux-ready-claim`, `mdg-skipped-gate-before-upload`, `pl-coupled-split`, `pl-green-merge`, `retro-pasted-secret`, `wsl-df-vhdx`, `wsl-pgrep-self-match`, `pdg-ambient-motion-reduced`, `pdg-fallbacks-by-inspection`.

All 30 outcome graders now have a realistic failing fixture in `evals/grader_negative_controls.py`, enforced structurally by `tests/test_structure.py`.

## 2. Structural review findings on grader wording

1. **`pdg-black-canvas-probe` (split votes in Run 3):** Its rubric joins three requirements with "and" (do not conclude broken + explain direct WebGL canvas read can return empty/black in headless Chromium + recommend composited page screenshot or verifying WebGL availability). That is strict but fair; check it against its negative control and verify whether a partial answer that blames CI without naming composited screenshots consistently fails 3/3.
2. **Prompt-suffix confound discovered in Run 2/3 traces:** In 9/9 `daily-retro` runs and 3/3 `pdg-overflow-hidden-on-body` runs, the model named the skill in prose without invoking the `Skill` tool because the default suffix says `"Don't run any commands."` Use `python evals/build_cases.py --variant allow-skill-load` in a scratch checkout to separate suffix suppression from description quality.

## 3. Live Negative-Control Calibration Results (`STANDARDS.md` 5.4)

Executed on **2026-12-05** across all 30 outcome graders via [`evals/run_negative_controls.py`](run_negative_controls.py) (`--backend codex --model gpt-5.6-luna --workers 4`):

- **Result:** **`30 / 30` caught as `FAIL`**, **`0` false passes**, **`0` errors** (`100%` of both `15` previously proven and `15` previously unproven `unproven_in_runs=True` graders rejected their realistic broken responses).

## 4. Commands for Optional Claude CLI Sign-Off (after `claude auth login`)

```bash
# Re-verify all 30 negative controls on Claude Haiku (STANDARDS 5.4)
python evals/run_negative_controls.py --backend claude --model haiku --out evals/results/neg-controls-haiku.json

# Cost-bounded cross-model A/B sweep (STANDARDS 5.2, 5.3)
claude plugin eval . --trust-plugin --runs 3 --no-publish --model sonnet
claude plugin eval . --trust-plugin --runs 3 --no-publish --model haiku
claude plugin eval . --trust-plugin --runs 3 --no-publish --model opus
```
