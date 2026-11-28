import shutil
import subprocess

import pytest

_CLEAR = [
    "HERMES_SESSION_ID", "HERMES_AGENT", "HERMES_KANBAN_TASK", "HERMES_KANBAN_BOARD",
    "HERMES_KANBAN_DB", "HERMES_KANBAN_WORKSPACES_ROOT", "HERMES_PROFILE",
    "HERMES_INTERACTIVE", "HERMES_SESSION_SOURCE", "TERMINAL_CWD", "ORCH_WORKER",
    "ORCH_HERMES_BIN", "ORCH_CODEX_BIN",
]


@pytest.fixture(autouse=True)
def _hermetic(tmp_path, monkeypatch):
    for name in _CLEAR:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ORCH_HOME", str(tmp_path / "orch"))
    monkeypatch.setenv("ORCH_NOTIFY", "0")


@pytest.fixture
def orch_home(tmp_path):
    return tmp_path / "orch"


@pytest.fixture
def hermes_home(tmp_path, monkeypatch):
    if shutil.which("hermes") is None:
        pytest.skip("hermes CLI not installed")
    home = tmp_path / "home"
    hh = home / ".hermes"
    home.mkdir()
    hh.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HERMES_HOME", str(hh))
    subprocess.run(["hermes", "kanban", "init"], check=True, capture_output=True, text=True)
    return hh


@pytest.fixture
def git_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*a):
        subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True)

    git("init", "-q", "-b", "main")
    git("config", "user.name", "orch-test")
    git("config", "user.email", "orch@test")
    (repo / "README.md").write_text("# test\n")
    git("add", "-A")
    git("commit", "-q", "-m", "init")
    return repo.resolve()
