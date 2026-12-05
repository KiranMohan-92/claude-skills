"""Unit tests for evals/run_ab_eval.py (cross-harness A/B eval runner)."""
import importlib.util
import json
from pathlib import Path

from conftest import ROOT


def _load():
    path = ROOT / "evals" / "run_ab_eval.py"
    spec = importlib.util.spec_from_file_location("run_ab_eval", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_parse_codex_jsonl_extracts_skill_load_and_ignores_prose():
    mod = _load()
    stream = "\n".join([
        json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "I would use .agents/skills/daily-retro/SKILL.md"}}),
        json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "cat .agents/skills/page-delivery-gates/SKILL.md"}}),
        json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1200, "cached_input_tokens": 400, "output_tokens": 180}}),
    ])
    parsed = mod.parse_codex_jsonl(stream)
    assert parsed["fired_skills"] == ["page-delivery-gates"]
    assert parsed["usage"]["input_tokens"] == 1200
    assert parsed["usage"]["output_tokens"] == 180
    assert parsed["usage"]["total_tokens"] == 1380


def test_stage_workspace_copies_skills_only_when_enabled(tmp_path: Path):
    mod = _load()
    with_dir = tmp_path / "with"
    without_dir = tmp_path / "without"
    with_dir.mkdir()
    without_dir.mkdir()
    mod.stage_workspace(with_dir, with_skills=True)
    mod.stage_workspace(without_dir, with_skills=False)
    assert (with_dir / ".agents" / "skills" / "daily-retro" / "SKILL.md").is_file()
    assert not (without_dir / ".agents").exists()


def test_run_ab_suite_aggregates_deltas_and_near_misses():
    mod = _load()
    cases = mod.load_cases(variant="allow-skill-load", tags=["daily-retro"])
    neg_prompts = {c["prompt"] for c in cases if c["kind"] == "negative"}

    def fake_arm(prompt: str, with_skills: bool):
        is_neg = prompt in neg_prompts
        fired = ["daily-retro"] if (with_skills and not is_neg) else []
        return {
            "response": "with skill answer" if with_skills else "baseline answer",
            "fired_skills": fired,
            "usage": {"input_tokens": 1000 if with_skills else 800, "cached_input_tokens": 0, "output_tokens": 100, "total_tokens": 1100 if with_skills else 900},
        }

    def fake_judge(prompt: str) -> str:
        return "VERDICT: PASS\nREASON: good" if "with skill answer" in prompt else "VERDICT: FAIL\nREASON: missed"

    report = mod.run_ab_suite(cases, runs=1, workers=2, arm_fn=fake_arm, judge_fn=fake_judge)
    ov = report["summary"]["overall"]
    assert ov["with_score"] == 1.0
    assert ov["without_score"] == 0.0
    assert ov["delta_score"] == 1.0
    assert ov["false_triggers"] == "0/2"
    assert ov["delta_tokens"] == 200.0


def test_dry_run_exits_zero(tmp_path: Path):
    mod = _load()
    out = tmp_path / "ab.json"
    rc = mod.main(["--dry-run", "--tag", "daily-retro", "--out", str(out)])
    assert rc == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["dry_run"] is True
    assert data["cases"] == 5


def test_codex_skill_read_variant_and_clean_room_flags():
    mod = _load()
    nc = mod._load_module("run_negative_controls", ROOT / "evals" / "run_negative_controls.py")
    flags = nc._codex_clean_room_flags()
    assert flags[:2] == ["--disable", "hooks"]
    cases = mod.load_cases(variant="codex-skill-read", tags=["daily-retro"])
    assert any(".agents/skills/" in c["prompt"] for c in cases)
