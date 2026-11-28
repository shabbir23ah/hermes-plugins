import json
import subprocess
from pathlib import Path

import pytest
import yaml

from orch import gitutil, paths, pipelines, runs, tasks
from orch.cli import main
from orch.errors import NotFoundError, PreconditionError
from orch.hermes import run_hermes, run_hermes_json
from orch.roles import role_from_dict


def make_role(name="dev", access="write"):
    return role_from_dict({
        "name": name, "version": 3, "description": "d", "harness": "command",
        "command": ["true"], "access": access, "soul": "s", "instructions": "i",
    })


def write_role_file(name, access="read-only"):
    d = paths.roles_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.yaml").write_text(yaml.safe_dump({
        "name": name, "version": 1, "description": "d", "harness": "command",
        "command": ["true"], "access": access, "soul": "s", "instructions": "i",
    }))


def blank_state(task_id="t_1"):
    return {
        "task_id": task_id, "board": "b", "project": "p", "pipeline": "pl", "stages": ["dev"],
        "title": "T", "body": "B", "acceptance": [], "spec_version": 1, "repo": "", "worktree": "",
        "branch": "", "base_ref": "", "status": "running", "stage_index": 0,
        "attempts": {"dev": 0}, "rework_count": 0, "pending_question": None, "answers": [],
        "last_findings": [], "runs": [], "accepted": None, "created_at": 1, "updated_at": 1,
    }


# ---- gitutil ----

def test_gitutil_commit_and_diff(git_repo):
    base = gitutil.head(git_repo)
    assert len(base) == 40
    assert gitutil.branch(git_repo) == "main"
    assert not gitutil.is_dirty(git_repo)
    assert gitutil.commit_all(git_repo, "noop") == base

    (git_repo / "a.txt").write_text("hello\n")
    assert gitutil.is_dirty(git_repo)
    new = gitutil.commit_all(git_repo, "add a")
    assert new != base and gitutil.head(git_repo) == new
    assert not gitutil.is_dirty(git_repo)
    assert gitutil.changed_files(git_repo, base, new) == ["a.txt"]
    assert "a.txt" in gitutil.diff_stat(git_repo, base, new)
    assert "+hello" in gitutil.diff(git_repo, base, new)
    assert gitutil.file_at(git_repo, new, "a.txt") == "hello\n"
    assert gitutil.file_at(git_repo, base, "a.txt") is None


def test_gitutil_commit_all_skips_new_junk(git_repo):
    base = gitutil.head(git_repo)
    (git_repo / "pkg" / "__pycache__").mkdir(parents=True)
    (git_repo / "pkg" / "__pycache__" / "x.pyc").write_bytes(b"\0")
    (git_repo / "real.txt").write_text("real\n")
    new = gitutil.commit_all(git_repo, "real")
    assert new != base
    assert gitutil.changed_files(git_repo, base, new) == ["real.txt"]


def test_gitutil_commit_all_only_junk_no_commit(git_repo):
    base = gitutil.head(git_repo)
    (git_repo / "__pycache__").mkdir()
    (git_repo / "__pycache__" / "m.pyc").write_bytes(b"\0")
    (git_repo / ".DS_Store").write_bytes(b"\0")
    assert gitutil.commit_all(git_repo, "junk") == base
    assert gitutil.head(git_repo) == base


def test_gitutil_commit_all_commits_junk_deletion(git_repo):
    (git_repo / "a.pyc").write_bytes(b"\0")
    subprocess.run(["git", "-C", str(git_repo), "add", "-f", "a.pyc"], check=True)
    subprocess.run(
        ["git", "-C", str(git_repo), "-c", "user.name=t", "-c", "user.email=t@t",
         "commit", "-q", "-m", "track pyc"], check=True,
    )
    base = gitutil.head(git_repo)
    (git_repo / "a.pyc").unlink()
    new = gitutil.commit_all(git_repo, "rm pyc")
    assert new != base
    assert gitutil.changed_files(git_repo, base, new) == ["a.pyc"]
    assert gitutil.file_at(git_repo, new, "a.pyc") is None


def test_gitutil_errors(tmp_path):
    with pytest.raises(PreconditionError):
        gitutil.head(tmp_path)


# ---- runs ----

def test_state_roundtrip_and_missing():
    with pytest.raises(NotFoundError):
        runs.load_state("nope")
    st = blank_state()
    runs.save_state(st)
    assert st["updated_at"] > 1
    assert runs.load_state("t_1") == st


