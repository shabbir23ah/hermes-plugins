import json
import subprocess

import pytest

from orch import accept, background, pipelines, runner, runs, service, tasks
from orch.cli import main
from orch.errors import PreconditionError, ValidationError
from orch.projects import Project
from tests.test_runner import env  # noqa: F401  (fixture)
from tests.test_service import make_state
from tests.test_tasks import write_role_file


@pytest.fixture
def fake_create(env, git_repo, monkeypatch):  # noqa: F811
    """create_task with the hermes CLI and project lookup faked out."""
    calls = []
    proj = Project(
        id="p1", slug="demo", name="Demo", board_slug="demo", primary_path=str(git_repo),
        folders=(str(git_repo),),
    )
    monkeypatch.setattr("orch.tasks.projects.resolve", lambda **kw: proj)
    monkeypatch.setattr("orch.tasks.projects.ensure_board", lambda slug: "demo")

    def fake_json(args, *, board=None):
        calls.append((list(args), board))
        return {"id": "t_new"}

    def fake_run(args, *, board=None, check=True, timeout=120):
        calls.append((list(args), board))
        return subprocess.CompletedProcess(args, 0, f"Workspace: {git_repo}\n", "")

    monkeypatch.setattr("orch.tasks.run_hermes_json", fake_json)
    monkeypatch.setattr("orch.tasks.run_hermes", fake_run)
    write_role_file("writer", "write")
    write_role_file("reviewer")
    pipelines.save_pipeline("demo", "std", ["writer", "reviewer"])
    pipelines.save_pipeline("demo", "solo", ["writer"])
    env.create_calls = calls
    return env


def _comments(env):
    return [c[0][2] for c in env.create_calls if c[0][0] == "comment"]


def test_create_draft_and_normal(fake_create):
    state = tasks.create_task(title="A", body="b", acceptance=[], pipeline="std", project="demo", start=False)
    assert state["status"] == "draft"
    assert "(draft)" in _comments(fake_create)[-1]
    # saved on disk too
    assert runs.load_state("t_new")["status"] == "draft"


def test_create_default_is_running(fake_create):
    state = tasks.create_task(title="A", body="b", acceptance=[], pipeline="std", project="demo")
    assert state["status"] == "running"
    assert "(draft)" not in _comments(fake_create)[-1]


def test_run_task_on_draft_starts_it(env):  # noqa: F811
    state = env.state()
    state["status"] = "draft"
    runs.save_state(state)
    out = runner.run_task("t_1")
    assert out["status"] == "review"
    assert len(out["runs"]) == 3
    comments = [c[0][2] for c in env.calls if c[0][0] == "comment"]
    assert "[orch] STARTED (was draft)" in comments


def test_start_task_accepts_draft(monkeypatch):
    make_state(status="draft")
    monkeypatch.setattr(background, "start_run", lambda tid: {"started": True, "pid": 1, "reason": ""})
    assert service.start_task("t_1")["started"] is True
    runs.save_state({**runs.load_state("t_1"), "status": "review"})
    with pytest.raises(PreconditionError):
        service.start_task("t_1")


def test_update_draft_edits_fields(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr("orch.tasks.run_hermes", lambda args, *, board=None, **k: env.calls.append((list(args), board)))
    state = env.state()
    state["status"] = "draft"
    state["updated_at"] = 1
    runs.save_state(state)
    out = tasks.update_draft("t_1", title="  New ", body="nb", acceptance=["x", "y"])
    assert out["title"] == "New" and out["body"] == "nb" and out["acceptance"] == ["x", "y"]
    assert out["updated_at"] > 1
    assert out["stages"] == ["writer", "reviewer", "qa"]  # pipeline untouched
    assert runs.load_state("t_1")["title"] == "New"
    assert any(c[0][:3] == ["comment", "t_1", "[orch] draft edited"] for c in env.calls)
    with pytest.raises(ValidationError):
        tasks.update_draft("t_1", title="  ")
    with pytest.raises(ValidationError):
        tasks.update_draft("t_1", acceptance="nope")


def test_update_draft_pipeline_change_resets(fake_create):
    tasks.create_task(title="A", body="b", acceptance=[], pipeline="std", project="demo", start=False)
    state = runs.load_state("t_new")
    state["attempts"] = {"writer": 2, "reviewer": 1}
    state["stage_index"] = 1
    runs.save_state(state)
    out = tasks.update_draft("t_new", pipeline="solo")
    assert out["pipeline"] == "solo" and out["stages"] == ["writer"]
    assert out["attempts"] == {"writer": 0} and out["stage_index"] == 0
    with pytest.raises(Exception):
        tasks.update_draft("t_new", pipeline="nope")


def test_update_draft_refused_for_non_draft():
    make_state(status="running")
    with pytest.raises(PreconditionError, match="only drafts can be edited"):
        tasks.update_draft("t_1", title="x")
    with pytest.raises(PreconditionError):
        service.update_draft("t_1", {"title": "x"})


def test_service_update_draft_rejects_unknown_key():
    make_state(status="draft")
    with pytest.raises(ValidationError, match="unknown key"):
        service.update_draft("t_1", {"status": "running"})
    with pytest.raises(ValidationError):
        service.update_draft("t_1", "x")


def test_service_new_task_start_must_be_bool():
    with pytest.raises(ValidationError):
        service.new_task("demo", "t", "b", [], "std", start="no")


def test_cancel_draft(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        "orch.accept.run_hermes", lambda args, **k: subprocess.CompletedProcess(args, 0, "", "")
    )
    state = env.state()
    state["status"] = "draft"
    runs.save_state(state)
    out = accept.cancel("t_1", "not needed")
    assert out["status"] == "cancelled"


def test_summary_run_count_and_active(monkeypatch):
    s = service.task_summary(make_state())
    assert s["run_count"] == 0 and s["active"] is False
    s = service.task_summary(make_state(runs=["001-writer", "002-reviewer"]))
    assert s["run_count"] == 2
    monkeypatch.setattr(background, "is_active", lambda tid: True)
    assert service.task_summary(make_state())["active"] is True

    def boom(tid):
        raise RuntimeError("x")

    monkeypatch.setattr(background, "is_active", boom)
    assert service.task_summary(make_state())["active"] is False


def test_cli_start_and_edit(capsys, monkeypatch):
    make_state(status="draft")
    monkeypatch.setattr("orch.tasks.run_hermes", lambda *a, **k: None)
    monkeypatch.setattr(background, "start_run", lambda tid: {"started": True, "pid": 1, "reason": ""})
    assert main(["task", "start", "t_1"]) == 0
    assert "t_1 started in background" in capsys.readouterr().out
    monkeypatch.setattr(background, "start_run", lambda tid: {"started": False, "pid": 1, "reason": "already running"})
    assert main(["task", "start", "t_1"]) == 0
    assert "already running" in capsys.readouterr().out
    assert main(["task", "edit", "t_1", "--title", "Renamed", "--acceptance", "a", "--acceptance", "b"]) == 0
    st = runs.load_state("t_1")
    assert st["title"] == "Renamed" and st["acceptance"] == ["a", "b"]
    runs.save_state({**st, "status": "review"})
    assert main(["task", "start", "t_1"]) == 5
    assert main(["task", "edit", "t_1", "--title", "z"]) == 5


def test_cli_new_draft_flag(fake_create, capsys):
    assert main(["task", "new", "--title", "A", "--body", "b", "--pipeline", "std",
                 "--project", "demo", "--draft", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "draft"
