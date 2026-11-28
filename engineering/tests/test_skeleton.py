import json

import pytest

from orch import paths
from orch.cli import main
from orch.errors import PreconditionError
from orch.hermes import HermesError, run_hermes, run_hermes_json


def _fake_hermes(tmp_path, monkeypatch, exit_code=0):
    script = tmp_path / "fake_hermes.sh"
    script.write_text(f'#!/bin/sh\necho "$@"\nexit {exit_code}\n')
    script.chmod(0o755)
    monkeypatch.setenv("ORCH_HERMES_BIN", str(script))


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out.strip() == "orch 0.1.0"


def test_info_json(capsys, tmp_path):
    assert main(["info", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["orch_home"] == str(tmp_path / "orch")
    assert data["version"] == "0.1.0"


def test_run_dir(orch_home):
    assert paths.run_dir("t_1") == orch_home / "runs" / "t_1"


def test_run_hermes_args(tmp_path, monkeypatch):
    _fake_hermes(tmp_path, monkeypatch)
    proc = run_hermes(["list", "--json"], board="b1")
    assert "kanban --board b1 list --json" in proc.stdout


def test_run_hermes_failure(tmp_path, monkeypatch):
    _fake_hermes(tmp_path, monkeypatch, exit_code=3)
    with pytest.raises(HermesError) as e:
        run_hermes(["list"], board="b1", check=True)
    assert e.value.returncode == 3


def test_missing_binary(monkeypatch):
    monkeypatch.setenv("ORCH_HERMES_BIN", "/nonexistent")
    with pytest.raises(PreconditionError):
        run_hermes(["list"], board="b1")


@pytest.mark.hermes
def test_real_hermes_list(hermes_home):
    assert isinstance(run_hermes_json(["list", "--json"], board="default"), list)
