import pytest
import yaml

from orch import paths, settings
from orch.cli import main
from orch.errors import ValidationError


def _write(text):
    paths.settings_file().parent.mkdir(parents=True, exist_ok=True)
    paths.settings_file().write_text(text)


def test_defaults_when_missing():
    assert settings.load() == {"cto_resume_limit": 2}
    assert settings.cto_resume_limit() == 2
    settings.load()["cto_resume_limit"] = 9  # callers get a copy
    assert settings.load()["cto_resume_limit"] == 2


@pytest.mark.parametrize("value", [0, 5, 100, None])
def test_valid_limits(value):
    _write(yaml.safe_dump({"cto_resume_limit": value}))
    assert settings.cto_resume_limit() == value


@pytest.mark.parametrize("text", [
    "cto_resume_limit: -1", "cto_resume_limit: 101", "cto_resume_limit: '2'",
    "cto_resume_limit: true", "cto_resume_limit: 2.5",
])
def test_invalid_limits(text):
    _write(text + "\n")
    with pytest.raises(ValidationError, match="cto_resume_limit must be a whole number 0-100"):
        settings.load()


def test_unknown_key_and_non_mapping():
    _write("x: 1\n")
    with pytest.raises(ValidationError, match="settings: unknown key 'x'"):
        settings.load()
    _write("- 1\n")
    with pytest.raises(ValidationError):
        settings.load()


def test_cli_settings_show(capsys):
    assert main(["settings", "show"]) == 0
    assert capsys.readouterr().out.strip() == "cto_resume_limit: 2"
    _write("cto_resume_limit: null\n")
    assert main(["settings", "show"]) == 0
    assert capsys.readouterr().out.strip() == "cto_resume_limit: unlimited"
