# Changelog: agent-ops plugin

The plugin version moves when any skill changes. Each skill also keeps its own `metadata.version` and `CHANGELOG.md`.

## 1.0.0 (2026-12-05)
- **Continuous CI mutation gate (`tests/test_mutations.py`):** 20 named single-rule mutants across all 6 script-backed skills (`100%` kill rate enforced in CI on every push).
- **7 clean-room E2E execution benchmarks (`benchmarks/`):** deterministic workspace tasks with untouched oracles and SHA-256 anti-gaming checks (`0/7` broken baseline, `7/7` golden fix), plus live Codex CLI benchmark results in `benchmarks/RESULTS.md` (`5/7` with skills vs `4/7` without, `7/7` tamper-clean).
- **Live empirical calibration & cross-harness A/B (`evals/GRADER_AUDIT.md`, `evals/RESULTS.md`):** `30/30` outcome graders verified to fail broken responses (`0` false passes) on Codex `gpt-5.6-luna`; added `evals/run_ab_eval.py` with clean-room MCP/hook isolation and token-cost telemetry.
- Updated `STANDARDS.md` (Criteria 4.6 & 5.5) and `FIELD_REPORT.md`.

## 0.13.0 (2026-12-05)
- **Cross-harness portability (Claude Code + Antigravity + Codex CLI):**
  - Ported `gate_deliverable.sh`, `contact_sheet.sh`, `progress_sheet.sh`, and `waitfor.sh` to pure Python 3 stdlib (including Windows `drawtext` fontfile fallback and Win32 `ctypes` process snapshots), keeping `.sh` files as thin POSIX shims.
  - Added multi-runtime transcript mining (`--runtime claude|codex|antigravity|all`, `--format auto|claude|codex|antigravity`) to `daily-retro/scripts/mine_transcript.py`.
  - Added `.antigravity-plugin/plugin.json` (checked against `.claude-plugin/plugin.json` in `tests/test_structure.py`) and updated all `SKILL.md`s + `README.md` with 3-harness install docs.
  - Upgraded `.github/workflows/ci.yml` to a dual-OS matrix (`ubuntu-24.04` + `windows-latest`).

## 0.12.0 (2026-11-25)
- `daily-retro` 0.10.0 and `page-delivery-gates` 0.12.0: trigger descriptions sharpened after trace analysis of Run 2 and Run 3 showed models naming skills in prose (9/9 on `daily-retro`, 3/3 on `pdg-overflow-hidden-on-body`) without invoking the `Skill` tool when prompts forbid running commands.
- `evals/build_cases.py`: added opt-in `--variant allow-skill-load` (default output unchanged) to isolate prompt-suffix suppression from description quality.
- `evals/grader_negative_controls.py` + `evals/run_negative_controls.py` + `evals/GRADER_AUDIT.md`: negative-control responses and executable calibration runner for all 30 outcome graders (specifically targeting the 15 cases where both arms scored 1.00 in Runs 2–3, for `STANDARDS.md` 5.4), enforced by `tests/test_structure.py` and `tests/test_negative_controls_runner.py`.
- `.gitignore` + `tests/test_structure.py`: ignore local `.omx/` state directories.
- Re-running `claude plugin eval` on Haiku, Sonnet, and Opus remains required before tagging `1.0.0`.

## 0.11.1 (2026-11-12)
- `page-delivery-gates` 0.11.1: contact sheets no longer show a scroll-eased scene in mid-flight; one new test, which fails on 0.11.0.

## 0.11.0 (2026-11-12)
- New skill: `page-delivery-gates` 0.11.0, the web-page counterpart of `media-delivery-gates`. It came from mining four months of transcripts for page work: the same hand-off checks had been written by hand in up to 16 sessions each.
- 7 new eval cases (5 from logged failures, 2 near-misses), for 44 in total.
- Scored run of the new cases recorded in `evals/RESULTS.md` (run 3): 0.93 with the plugin, 0.80 without, no false triggers; the skill did not fire in any run, so the gain is not yet attributable to it.
- CI installs Playwright's Chromium and runs the new browser tests on a runner without a GPU.

## 0.10.1 (2026-10-27)
- `codex-delegate` 0.10.1: `status` no longer reports a job that finishes mid-check as killed; three new guard tests.

## 0.10.0 (2026-10-25)
- New skills: `codex-delegate` 0.10.0 and `parallel-lanes` 0.10.0, built from one month of game development (Claude leading, Codex reviewing, 22 worktree lanes) and checked against Anthropic's guidance on when to fold subagents into the main loop.
- `daily-retro` 0.9.1: automated prompts are no longer counted as user messages.
- 12 new eval cases (8 from logged failures, 4 near-misses), for 37 in total.
- First scored eval run recorded in `evals/RESULTS.md`.

## 0.9.0 (2026-10-25)
- First public release: `media-delivery-gates` 0.9.0, `long-job-updates` 0.9.0, `win-wsl-shell` 0.9.0, `daily-retro` 0.9.0.
- Pre-1.0 because `STANDARDS.md` requires a scored baseline run (5.2) and grader failure checks (5.4) before 1.0.0; neither has run yet.
- CI: Anthropic's `quick_validate.py` (pinned commit), `claude plugin validate` (pinned CLI), shellcheck, and pytest with ffmpeg fixtures.
- 25 eval cases (17 from logged failures, 8 designed near-misses), runnable with `claude plugin eval`.