def test_new_run_and_finish_run():
    runs.save_state(blank_state())
    d1 = runs.new_run("t_1", make_role("dev"), 0)
    d2 = runs.new_run("t_1", make_role("reviewer", "read-only"), 1)
    assert d1.name == "001-dev" and d2.name == "002-reviewer"
    assert runs.load_state("t_1")["runs"] == ["001-dev", "002-reviewer"]
    meta = runs.read_run("t_1", "001-dev")
    assert meta["role"] == "dev" and meta["role_version"] == 3
    assert meta["harness"] == "command" and meta["access"] == "write"
    assert meta["finished_at"] is None and meta["outcome"] is None
    done = runs.finish_run("t_1", "001-dev", outcome="pass")
    assert done["outcome"] == "pass" and done["finished_at"]
    assert runs.read_run("t_1", "001-dev")["outcome"] == "pass"
    with pytest.raises(NotFoundError):
        runs.read_run("t_1", "009-x")


def test_task_lock_held_twice():
    with runs.task_lock("t_1"):
        with pytest.raises(PreconditionError, match="already running"):
            with runs.task_lock("t_1"):
                pass
    with runs.task_lock("t_1"):
        pass


def test_cli_show_and_list(capsys):
    runs.save_state(blank_state("t_a"))
    other = blank_state("t_b")
    other["project"] = "q"
    other["created_at"] = 0
    runs.save_state(other)
    runs.new_run("t_a", make_role("dev"), 0)
    runs.finish_run("t_a", "001-dev", outcome="pass")

    assert main(["task", "list", "--json"]) == 0
    assert [s["task_id"] for s in json.loads(capsys.readouterr().out)] == ["t_b", "t_a"]
    assert main(["task", "list", "--project", "p", "--json"]) == 0
    assert [s["task_id"] for s in json.loads(capsys.readouterr().out)] == ["t_a"]
    assert main(["task", "list"]) == 0
    assert "t_a" in capsys.readouterr().out
    assert main(["task", "show", "t_a", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["run_details"][0]["outcome"] == "pass"
    assert main(["task", "show", "t_a"]) == 0
    assert "001-dev  pass" in capsys.readouterr().out
    assert main(["task", "show", "ghost"]) == 4


# ---- create_task (real hermes) ----

@pytest.mark.hermes
def test_create_task_real(hermes_home, git_repo, capsys):
    run_hermes(["project", "create", "Repo T", str(git_repo)])
    write_role_file("dev", "write")
    write_role_file("reviewer")
    pipelines.save_pipeline("repo-t", "std", ["dev", "reviewer"])

    kw = dict(title="Add thing", body="Do the thing", acceptance=["it works", "tests pass"],
              pipeline="std", project="repo-t")
    state = tasks.create_task(**kw)
    tid = state["task_id"]

    cards = run_hermes_json(["list", "--json"], board="repo-t")
    assert tid in {c["id"] for c in cards}
    shown = run_hermes_json(["show", tid, "--json"], board="repo-t")
    assert "Acceptance:" in json.dumps(shown) and "Managed by orch." in json.dumps(shown)
    assert "[orch] created" in json.dumps(shown)
    assert tid not in {c["id"] for c in run_hermes_json(["list", "--json"], board="default")}

    assert state["status"] == "running" and state["board"] == "repo-t"
    assert state["stages"] == ["dev", "reviewer"] and state["attempts"] == {"dev": 0, "reviewer": 0}
    wt = state["worktree"]
    assert (git_repo / ".worktrees") in Path(wt).parents
    assert Path(wt).is_dir()
    assert state["base_ref"] == gitutil.head(Path(wt))
    assert state["repo"] == str(git_repo)
    assert runs.load_state(tid) == state

    again = tasks.create_task(**kw)
    assert again["task_id"] == tid and again == state

    assert main(["task", "new", "--title", "Other", "--body", "b", "--pipeline", "std",
                 "--project", "repo-t", "--acceptance", "x"]) == 0
    assert capsys.readouterr().out.startswith("created ")


def test_create_task_requires_known_pipeline(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "nohome"))
    with pytest.raises(PreconditionError):
        tasks.create_task(title="t", body="b", acceptance=[], pipeline="std", cwd=str(tmp_path))


# ---- briefs (hermes faked; worktree is a real git worktree) ----

@pytest.fixture
def brief_env(tmp_path, git_repo, monkeypatch):
    from types import SimpleNamespace

    (git_repo / "docs").mkdir()
    (git_repo / "docs" / "p.md").write_text("# P\n\n## TODO 3\nbuild it\n\n## TODO 4\nother\n")
    gitutil.commit_all(git_repo, "plan")
    wt = tmp_path / "wt"
    subprocess.run(["git", "-C", str(git_repo), "worktree", "add", "-q", "-b", "feat", str(wt)], check=True)
    write_role_file("dev", "write")
    write_role_file("audit", "read-only")
    write_role_file("qa", "test-only")
    calls = []
    proj = SimpleNamespace(slug="p", primary_path=str(git_repo))
    monkeypatch.setattr("orch.tasks.projects.resolve", lambda **k: proj)
    monkeypatch.setattr("orch.tasks.projects.ensure_board", lambda slug: "b")
    stages = {"std": ["dev", "audit", "qa"], "short": ["dev", "audit"]}
    monkeypatch.setattr(
        "orch.tasks.pipelines.load_pipeline",
        lambda project, name: SimpleNamespace(name=name, stages=tuple(stages[name])),
    )
    monkeypatch.setattr("orch.tasks.run_hermes_json", lambda args, board=None: {"id": "t_9"})

    def fake_run(args, board=None, **k):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, f"Workspace: {wt}\n", "")

    monkeypatch.setattr("orch.tasks.run_hermes", fake_run)
    return SimpleNamespace(repo=git_repo, wt=wt)


