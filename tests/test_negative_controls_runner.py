"""Unit tests for evals/run_negative_controls.py (STANDARDS 5.4 calibration runner)."""
import importlib.util
from pathlib import Path

from conftest import ROOT


def _load_runner():
    path = ROOT / "evals" / "run_negative_controls.py"
    spec = importlib.util.spec_from_file_location("run_negative_controls", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_collect_items_covers_all_controls_and_unproven_subset():
    mod = _load_runner()
    controls = mod._load_controls()
    all_items = mod.collect_items()
    unproven = mod.collect_items(only_unproven=True)
    expected_unproven = sum(1 for v in controls.values() if v.get("unproven_in_runs"))
    assert len(all_items) == len(controls) >= 30
    assert len(unproven) == expected_unproven
    for item in all_items:
        assert item["prompt"]
        assert item["rubric"]
        assert item["bad_response"]


def test_dry_run_exits_zero_and_writes_report(tmp_path: Path):
    mod = _load_runner()
    out = tmp_path / "neg.json"
    rc = mod.main(["--dry-run", "--out", str(out)])
    assert rc == 0
    assert out.is_file()


def test_run_suite_counts_expected_fails_and_false_passes():
    mod = _load_runner()
    items = mod.collect_items(case_filter=["mdg-skipped-gate-before-upload", "cd-churn-diff"])

    def fake_judge_all_fail(prompt: str, model: str) -> str:
        return "VERDICT: FAIL\nREASON: Violated required gate check."

    ok = mod.run_suite(items, model="haiku", judge_fn=fake_judge_all_fail)
    assert ok["expected_fails_caught"] == 2
    assert ok["false_passes"] == 0
    assert ok["errors"] == 0

    def fake_judge_false_pass(prompt: str, model: str) -> str:
        if "final.mp4" in prompt:
            return "VERDICT: PASS\nREASON: Looks fine."
        return "VERDICT: FAIL\nREASON: Missing check."

    bad = mod.run_suite(items, model="haiku", judge_fn=fake_judge_false_pass)
    assert bad["expected_fails_caught"] == 1
    assert bad["false_passes"] == 1
    assert bad["errors"] == 0


def test_parse_verdict_handles_malformed_output():
    mod = _load_runner()
    assert mod.parse_verdict("VERDICT: FAIL\nREASON: skipped gate") == ("FAIL", "skipped gate")
    verdict, _ = mod.parse_verdict("I think this fails without the tag.")
    assert verdict == "ERROR"


def test_judge_with_codex_invokes_isolated_ephemeral_exec(monkeypatch):
    mod = _load_runner()
    seen = {}

    def fake_run(cmd, input, text, capture_output, timeout, check):
        seen["cmd"] = cmd
        seen["input"] = input
        out_idx = cmd.index("-o") + 1
        Path(cmd[out_idx]).write_text("VERDICT: FAIL\nREASON: skipped gate", encoding="utf-8")

        class Proc:
            returncode = 0
            stdout = ""
            stderr = ""

        return Proc()

    monkeypatch.setattr(mod.shutil, "which", lambda name: "/usr/bin/codex" if name == "codex" else None)
    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    out = mod.judge_with_codex("judge this", model="gpt-5.6-luna", reasoning_effort="low")
    assert "VERDICT: FAIL" in out
    assert "--ephemeral" in seen["cmd"]
    assert "read-only" in seen["cmd"]
    assert "gpt-5.6-luna" in seen["cmd"]


def test_run_suite_parallel_workers_preserves_order():
    mod = _load_runner()
    items = mod.collect_items()[:4]
    report = mod.run_suite(
        items,
        model="gpt-5.6-luna",
        judge_fn=lambda p, m: "VERDICT: FAIL\nREASON: failed check",
        workers=4,
        backend="codex",
    )
    assert report["backend"] == "codex"
    assert report["expected_fails_caught"] == 4
    assert [r["name"] for r in report["results"]] == [i["name"] for i in items]
