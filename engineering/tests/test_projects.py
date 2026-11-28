import json
import sqlite3
import subprocess

import pytest

from orch import projects
from orch.cli import main
from orch.errors import NotFoundError, PreconditionError
from orch.hermes import run_hermes, run_hermes_json

SCHEMA = """
CREATE TABLE projects (id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL, description TEXT, icon TEXT, color TEXT, board_slug TEXT, primary_path TEXT, created_at INTEGER NOT NULL, archived INTEGER NOT NULL DEFAULT 0);
CREATE TABLE project_folders (project_id TEXT NOT NULL, path TEXT NOT NULL, label TEXT, is_primary INTEGER NOT NULL DEFAULT 0, added_at INTEGER NOT NULL, PRIMARY KEY (project_id, path));
"""


@pytest.fixture
def fake_db(tmp_path, monkeypatch):
    hh = tmp_path / "hh"
    hh.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(hh))
    conn = sqlite3.connect(hh / "projects.db")
    conn.executescript(SCHEMA)

    def add(slug, folders, archived=0, board=None):
        pid = f"p_{slug}"
        conn.execute(
            "INSERT INTO projects (id, slug, name, board_slug, primary_path, created_at, archived)"
            " VALUES (?,?,?,?,?,1,?)",
            (pid, slug, slug.title(), board, folders[0], archived),
        )
        for i, f in enumerate(folders):
            conn.execute(
                "INSERT INTO project_folders (project_id, path, is_primary, added_at)"
                " VALUES (?,?,?,1)",
                (pid, f, 1 if i == 0 else 0),
            )
        conn.commit()

    yield add
    conn.close()


def test_missing_db_is_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "nope"))
    assert projects.list_projects() == []
    with pytest.raises(NotFoundError):
        projects.get_project("x")


def test_nested_folders_pick_longest(fake_db, tmp_path):
    outer = tmp_path / "x" / "repo"
    inner = outer / "sub"
    inner.mkdir(parents=True)
    fake_db("outer", [str(outer)])
    fake_db("inner", [str(inner)])
    assert projects.project_for_path(inner / "deep").slug == "inner"
    assert projects.project_for_path(outer / "other").slug == "outer"
    assert projects.project_for_path(inner).slug == "inner"
    assert projects.get_project("p_inner").slug == "inner"


def test_archived_never_matches_and_unknown_path_exit_5(fake_db, tmp_path, capsys):
    d = tmp_path / "old"
    d.mkdir()
    fake_db("old", [str(d)], archived=1)
    assert projects.project_for_path(d) is None
    assert projects.list_projects() == []
    assert [p.slug for p in projects.list_projects(include_archived=True)] == ["old"]
    with pytest.raises(PreconditionError, match="no Desktop project owns"):
        projects.resolve(cwd=str(d))
    assert main(["project", "resolve", "--cwd", str(d)]) == 5
    assert "orch: no Desktop project owns" in capsys.readouterr().err


def test_cli_list_and_resolve(fake_db, tmp_path, capsys):
    d = tmp_path / "a"
    d.mkdir()
    fake_db("alpha", [str(d)])
    assert main(["project", "list", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["slug"] == "alpha" and data[0]["board_slug"] is None
    assert main(["project", "resolve", "--cwd", str(d), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["slug"] == "alpha"
    assert main(["project", "resolve", "--project", "ghost"]) == 4


def _slugs():
    return {b["slug"] for b in run_hermes_json(["kanban", "boards", "list", "--json"])}


def _mk_project(name, repo):
    run_hermes(["project", "create", name, str(repo)])


@pytest.mark.hermes
def test_ensure_board_real(hermes_home, git_repo, tmp_path):
    _mk_project("Repo A", git_repo)
    assert projects.get_project("repo-a").board_slug is None

    assert projects.ensure_board("repo-a") == "repo-a"
    assert projects.get_project("repo-a").board_slug == "repo-a"
    before = _slugs()
    assert "repo-a" in before

    assert projects.ensure_board("repo-a") == "repo-a"
    assert _slugs() == before

    repo_b = tmp_path / "repo_b"
    repo_b.mkdir()
    for a in (["init", "-q", "-b", "main"], ["config", "user.name", "t"],
              ["config", "user.email", "t@t"], ["commit", "-q", "--allow-empty", "-m", "i"]):
        subprocess.run(["git", *a], cwd=repo_b, check=True, capture_output=True)
    _mk_project("Repo B", repo_b)
    assert projects.ensure_board("repo-b") == "repo-b"

    created = run_hermes_json(["create", "x", "--json"], board="repo-a")
    cid = created["id"]
    ids_a = {t["id"] for t in run_hermes_json(["list", "--json"], board="repo-a")}
    ids_b = {t["id"] for t in run_hermes_json(["list", "--json"], board="repo-b")}
    assert cid in ids_a
    assert cid not in ids_b
