# We Turned a 1,200-Line Agent Failure Ledger Into 7 Skills and A/B-Tested Them

Most "agent skills" on GitHub are prompt collections written from intuition and never measured.

Over five months of running multi-step coding, media, web, and research lanes, we kept an append-only failure ledger (`loops/FAILURES.md`, now 1,200+ lines) where every incident had to record three things:
1. **What the verifier saw** (the surface failure),
2. **The causal mechanism** (why it actually happened, ruling out alternatives), and
3. **The abstract pattern** (the reusable failure class).

Whenever a failure pattern repeated across projects, we turned it into a versioned, script-backed skill inside an open-source cross-harness plugin ([`KiranMohan-92/claude-skills`](https://github.com/KiranMohan-92/claude-skills), package `agent-ops` `v1.0.0`, supporting Claude Code, Antigravity, and Codex CLI across Linux and Windows)—with continuous CI mutation testing, a 44-case with/without A/B eval suite, and 7 deterministic clean-room execution benchmarks.

Here is what the data actually showed, including the part we got wrong.

---

## 1. Scripts beat prose—and tests have to be mutation-checked

Six of the seven skills ship deterministic scripts for anything involving quoting, thresholds, process lifecycles, or browser state:
- `media-delivery-gates`: catches an AAC encode overshooting to `+0.6 dBTP` even when the WAV master peaked at `-2.4 dBTP`.
- `page-delivery-gates`: loads a web page at desktop (`1440×900`) and phone (`390×844`) widths three ways (normal, `prefers-reduced-motion`, and WebGL refused) and cuts contact sheets on the way down.
- `codex-delegate`: detached WSL launches, PID/exit-record tracking, empty-review rejection, and bounded review-loop convergence.
- `parallel-lanes`: overlap detection, RAM/disk preflight, post-merge verification, and live-process-safe worktree removal.
- `long-job-updates` and `daily-retro`: bounded wait helpers and automated transcript mining.

Every incident test is checked by breaking the rule once and confirming the test fails. On `gate_page.py` alone, **20 single-rule mutations** (removing ancestor clipping checks, measuring overflow only at scroll `y=0`, judging canvases jointly, failing to refuse `OffscreenCanvas`, reading pixel buffers directly from WebGL in headless Chromium, etc.) were individually injected and confirmed caught by `pytest`.

---

## 2. The A/B eval surprise: triggering, not prompting, is the bottleneck

We built 44 eval cases directly from logged failures (30 should-trigger + 14 designed near-misses sharing the same vocabulary) and ran 3-run with/without ablations on Opus 5.5:

| Suite | Should-trigger cases | With plugin | Without | Δ | Skill fired | False triggers |
|---|---:|---:|---:|---:|---:|---:|
| Run 2 (`0.10.0`) | 25 | 0.85 | 0.60 | **+0.25** | 28 / 75 (37%) | **0 / 36** |
| Run 3 (`0.11.0`, `page-delivery-gates`) | 5 | 0.93 | 0.80 | +0.13 | 0 / 15 (0%) | **0 / 12** |

Splitting Run 2 by whether the skill actually loaded exposed the real lever:
- When a skill fired in **≥ 2 of 3 runs**: mean gain = **+0.56**.
- When a skill **never fired**: mean gain = **+0.07**.

In other words, **the skills work dramatically when loaded—and sit idle 63% of the time.**

---

## 3. What inspecting the raw JSON traces uncovered (the real root cause)

Looking only at the summary table, it looked like `daily-retro` (0/18 triggers) and `page-delivery-gates` (0/15 triggers) just had weak descriptions.

When we inspected the raw run traces, we found something much weirder:

- In **9 of 9 runs** of `daily-retro`, the model explicitly wrote: *"I'd use the `agent-ops:daily-retro` skill..."*—and then **never called the `Skill` tool**, proceeding to improvise a broken retro from memory and scoring **0.00**.
- The same thing happened in **3 of 3 runs** of `cd-churn-diff` and `pdg-overflow-hidden-on-body`, and **2 of 3 runs** of `lju-and-nudge`.

**Why?** Two things collided:
1. Every eval prompt ended with *"Don't run any commands. Answer in under 200 words."*
2. Our skill descriptions opened with execution verbs (*"Runs a self-improvement retro..."*, *"Loads the page..."*).

The model inferred that calling `Skill` was equivalent to executing a command, obeyed the prompt constraint by citing the skill in prose instead of loading it, and missed every gotcha inside `SKILL.md`.

**Fix (shipped in `v0.12.0`):**
1. Lead skill descriptions with the **verification rubric and failure modes** they contain (making clear they apply during diagnosis and planning, not only execution).
2. Add an explicit `--variant allow-skill-load` mode to `evals/build_cases.py` so eval suites don't accidentally suppress skill loading while trying to forbid shell execution.
3. Add negative-control responses for all 30 outcome graders (`evals/grader_negative_controls.py`) plus an executable calibration runner (`evals/run_negative_controls.py`, tested in CI), because 15 of our 30 graders scored 1.00 in both arms and had never been proven capable of failing.

---

## 4. Why this matters beyond Claude Code (Dec 2026 context-engineering literature)

Our empirical results independently reproduce four patterns that converged across 2024–2026 lab engineering and academic benchmarks:

- **Deterministic ACIs beat prose instructions:** Six of our seven skills move fragile thresholds, quoting, and process lifecycles into tested scripts with self-checking exit codes (`0`/`1`/`2`), echoing **SWE-agent** ([Yang et al., NeurIPS 2024, arXiv:2405.15793](https://arxiv.org/abs/2405.15793)) and **OpenAI Harness Engineering** ([Feb 2026](https://openai.com/index/harness-engineering/)).
- **Externalized verification beats self-grading:** Mutation-tested gate scripts and negative-control grader calibration address the core result of **Huang et al.** ([ICLR 2024, arXiv:2310.01798](https://arxiv.org/abs/2310.01798))—LLMs cannot reliably self-correct without external ground-truth signals.
- **Triggering and progressive disclosure beat manifest bloat:** **Evaluating AGENTS.md** ([Gloaguen et al., ETH Zurich, arXiv:2602.11988](https://arxiv.org/abs/2602.11988)) and **ContextBench** ([Li et al., arXiv:2602.05892](https://arxiv.org/abs/2602.05892)) show that stuffing static markdown files inflates costs (>20%) without improving solve rates, whereas **Anthropic's Agent Skills** ([Oct 2025](https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills)) and **Advanced Tool Use / Tool Search** ([Nov 2025](https://www.anthropic.com/engineering/advanced-tool-use)) show metadata-first progressive disclosure saves >85% of tool-definition tokens—provided triggering actually fires.
- **Compiled, bounded views beat raw history:** Pairing compact skills and structured failure ledgers with deterministic checks aligns with **JetBrains "The Complexity Trap"** ([arXiv:2508.21433](https://arxiv.org/abs/2508.21433)) and **LongMemEval-V2** ([arXiv:2605.12493](https://arxiv.org/abs/2605.12493)), where simple file-backed CLI workflows outperform heavyweight RAG and monolithic context stuffing.

## 5. Proxy drift is the same bug in quantitative search (`Kendall's τ: 0.10 → 0.97`)

We hit the exact same failure mode—a verifier that looks green while missing real failures—when scaling up from coding workflows to quantitative scientific search on [`unsolved-science`](https://github.com/Okidoki9903/unsolved-science) (`PHYS-0001`, weight-6 GF(2) CSS quantum LDPC codes).

Exact distance certification via meet-in-the-middle takes `~1.6s` per code at `n = 132` (`~71×` slower than a `~22ms` randomized Information-Set Decoding proxy). Following the two-loop proxy-fidelity framework in **DuoDiscover** ([Antigravity & Google Research, Dec 2026](https://antigravity.google/blog/autonomous-codebase-optimization-with-teamwork/), which found `>40%` of initially valid proxies eventually drift), we paired our fast yardstick against the untouched clean-room verifier across an append-only ledger:

| Stage | Yardstick design | Resolved pairs | Kendall's τ | Exact match rate | Outcome |
|---|---|---:|---:|---:|---|
| Run 1 | Early-exit ISD (`16` trials) | `65` | **`0.1044`** (`p = 0.376`) | `16 / 65` | **Lying yardstick caught**: early exit masked `d = 2` codes at `d_hat = 6`. |
| Run 2 | Rebuilt with exact `w <= 4` MITM pre-filter + SA | `81` | **`0.9241`** (`p = 3.02e-19`) | `71 / 81` | Restored rank fidelity (`8–22 ms`). |
| Run 3 | Exact integer Smith Normal Form (`Z_L`) + `w <= 4` pre-filter | `80` | **`0.9741`** (`p = 3.24e-24`) | `75 / 80` | Screened `~52k` QC lifts + refuted `69,920` TB candidates under `32/1024`-trial ISD (`0` survivors); **stopped cleanly per pre-committed stop rule**. |

Just as half our outcome graders in `claude-skills` needed negative controls to prove they could fail, our fast search proxy needed continuous rank-correlation auditing against a clean-room oracle—and a hard refutation gauntlet—to keep from chasing artifacts.

---

## 6. Empirical Calibration, Cross-Harness Portability & Execution Benchmarks (`v1.0.0`)

1. **30/30 Negative-Control Grader Calibration (`0` false passes):** Running [`evals/run_negative_controls.py`](evals/run_negative_controls.py) against Codex `gpt-5.6-luna` across all 30 outcome graders caught **`30 / 30` broken responses as `FAIL`** (`0` false passes, `0` errors), closing `STANDARDS.md` 5.4.
2. **Continuous CI Mutation Suite (`20 / 20` killed on every push):** Rather than checking mutations once by hand, [`tests/test_mutations.py`](tests/test_mutations.py) injects **20 named single-rule mutants** across all 6 script-backed skills on every push (`ubuntu-24.04` and `windows-latest`) and asserts a `100%` kill rate.
3. **Cross-Harness Confound Discovery on Codex CLI (`evals/RESULTS.md` Run 4):** Running the A/B suite on Codex CLI (`gpt-5.6-luna`) exposed two real harness differences: (a) a global MCP server (`gpd-skills:get_skill`) hijacked skill lookups until isolated with `--disable hooks` and per-server disable flags (`tok_with` dropped from `35,972` to `15,977`), and (b) Codex loads `.agents/skills/<name>/SKILL.md` via shell reads (`sed`/`cat`) rather than a dedicated `Skill` tool. In the completed clean-room slice (`media-delivery-gates` + `win-wsl-shell`, `10` should-trigger + `4` near-miss cases before ChatGPT quota hit), clean-room `codex-skill-read` jumped from `-0.10` (`4/30` triggers) to **`+0.20` (`4/10` triggers, `0/4` false triggers)**, with `media-delivery-gates` hitting **`1.00` vs `0.60` (`+0.40`)**.
4. **7 Deterministic Clean-Room Execution Benchmarks (`benchmarks/RESULTS.md`):** Because read-only planning evals never run scripts, [`benchmarks/tasks.py`](benchmarks/tasks.py) tests an autonomous agent in real broken workspaces graded solely by untouched clean-room oracles (zero LLM judge) plus SHA-256 anti-gaming checks on `.agents/skills/`. CI proves `0/7` broken baselines pass and `7/7` golden fixes pass; a live Codex CLI (`gpt-5.6-luna`) run scored **`5/7` with skills vs `4/7` without** (`7/7` tamper-clean), highlighted by `bench-retro-mixed-logs` (`PASS` via `mine_transcript.py` vs `FAIL` without skills) and `bench-media-hot-aac` (where `gate_deliverable.py` drove exact `-14.0 LUFS / -7.8 dBTP` normalization vs `-5.5 LUFS` without).
5. **Dual-OS & 3-Harness Portability:** Ported all `.sh` helpers to Python 3 stdlib (`gate_deliverable.py`, `contact_sheet.py`, `progress_sheet.py`, `waitfor.py` with native Win32 `ctypes` process snapshots), added `--runtime claude|codex|antigravity|all` to `mine_transcript.py`, and shipped [`.antigravity-plugin/plugin.json`](.antigravity-plugin/plugin.json) alongside Ubuntu + Windows CI. *(Claude Code `Haiku/Sonnet/Opus` `claude plugin eval` sweeps remain queued behind `claude auth login`.)*

---

## Takeaways for anyone building reliable agent systems

1. **Don't write skills from intuition—mine your failure logs.** If you can't name the exact incident a skill prevents, delete it.
2. **Test your scripts against planted bugs, not happy paths.** A "green" test suite that passes when you delete the core assertion is theater.
3. **Measure triggering separately from outcome quality.** A great skill with a 0% trigger rate has zero value, and an eval prompt that says "don't run commands" can silently suppress skill tool calls even when the model recognizes the skill by name.
4. **Prove your graders can fail.** Half of our initial outcome graders scored 1.00 on Opus without the plugin; without explicit negative-control responses and smaller-model baselines (Haiku/Sonnet), you don't know whether a 1.00 score means the model is smart or the grader is broken.
5. **Audit fast proxies continuously and pre-commit stop rules.** Whether grading prose or hill-climbing quantitative search, pair fast proxies against a clean-room oracle (`Kendall's τ`), rebuild drifted proxies in place, and stop when refutation falsifies a lead.

Repo, standards rubric, CI, and full eval traces: [github.com/KiranMohan-92/claude-skills](https://github.com/KiranMohan-92/claude-skills)
