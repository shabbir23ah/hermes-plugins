import json
import subprocess

import pytest

from orch import chain, gitutil, roles, runner, runs
from orch.cli import main
from orch.errors import OwnerOnlyError, PreconditionError, ValidationError
from tests.test_runner import env, outcomes  # noqa: F401  (fixture reuse)


def _commit(repo, name, email, fname="extra.txt"):
    (repo / fname).write_text(f"{name}\n")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", f"user.name={name}", "-c", f"user.email={email}",
         "commit", "-q", "-m", name],
        check=True, capture_output=True,
    )


def _comments(env):
    return [c[0][2] for c in env.calls if c[0][0] == "comment"]


def test_chain_valid_after_happy_run(env):
    state = runner.run_task("t_1")
    assert state["status"] == "review"
    assert chain.chain_valid("t_1") == (True, "ok")
    verdicts = chain.chain("t_1")
    assert [v.role for v in verdicts] == ["writer", "reviewer", "qa"]
    assert all(v.valid for v in verdicts)
    assert verdicts[1].commit == gitutil.head(env.repo)


def test_orch_commit_after_review_invalidates_and_rereviews(env):
    runner.run_task("t_1")
    first_head = gitutil.head(env.repo)
    _commit(env.repo, "orch", "orch@localhost")
    new_head = gitutil.head(env.repo)
    assert new_head != first_head

    ok, why = chain.chain_valid("t_1")
    assert not ok and why.startswith("reviewer:")
    by_role = {v.role: v for v in chain.chain("t_1")}
    assert by_role["writer"].valid and not by_role["reviewer"].valid and not by_role["qa"].valid

    state = runner.run_task("t_1")
    assert state["status"] == "review"
    assert chain.chain_valid("t_1") == (True, "ok")
    assert len(state["runs"]) == 5
    assert [env.meta(r)["role"] for r in state["runs"][3:]] == ["reviewer", "qa"]
    assert env.meta(state["runs"][3])["head_before"] == new_head
    assert any("earlier approvals invalidated" in c for c in _comments(env))
    assert [c[0][0] for c in env.calls if c[0][0] in ("reopen-review", "claim")] == ["reopen-review", "claim"]
    reopen = next(c for c in env.calls if c[0][0] == "reopen-review")
    assert reopen[0] == ["reopen-review", "t_1", "--reason", "new commit"]


def test_foreign_commit_blocks(env):
    runner.run_task("t_1")
    _commit(env.repo, "someone", "someone@example.com")
    state = runner.run_task("t_1")
    assert state["status"] == "blocked"
    assert any("branch changed outside orch at" in c and "owner must review" in c for c in _comments(env))
    assert len(state["runs"]) == 3
    ok, why = chain.chain_valid("t_1")
    assert not ok


def test_crash_recovery_keeps_writer_files(env):
    role = roles.load_role("writer")
    run_dir = runs.new_run("t_1", role, 0)
    (env.repo / "half.txt").write_text("partial work\n")
    assert env.meta(run_dir.name)["finished_at"] is None

    state = runner.run_task("t_1", max_steps=1)
    meta = env.meta(run_dir.name)
    assert meta["outcome"] == "interrupted"
    assert meta["reason"] == "orch stopped before the run finished"
    assert meta["finished_at"] is not None
    assert (env.repo / "half.txt").read_text() == "partial work\n"
    assert any(f"recovered interrupted run {run_dir.name}; worktree kept as-is" in c for c in _comments(env))
    assert state["runs"][0] == run_dir.name
    assert len(state["runs"]) == 2  # exactly one new launch


def test_crash_recovery_restores_reviewer_worktree(env):
    runner.run_task("t_1", max_steps=1)  # writer only
    role = roles.load_role("reviewer")
    run_dir = runs.new_run("t_1", role, 1)
    (env.repo / "junk.txt").write_text("x\n")
    (env.repo / "app.txt").write_text("tampered\n")
    runner.run_task("t_1", max_steps=0)
    assert env.meta(run_dir.name)["outcome"] == "interrupted"
    assert not gitutil.is_dirty(env.repo)
    assert not (env.repo / "junk.txt").exists()


def test_writer_noop_on_rework_is_invalid(env):
    env.configure("writer", ["pass", "nochange"])
    env.configure("reviewer", ["changes"])
    state = runner.run_task("t_1", max_steps=3)
    assert outcomes(env) == ["pass", "changes", "invalid"]
    assert "no changes" in env.meta(state["runs"][2])["reason"]
    assert state["stage_index"] == 0


def test_writer_self_commit_is_undone_but_files_kept(env):
    env.configure("writer", ["commit"])
    base = gitutil.head(env.repo)
    state = runner.run_task("t_1", max_steps=1)
    assert outcomes(env) == ["access_violation"]
    assert gitutil.head(env.repo) == base
    assert (env.repo / "app.txt").read_text() == "line\n"
    assert state["stage_index"] == 0


