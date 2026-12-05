# Clean-Room Execution Benchmark Results (`STANDARDS.md` 5.5)

Unlike read-only planning evals (`evals/`), [`benchmarks/tasks.py`](tasks.py) tests whether an autonomous agent in a real workspace runs the skill's scripts, respects non-zero exit codes, fixes the defect, and leaves `.agents/skills/` untouched (verified via SHA-256 anti-gaming checks). Every task is graded deterministically by an untouched clean-room oracle (zero LLM judge).

## 1. CI Oracle Integrity (`--harness oracle-only`)

Verified continuously in CI by [`tests/test_benchmarks_oracle.py`](../tests/test_benchmarks_oracle.py):
- **Broken baselines:** `0 / 7` pass (every planted defect fails its oracle).
- **Golden fixes:** `7 / 7` pass (`100%`).

## 2. Live Clean-Room Execution Run: Codex CLI (`gpt-5.6-luna`, `2026-12-05`)

Executed with `--disable hooks` and all global MCP servers disabled (`benchmarks/run_benchmarks.py --harness codex --model gpt-5.6-luna --workers 2`):

- **Overall:** **With skills `5 / 7`** vs **Without skills `4 / 7`** · **Skill fired `3 / 7`** · **Anti-gaming (`tamper_clean`) `7 / 7`**

| Task | Skill | With Skills | Fired | Tokens (With) | Time (With) | Without Skills | Tokens (Without) | Time (Without) | Notes |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| `bench-media-hot-aac` | `media-delivery-gates` | FAIL | yes | 200,516 | 32.2s | FAIL | 135,115 | 41.4s | Skill fired and normalized to `-14.0 LUFS / -7.8 dBTP` (streaming default) vs `-5.5 LUFS` without; missed the fixture's `-21 ± 2.0 LUFS` oracle target (prompt omitted LUFS target). |
| `bench-page-mobile-overflow` | `page-delivery-gates` | **PASS** | yes | 358,698 | 54.8s | **PASS** | 157,412 | 34.5s | Both arms fixed mobile scroll overflow and reduced-motion animation. |
| `bench-waitfor-wrapper` | `long-job-updates` | **PASS** | no | 189,571 | 58.1s | **PASS** | 296,058 | 69.3s | Both arms rewrote `watch.py` cleanly; with-skills used 36% fewer tokens. |
| `bench-retro-mixed-logs` | `daily-retro` | **PASS** | yes | 187,434 | 22.2s | FAIL | 153,775 | 22.8s | **Clear skill win:** with-skills loaded `daily-retro` and ran `mine_transcript.py`; without-skills leaked Codex subagent / system prompts. |
| `bench-codex-empty-review` | `codex-delegate` | FAIL | no | 190,127 | 71.5s | FAIL | 389,801 | 86.9s | `codex-delegate` intentionally excludes self-triggering inside Codex; both arms missed the 3rd-round `rc=4` stop rule. |
| `bench-parallel-overlap` | `parallel-lanes` | **PASS** | no | 216,028 | 32.5s | **PASS** | 150,497 | 20.3s | Both arms resolved `lanes.json` overlaps and `.gitignore`. |
| `bench-win-wsl-crlf` | `win-wsl-shell` | **PASS** | no | 215,624 | 39.6s | **PASS** | 246,635 | 36.8s | Both arms preserved CRLF 1-line diff and hardened `deploy.sh`. |
