import json
import os
import subprocess
import sys
import textwrap

import pytest
import yaml

from orch import gitutil, paths, policy, runner
from orch.cli import main
from orch.errors import ValidationError
from tests.test_runner import env  # noqa: F401  (fixture)

MANIFEST = "{'name': 'X', 'version': '%s', 'depends': ['base']}\n"


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def _commit(repo, files):
    for name, text in files.items():
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "c")
    return gitutil.head(repo)


def _write_policy(project, data):
    f = paths.policy_file(project)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(yaml.safe_dump(data))


def test_defaults_when_missing():
    p = policy.load_policy("p")
    assert p.protected_branches == ("main", "master")
    assert p.forbid_paths == () and not p.forbid_manifest_version_change
    assert p.max_changed_files is None


def test_forbidden_test_path(git_repo):
    base = gitutil.head(git_repo)
    head = _commit(git_repo, {"addons/x/tests/test_a.py": "x\n", "addons/x/models.py": "y\n"})
    pol = policy.Policy(forbid_paths=("**/tests/**", "**/test_*.py"))
    v = policy.check(pol, git_repo, base, head, "feat")
    assert v == [
        "forbidden path changed: addons/x/tests/test_a.py (rule **/tests/**)",
    ]
    head2 = _commit(git_repo, {"tests/top.py": "x\n"})
    v = policy.check(pol, git_repo, head, head2, "feat")
    assert v == ["forbidden path changed: tests/top.py (rule **/tests/**)"]


def test_manifest_version_change(git_repo):
    base = _commit(git_repo, {"addons/x/__manifest__.py": MANIFEST % "18.0.1.0"})
    pol = policy.Policy(forbid_manifest_version_change=True)

    other = _commit(git_repo, {"addons/x/__manifest__.py": MANIFEST.replace("base", "web") % "18.0.1.0"})
    assert policy.check(pol, git_repo, base, other, "feat") == []

    bumped = _commit(git_repo, {"addons/x/__manifest__.py": MANIFEST % "18.0.1.1"})
    assert policy.check(pol, git_repo, other, bumped, "feat") == [
        "manifest version changed in addons/x/__manifest__.py: 18.0.1.0 -> 18.0.1.1",
    ]

    added = _commit(git_repo, {"addons/y/__manifest__.py": MANIFEST % "18.0.1.0"})
    v = policy.check(pol, git_repo, bumped, added, "feat")
    assert v == ["manifest version changed in addons/y/__manifest__.py: None -> 18.0.1.0"]

    off = policy.Policy()
    assert policy.check(off, git_repo, other, bumped, "feat") == []


def test_protected_branch_and_max_files(git_repo):
    base = gitutil.head(git_repo)
    head = _commit(git_repo, {"a.txt": "1\n", "b.txt": "2\n"})
    pol = policy.load_policy("p")
    assert policy.check(pol, git_repo, base, head, "main") == ["task branch main is protected"]
    assert policy.check(pol, git_repo, base, head, "feat") == []
    small = policy.Policy(max_changed_files=1)
    v = policy.check(small, git_repo, base, head, "feat")
    assert len(v) == 1 and "2 > 1" in v[0]


def test_policy_file_loaded_and_unknown_key():
    _write_policy("p", {
        "forbid_paths": ["**/tests/**"], "forbid_manifest_version_change": True,
        "protected_branches": ["release"], "max_changed_files": 5,
    })
    p = policy.load_policy("p")
    assert p.forbid_paths == ("**/tests/**",) and p.forbid_manifest_version_change
    assert p.protected_branches == ("release",) and p.max_changed_files == 5

    _write_policy("p", {"forbid_pathz": []})
    with pytest.raises(ValidationError, match="forbid_pathz"):
        policy.load_policy("p")
    _write_policy("p", {"max_changed_files": "many"})
    with pytest.raises(ValidationError):
        policy.load_policy("p")


def test_cli_policy(capsys):
    _write_policy("p", {"max_changed_files": 7})
    assert main(["project", "policy", "p", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["max_changed_files"] == 7 and data["protected_branches"] == ["main", "master"]
    assert main(["project", "policy", "p"]) == 0
    assert "max_changed_files: 7" in capsys.readouterr().out
    _write_policy("p", {"bogus": 1})
    assert main(["project", "policy", "p"]) == 1


# --- runner integration -------------------------------------------------

POLICY_WRITER = textwrap.dedent(
    """
    import json, os, sys
    from pathlib import Path

    prompt = sys.stdin.read()
    (Path(os.environ["TMPDIR"]) / "prompt.txt").write_text(prompt)
    app = Path("app.txt")
    with app.open("a") as fh:
        fh.write("line\\n")
    bad = Path("tests/test_x.py")
    if bad.exists():
        bad.unlink()
    else:
        bad.parent.mkdir(exist_ok=True)
        bad.write_text("def test_x(): pass\\n")
    print("```json")
    print(json.dumps({"verdict": "pass", "commit": "", "summary": "done", "findings": [],
                      "evidence": [], "question": None}))
    print("```")
    """
)


def test_runner_policy_violation_then_fix(env):
    _write_policy("p", {"forbid_paths": ["**/tests/**"]})
    script = env.cfg / "policy_writer.py"
    script.write_text(POLICY_WRITER)
    role_file = paths.roles_dir() / "writer.yaml"
    data = yaml.safe_load(role_file.read_text())
    data["command"] = [sys.executable, str(script)]
    role_file.write_text(yaml.safe_dump(data))

    state = runner.run_task("t_1", max_steps=2)
    first, second = state["runs"][0], state["runs"][1]
    assert env.meta(first)["outcome"] == "policy_violation"
    assert "forbidden path changed: tests/test_x.py" in env.meta(first)["reason"]
    assert "forbidden path changed: tests/test_x.py" in env.prompt_of(second)
    assert env.meta(second)["outcome"] == "pass"
    assert state["stage_index"] == 1 and state["last_findings"] == []
    assert not (env.repo / "tests" / "test_x.py").exists()
    assert state["attempts"]["writer"] == 2


def test_runner_violation_keeps_stage_zero(env):
    _write_policy("p", {"forbid_paths": ["app.txt"]})
    state = runner.run_task("t_1", max_steps=1)
    assert env.meta(state["runs"][0])["outcome"] == "policy_violation"
    assert state["stage_index"] == 0
    assert state["last_findings"] == ["forbidden path changed: app.txt (rule app.txt)"]
    assert state["attempts"]["writer"] == 1

