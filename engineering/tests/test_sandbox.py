import os
import subprocess
import sys
from dataclasses import replace

import pytest

from orch import sandbox
from orch.errors import PreconditionError
from orch.roles import Role

def _can_sandbox() -> bool:
    """True when sandbox-exec exists and can be applied (it cannot nest inside another sandbox)."""
    if sys.platform != "darwin" or not os.access(sandbox.SANDBOX_EXEC, os.X_OK):
        return False
    probe = subprocess.run(
        [sandbox.SANDBOX_EXEC, "-p", "(version 1)(allow default)", "true"], capture_output=True
    )
    return probe.returncode == 0


darwin = pytest.mark.skipif(not _can_sandbox(), reason="sandbox-exec unavailable or nested")


def make_role(**kw) -> Role:
    base = dict(
        name="tester", version=1, description="d", harness="command", model=None,
        provider=None, effort="medium", access="read-only", soul="s", instructions="i",
        skills=(), env_keys=(), test_commands=(), command=("true",), max_attempts=1,
        timeout_s=60,
    )
    base.update(kw)
    return Role(**base)


def git(repo, *a):
    return subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True).stdout


def test_clean_env_only_allowed(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_SESSION_ID", "leak")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "leak")
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hh"))
    monkeypatch.setenv("HERMES_KANBAN_TASK", "t1")
    env = sandbox.clean_env(
        make_role(), worker_home=tmp_path / "wh", tmp_dir=tmp_path / "tmp", extra={"X_EXTRA": "1"}
    )
    allowed = set(sandbox.BASE_ENV_KEYS) | {
        "TMPDIR", "ORCH_WORKER", "TERM", "X_EXTRA", "PYTHONDONTWRITEBYTECODE",
        "PYTHONPYCACHEPREFIX", *sandbox.push_block_env()
    }
    assert set(env) <= allowed
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert env["PYTHONPYCACHEPREFIX"] == str(tmp_path / "tmp" / "pycache")
    assert "HERMES_SESSION_ID" not in env and "ANTHROPIC_API_KEY" not in env
    assert env["ORCH_WORKER"] == "1" and env["TERM"] == "dumb"
    assert env["TMPDIR"] == str(tmp_path / "tmp") + "/"


def test_clean_env_hermes_harness_sets_home(tmp_path):
    env = sandbox.clean_env(
        make_role(harness="hermes"), worker_home=tmp_path / "wh", tmp_dir=tmp_path / "t"
    )
    assert env["HERMES_HOME"] == str(tmp_path / "wh")


def test_clean_env_resolves_env_key_from_dotenv(tmp_path, monkeypatch):
    hh = tmp_path / "hh"
    hh.mkdir()
    (hh / ".env").write_text('# comment\n\nMY_KEY="secret-val"\nOTHER=\'x\'\nPLAIN=y\n')
    monkeypatch.setenv("HERMES_HOME", str(hh))
    monkeypatch.delenv("MY_KEY", raising=False)
    role = make_role(env_keys=("MY_KEY",))
    env = sandbox.clean_env(role, worker_home=tmp_path / "w", tmp_dir=tmp_path / "t")
    assert env["MY_KEY"] == "secret-val"
    assert "OTHER" not in env and "PLAIN" not in env
    assert sandbox.owner_secrets(hh / ".env")["OTHER"] == "x"


def test_clean_env_prefers_os_environ(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("MY_KEY", "from-env")
    env = sandbox.clean_env(
        make_role(env_keys=("MY_KEY",)), worker_home=tmp_path / "w", tmp_dir=tmp_path / "t"
    )
    assert env["MY_KEY"] == "from-env"


def test_clean_env_missing_key(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.delenv("NOPE_KEY", raising=False)
    with pytest.raises(PreconditionError, match="needs env key NOPE_KEY which is not set"):
        sandbox.clean_env(
            make_role(env_keys=("NOPE_KEY",)), worker_home=tmp_path / "w", tmp_dir=tmp_path / "t"
        )


def test_profile_format(tmp_path):
    prof = sandbox.sandbox_profile([tmp_path / 'a"b'])
    assert prof.startswith("(version 1)(allow default)(deny file-write* (require-not (require-any ")
    assert '\\"' in prof and '(literal "/dev/null")' in prof and '(subpath "/dev/fd")' in prof


def test_allowlist_by_access(tmp_path):
    wt = tmp_path / "wt"
    wt.mkdir()
    kw = dict(worktree=wt, worker_home=tmp_path / "wh", tmp_dir=tmp_path / "t")
    assert wt.resolve() not in sandbox.write_allowlist(make_role(access="read-only"), **kw)
    assert wt.resolve() in sandbox.write_allowlist(make_role(access="test-only"), **kw)
    assert wt.resolve() in sandbox.write_allowlist(make_role(access="write"), **kw)


def _run_sandboxed(role, tmp_path):
    wt = tmp_path / "wt"
    other = tmp_path / "other"
    wh = tmp_path / "wh"
    tmp = tmp_path / "tmpdir"
    for d in (wt, other, wh, tmp):
        d.mkdir()
    argv = sandbox.wrap_argv(role, worktree=wt, worker_home=wh, tmp_dir=tmp)
    subprocess.run(
        [*argv, "sh", "-c", f"echo x > '{wt}/a'; echo y > '{other}/b'; echo ran > '{tmp}/ran'"],
        capture_output=True, text=True,
    )
    assert (tmp / "ran").exists(), "sandboxed command did not run"
    return wt / "a", other / "b"


@darwin
def test_sandbox_read_only(tmp_path):
    a, b = _run_sandboxed(make_role(access="read-only"), tmp_path)
    assert not a.exists() and not b.exists()


@darwin
def test_sandbox_write(tmp_path):
    a, b = _run_sandboxed(make_role(access="write"), tmp_path)
    assert a.exists() and not b.exists()


def test_check_after(git_repo):
    ro = make_role(access="read-only")
    to = make_role(access="test-only")
    wr = make_role(access="write")
    head = git(git_repo, "rev-parse", "HEAD").strip()

    before = sandbox.snapshot(git_repo)
    assert sandbox.check_after(ro, git_repo, before, head) == []
    assert sandbox.check_after(wr, git_repo, before, head) == []

    (git_repo / "README.md").write_text("changed\n")
    v = sandbox.check_after(ro, git_repo, before, head)
    assert len(v) == 1 and v[0].startswith("files changed by a read-only role:") and "README.md" in v[0]
    git(git_repo, "checkout", "--", "README.md")

    (git_repo / "new.txt").write_text("n\n")
    v = sandbox.check_after(to, git_repo, before, head)
    assert v and v[0].startswith("files changed by a test-only role:") and "new.txt" in v[0]
    (git_repo / "new.txt").unlink()

    (git_repo / "c.txt").write_text("c\n")
    git(git_repo, "add", "-A")
    git(git_repo, "commit", "-q", "-m", "x")
    v = sandbox.check_after(wr, git_repo, before, head)
    assert "write role must not commit (HEAD moved)" in v
    v = sandbox.check_after(ro, git_repo, before, head)
    assert any(x.startswith("HEAD moved from") for x in v)


def test_check_after_branch_change(git_repo):
    wr = make_role(access="write")
    head = git(git_repo, "rev-parse", "HEAD").strip()
    before = sandbox.snapshot(git_repo)
    git(git_repo, "checkout", "-q", "-b", "other")
    v = sandbox.check_after(wr, git_repo, before, head)
    assert len(v) == 1 and "branch" in v[0]


def test_push_block(git_repo, tmp_path):
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    git(git_repo, "remote", "add", "origin", str(bare))
    env = {**os.environ, **sandbox.push_block_env()}
    proc = subprocess.run(
        ["git", "push", "origin", "main"], cwd=git_repo, env=env, capture_output=True, text=True
    )
    assert proc.returncode != 0
    refs = subprocess.run(
        ["git", "for-each-ref"], cwd=bare, capture_output=True, text=True, check=True
    ).stdout
    assert refs.strip() == ""


def test_ensure_enforceable_missing(monkeypatch):
    monkeypatch.setattr(sandbox, "SANDBOX_EXEC", "/nonexistent/sandbox-exec")
    with pytest.raises(PreconditionError, match="refusing to run role tester"):
        sandbox.ensure_enforceable(make_role())


@darwin
def test_ensure_enforceable_ok():
    sandbox.ensure_enforceable(replace(make_role(), access="write"))


def test_allowlist_devin_dirs(tmp_path):
    kw = dict(worktree=tmp_path / "wt", worker_home=tmp_path / "wh", tmp_dir=tmp_path / "t")
    home = sandbox.Path.home()
    devin_dirs = [
        (home / ".devin").resolve(),
        (home / ".config" / "devin").resolve(),
        (home / ".local" / "share" / "devin").resolve(),
    ]
    allow = sandbox.write_allowlist(make_role(harness="devin", model="m", command=()), **kw)
    assert all(d in allow for d in devin_dirs)
    allow = sandbox.write_allowlist(make_role(harness="codex", model="m", command=()), **kw)
    assert not any(d in allow for d in devin_dirs)


def test_devin_dirs(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert sandbox.devin_dirs() == [
        tmp_path / ".devin",
        tmp_path / ".config" / "devin",
        tmp_path / ".local" / "share" / "devin",
    ]


@darwin
def test_ensure_enforceable_devin_not_logged_in(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    role = make_role(harness="devin", model="m", command=())
    with pytest.raises(PreconditionError, match="devin auth login"):
        sandbox.ensure_enforceable(role)
    key = tmp_path / ".config" / "devin" / "api_key"
    key.parent.mkdir(parents=True)
    key.write_text("k")
    sandbox.ensure_enforceable(role)


def test_allowlist_devin_symlinked_dir(monkeypatch, tmp_path):
    home = tmp_path / "home"
    target = tmp_path / "real" / "devin"
    target.mkdir(parents=True)
    (home / ".config").mkdir(parents=True)
    link = home / ".config" / "devin"
    link.symlink_to(target)
    monkeypatch.setenv("HOME", str(home))
    kw = dict(worktree=tmp_path / "wt", worker_home=tmp_path / "wh", tmp_dir=tmp_path / "t")
    allow = sandbox.write_allowlist(make_role(harness="devin", model="m", command=()), **kw)
    assert link.absolute() in allow
    assert target.resolve() in allow
