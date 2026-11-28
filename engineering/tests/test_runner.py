import json
import os
import subprocess
import sys
import textwrap

import pytest
import yaml

from orch import gitutil, paths, runner, runs, sandbox
from orch.cli import main
from orch.errors import PreconditionError

WORKER = textwrap.dedent(
    """
    import json, os, re, subprocess, sys
    from pathlib import Path

    cfg_dir, role = Path(sys.argv[1]), sys.argv[2]
    prompt = sys.stdin.read()
    (Path(os.environ["TMPDIR"]) / "prompt.txt").write_text(prompt)
    head = re.search(r"^head: (\\w+)$", prompt, re.M).group(1)
    cfg_file = cfg_dir / (role + ".json")
    modes = json.loads(cfg_file.read_text())["modes"] if cfg_file.exists() else ["pass"]
    app = Path("app.txt")
    # attempt number = number of lines the writer has appended so far (+1 for a writer)
    n = len(app.read_text().splitlines()) if app.exists() else 0
    idx = n if role == "writer" else max(n - 1, 0)
    mode = modes[min(idx, len(modes) - 1)]

    def out(verdict, commit="", summary="done", findings=(), question=None):
        print("```json")
        print(json.dumps({"verdict": verdict, "commit": commit, "summary": summary,
                          "findings": list(findings), "evidence": [], "question": question}))
        print("```")

    if role == "writer":
        if mode == "question" and "A: " not in prompt:
            out("blocked", question="which db?")
            sys.exit(0)
        if mode != "nochange":
            with app.open("a") as fh:
                fh.write("line\\n")
        if mode == "commit":
            subprocess.run(["git", "add", "-A"], check=True)
            subprocess.run(["git", "commit", "-q", "-m", "sneaky"], check=True)
        out("pass")
    else:
        if mode == "edit":
            app.write_text("tampered\\n")
            Path("new.txt").write_text("x\\n")
        if mode == "changes":
            out("changes", head, "needs work", ["fix the thing"])
        elif mode == "wrongcommit":
            out("pass", "deadbeefdeadbeef")
        else:
            out("pass", head[:12])
    """
)


def _can_sandbox() -> bool:
    """True when sandbox-exec can actually be applied (it cannot nest inside another sandbox)."""
    if sys.platform != "darwin" or not os.access(sandbox.SANDBOX_EXEC, os.X_OK):
        return False
    probe = subprocess.run(
        [sandbox.SANDBOX_EXEC, "-p", "(version 1)(allow default)", "true"], capture_output=True
    )
    return probe.returncode == 0


class Env:
    def __init__(self, tmp_path, repo, calls):
        self.tmp_path = tmp_path
        self.repo = repo
        self.calls = calls
        self.cfg = tmp_path / "cfg"
        self.cfg.mkdir()
        (self.cfg / "worker.py").write_text(WORKER)

    def configure(self, role, modes):
        (self.cfg / f"{role}.json").write_text(json.dumps({"modes": modes}))

    def role(self, name, access, max_attempts=3):
        d = paths.roles_dir()
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{name}.yaml").write_text(yaml.safe_dump({
            "name": name, "version": 2, "description": "d", "harness": "command",
            "command": [sys.executable, str(self.cfg / "worker.py"), str(self.cfg), name],
            "access": access, "soul": "s", "instructions": "i",
            "max_attempts": max_attempts, "timeout_s": 60,
            **({"test_commands": ["true"]} if access == "test-only" else {}),
        }))

    def state(self):
        return runs.load_state("t_1")

    def prompt_of(self, run_id):
        return (paths.run_dir("t_1") / run_id / "tmp" / "prompt.txt").read_text()

    def meta(self, run_id):
        return runs.read_run("t_1", run_id)


@pytest.fixture
def env(tmp_path, git_repo, monkeypatch):
    calls = []

    def fake_hermes(args, *, board=None, check=True, timeout=120):
        calls.append((list(args), board))
        return subprocess.CompletedProcess(args, 0, "", "")

    def fake_hermes_json(args, *, board=None):
        calls.append((list(args), board))
        return {"task": {"status": card_status["value"]}}

    card_status = {"value": "running"}
    monkeypatch.setattr("orch.runner.run_hermes", fake_hermes)
    monkeypatch.setattr("orch.runner.run_hermes_json", fake_hermes_json)
    if not _can_sandbox():
        monkeypatch.setattr(sandbox, "ensure_enforceable", lambda role: None)
        monkeypatch.setattr(sandbox, "wrap_argv", lambda *a, **k: [])
    e = Env(tmp_path, git_repo, calls)
    e.card_status = card_status
    e.role("writer", "write", max_attempts=2)
    e.role("reviewer", "read-only", max_attempts=5)
    e.role("qa", "test-only", max_attempts=5)
    base = gitutil.head(git_repo)
    state = {
        "task_id": "t_1", "board": "b", "project": "p", "pipeline": "pl",
        "stages": ["writer", "reviewer", "qa"], "title": "T", "body": "B",
        "acceptance": ["works"], "spec_version": 1, "repo": str(git_repo),
        "worktree": str(git_repo), "branch": "orch/t_1", "base_ref": base, "status": "running",
        "stage_index": 0, "attempts": {"writer": 0, "reviewer": 0, "qa": 0}, "rework_count": 0,
        "pending_question": None, "answers": [], "last_findings": [], "runs": [],
        "accepted": None, "created_at": 1, "updated_at": 1,
    }
    runs.save_state(state)
    return e


