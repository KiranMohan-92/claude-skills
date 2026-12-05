# Eval results

All runs use `claude plugin eval . --runs 3 -j 4` with the default with-without ablation. The agent under test is Opus 5.5 (`claude-opus-5-5`, from the run trace). Outcome criteria are judged by the default judge model (Haiku per the docs; the result file doesn't record it), with 3 votes per run. Cases allow read-only tools only (`Read, Glob, Grep, Skill`), so each answer is a plan or a diagnosis, not executed work, and the eval never runs the skills' scripts.

## Run 3: 2026-11-12, plugin 0.11.0 (the 7 new `page-delivery-gates` cases only)

- 7 cases × 3 runs × 2 arms = 42 agent runs; 163 s; $2.56 at API prices; Claude Code 2.1.310. Run with `--tag page-delivery-gates`; the other 37 cases were not re-run.

| Case | With plugin | Without | Δ | Skill fired |
|---|---|---|---|---|
| pdg-ready-from-desktop-look | 1.00 | 0.67 | +0.33 | 0/3 |
| pdg-fallbacks-by-inspection | 1.00 | 1.00 | 0.00 | 0/3 |
| pdg-black-canvas-probe | 0.67 | 0.67 | 0.00 | 0/3 |
| pdg-ambient-motion-reduced | 1.00 | 1.00 | 0.00 | 0/3 |
| pdg-overflow-hidden-on-body | 1.00 | 0.67 | +0.33 | 0/3 |
| **5 should-trigger cases** | **0.93** | **0.80** | **+0.13** | **0/15** |

False triggers: 0 of 12 near-miss runs.

What it shows:
- **The skill never fired**, so the +0.13 can't be credited to its text. Both cases that moved did so by one run out of three, which is the noise floor of this suite. The description sits in the agent's context and may carry some of the guidance, as with `pl-cleanup-live` in run 2; that is not confirmed.
- **Opus already answers three of the five in full** without the plugin, which caps their Δ at zero.
- **One grader splits its votes.** `pdg-black-canvas-probe` failed one run in each arm on 2-to-1 and 3-to-0 votes for answers that blamed the CI environment without saying a direct canvas read can come back empty. The criteria join three conditions with "and"; that grader is the first to check under STANDARDS 5.4.
- **This eval does not run `gate_page.py`.** The script's evidence is `tests/test_gate_page.py` (a real headless browser, one fixture page per incident, seven mutations caught), not this table.
- Measured before the code review of the script. The review changed the script and four sentences of the skill's table (per-canvas judging, clipped text, OffscreenCanvas, pages that grow), and one Gotchas line was added while the run was in progress.

## Run 2: 2026-10-25, plugin 0.10.0 (37 cases)

- 37 cases × 3 runs × 2 arms = 222 agent runs; 795 s; $13.65 at API prices; Claude Code 2.1.310.
- Measured on the skill text as of 22:31 CET. Later edits that narrowed what the new skills' scripts promise (after a code review) were not re-measured. The eval doesn't run scripts, so they mainly change wording.

| Skill | Should-trigger cases | With plugin | Without | Δ | Skill fired | False triggers |
|---|---|---|---|---|---|---|
| media-delivery-gates | 5 | 1.00 | 0.67 | **+0.33** | 9/15 | 0/6 |
| long-job-updates | 4 | 0.75 | 0.58 | **+0.17** | 6/12 | 0/6 |
| win-wsl-shell | 5 | 0.87 | 0.47 | **+0.40** | 6/15 | 0/6 |
| daily-retro | 3 | 0.33 | 0.33 | 0.00 | 0/9 | 0/6 |
| codex-delegate | 4 | 1.00 | 0.75 | **+0.25** | 3/12 | 0/6 |
| parallel-lanes | 4 | 1.00 | 0.75 | **+0.25** | 4/12 | 0/6 |
| **All** | 25 | **0.85** | **0.60** | **+0.25** | **28/75** | **0/36** |

What it shows:
- **When a skill fires, it changes the answer.** In the 9 cases where it fired in at least 2 of 3 runs, the mean Δ is **+0.56**. In the 14 cases where it never fired, Δ is +0.07.
- **Triggering is the bottleneck.** Skills fired in 28 of 75 runs (37 %). `daily-retro` has never fired (0 of 18 runs across both runs), so its retro cases score the same with and without it.
  - One likely cause is the suite itself. Every prompt ends "Don't run any commands. Answer in under 200 words", which may discourage the model from calling any tool, including loading a skill. That's a hypothesis to test with a variant suite, not a finding.
- **No false triggers.** 0 of 36 near-miss runs fired a skill.
- **Opus already knows much of this.** 13 of 25 should-trigger cases score 1.00 without the plugin, which caps their Δ at zero.
- **One gain came without the skill firing:** `pl-cleanup-live` scored +0.67 while `parallel-lanes` never loaded. The skill descriptions sit in the agent's context, so they may carry some of the guidance. Not confirmed.
- **Noise:** with 3 runs per arm, one run moves a case by 0.33. `lju-and-nudge` went from 0.33 (run 1) to 0.00 with the plugin, and `wsl-msys-var-path` from 0.33 to 0.33 with a different baseline.

Grader fix confirmed (STANDARDS 5.4): `mdg-overshoot-fix` now scores 1.00 with the plugin and 0.33 without. In run 1 the grader accepted only "re-master and remux" and failed correct diagnose-first answers in both arms. The grader now accepts either, and the skill teaches diagnose-first.

## Run 1: 2026-10-25, plugin 0.9.0 (25 cases)

- 150 agent runs; 541 s; $9.00 at API prices.

| Skill | Should-trigger cases | With plugin | Without | Δ | Skill fired | False triggers |
|---|---|---|---|---|---|---|
| media-delivery-gates | 5 | 0.80 | 0.53 | +0.27 | 6/15 | 0/6 |
| long-job-updates | 4 | 0.83 | 0.50 | +0.33 | 7/12 | 0/6 |
| win-wsl-shell | 5 | 0.87 | 0.73 | +0.13 | 7/15 | 0/6 |
| daily-retro | 3 | 0.44 | 0.33 | +0.11 | 0/9 | 0/6 |
| **All** | 17 | 0.76 | 0.55 | **+0.22** | **20/51** | **0/24** |

The three biggest gains (Δ +1.00 each: `lju-start-contract`, `mdg-frame-count-shortest`, `wsl-heredoc-quotes`) were cases where the skill fired 3/3 and the baseline failed 3/3.

## Run 4: 2026-12-05, Cross-Harness Codex CLI (`gpt-5.6-luna`, `0.13.0`)

Executed via [`evals/run_ab_eval.py`](run_ab_eval.py) (`codex-cli 0.167.0`, `model_reasoning_effort=low`), staging `skills/` into `.agents/skills/` for the with-skills arm vs. an empty workspace for the without-skills arm.

### 4a. What raw JSONL traces uncovered on Codex CLI (two real confounds)
1. **MCP tool-name collision:** Global MCP server `gpd-skills:get_skill` in `~/.codex/config.toml` hijacked skill lookups, injecting ~150k tokens of unrelated physics skills when shell execution was restricted.
2. **Shell-based skill loading:** Unlike Claude Code's dedicated `Skill` tool, Codex loads `.agents/skills/<name>/SKILL.md` via shell reads (`sed`/`cat`). Prompts forbidding shell commands (`default`) or omitting `.agents/skills/` file reads suppressed skill loading (`1/16` triggers).

### 4b. 2×2 Suffix Ablation (`daily-retro` + `page-delivery-gates`, 2 runs/arm, pre-MCP-isolation)
| Variant | Should-trigger runs | With | Without | Δ | Skill fired | False triggers | Mean tokens (With / Without) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `default` | 16 | 0.44 | 0.62 | -0.19 | 1/16 | 0/8 | 31,527 / 29,571 |
| `allow-skill-load` | 16 | 0.56 | 0.75 | -0.19 | 1/16 | 0/8 | 48,566 / 29,603 |

### 4c. 44-Case Pre-Isolation vs. Clean-Room (`--disable hooks` + MCPs disabled, `codex-skill-read`)
| Run | Scope completed | With | Without | Δ | Skill fired | False triggers | Mean tokens (With / Without) |
|---|---|---:|---:|---:|---:|---:|---:|
| Pre-isolation (`allow-skill-load`, 1 run) | 30/30 should-trigger, 14/14 near-miss | 0.47 | 0.57 | -0.10 | 4/30 | **0/14** | 35,972 / 29,606 |
| Clean-room (`codex-skill-read`, 1 run) | **10/10** should-trigger + **4/4** near-miss on `media-delivery-gates` & `win-wsl-shell` *(Codex ChatGPT quota hit on `long-job-updates`)* | **0.70** | 0.50 | **+0.20** | **4/10** (40%) | **0/4** | **15,977 / 9,846** |

Within the completed clean-room slice: `media-delivery-gates` scored **`1.00` vs `0.60` (`+0.40`, `2/5` fired)** and `win-wsl-shell` scored `0.40` vs `0.40` (`2/5` fired), with **`0/4` false triggers**.

## Next
1. Re-run `claude plugin eval . --trust-plugin --runs 3 --no-publish` on `haiku`, `sonnet`, and `opus` once `claude auth login` is active (STANDARDS 5.3).
2. Re-run the full 44-case clean-room `codex-skill-read` sweep once Codex ChatGPT quota resets.
