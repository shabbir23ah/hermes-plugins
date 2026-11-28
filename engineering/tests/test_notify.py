import json
import subprocess

import pytest
import yaml

from orch import accept, gitutil, notify, paths, runner
from orch.cli import main
from orch.errors import ValidationError
from tests.test_runner import env  # noqa: F401  (fixture)


@pytest.fixture
def state(git_repo):
    return {
        "task_id": "t_1", "project": "proj", "title": "Add login", "worktree": str(git_repo),
        "branch": "proj/t_1-add-login",
    }


@pytest.fixture
def live(monkeypatch):
    """Enable sending and record subprocess.run calls in orch.notify."""
    monkeypatch.delenv("ORCH_NOTIFY", raising=False)
    monkeypatch.setattr(notify, "_is_darwin", lambda: True)
    calls = []
    real_run = subprocess.run

    def fake_run(argv, **kw):
        if argv[0] not in ("osascript", "hermes"):
            return real_run(argv, **kw)
        calls.append((list(argv), kw))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr("orch.notify.subprocess.run", fake_run)
    return calls


def _write_cfg(data):
    p = paths.notify_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(data))


def test_messages(state, git_repo):
    h = gitutil.head(git_repo)[:10]
    assert notify.message("review", state) == (
        "orch · proj", f"Ready for CTO review: Add login (t_1) at {h}")
    assert notify.message("done", state)[1] == (
        f"Accepted: Add login (t_1) at {h}, branch proj/t_1-add-login, not pushed")
    assert notify.message("blocked", state, "stuck")[1] == "Blocked: Add login (t_1): stuck"
    assert notify.message("question", state, "which db?")[1] == (
        "Question on Add login (t_1): which db?")
    assert notify.message("resumed", state, "by owner")[1] == "Resumed Add login (t_1) by owner"
    assert "resumed" in notify.EVENTS


def test_head_fallback(state, tmp_path):
    state["worktree"] = str(tmp_path / "missing")
    assert notify.message("review", state)[1] == "Ready for CTO review: Add login (t_1) at "


def test_redaction_and_clipping(state):
    secret = "sk-" + "a1B2c3D4" * 5
    body = notify.message("blocked", state, f"token {secret} leaked")[1]
    assert secret not in body and "[redacted]" in body
    long = notify.message("question", state, "x " * 400)[1]
    assert len(long) == 240


def test_config_defaults_and_unknown_key(orch_home):
    assert notify.load_config() == {
        "macos": True, "hermes": False, "hermes_target": "telegram", "events": list(notify.EVENTS),
    }
    _write_cfg({"macos": True, "bogus": 1})
    with pytest.raises(ValidationError, match="bogus"):
        notify.load_config()


def test_send_channels(live, state):
    _write_cfg({"hermes": True, "hermes_target": "telegram"})
    assert notify.send("blocked", state, 'it said "no" \\ ok') == ["macos", "hermes"]
    osa, hermes = live
    assert osa[0][:2] == ["osascript", "-e"]
    assert 'it said \\"no\\" \\\\ ok' in osa[0][2]
    assert osa[1]["timeout"] == 10
    assert hermes[0][:5] == ["hermes", "send", "-t", "telegram", "-q"]
    assert hermes[0][5].startswith("orch · proj: Blocked: Add login")
    assert hermes[1]["timeout"] == 30


def test_send_events_filter(live, state):
    _write_cfg({"events": ["done"]})
    assert notify.send("review", state) == []
    assert live == []
    assert notify.send("done", state) == ["macos"]


def test_send_disabled_by_env(live, state, monkeypatch):
    monkeypatch.setenv("ORCH_NOTIFY", "0")
    assert notify.send("review", state) == []
    assert live == []


def test_osascript_failure_is_swallowed_and_logged(state, monkeypatch):
    monkeypatch.delenv("ORCH_NOTIFY", raising=False)
    monkeypatch.setattr(notify, "_is_darwin", lambda: True)

    def boom(argv, **kw):
        if argv[0] != "osascript":
            return real_run(argv, **kw)
        raise subprocess.TimeoutExpired(argv, 10)

    real_run = subprocess.run
    monkeypatch.setattr("orch.notify.subprocess.run", boom)
    assert notify.send("review", state) == []
    line = (paths.orch_home() / "notify.log").read_text().strip().splitlines()[-1]
    assert " review t_1 macos error" in line


def test_nonzero_exit_counts_as_failure(state, monkeypatch):
    monkeypatch.delenv("ORCH_NOTIFY", raising=False)
    monkeypatch.setattr(notify, "_is_darwin", lambda: True)
    monkeypatch.setattr(
        "orch.notify.subprocess.run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 1, "", "nope"),
    )
    assert notify.send("review", state) == []
    assert "error" in (paths.orch_home() / "notify.log").read_text()


def test_bad_config_never_raises(live, state):
    paths.notify_file().parent.mkdir(parents=True, exist_ok=True)
    paths.notify_file().write_text("nonsense: 1\n")
    assert notify.send("review", state) == []


def test_cli_notify_test(live, capsys):
    monkey_rc = main(["notify", "test", "--event", "question", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert monkey_rc == 0 and out["channels"] == ["macos"] and out["event"] == "question"


def test_runner_review_and_accept_notify(env, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr("orch.notify.send", lambda event, state, detail="": sent.append(event) or [])
    monkeypatch.setattr(
        "orch.accept.run_hermes", lambda args, *, board=None, check=True, timeout=120:
        subprocess.CompletedProcess(args, 0, "", ""),
    )
    runner.run_task("t_1")
    assert sent == ["review"]
    accept.accept("t_1")
    assert sent == ["review", "done"]


def test_runner_blocked_and_question_notify(env, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(
        "orch.notify.send", lambda event, state, detail="": sent.append((event, detail)) or [],
    )
    env.configure("writer", ["question"])
    runner.run_task("t_1")
    assert sent == [("question", "which db?")]
    env.configure("reviewer", ["changes"])
    env.configure("writer", ["pass"])
    runner.answer("t_1", "sqlite")
    sent.clear()
    runner.run_task("t_1")
    assert sent and sent[-1][0] == "blocked" and "max attempts" in sent[-1][1]
