import json

import pytest
import yaml

from orch import paths, pipelines
from orch.cli import main
from orch.errors import ValidationError


def make_role(name, access="read-only"):
    data = {
        "name": name, "version": 1, "description": f"{name} role", "harness": "command",
        "command": ["true"], "access": access, "soul": "s", "instructions": "i",
    }
    if access == "test-only":
        data["test_commands"] = ["true"]
    d = paths.roles_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.yaml").write_text(yaml.safe_dump(data))


@pytest.fixture
def roles_ready():
    make_role("dev", "write")
    make_role("dev2", "write")
    make_role("reviewer")
    make_role("qa", "test-only")


def test_save_and_load_two_and_three_stages(roles_ready):
    p3 = pipelines.save_pipeline("proj", "feature", ["dev", "reviewer", "qa"], "A feature")
    p2 = pipelines.save_pipeline("proj", "quick", ["dev", "reviewer"])
    assert pipelines.load_pipeline("proj", "feature") == p3
    assert pipelines.load_pipeline("proj", "quick") == p2
    assert p3.stages == ("dev", "reviewer", "qa")
    assert p3.description == "A feature"
    assert [p.name for p in pipelines.list_pipelines("proj")] == ["feature", "quick"]


def test_invalid_stage_layouts(roles_ready):
    with pytest.raises(ValidationError, match=r"stages\[0\].*write"):
        pipelines.save_pipeline("proj", "a-pipe", ["reviewer", "qa"])
    with pytest.raises(ValidationError, match=r"stages\[2\].*must not have access write"):
        pipelines.save_pipeline("proj", "a-pipe", ["dev", "reviewer", "dev2"])
    with pytest.raises(ValidationError, match=r"stages\[1\].*duplicate"):
        pipelines.save_pipeline("proj", "a-pipe", ["dev", "dev"])
    with pytest.raises(ValidationError, match=r"stages\[1\]: role not found: ghost"):
        pipelines.save_pipeline("proj", "a-pipe", ["dev", "ghost"])
    with pytest.raises(ValidationError, match="stages"):
        pipelines.save_pipeline("proj", "a-pipe", [])
    assert not paths.pipelines_dir("proj").exists()


def test_unknown_key_and_name_mismatch(roles_ready):
    problems = pipelines.validate_pipeline_dict(
        {"name": "x-pipe", "stages": ["dev"], "extra": 1}, expected_name="other"
    )
    assert "extra: unknown key" in problems
    assert any(p.startswith("name:") for p in problems)


def test_invalid_project_slug(roles_ready):
    for bad in ("Bad", "../x", "", "a b"):
        with pytest.raises(ValidationError):
            pipelines.save_pipeline(bad, "feature", ["dev"])
        with pytest.raises(ValidationError):
            pipelines.load_pipeline(bad, "feature")
        with pytest.raises(ValidationError):
            pipelines.list_pipelines(bad)
        with pytest.raises(ValidationError):
            pipelines.project_context(bad)


def test_project_context():
    assert pipelines.project_context("proj") == ""
    d = paths.project_dir("proj")
    d.mkdir(parents=True)
    (d / "context.md").write_text("Use tabs.\n")
    assert pipelines.project_context("proj") == "Use tabs.\n"


def test_cli_set_list_show_validate(roles_ready, capsys):
    assert main(["pipeline", "set", "proj", "zeta", "--stages", "dev,reviewer,qa"]) == 0
    assert "saved proj/zeta: dev -> reviewer -> qa" in capsys.readouterr().out
    assert main(["pipeline", "set", "proj", "alpha", "--stages", "dev,reviewer", "--description", "Two"]) == 0
    capsys.readouterr()
    assert main(["pipeline", "list", "proj", "--json"]) == 0
    items = json.loads(capsys.readouterr().out)
    assert [i["name"] for i in items] == ["alpha", "zeta"]
    assert main(["pipeline", "show", "proj", "alpha", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["stages"] == ["dev", "reviewer"]
    assert main(["pipeline", "validate", "proj", "alpha"]) == 0
    assert capsys.readouterr().out.strip() == "ok"


def test_cli_validate_reports_problems(roles_ready, capsys):
    pipelines.save_pipeline("proj", "feature", ["dev", "reviewer"])
    (paths.roles_dir() / "reviewer.yaml").unlink()
    assert main(["pipeline", "validate", "proj", "feature"]) == 1
    assert "role not found: reviewer" in capsys.readouterr().err
    assert main(["pipeline", "show", "proj", "nope-pipe"]) == 4
    assert main(["pipeline", "set", "proj", "x-pipe", "--stages", "ghost"]) == 1