def outcomes(env):
    return [env.meta(r)["outcome"] for r in env.state()["runs"]]


def test_happy_path(env):
    state = runner.run_task("t_1")
    assert state["status"] == "review"
    assert len(state["runs"]) == 3
    assert outcomes(env) == ["pass", "pass", "pass"]
    reviews = [c for c in env.calls if c[0][0] == "request-review"]
    assert len(reviews) == 1
    args = reviews[0][0]
    meta = json.loads(args[args.index("--metadata") + 1])
    assert meta["commit"] == gitutil.head(env.repo)
    assert meta["pipeline"] == "pl" and meta["runs"] == state["runs"]
    assert gitutil.head(env.repo) != state["base_ref"]
    assert any(c[0][0] == "comment" and "writer v2 -> pass" in c[0][2] for c in env.calls)


def test_finish_when_card_already_in_review(env):
    env.card_status["value"] = "review"
    state = env.state()
    state["stage_index"] = len(state["stages"])
    runs.save_state(state)
    state = runner.run_task("t_1")
    assert state["status"] == "review"
    assert not [c for c in env.calls if c[0][0] == "request-review"]
    head = gitutil.head(env.repo)
    assert any(
        c[0][0] == "comment"
        and c[0][2] == f"[orch] pipeline passed again at {head[:10]} (card already in review)"
        for c in env.calls
    )


def test_finish_refuses_unexpected_card_status(env):
    env.card_status["value"] = "done"
    state = env.state()
    state["stage_index"] = len(state["stages"])
    runs.save_state(state)
    with pytest.raises(PreconditionError, match="card is done"):
        runner.run_task("t_1")
    assert not [c for c in env.calls if c[0][0] == "request-review"]


def test_changes_then_pass(env):
    env.configure("reviewer", ["changes", "pass"])
    state = runner.run_task("t_1")
    assert state["status"] == "review"
    assert state["rework_count"] == 1
    assert len(state["runs"]) == 5
    assert "## Findings to fix" not in env.prompt_of(state["runs"][0])
    second_writer = env.prompt_of(state["runs"][2])
    assert "## Findings to fix" in second_writer and "- fix the thing" in second_writer
    assert env.meta(state["runs"][1])["outcome"] == "changes"


def test_max_attempts_blocks(env):
    env.configure("reviewer", ["changes"])
    state = runner.run_task("t_1")
    assert state["status"] == "blocked"
    assert state["attempts"]["writer"] == 2
    comments = [c[0][2] for c in env.calls if c[0][0] == "comment"]
    assert any("BLOCKED" in c and "max attempts" in c for c in comments)
    assert not any(c[0][0] == "block" for c in env.calls)
    with pytest.raises(PreconditionError, match="task is blocked"):
        runner.run_task("t_1")


def test_question_and_answer(env):
    env.configure("writer", ["question", "pass"])
    state = runner.run_task("t_1")
    assert state["status"] == "waiting_cto"
    assert state["pending_question"]["question"] == "which db?"
    assert state["pending_question"]["role"] == "writer"
    assert outcomes(env) == ["question"]
    with pytest.raises(PreconditionError, match="waiting_cto"):
        runner.run_task("t_1")

    state = runner.answer("t_1", "use sqlite")
    assert state["status"] == "running" and state["pending_question"] is None
    assert state["answers"] == [["which db?", "use sqlite"]]
    state = runner.run_task("t_1")
    assert state["status"] == "review"
    writer_prompt = env.prompt_of(state["runs"][1])
    assert "Q: which db?" in writer_prompt and "A: use sqlite" in writer_prompt
    with pytest.raises(PreconditionError):
        runner.answer("t_1", "again")


