import json
import os
import stat
import time
from pathlib import Path

import pytest

from orch import contract
from orch.errors import ValidationError
from orch.harness import execute, get_harness
from orch.roles import role_from_dict

GOOD = {
    "verdict": "pass", "commit": "", "summary": "done",
    "findings": [], "evidence": [], "question": None,
}


def make_role(**over):
    data = {
        "name": "worker", "description": "d", "harness": "command", "access": "write",
        "soul": "s", "instructions": "i", "command": ["true"],
    }
    data.update(over)
    return role_from_dict(data)


def script(path: Path, body: str) -> Path:
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def test_codex_argv_write_and_read_only(tmp_path, monkeypatch):
    monkeypatch.delenv("ORCH_CODEX_BIN", raising=False)
    h = get_harness("codex")
    run_dir = tmp_path / "run"
    role = make_role(harness="codex", model="gpt-x", effort="xhigh", command=None)
    launch = h.build(role, "PROMPT", cwd=tmp_path / "wt", run_dir=run_dir)
    assert launch.argv == [
        "codex", "exec", "--skip-git-repo-check", "--ephemeral", "--color", "never",
        "-m", "gpt-x", "-c", 'model_reasoning_effort="xhigh"',
        "--sandbox", "danger-full-access", "-C", str(tmp_path / "wt"),
        "--output-schema", str(run_dir / "schema.json"),
        "-o", str(run_dir / "tmp" / "final.txt"), "-",
    ]
    assert launch.stdin_text == "PROMPT"
    assert launch.result_file == run_dir / "tmp" / "final.txt"
    assert (run_dir / "tmp").is_dir()
    assert json.loads((run_dir / "schema.json").read_text()) == contract.RESULT_SCHEMA
    assert (run_dir / "prompt.md").read_text() == "PROMPT"

    for access in ("read-only", "test-only", "write"):
        extra = {"test_commands": ["pytest"]} if access == "test-only" else {}
        r = make_role(harness="codex", model="gpt-x", access=access, command=None, **extra)
        argv = h.build(r, "p", cwd=tmp_path, run_dir=run_dir).argv
        assert argv[argv.index("--sandbox") + 1] == "danger-full-access"
        assert argv[argv.index("-o") + 1] == str(run_dir / "tmp" / "final.txt")


def test_hermes_argv(tmp_path, monkeypatch):
    monkeypatch.delenv("ORCH_HERMES_BIN", raising=False)
    role = make_role(
        harness="hermes", model="m1", provider="prov", effort="high", access="test-only",
        test_commands=["pytest"], skills=["a", "b"], command=None,
    )
    launch = get_harness("hermes").build(role, "PROMPT", cwd=tmp_path, run_dir=tmp_path / "r")
    assert launch.argv == [
        "hermes", "-p", "orch-worker", "chat", "-Q", "--oneshot",
        "--query-file", str(tmp_path / "r" / "prompt.md"),
        "-m", "m1", "--reasoning", "high", "-t", "terminal,file", "--max-turns", "150",
        "--provider", "prov", "-s", "a", "-s", "b",
    ]
    assert launch.stdin_text is None and launch.result_file is None
    assert (tmp_path / "r" / "prompt.md").read_text() == "PROMPT"


def test_unknown_harness():
    with pytest.raises(ValidationError):
        get_harness("nope")


def test_execute_command_role(tmp_path):
    s = script(tmp_path / "w.sh", f"cat >/dev/null\necho '{json.dumps(GOOD)}'\n")
    role = make_role(command=[str(s)])
    launch = get_harness("command").build(role, "hi", cwd=tmp_path, run_dir=tmp_path / "run")
    out = execute(launch, env=dict(os.environ), timeout_s=30)
    assert out.exit_code == 0 and not out.timed_out
    assert contract.parse_result(out.final_text).verdict == "pass"


def test_timeout_kills_process_group(tmp_path):
    pidfile = tmp_path / "pid"
    s = script(tmp_path / "slow.sh", f"echo $$ > {pidfile}\nsleep 30 &\nsleep 30\n")
    role = make_role(command=[str(s)])
    launch = get_harness("command").build(role, "hi", cwd=tmp_path, run_dir=tmp_path / "run")
    t0 = time.monotonic()
    out = execute(launch, env=dict(os.environ), timeout_s=1)
    assert time.monotonic() - t0 < 15
    assert out.timed_out is True and out.exit_code is None
    pgid = int(pidfile.read_text())
    for _ in range(50):
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail("process group still alive")


def test_codex_with_fake_bin(tmp_path, monkeypatch):
    fake = script(
        tmp_path / "fakecodex.sh",
        'while [ $# -gt 0 ]; do [ "$1" = "-o" ] && out="$2"; shift; done\n'
        f"cat >/dev/null\nprintf '%s' '{json.dumps(GOOD)}' > \"$out\"\necho noise\n",
    )
    monkeypatch.setenv("ORCH_CODEX_BIN", str(fake))
    role = make_role(harness="codex", model="gpt-x", command=None)
    launch = get_harness("codex").build(role, "p", cwd=tmp_path, run_dir=tmp_path / "run")
    out = execute(launch, env=dict(os.environ), timeout_s=30)
    assert out.exit_code == 0
    assert json.loads(out.final_text) == GOOD
    assert out.stdout.strip() == "noise"


def test_logs_written(tmp_path):
    s = script(tmp_path / "w.sh", "echo out-text\necho err-text >&2\nexit 3\n")
    role = make_role(command=[str(s)])
    run_dir = tmp_path / "deep" / "run"
    launch = get_harness("command").build(role, "p", cwd=tmp_path, run_dir=run_dir)
    out = execute(launch, env=dict(os.environ), timeout_s=30)
    assert out.exit_code == 3
    assert (run_dir / "stdout.log").read_text() == "out-text\n"
    assert (run_dir / "stderr.log").read_text() == "err-text\n"


def test_devin_argv_write_and_read_only(tmp_path, monkeypatch):
    monkeypatch.delenv("ORCH_DEVIN_BIN", raising=False)
    h = get_harness("devin")
    run_dir = tmp_path / "run"
    wt = tmp_path / "wt"
    role = make_role(harness="devin", model="swe-x", command=None)
    launch = h.build(role, "PROMPT", cwd=wt, run_dir=run_dir)
    assert launch.argv == [
        "devin", "--model", "swe-x", "--permission-mode", "dangerous",
        "--respect-workspace-trust", "false", "--prompt-file", str(run_dir / "prompt.md"), "-p",
    ]
    assert launch.cwd == wt
    assert launch.stdin_text is None
    assert launch.result_file is None
    assert (run_dir / "prompt.md").read_text() == "PROMPT"

    ro = make_role(harness="devin", model="swe-x", command=None, access="read-only")
    launch = h.build(ro, "P2", cwd=wt, run_dir=run_dir)
    assert launch.argv[3:5] == ["--permission-mode", "auto"]

    monkeypatch.setenv("ORCH_DEVIN_BIN", "/x/devin")
    assert h.build(role, "P", cwd=wt, run_dir=run_dir).argv[0] == "/x/devin"


def test_devin_role_validation():
    with pytest.raises(ValidationError, match="model: required"):
        make_role(harness="devin", command=None)
    with pytest.raises(ValidationError, match="provider: only allowed"):
        make_role(harness="devin", model="m", provider="p", command=None)
