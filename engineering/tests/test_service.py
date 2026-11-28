import os
import sqlite3
import subprocess
import sys
import textwrap
import time

import pytest
import yaml

from orch import background, gitutil, paths, roles, runs, service
from orch.errors import NotFoundError, OwnerOnlyError, PreconditionError, ValidationError
from tests.test_runner import _can_sandbox


def role_data(**over):
    d = {
        "name": "reviewer", "description": "Reviews diffs", "harness": "codex", "model": "gpt-5",
        "access": "read-only", "soul": "Careful.", "instructions": "Review the diff.",
    }
    d.update(over)
    return d


@pytest.fixture
def projects_db(tmp_path, monkeypatch):
    hh = tmp_path / "hh"
    hh.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(hh))
    conn = sqlite3.connect(hh / "projects.db")
    conn.executescript(
        """
        CREATE TABLE projects(id TEXT, slug TEXT, name TEXT, board_slug TEXT, primary_path TEXT, archived INT);
        CREATE TABLE project_folders(project_id TEXT, path TEXT, is_primary INT);
        INSERT INTO projects VALUES ('p1', 'demo', 'Demo', 'demo', '/tmp/demo', 0);
        INSERT INTO project_folders VALUES ('p1', '/tmp/demo', 1);
        """
    )
    conn.commit()
    conn.close()


def make_state(task_id="t_1", **over):
    state = {
        "task_id": task_id, "board": "b", "project": "demo", "pipeline": "pl",
        "stages": ["writer", "reviewer"], "title": "T", "body": "B", "acceptance": [],
        "spec_version": 1, "repo": "/nonexistent", "worktree": "/nonexistent", "branch": "demo/t_1",
        "base_ref": "abc", "status": "running", "stage_index": 0,
        "attempts": {"writer": 0, "reviewer": 0}, "rework_count": 0, "pending_question": None,
        "answers": [], "last_findings": [], "runs": [], "accepted": None, "created_at": 1,
        "updated_at": 1,
    }
    state.update(over)
    runs.save_state(state)
    return state


def test_overview(projects_db):
    service.save_role_draft(role_data())
    make_state()
    ov = service.overview("demo")
    assert ov["project"]["slug"] == "demo" and ov["board"] == "demo"
    assert [t["task_id"] for t in ov["tasks"]] == ["t_1"]
    t = ov["tasks"][0]
    assert t["stage_role"] == "writer" and t["stages"] == ["writer", "reviewer"] and t["head10"] == ""
    assert [d["name"] for d in ov["drafts"]] == ["reviewer"]
    assert ov["roles"] == [] and ov["pipelines"] == []
    with pytest.raises(NotFoundError):
        service.overview("nope")


def test_task_detail_tolerates_missing_worktree(projects_db):
    make_state()
    d = service.task_detail("t_1")
    assert d["task_id"] == "t_1" and d["runs"] == []
    assert d["background"]["running"] is False
    assert d["chain"]["valid"] is False
    with pytest.raises(NotFoundError):
        service.task_detail("t_missing")
    with pytest.raises(ValidationError):
        service.task_detail("../x")


def test_save_role_draft_reports_all_problems():
    with pytest.raises(ValidationError) as ei:
        service.save_role_draft({"name": "x", "harness": "nope", "bogus": 1})
    assert len(ei.value.problems) >= 4
    assert roles.list_drafts() == []


def test_approve_wrong_confirm():
    service.save_role_draft(role_data())
    for bad in ("", "other", None):
        with pytest.raises(OwnerOnlyError):
            service.approve_role("reviewer", bad)
    assert roles.list_roles() == []


def test_approve_right_confirm_no_tty(monkeypatch):
    service.save_role_draft(role_data())
    monkeypatch.setattr("orch.profiles.ensure_profile", lambda role: None)
    role = service.approve_role("reviewer", "reviewer")
    assert role["version"] == 1
    assert roles.load_role("reviewer").version == 1
    assert [r["name"] for r in service.list_roles()] == ["reviewer"]


@pytest.mark.parametrize("marker", ["ORCH_WORKER", "HERMES_KANBAN_TASK"])
def test_owner_actions_refused_for_workers(monkeypatch, marker):
    service.save_role_draft(role_data())
    monkeypatch.setattr("orch.profiles.ensure_profile", lambda role: None)
    service.approve_role("reviewer", "reviewer")
    service.save_role_draft(role_data(description="v2"))
    make_state(status="blocked")
    monkeypatch.setenv(marker, "1")
    with pytest.raises(OwnerOnlyError):
        service.approve_role("reviewer", "reviewer")
    with pytest.raises(OwnerOnlyError):
        service.retire_role("reviewer", "reviewer")
    with pytest.raises(OwnerOnlyError):
        service.resume("t_1", "t_1")
    assert roles.load_role("reviewer").version == 1


