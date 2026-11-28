import json

import pytest
import yaml

from orch import paths, roles
from orch.cli import main
from orch.errors import NotFoundError, ValidationError


def codex_role(**over):
    d = {
        "name": "reviewer",
        "version": 1,
        "description": "Reviews diffs",
        "harness": "codex",
        "model": "gpt-5",
        "access": "read-only",
        "soul": "Careful.",
        "instructions": "Review the diff.",
    }
    d.update(over)
    return d


def write_role(directory, data, name=None):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name or data['name']}.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def test_round_trip_fills_defaults():
    data = codex_role(env_keys=["API_KEY"])
    role = roles.role_from_dict(data)
    assert role.profile_name == "orch-reviewer"
    expected = dict(data, effort="medium", skills=[], test_commands=[], command=[],
                    max_attempts=3, timeout_s=1800)
    out = role.to_dict()
    assert out == expected
    assert list(out)[:3] == ["name", "version", "description"]
    assert "provider" not in out
    assert roles.role_from_dict(yaml.safe_load(roles.dump_role_yaml(role))) == role


def test_collects_all_problems():
    data = codex_role(access="root", foo=1)
    del data["soul"]
    problems = roles.validate_role_dict(data)
    assert len(problems) == 3
    assert any(p.startswith("soul:") for p in problems)
    assert "access: must be one of read-only, test-only, write" in problems
    assert any(p.startswith("foo:") for p in problems)


def test_test_commands_rules():
    # test-only without commands is a valid generic role: each task's brief supplies them
    assert not roles.validate_role_dict(codex_role(access="test-only"))
    assert roles.validate_role_dict(codex_role(access="write", test_commands=["pytest"]))
    assert not roles.validate_role_dict(codex_role(access="test-only", test_commands=["pytest"]))


def test_command_rules():
    cmd = codex_role(harness="command")
    del cmd["model"]
    assert any(p.startswith("command:") for p in roles.validate_role_dict(cmd))
    assert not roles.validate_role_dict(dict(cmd, command=["echo", "hi"]))
    assert any(p.startswith("command:") for p in roles.validate_role_dict(codex_role(command=["x"])))


def test_provider_and_skills_only_hermes():
    problems = roles.validate_role_dict(codex_role(provider="p", skills=["s"]))
    assert any(p.startswith("provider:") for p in problems)
    assert any(p.startswith("skills:") for p in problems)
    ok = codex_role(harness="hermes", provider="p", skills=["s"])
    assert not roles.validate_role_dict(ok)


def test_name_must_match_file_stem(tmp_path):
    path = write_role(tmp_path, codex_role(name="reviewer"), name="other")
    with pytest.raises(ValidationError, match="other"):
        roles.load_role_file(path)


def test_load_role_errors(orch_home):
    with pytest.raises(NotFoundError, match="role not found: nope"):
        roles.load_role("nope")
    data = codex_role()
    del data["version"]
    write_role(paths.roles_dir(), data)
    with pytest.raises(ValidationError, match="version"):
        roles.load_role("reviewer")
    assert roles.load_role_file(paths.roles_dir() / "reviewer.yaml").version is None


def test_yaml_parse_error(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("a: [unclosed")
    with pytest.raises(ValidationError):
        roles.load_role_file(p)


def test_cli_validate(tmp_path, capsys):
    bad = write_role(tmp_path, codex_role(access="nope"))
    assert main(["role", "validate", str(bad)]) == 1
    assert capsys.readouterr().err.startswith("- access:")
    good = write_role(tmp_path / "g", codex_role())
    assert main(["role", "validate", str(good)]) == 0
    assert capsys.readouterr().out.strip() == "ok"


def test_cli_list_and_show(orch_home, capsys):
    write_role(paths.roles_dir(), codex_role(name="zeta"))
    write_role(paths.roles_dir(), codex_role(name="alpha"))
    (paths.roles_dir() / "drafts").mkdir()
    assert main(["role", "list", "--json"]) == 0
    assert [r["name"] for r in json.loads(capsys.readouterr().out)] == ["alpha", "zeta"]
    assert main(["role", "list"]) == 0
    assert capsys.readouterr().out.splitlines()[0] == "alpha  v1  codex/read-only  Reviews diffs"
    assert main(["role", "show", "alpha"]) == 0
    assert yaml.safe_load(capsys.readouterr().out)["name"] == "alpha"
    assert main(["role", "show", "nope"]) == 4
