import json
import subprocess

import pytest
import yaml

from orch import accept, gitutil, paths, runner, runs
from orch.cli import main
from orch.errors import PreconditionError
from tests.test_runner import env  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def _kanban(env, monkeypatch):  # noqa: F811
    def fake_hermes(args, *, board=None, check=True, timeout=120):
        env.calls.append((list(args), board))
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr("orch.accept.run_hermes", fake_hermes)


def _calls(env, name):
    return [c[0] for c in env.calls if c[0][0] == name]


def _commit(repo, fname="extra.txt"):
    (repo / fname).write_text("x\n")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=orch", "-c", "user.email=orch@localhost",
         "commit", "-q", "-m", "late"],
        check=True, capture_output=True,
    )


def test_accept_valid_chain(env):
    state = runner.run_task("t_1")
    assert state["status"] == "review"
    head = gitutil.head(env.repo)
    out = accept.accept("t_1", note="looks good")
    assert out["status"] == "done" and env.state()["status"] == "done"
    record = json.loads((paths.run_dir("t_1") / "acceptance.json").read_text())
    assert record["commit"] == head
    assert record["note"] == "looks good"
    assert record["pipeline"] == "pl" and record["spec_version"] == 1
    assert record["runs"] == state["runs"]
    assert env.state()["accepted"] == record
    complete = _calls(env, "complete")
    assert len(complete) == 1
    args = complete[0]
    meta = json.loads(args[args.index("--metadata") + 1])
    assert meta["commit"] == head
    assert args[args.index("--result") + 1] == f"accepted at {head[:10]}"
    summary = args[args.index("--summary") + 1]
    assert "Not pushed" in summary and "orch/t_1" in summary
    assert not _calls(env, "push")


def test_accept_refused_when_qa_is_stale(env):
    runner.run_task("t_1")
    _commit(env.repo)
    with pytest.raises(PreconditionError, match="cannot accept: reviewer:"):
        accept.accept("t_1")
    assert env.state()["status"] == "review"
    assert not _calls(env, "complete")
    assert not (paths.run_dir("t_1") / "acceptance.json").exists()


def test_accept_refused_when_running(env):
    with pytest.raises(PreconditionError, match="running"):
        accept.accept("t_1")
    assert not _calls(env, "complete")


def test_reject_reopens_and_feeds_writer(env):
    state = runner.run_task("t_1")
    assert state["status"] == "review"
    out = accept.reject("t_1", ["handle empty input", "add a docstring"])
    assert out["status"] == "running" and out["stage_index"] == 0
    assert out["last_findings"] == ["handle empty input", "add a docstring"]
    assert out["rework_count"] == 1
    names = [c[0][0] for c in env.calls if c[0][0] in ("reopen-review", "claim")]
    assert names == ["reopen-review", "claim"]
    reopen = _calls(env, "reopen-review")[0]
    assert reopen == ["reopen-review", "t_1", "--reason", "handle empty input; add a docstring"]
    assert _calls(env, "claim")[0] == ["claim", "t_1", "--ttl", "604800"]
    assert any(c[0][0] == "comment" and c[0][2].startswith("[orch] CTO rejected:") for c in env.calls)

    state = runner.run_task("t_1", max_steps=1)
    prompt = env.prompt_of(state["runs"][3])
    assert "- handle empty input" in prompt and "- add a docstring" in prompt


def test_reject_requires_review(env):
    with pytest.raises(PreconditionError):
        accept.reject("t_1", ["x"])


def test_accept_refused_on_policy_violation(env):
    runner.run_task("t_1")
    f = paths.policy_file("p")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(yaml.safe_dump({"forbid_paths": ["app.txt"]}))
    with pytest.raises(PreconditionError, match="cannot accept: policy: forbidden path changed: app.txt"):
        accept.accept("t_1")
    assert env.state()["status"] == "review"
    assert not _calls(env, "complete")


def test_cancel(env):
    out = accept.cancel("t_1", "no longer needed")
    assert out["status"] == "cancelled"
    names = [c[0][0] for c in env.calls]
    assert names.index("comment") < names.index("archive")
    assert _calls(env, "archive")[0] == ["archive", "t_1"]
    with pytest.raises(PreconditionError):
        accept.cancel("t_1", "again")


def test_cancel_refused_when_done(env):
    runner.run_task("t_1")
    accept.accept("t_1")
    with pytest.raises(PreconditionError, match="done"):
        accept.cancel("t_1", "late")
    assert runs.load_state("t_1")["status"] == "done"


def test_cli_accept_reject_cancel(env, capsys):
    runner.run_task("t_1")
    assert main(["task", "reject", "t_1", "--finding", "a", "--finding", "b"]) == 0
    assert env.state()["last_findings"] == ["a", "b"]
    assert main(["task", "accept", "t_1"]) == 5  # running again
    capsys.readouterr()
    runner.run_task("t_1")
    head = gitutil.head(env.repo)
    assert main(["task", "accept", "t_1", "--note", "ok"]) == 0
    assert capsys.readouterr().out.strip().endswith(
        f"accepted t_1 at {head[:10]} (branch orch/t_1, not pushed)"
    )
    assert main(["task", "cancel", "t_1", "--reason", "x"]) == 5