def test_retire_and_resume(monkeypatch):
    service.save_role_draft(role_data())
    monkeypatch.setattr("orch.profiles.ensure_profile", lambda role: None)
    service.approve_role("reviewer", "reviewer")
    with pytest.raises(OwnerOnlyError):
        service.retire_role("reviewer", "x")
    assert service.retire_role("reviewer", "reviewer")["retired"] is True
    assert roles.list_roles() == []

    make_state(status="blocked", attempts={"writer": 3, "reviewer": 0})
    monkeypatch.setattr("orch.runner.run_hermes", lambda *a, **k: None)
    with pytest.raises(OwnerOnlyError):
        service.resume("t_1", "wrong")
    assert service.resume("t_1", "t_1")["status"] == "running"
    assert runs.load_state("t_1")["attempts"]["writer"] == 0


def test_summary_has_cto_resume_fields():
    t = service.task_summary(make_state(cto_resumes=1, block_kind="worker"))
    assert t["cto_resumes"] == 1 and t["block_kind"] == "worker"
    t = service.task_summary(make_state())
    assert t["cto_resumes"] == 0 and t["block_kind"] is None


def test_service_resume_passes_note(monkeypatch):
    make_state(status="blocked", block_reason="stuck")
    monkeypatch.setattr("orch.runner.run_hermes", lambda *a, **k: None)
    out = service.resume("t_1", "t_1", "try x")
    assert out["status"] == "running"
    assert runs.load_state("t_1")["answers"] == [["Task was blocked: stuck", "try x"]]


def test_draft_worker_and_presets(monkeypatch):
    service.save_role_draft(role_data())
    monkeypatch.setattr("orch.profiles.ensure_profile", lambda role: None)
    service.approve_role("reviewer", "reviewer")
    assert "sonnet" in service.presets()
    out = service.draft_worker("reviewer", preset="devin")
    assert out["harness"] == "devin"
    assert roles.load_role("reviewer").harness == "codex"  # active role untouched
    assert "devin" in service.role_diff("reviewer")["diff"]
    with pytest.raises(ValidationError):
        service.draft_worker("reviewer")


def test_pipeline_policy_notify(monkeypatch):
    monkeypatch.setattr("orch.profiles.ensure_profile", lambda role: None)
    service.save_role_draft(role_data(name="writer", access="write"))
    service.save_role_draft(role_data())
    service.approve_role("writer", "writer")
    service.approve_role("reviewer", "reviewer")
    p = service.save_pipeline("demo", "std", ["writer", "reviewer"], "d")
    assert p["stages"] == ["writer", "reviewer"]
    assert [x["name"] for x in service.list_pipelines("demo")] == ["std"]
    with pytest.raises(ValidationError):
        service.save_pipeline("demo", "bad", ["reviewer"], "")

    assert service.get_policy("demo")["forbid_paths"] == []
    out = service.save_policy("demo", {"forbid_paths": ["*.env"], "max_changed_files": 5})
    assert out["forbid_paths"] == ["*.env"] and out["max_changed_files"] == 5
    with pytest.raises(ValidationError):
        service.save_policy("demo", {"nope": 1})
    with pytest.raises(ValidationError):
        service.save_policy("demo", {"max_changed_files": -1})
    assert service.get_policy("demo")["max_changed_files"] == 5  # invalid write rolled back

    assert service.get_notify()["macos"] is True
    assert service.save_notify({"macos": False, "events": ["done"]})["events"] == ["done"]
    with pytest.raises(ValidationError):
        service.save_notify({"events": ["bogus"]})
    assert service.get_notify()["events"] == ["done"]
    assert not list(paths.orch_home().rglob("*.tmp"))


def test_settings_save_validate_rollback(monkeypatch):
    assert service.get_settings() == {"cto_resume_limit": 2}
    assert service.save_settings({"cto_resume_limit": 5}) == {"cto_resume_limit": 5}
    assert service.save_settings({"cto_resume_limit": None}) == {"cto_resume_limit": None}
    for bad in ({"cto_resume_limit": 101}, {"nope": 1}):
        with pytest.raises(ValidationError):
            service.save_settings(bad)
    with pytest.raises(ValidationError):
        service.save_settings("x")
    assert service.get_settings() == {"cto_resume_limit": None}  # invalid writes rolled back
    assert not list(paths.orch_home().rglob("*.tmp"))
    make_state()
    assert service.task_summary(runs.load_state("t_1"))["cto_resume_limit"] is None
    monkeypatch.setenv("ORCH_WORKER", "1")
    with pytest.raises(OwnerOnlyError):
        service.save_settings({"cto_resume_limit": 1})
    assert service.get_settings() == {"cto_resume_limit": None}


def test_reject_validation():
    make_state()
    with pytest.raises(ValidationError):
        service.reject("t_1", [])


def test_start_task_requires_running(monkeypatch):
    make_state(status="review")
    with pytest.raises(PreconditionError):
        service.start_task("t_1")


# ---- background -----------------------------------------------------------

STANDIN = textwrap.dedent(
    """
    import sys, time
    from orch import runs
    with runs.task_lock(sys.argv[1]):
        print("standin running", flush=True)
        time.sleep(2)
    """
)


def wait_until(pred, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.1)
    return False


