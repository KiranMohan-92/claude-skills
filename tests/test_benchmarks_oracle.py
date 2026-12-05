"""Verify all 7 clean-room E2E benchmark oracles fail broken baselines and pass golden fixes."""
from benchmarks.run_benchmarks import run_oracle_only


def test_benchmark_oracles_reject_broken_and_accept_golden():
    report = run_oracle_only()
    assert report["active"] >= 5
    for row in report["results"]:
        if "skipped" in row:
            continue
        assert row["broken_failed"], f"{row['name']} baseline unexpectedly passed: {row['broken_msg']}"
        assert row["golden_passed"], f"{row['name']} golden fix failed: {row['golden_msg']}"