def test_exception_after_new_run_finishes_run_as_error(env, monkeypatch):
    def boom(name):
        raise RuntimeError("harness exploded")

    monkeypatch.setattr("orch.runner.get_harness", boom)
    with pytest.raises(RuntimeError, match="harness exploded"):
        runner.run_task("t_1")
    state = env.state()
    assert len(state["runs"]) == 1
    meta = env.meta(state["runs"][0])
    assert meta["outcome"] == "error" and "harness exploded" in meta["reason"]
    assert meta["finished_at"] is not None
    assert any("error" in c and "harness exploded" in c for c in _comments(env))


def test_resume_refused_without_owner(env, monkeypatch, capsys):
    state = env.state()
    state["status"] = "blocked"
    runs.save_state(state)
    monkeypatch.setenv("ORCH_WORKER", "1")
    assert main(["task", "resume", "t_1"]) == 3
    assert env.state()["status"] == "blocked"
    assert "workers cannot resume" in capsys.readouterr().err


def test_resume_resets_attempts(env):
    state = env.state()
    state["status"] = "blocked"
    state["attempts"]["writer"] = 2
    runs.save_state(state)
    state = runner.resume("t_1")
    assert state["status"] == "running" and state["attempts"]["writer"] == 0
    with pytest.raises(PreconditionError, match="not blocked"):
        runner.resume("t_1")


# ---- Hermes (CTO) resume ---------------------------------------------------

def _block_state(env, **over):
    state = env.state()
    state.update(status="blocked", block_kind="worker", block_reason="stuck on x")
    state["attempts"]["writer"] = 2
    state.update(over)
    runs.save_state(state)


@pytest.fixture
def sent(monkeypatch):
    calls = []
    monkeypatch.setattr("orch.runner.notify.send", lambda *a, **k: calls.append(a))
    return calls


def test_cto_resume_with_note(env, sent):
    _block_state(env)
    state = runner.resume("t_1", by="cto", note="  use sqlite  ")
    assert state["status"] == "running" and state["attempts"]["writer"] == 0
    assert state["cto_resumes"] == 1
    assert state["answers"] == [["Task was blocked: stuck on x", "use sqlite"]]
    assert "block_kind" not in state and "block_reason" not in state
    assert "[orch] RESUMED by Hermes (1/2): use sqlite" in _comments(env)
    assert sent[0][0] == "resumed" and sent[0][2] == "by Hermes (1/2): use sqlite"
    assert env.state()["cto_resumes"] == 1


def test_cto_resume_cap_and_owner_after(env, sent):
    _block_state(env)
    for n in (1, 2):
        assert runner.resume("t_1", by="cto", note="n")["cto_resumes"] == n
        _block_state(env)
    with pytest.raises(OwnerOnlyError, match="resumed this task 2 times"):
        runner.resume("t_1", by="cto", note="n")
    assert env.state()["status"] == "blocked"
    state = runner.resume("t_1", by="owner")
    assert state["status"] == "running" and state["cto_resumes"] == 0
    assert "[orch] RESUMED by owner" in _comments(env)
    assert sent[-1][0] == "resumed" and sent[-1][2] == "by owner"
    # the reset lets Hermes resume again
    _block_state(env)
    assert runner.resume("t_1", by="cto", note="n")["cto_resumes"] == 1


def _set_limit(value):
    from orch import paths
    paths.settings_file().parent.mkdir(parents=True, exist_ok=True)
    paths.settings_file().write_text(f"cto_resume_limit: {value}\n")


def test_cto_resume_limit_five(env, sent):
    _set_limit(5)
    for n in range(1, 6):
        _block_state(env)
        assert runner.resume("t_1", by="cto", note="n")["cto_resumes"] == n
    _block_state(env)
    with pytest.raises(OwnerOnlyError, match="resumed this task 5 times"):
        runner.resume("t_1", by="cto", note="n")
    assert "(5/5)" in sent[-1][2]


def test_cto_resume_limit_zero(env, sent):
    _set_limit(0)
    _block_state(env)
    with pytest.raises(OwnerOnlyError, match="not allowed to resume tasks .limit is 0"):
        runner.resume("t_1", by="cto", note="n")
    assert env.state()["status"] == "blocked"


def test_cto_resume_unlimited(env, sent):
    _set_limit("null")
    for n in range(1, 8):
        _block_state(env)
        assert runner.resume("t_1", by="cto", note="n")["cto_resumes"] == n
    assert "[orch] RESUMED by Hermes (7, no limit): n" in _comments(env)
    assert sent[-1][2] == "by Hermes (7, no limit): n"


def test_owner_resume_note(env, sent):
    _block_state(env)
    state = runner.resume("t_1", note="try again")
    assert state["answers"] == [["Task was blocked: stuck on x", "try again"]]
    assert "[orch] RESUMED by owner: try again" in _comments(env)
    assert state.get("cto_resumes", 0) == 0


def test_cto_resume_refused_on_foreign_commit(env, sent):
    _block_state(env, block_kind="foreign_commit")
    before = env.state()
    with pytest.raises(OwnerOnlyError, match="outside orch"):
        runner.resume("t_1", by="cto", note="n")
    assert env.state() == before
    assert sent == []


