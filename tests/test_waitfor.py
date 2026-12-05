"""waitfor.py: cross-platform bounded wait, immune to matching its own ancestry."""
import os
import subprocess
import sys
import time
import uuid

import pytest

from conftest import SKILLS, run

WAITFOR = SKILLS / "long-job-updates" / "scripts" / "waitfor.py"
WAITFOR_SH = SKILLS / "long-job-updates" / "scripts" / "waitfor.sh"


def test_file_already_present_is_done(tmp_path):
    f = tmp_path / "out.txt"
    f.write_text("x")
    r = run(sys.executable, WAITFOR, "--file", f, "--max", "5")
    assert r.returncode == 0
    assert r.stdout.startswith("DONE")


def test_log_match_and_status_command(tmp_path):
    log = tmp_path / "job.log"
    log.write_text("chunk 3/5\nALL CHUNKS OK\n")
    status_cmd = f'{sys.executable} -c "print(open(r\'{log}\').read().splitlines()[-1])"'
    r = run(sys.executable, WAITFOR, "--log", log, "ALL CHUNKS", "--status", status_cmd, "--max", "5")
    assert r.returncode == 0
    assert "ALL CHUNKS OK" in r.stdout


def test_gone_ignores_its_own_caller(tmp_path):
    name = f"nosuchjob_{uuid.uuid4().hex[:8]}"
    t0 = time.time()
    cmd = f'"{sys.executable}" "{WAITFOR}" --gone {name} --max 30'
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stdout + r.stderr
    assert time.time() - t0 < 10


def test_running_job_returns_10_at_the_cap(tmp_path):
    name = f"longjob_{uuid.uuid4().hex[:8]}"
    script = tmp_path / f"{name}.py"
    script.write_text("import time; time.sleep(60)\n")
    p = subprocess.Popen([sys.executable, str(script)])
    try:
        r = run(sys.executable, WAITFOR, "--gone", name, "--max", "1", timeout=40)
        assert r.returncode == 10, r.stdout + r.stderr
        assert r.stdout.startswith("RUNNING")
    finally:
        p.kill()
        p.wait()


def test_gone_reports_done_when_job_exits(tmp_path):
    name = f"shortjob_{uuid.uuid4().hex[:8]}"
    script = tmp_path / f"{name}.py"
    script.write_text("import time; time.sleep(2)\n")
    p = subprocess.Popen([sys.executable, str(script)])
    try:
        r = run(sys.executable, WAITFOR, "--gone", name, "--max", "30", timeout=40)
        assert r.returncode == 0, r.stdout + r.stderr
        assert r.stdout.startswith("DONE")
    finally:
        p.kill()
        p.wait()


def test_anchored_regex_still_sees_a_live_job(tmp_path):
    name = f"anchored_{uuid.uuid4().hex[:8]}"
    script = tmp_path / f"{name}.py"
    script.write_text("import time; time.sleep(60)\n")
    p = subprocess.Popen([sys.executable, str(script)])
    try:
        time.sleep(0.5)
        r = run(sys.executable, WAITFOR, "--gone", f"^.*{name}", "--max", "0", timeout=20)
        assert r.returncode == 10, r.stdout + r.stderr
    finally:
        p.kill()
        p.wait()


def test_leading_dot_pattern_still_sees_a_live_job(tmp_path):
    tag = uuid.uuid4().hex[:8]
    script = tmp_path / f"xreview_{tag}.py"
    script.write_text("import time; time.sleep(60)\n")
    p = subprocess.Popen([sys.executable, str(script)])
    try:
        time.sleep(0.5)
        r = run(sys.executable, WAITFOR, "--gone", f".review_{tag}", "--max", "0", timeout=20)
        assert r.returncode == 10, r.stdout + r.stderr
    finally:
        p.kill()
        p.wait()


def test_invalid_pattern_is_an_error_not_done():
    r = run(sys.executable, WAITFOR, "--gone", "(unclosed", "--max", "5")
    assert r.returncode == 2
    assert "ERROR" in r.stderr


def test_wait_is_bounded_by_max(tmp_path):
    t0 = time.time()
    r = run(sys.executable, WAITFOR, "--file", tmp_path / "never.txt", "--max", "2", timeout=20)
    assert r.returncode == 10
    assert time.time() - t0 < 5


def test_bad_arguments_exit_2():
    assert run(sys.executable, WAITFOR).returncode == 2
    assert run(sys.executable, WAITFOR, "--nope").returncode == 2
    assert run(sys.executable, WAITFOR, "--gone").returncode == 2
    assert run(sys.executable, WAITFOR, "--log", "only-one-arg").returncode == 2
    assert run(sys.executable, WAITFOR, "--file", "x", "--max", "soon").returncode == 2


@pytest.mark.skipif(os.name == "nt", reason="POSIX bash shim test")
def test_posix_waitfor_sh_shim(tmp_path):
    f = tmp_path / "ok.txt"
    f.write_text("1")
    r = run("bash", WAITFOR_SH, "--file", f, "--max", "2")
    assert r.returncode == 0
