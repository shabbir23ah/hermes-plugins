import json

import yaml

from orch import paths
from orch.cli import main


def _check(out: str, name: str) -> dict:
    return next(c for c in json.loads(out) if c["name"] == name)


def test_invalid_role_fails_doctor(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hh"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    roles = paths.roles_dir()
    roles.mkdir(parents=True)
    (roles / "broken.yaml").write_text(yaml.safe_dump({"name": "broken"}))
    code = main(["doctor", "--json"])
    assert code == 5
    checks = json.loads(capsys.readouterr().out)
    assert all(set(c) == {"name", "ok", "detail"} for c in checks)
    roles_check = next(c for c in checks if c["name"] == "roles valid")
    assert roles_check["ok"] is False
    assert "broken" in roles_check["detail"]


def test_env_keys_report_names_not_values(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hh"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("SECRET_TOKEN", "s3cr3t-value")
    roles = paths.roles_dir()
    roles.mkdir(parents=True)
    (roles / "worker.yaml").write_text(yaml.safe_dump({
        "name": "worker", "version": 1, "description": "d", "harness": "command",
        "command": ["true"], "access": "read-only", "soul": "s", "instructions": "i",
        "env_keys": ["SECRET_TOKEN", "MISSING_KEY"],
    }))
    main(["doctor", "--json"])
    out = capsys.readouterr().out
    assert "s3cr3t-value" not in out
    env = _check(out, "env keys")
    assert env["ok"] is False
    assert "MISSING_KEY" in env["detail"]


def test_unbound_projects_informational(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hh"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    main(["doctor", "--json"])
    boards = _check(capsys.readouterr().out, "project boards")
    assert boards["ok"] is True


def test_human_output(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hh"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    main(["doctor"])
    out = capsys.readouterr().out
    assert "sandbox-exec" in out and "roles valid" in out


def _all_ok_except_devin(monkeypatch, tmp_path):
    from orch import cli_doctor

    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hh"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("ORCH_DEVIN_BIN", "no-such-devin-bin")
    monkeypatch.setattr(cli_doctor, "_check_hermes", lambda: {"name": "hermes", "ok": True, "detail": "x"})
    monkeypatch.setattr(cli_doctor, "_check_sandbox", lambda: {"name": "sandbox-exec", "ok": True, "detail": "x"})
    monkeypatch.setattr(cli_doctor, "_check_orch_home", lambda: {"name": "orch_home writable", "ok": True, "detail": "x"})


def test_devin_missing_without_devin_role_is_ok(tmp_path, monkeypatch, capsys):
    _all_ok_except_devin(monkeypatch, tmp_path)
    assert main(["doctor", "--json"]) == 0
    assert _check(capsys.readouterr().out, "devin")["ok"] is False


def test_devin_missing_with_devin_role_fails(tmp_path, monkeypatch, capsys):
    _all_ok_except_devin(monkeypatch, tmp_path)
    roles = paths.roles_dir()
    roles.mkdir(parents=True)
    (roles / "dev.yaml").write_text(yaml.safe_dump({
        "name": "dev", "version": 1, "description": "d", "harness": "devin", "model": "m",
        "access": "write", "soul": "s", "instructions": "i",
    }))
    assert main(["doctor", "--json"]) == 5