def test_wrong_commit_is_invalid_and_retried(env):
    env.configure("reviewer", ["wrongcommit"])
    state = runner.run_task("t_1", max_steps=3)
    assert outcomes(env) == ["pass", "invalid", "invalid"]
    assert "different commit" in env.meta(state["runs"][1])["reason"]
    assert state["stage_index"] == 1
    assert state["attempts"]["reviewer"] == 2
    assert state["status"] == "running"


def test_writer_without_changes_is_invalid(env):
    env.configure("writer", ["nochange"])
    state = runner.run_task("t_1", max_steps=1)
    assert outcomes(env) == ["invalid"]
    assert "no changes" in env.meta(state["runs"][0])["reason"]
    assert state["stage_index"] == 0
    assert gitutil.head(env.repo) == state["base_ref"]


def test_readonly_edit_is_violation_and_restored(env, monkeypatch):
    # The real sandbox would make the edit fail outright; disable wrapping so the
    # post-run check (the second line of defence) is what is exercised.
    monkeypatch.setattr(sandbox, "wrap_argv", lambda *a, **k: [])
    env.configure("reviewer", ["edit", "pass"])
    state = runner.run_task("t_1", max_steps=2)
    assert outcomes(env) == ["pass", "access_violation"]
    assert not gitutil.is_dirty(env.repo)
    assert (env.repo / "app.txt").read_text() == "line\n"
    assert not (env.repo / "new.txt").exists()
    assert state["stage_index"] == 1


def test_writer_commit_is_violation(env):
    env.configure("writer", ["commit"])
    state = runner.run_task("t_1", max_steps=1)
    assert outcomes(env) == ["access_violation"]
    assert "must not commit" in env.meta(state["runs"][0])["reason"]
    assert state["stage_index"] == 0


def test_cli_run_and_answer(env, capsys):
    env.configure("writer", ["question", "pass"])
    assert main(["task", "run", "t_1", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["status"] == "waiting_cto" and data["last_run"]["outcome"] == "question"
    assert main(["task", "answer", "t_1", "sqlite"]) == 0
    assert main(["task", "run", "t_1"]) == 0
    assert "status=review" in capsys.readouterr().out
    assert main(["task", "run", "t_1"]) == 5


def _set_briefs(env, briefs):
    state = env.state()
    state["briefs"] = briefs
    runs.save_state(state)


def _brief(text="", commands=(), **kw):
    return {"source": "text" if text else "none", "file": None, "anchor": None, "text": text,
            "test_commands": list(commands), **kw}


def test_task_test_commands_reach_qa_prompt(env):
    _set_briefs(env, {"qa": _brief("check the admin page", ["bash qa.sh {base} {head}"])})
    state = runner.run_task("t_1")
    assert state["status"] == "review"
    text = env.prompt_of(state["runs"][2])
    base = state["base_ref"]
    assert f"- bash qa.sh {base} " in text and "- true" not in text
    assert "## Your brief for this stage (qa)\ncheck the admin page\n" in text


def test_test_only_without_commands_blocks_task(env):
    d = paths.roles_dir()
    data = yaml.safe_load((d / "qa.yaml").read_text())
    data.pop("test_commands")
    (d / "qa.yaml").write_text(yaml.safe_dump(data))
    state = env.state()
    state["stage_index"] = 2
    runs.save_state(state)
    out = runner.run_task("t_1")
    assert out["status"] == "blocked"
    assert out["block_reason"] == "qa: no test commands; add them to this task's qa brief"
    assert out["runs"] == [] and out["attempts"]["qa"] == 0


def test_each_stage_sees_only_its_own_brief(env):
    _set_briefs(env, {
        "writer": _brief("DEV-ONLY-BRIEF"),
        "reviewer": {**_brief(), "source": "file", "file": "docs/p.md", "anchor": "todo-3", "text": "AUDIT-ONLY-BRIEF"},
    })
    state = runner.run_task("t_1")
    assert state["status"] == "review"
    dev, audit, qa = (env.prompt_of(r) for r in state["runs"])
    assert "DEV-ONLY-BRIEF" in dev and "AUDIT-ONLY-BRIEF" not in dev
    assert "AUDIT-ONLY-BRIEF" in audit and "DEV-ONLY-BRIEF" not in audit
    assert f"(from docs/p.md#todo-3 at {state['base_ref'][:10]})" in audit
    assert "## Your brief" not in qa and "BRIEF" not in qa


def test_stage_without_brief_has_no_brief_section(env):
    state = runner.run_task("t_1")  # old-style state without "briefs"
    assert "briefs" not in env.state() or env.state()["briefs"] == {}
    for rid in state["runs"]:
        assert "## Your brief" not in env.prompt_of(rid)
        assert "notes" not in env.meta(rid)