def _create(**over):
    kw = dict(title="T", body="B", acceptance=[], pipeline="std", project="p", start=False)
    kw.update(over)
    return tasks.create_task(**kw)


def test_create_task_stores_resolved_briefs(brief_env):
    state = _create(briefs={
        "dev": {"file": "docs/p.md#todo-3"}, "audit": {"text": "check it"},
        "qa": {"test_commands": ["bash qa.sh {base} {head}"]},
    })
    assert state["briefs"]["dev"] == {
        "source": "file", "file": "docs/p.md", "anchor": "todo-3",
        "text": "## TODO 3\nbuild it", "test_commands": [],
    }
    assert state["briefs"]["audit"]["source"] == "text"
    assert state["briefs"]["qa"]["test_commands"] == ["bash qa.sh {base} {head}"]
    assert runs.load_state("t_9")["briefs"] == state["briefs"]


def test_create_task_without_briefs_and_invalid(brief_env):
    assert _create()["briefs"] == {}
    with pytest.raises(Exception, match="not a stage"):
        _create(briefs={"ghost": {"text": "x"}})


def test_update_draft_reresolves_at_base_ref(brief_env):
    state = _create(briefs={"dev": {"text": "old"}})
    (brief_env.wt / "docs" / "p.md").write_text("changed\n")  # worktree edit after base: ignored
    gitutil.commit_all(brief_env.wt, "later")
    out = tasks.update_draft("t_9", briefs={"dev": {"file": "docs/p.md#todo-3"}, "qa": {"test_commands": ["t"]}})
    assert out["briefs"]["dev"]["text"] == "## TODO 3\nbuild it"
    assert out["briefs"]["qa"]["test_commands"] == ["t"]
    assert out["base_ref"] == state["base_ref"]
    assert tasks.update_draft("t_9", briefs={})["briefs"] == {}
    with pytest.raises(Exception, match="not found"):
        tasks.update_draft("t_9", briefs={"dev": {"file": "docs/nope.md"}})
    assert runs.load_state("t_9")["briefs"] == {}


def test_pipeline_change_drops_stale_briefs(brief_env):
    _create(briefs={"dev": {"text": "keep"}, "qa": {"test_commands": ["t"]}})
    out = tasks.update_draft("t_9", pipeline="short")
    assert list(out["briefs"]) == ["dev"]
    out = tasks.update_draft("t_9", title="only title")
    assert list(out["briefs"]) == ["dev"]


def test_old_state_without_briefs_edits_fine(brief_env):
    _create()
    st = runs.load_state("t_9")
    st.pop("briefs")
    runs.save_state(st)
    assert tasks.update_draft("t_9", pipeline="short")["briefs"] == {}


def test_cli_briefs_new_edit_show(brief_env, tmp_path, capsys, monkeypatch):
    f = tmp_path / "b.yaml"
    f.write_text(yaml.safe_dump({
        "dev": {"file": "docs/p.md#todo-3"}, "qa": {"text": "run it", "test_commands": ["pytest -q"]},
    }))
    assert main(["task", "new", "--title", "T", "--body", "B", "--pipeline", "std", "--project", "p",
                 "--draft", "--briefs", str(f)]) == 0
    capsys.readouterr()
    assert main(["task", "show", "t_9"]) == 0
    out = capsys.readouterr().out
    assert "brief dev: file docs/p.md#todo-3" in out
    assert "brief qa: text run it" in out and "test: pytest -q" in out
    assert "brief audit" not in out
    assert main(["task", "show", "t_9", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["briefs"]["dev"]["text"] == "## TODO 3\nbuild it"
    g = tmp_path / "c.yaml"
    g.write_text(yaml.safe_dump({"audit": {"text": "only audit"}}))
    assert main(["task", "edit", "t_9", "--briefs", str(g)]) == 0
    assert list(runs.load_state("t_9")["briefs"]) == ["audit"]
    g.write_text(yaml.safe_dump({"dev": {"text": "x", "file": "a.md"}}))
    assert main(["task", "edit", "t_9", "--briefs", str(g)]) == 1
    assert main(["task", "edit", "t_9", "--briefs", str(tmp_path / "missing.yaml")]) == 4
    g.write_text("- a\n- b\n")
    assert main(["task", "edit", "t_9", "--briefs", str(g)]) == 1