def test_old_state_foreign_commit_detected(env):
    _block_state(env, block_reason="branch changed outside orch at abc; owner must review")
    state = env.state()
    del state["block_kind"]
    runs.save_state(state)
    assert runner.block_kind(env.state()) == "foreign_commit"
    with pytest.raises(OwnerOnlyError):
        runner.resume("t_1", by="cto", note="n")
    state = env.state()
    state["block_reason"] = "other"
    assert runner.block_kind(state) == "worker"


@pytest.mark.parametrize("note", ["", "   ", "x" * 2001])
def test_cto_resume_note_validation(env, note):
    _block_state(env)
    with pytest.raises(ValidationError):
        runner.resume("t_1", by="cto", note=note)
    assert env.state()["status"] == "blocked"
    with pytest.raises(ValueError):
        runner.resume("t_1", by="worker", note="n")


def test_block_stores_kind_and_reason(env):
    env.configure("reviewer", ["changes"])
    state = runner.run_task("t_1")  # writer max attempts
    assert state["status"] == "blocked"
    assert state["block_kind"] == "max_attempts" and "max attempts" in state["block_reason"]

    env.configure("writer", ["pass"])
    env.configure("reviewer", ["pass"])
    runner.resume("t_1")
    state = runner.run_task("t_1")
    assert state["status"] == "review"
    _commit(env.repo, "someone", "someone@example.com")
    state = runner.run_task("t_1")
    assert state["block_kind"] == "foreign_commit"
    assert state["block_reason"].startswith("branch changed outside orch")


def test_worker_verdict_block_kind(env):
    st = env.state()
    runner._block(st, "worker said no")
    assert st["block_kind"] == "worker" and st["block_reason"] == "worker said no"


def test_cto_note_reaches_worker_prompt(env, sent):
    env.configure("writer", ["pass"])
    _block_state(env)
    runner.resume("t_1", by="cto", note="use sqlite not postgres")
    state = runner.run_task("t_1", max_steps=1)
    text = env.prompt_of(state["runs"][-1])
    assert "## Answers from the CTO" in text
    assert "A: use sqlite not postgres" in text and "Q: Task was blocked: stuck on x" in text


@pytest.fixture
def bg(monkeypatch):
    calls = []
    monkeypatch.setattr("orch.cli_tasks.background.start_run", lambda tid: calls.append(tid) or {})
    return calls


@pytest.fixture
def clean_env(monkeypatch):
    for k in ("ORCH_WORKER", "HERMES_KANBAN_TASK", "HERMES_SESSION_PROFILE", "HERMES_SESSION_ID",
              "HERMES_AGENT"):
        monkeypatch.delenv(k, raising=False)


def test_cli_cto_resume(env, bg, sent, clean_env, monkeypatch, capsys):
    _block_state(env)
    monkeypatch.setenv("HERMES_SESSION_ID", "s1")
    assert main(["task", "resume", "t_1", "--note", "do it differently"]) == 0
    assert "t_1 status=running (resumed by Hermes 1/2)" in capsys.readouterr().out
    assert bg == ["t_1"]
    assert env.state()["status"] == "running"


def test_cli_agent_without_note_exits_1(env, bg, clean_env, monkeypatch, capsys):
    _block_state(env)
    monkeypatch.setenv("HERMES_SESSION_ID", "s1")
    assert main(["task", "resume", "t_1"]) == 1
    assert bg == [] and env.state()["status"] == "blocked"


def test_cli_cto_resume_cap_exit_3(env, bg, sent, clean_env, monkeypatch):
    _block_state(env, cto_resumes=2)
    monkeypatch.setenv("HERMES_AGENT", "1")
    assert main(["task", "resume", "t_1", "--note", "n"]) == 3
    assert bg == []


@pytest.mark.parametrize("var,value", [
    ("ORCH_WORKER", "1"),
    ("HERMES_KANBAN_TASK", "t_9"),
    ("HERMES_SESSION_PROFILE", "orch-dev"),
    ("HERMES_HOME", "/x/profiles/orch-qa"),
])
def test_cli_worker_env_exit_3(env, bg, clean_env, monkeypatch, capsys, var, value):
    _block_state(env)
    monkeypatch.setenv("HERMES_SESSION_ID", "s1")  # even with an agent marker, workers lose
    monkeypatch.setenv(var, value)
    assert main(["task", "resume", "t_1", "--note", "n"]) == 3
    assert "workers cannot resume" in capsys.readouterr().err
    assert bg == [] and env.state()["status"] == "blocked"


def test_cli_resume_not_found(env, clean_env, monkeypatch):
    monkeypatch.setenv("HERMES_SESSION_ID", "s1")
    assert main(["task", "resume", "t_nope", "--note", "n"]) == 4


def test_cli_chain_json(env, capsys):
    runner.run_task("t_1")
    assert main(["task", "chain", "t_1", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["valid"] is True and len(data["stages"]) == 3
    assert main(["task", "chain", "t_1"]) == 0
    assert "chain: ok" in capsys.readouterr().out
