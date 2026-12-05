# claude-skills

[![ci](https://github.com/KiranMohan-92/claude-skills/actions/workflows/ci.yml/badge.svg)](https://github.com/KiranMohan-92/claude-skills/actions/workflows/ci.yml)

A cross-harness agent skills package (**`agent-ops`**) for **Claude Code**, **Antigravity**, and **Codex CLI**: seven skills for running long, multi-step agent work reliably. Each skill was written after a logged failure in my own work, then generalised, versioned, tested across Linux and Windows, and given evals.

> **Field Report:** [We Turned a 1,200-Line Agent Failure Ledger Into 7 Skills and A/B-Tested Them](FIELD_REPORT.md) — mutation-checked scripts (`20` planted bugs caught on `gate_page.py`), 44-case A/B evals (`+0.56` when loaded vs `+0.07` when idle), negative-control grader calibration, and quantitative proxy-drift auditing (`Kendall's τ: 0.10 → 0.97`).

| Skill | Version | What it prevents | Scripts and tests |
|---|---|---|---|
| [`media-delivery-gates`](skills/media-delivery-gates/SKILL.md) | 0.10.0 | Delivering a video whose encoded audio peaks above the ceiling, or with a continuity error nobody looked for. | `gate_deliverable.py`, `contact_sheet.py` (+ `.sh` POSIX shims); CI proves a +0.6 dBTP AAC clip fails and a clean clip passes. |
| [`long-job-updates`](skills/long-job-updates/SKILL.md) | 0.10.0 | Users chasing status ("And?") during long renders, batches and scrapes. | `waitfor.py` (bounded, ancestry-safe on Linux & Windows), `progress_sheet.py` (+ `.sh` shims). |
| [`win-wsl-shell`](skills/win-wsl-shell/SKILL.md) | 0.10.0 | Quoting, path-conversion, line-ending and wait failures between Git Bash, PowerShell and WSL. | Rules only; each traces to a logged failure. |
| [`daily-retro`](skills/daily-retro/SKILL.md) | 0.11.0 | Repeating yesterday's friction. Mines Claude Code, Codex, and Antigravity transcripts into a digest and drafts skills and rules from it. | `mine_transcript.py` (`--runtime claude\|codex\|antigravity\|all`) with pytest; skips automated (SDK, subagent, agent-to-agent) prompts. |
| [`codex-delegate`](skills/codex-delegate/SKILL.md) | 0.11.0 | Delegating to Codex CLI and getting nothing back: dead lanes reported as running, empty reviews read as "no findings", review loops that never converge. | `codex_run.sh` (probe, detached launch, PID status, diff scope), `review_loop.py` (verdict, pinning, stop rule); tested against a fake `codex`. |
| [`page-delivery-gates`](skills/page-delivery-gates/SKILL.md) | 0.12.0 | Handing over a web page that breaks for some viewers: wider than a phone screen only while something animates in, blank or still moving with reduced motion on, dead without WebGL. Also stops the check itself inventing defects (a "black" canvas, holes in the screenshot). | `gate_page.py` loads the page at desktop and phone width three ways (normal, reduced motion, WebGL refused) and writes contact sheets; tested in a real headless browser on fixture pages, one per incident. |
| [`parallel-lanes`](skills/parallel-lanes/SKILL.md) | 0.11.0 | Fanning out work that isn't independent, running the machine out of RAM or disk, "green" lanes that break main, and cleanup that deletes a live worktree. Starts with whether to fan out at all. | `lane_overlap.py`, `lane_preflight.py`, `lane_integrate.py`, `worktree_safe_remove.py`; tested on real repos and worktrees. |

## Install

### Claude Code
```text
/plugin marketplace add KiranMohan-92/claude-skills
/plugin install agent-ops@kiranmohan-skills
```

### Antigravity
Includes [`.antigravity-plugin/plugin.json`](.antigravity-plugin/plugin.json) (`agent-ops`):
```bash
git clone https://github.com/KiranMohan-92/claude-skills.git ~/.gemini/config/plugins/agent-ops
```
Or copy/symlink `skills/*` into your workspace `.agents/skills/` (or `~/.gemini/config/skills/`).

### Codex CLI
```bash
npx skills add KiranMohan-92/claude-skills
```
Or copy/symlink `skills/*` into `.agents/skills/` (project) or `~/.agents/skills/` (global). Note: `codex-delegate` is for delegating *to* Codex from another agent and will not self-trigger inside Codex.

### Pin it for a team
The plugin's version lives in `plugin.json`, and each release is tagged (`v0.9.0`, `v0.10.0`, `v0.10.1`, `v0.11.0`, `v0.11.1`, `v0.12.0`, …). Point the marketplace at a tag or a full commit SHA so nobody gets an update before it's reviewed. `enabledPlugins` alone doesn't pin a version. In managed or project settings:

```json
{
  "extraKnownMarketplaces": {
    "kiranmohan-skills": {
      "source": { "source": "github", "repo": "KiranMohan-92/claude-skills", "ref": "v0.12.0" }
    }
  },
  "enabledPlugins": { "agent-ops@kiranmohan-skills": true }
}
```

To pin harder, a team's own marketplace can list the plugin with `"source": {"source": "github", "repo": "KiranMohan-92/claude-skills", "ref": "v0.12.0", "sha": "<40-char commit>"}`. When both are set, the SHA wins.

## Quality gates

Every push runs [CI](.github/workflows/ci.yml):

| Check | What it enforces |
|---|---|
| Anthropic's `quick_validate.py` (pinned commit of `anthropics/skills`) | Frontmatter: name, description length, allowed keys |
| `claude plugin validate` (pinned CLI version) | `plugin.json` and `marketplace.json` |
| `shellcheck -S warning` | Every shell script |
| `tests/test_structure.py` | Versions match changelogs; `.claude-plugin` and `.antigravity-plugin` agree; no personal paths or credential patterns; LF endings; referenced scripts exist; eval coverage per skill |
| `tests/test_mutations.py` | **Continuous CI mutation gate:** injects 20 named single-rule bugs across all 6 script-backed skills and asserts 100% kill rate on every push |
| `tests/test_benchmarks_oracle.py` | **7 clean-room execution benchmark oracles** (`benchmarks/tasks.py`): proves broken baselines fail `0/7` and golden fixes pass `7/7` with SHA-256 anti-gaming checks |
| `pytest` across **Ubuntu + Windows** (`ffmpeg` fixtures, fake `codex`, real git worktrees, headless Chromium) | Cross-platform script behaviour on both `ubuntu-24.04` and `windows-latest` |
| Eval cases match `evals/build_cases.py` | No hand-edited drift in the eval suite |

[`STANDARDS.md`](STANDARDS.md) is the rubric behind these checks, written so another engineer can grade a skill in 15 minutes. Live clean-room execution benchmark results live in [`benchmarks/RESULTS.md`](benchmarks/RESULTS.md).

## Evals

`evals/` holds 44 cases for [`claude plugin eval`](https://code.claude.com/docs/en/plugin-evals), generated from one table in [`evals/build_cases.py`](evals/build_cases.py): 30 built from logged failures (each names its source) and 14 designed near-misses.
- **Should-trigger cases (30):** an LLM grader checks the behaviour the skill should produce. It's scored in both arms, so the with-minus-without delta is what the skill adds. A `tool_used: Skill` indicator records whether the skill fired.
- **Near-miss cases (14):** same vocabulary, different need (e.g. "what is LUFS?", a Linux-only shell question, a team sprint retro, asyncio "parallel" requests). A scored grader requires that the skill does **not** fire.

Run them (needs a logged-in Claude Code ≥ 2.1.269; on Windows, run under WSL 2):

```bash
claude plugin eval . --trust-plugin --runs 3 --no-publish
claude plugin eval . --trust-plugin --tag media-delivery-gates --model haiku
```

**Results** (Opus 5.5, 3 runs per arm; full tables and caveats in [`evals/RESULTS.md`](evals/RESULTS.md)):

| Run | Should-trigger cases | With plugin | Without | Δ | Skill fired | False triggers |
|---|---|---|---|---|---|---|
| 2 (0.10.0) | 25 | 0.85 | 0.60 | **+0.25** | 28/75 | 0/36 |
| 1 (0.9.0) | 17 | 0.76 | 0.55 | **+0.22** | 20/51 | 0/24 |

Run 3 (0.11.0) covered only the 7 new `page-delivery-gates` cases: 0.93 with the plugin, 0.80 without (Δ +0.13), no false triggers in 12 runs. The skill fired in 0 of 15 runs, so that gain can't be credited to it yet; its script is covered by browser tests, which this eval doesn't run.

When a skill fires in at least 2 of 3 runs, the mean gain is +0.56. When it never fires, +0.07. Trace inspection of Runs 2–3 showed models naming skills in prose (9/9 on `daily-retro`) without calling the `Skill` tool when eval prompts forbade running commands; `0.12.0` sharpens descriptions around diagnostic rubrics and adds `--variant allow-skill-load` in `evals/build_cases.py`.

**Before 1.0.0** (from [`STANDARDS.md`](STANDARDS.md)): the baseline run (5.2) and negative-control responses for all 30 outcome graders (`evals/grader_negative_controls.py`, 5.4) are done. Still open: multi-model eval runs across Haiku, Sonnet, and Opus on the `0.12.0` descriptions (5.3).

## Layout

```text
.claude-plugin/       Claude Code plugin.json (version) + marketplace.json
.antigravity-plugin/  Antigravity plugin.json manifest
skills/<name>/        SKILL.md, CHANGELOG.md, scripts/
evals/                build_cases.py, run_ab_eval.py, run_negative_controls.py, 44 cases
benchmarks/           7 clean-room E2E workspace tasks + oracle/harness runner
tests/                pytest: scripts, 20 CI mutants, benchmark oracles, packaging rules
STANDARDS.md          the skill rubric
FIELD_REPORT.md       empirical write-up: ledger → scripts, A/B evals, benchmarks & proxy drift
```

## License

[MIT](LICENSE)