def test_background_standin(monkeypatch):
    """start_run's spawn/lock/status logic with a stand-in child that holds the task lock."""
    make_state()
    real_popen = subprocess.Popen
    seen = {}

    def fake_popen(argv, **kw):
        seen["argv"], seen["kw"] = argv, kw
        return real_popen([sys.executable, "-c", STANDIN, argv[-1]], **kw)

    monkeypatch.setattr(background.subprocess, "Popen", fake_popen)
    monkeypatch.setenv("HERMES_SESSION_ID", "abc")
    monkeypatch.setenv("HERMES_KANBAN_TASK", "k")
    monkeypatch.setenv("ORCH_WORKER", "1")
    monkeypatch.setenv("KEEP_ME", "1")

    first = background.start_run("t_1")
    assert first["started"] is True and first["pid"]
    assert seen["argv"] == [sys.executable, "-m", "orch.cli", "task", "run", "t_1"]
    kw = seen["kw"]
    assert kw["start_new_session"] is True
    assert str(kw["cwd"]) == str(background._repo_root())
    env = kw["env"]
    assert env["PYTHONPATH"] == str(background._repo_root()) and env["KEEP_ME"] == "1"
    assert not any(k.startswith(("HERMES_SESSION", "HERMES_KANBAN_")) for k in env)
    assert "ORCH_WORKER" not in env
    assert (paths.run_dir("t_1") / "background.pid").read_text() == str(first["pid"])

    assert wait_until(lambda: background._lock_held("t_1"))
    second = background.start_run("t_1")
    assert second["started"] is False and second["reason"] == "already running"
    st = background.run_status("t_1")
    assert st["running"] is True and st["pid"] == first["pid"]

    assert wait_until(lambda: not background.run_status("t_1")["running"])
    st = background.run_status("t_1")
    assert st["pid"] is None and "standin running" in st["log_tail"]


def test_background_unknown_task():
    with pytest.raises(NotFoundError):
        background.start_run("t_nope")


@pytest.mark.skipif(not _can_sandbox(), reason="needs a working sandbox-exec")
def test_background_real_flow(tmp_path, git_repo, monkeypatch):
    worker = tmp_path / "worker.py"
    worker.write_text(textwrap.dedent(
        """
        import json, sys, time
        sys.stdin.read()
        time.sleep(2)
        open("app.txt", "w").write("x\\n")
        print("```json")
        print(json.dumps({"verdict": "pass", "commit": "", "summary": "ok", "findings": [],
                          "evidence": [], "question": None}))
        print("```")
        """
    ))
    fake = tmp_path / "fakehermes"
    fake.write_text('#!/bin/sh\necho \'{"task": {"status": "running"}}\'\n')
    fake.chmod(0o755)
    monkeypatch.setenv("ORCH_HERMES_BIN", str(fake))
    d = paths.roles_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / "writer.yaml").write_text(yaml.safe_dump({
        "name": "writer", "version": 1, "description": "d", "harness": "command",
        "command": [sys.executable, str(worker)], "access": "write", "soul": "s",
        "instructions": "i", "timeout_s": 60,
    }))
    make_state(
        stages=["writer"], attempts={"writer": 0}, repo=str(git_repo), worktree=str(git_repo),
        base_ref=gitutil.head(git_repo), branch="demo/t_1",
    )
    assert background.start_run("t_1")["started"] is True
    assert wait_until(lambda: background._lock_held("t_1"))
    assert background.start_run("t_1") == {
        "started": False, "pid": background.run_status("t_1")["pid"], "reason": "already running",
    }
    assert wait_until(lambda: not background.run_status("t_1")["running"], timeout=60)
    assert runs.load_state("t_1")["status"] == "review"


# ---- briefs ----

def test_service_new_task_and_edit_pass_briefs(monkeypatch):
    seen = {}

    def fake_create(**kw):
        seen.update(kw)
        return make_state(status="draft")

    monkeypatch.setattr("orch.tasks.create_task", fake_create)
    service.new_task("demo", "T", "B", [], "std", start=False, briefs={"dev": {"text": "x"}})
    assert seen["briefs"] == {"dev": {"text": "x"}}
    service.new_task("demo", "T", "B", [], "std")
    assert seen["briefs"] is None
    with pytest.raises(ValidationError, match="briefs"):
        service.new_task("demo", "T", "B", [], "std", briefs=["x"])

    edits = {}
    monkeypatch.setattr("orch.tasks.update_draft", lambda tid, **kw: edits.update(kw) or make_state(status="draft"))
    service.update_draft("t_1", {"briefs": {"dev": {"text": "y"}}})
    assert edits == {"briefs": {"dev": {"text": "y"}}}


def test_task_detail_returns_briefs(projects_db):
    stored = {"dev": {"source": "text", "file": None, "anchor": None, "text": "x", "test_commands": []}}
    make_state(briefs=stored)
    assert service.task_detail("t_1")["briefs"] == stored
    make_state("t_2")
    assert service.task_detail("t_2")["briefs"] == {}
