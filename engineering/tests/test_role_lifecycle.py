import json
import shutil

import pytest
import yaml

from orch import paths, roles
from orch.cli import main
from orch.errors import NotFoundError, OwnerOnlyError, ValidationError
from orch.owner import require_owner


class FakeStdin:
    def __init__(self, line="", tty=True):
        self._line, self._tty = line, tty

    def isatty(self):
        return self._tty

    def readline(self):
        return self._line


def role_data(**over):
    d = {
        "name": "reviewer",
        "description": "Reviews diffs",
        "harness": "codex",
        "model": "gpt-5",
        "access": "read-only",
        "soul": "Careful and blunt.",
        "instructions": "Review the diff.",
    }
    d.update(over)
    return d


def make_draft(tmp_path, **over):
    f = tmp_path / "src.yaml"
    f.write_text(yaml.safe_dump(role_data(**over)))
    return roles.save_draft(f)


def owner_approve(name, **kw):
    require_owner(f"approve role {name}", confirm_token=name, stdin=FakeStdin(name + "\n"),
                  stdout=open("/dev/null", "w"))
    return roles.approve_draft(name, **kw)


def test_draft_is_inactive(tmp_path):
    make_draft(tmp_path)
    assert roles.list_roles() == []
    assert [r.name for r in roles.list_drafts()] == ["reviewer"]


def test_approve_versions_and_history(tmp_path):
    make_draft(tmp_path)
    assert owner_approve("reviewer", create_profile=False).version == 1
    assert roles.load_role("reviewer").version == 1
    assert roles.list_drafts() == []
    make_draft(tmp_path, soul="Even blunter.")
    assert "Even blunter." in roles.diff_draft("reviewer")
    assert owner_approve("reviewer", create_profile=False).version == 2
    assert (paths.role_history_dir("reviewer") / "v1.yaml").is_file()
    assert roles.load_role("reviewer").soul == "Even blunter."


def test_agent_env_refused(tmp_path, monkeypatch, capsys):
    make_draft(tmp_path)
    monkeypatch.setenv("HERMES_SESSION_ID", "x")
    with pytest.raises(OwnerOnlyError):
        require_owner("approve role reviewer", confirm_token="reviewer",
                      stdin=FakeStdin("reviewer\n"))
    assert main(["role", "approve", "reviewer", "--no-profile"]) == 3
    assert "orch: approve role reviewer must be done by the owner" in capsys.readouterr().err
    assert roles.list_roles() == []
    assert [r.name for r in roles.list_drafts()] == ["reviewer"]


def test_non_tty_and_wrong_confirmation(tmp_path):
    make_draft(tmp_path)
    with pytest.raises(OwnerOnlyError):
        require_owner("x", confirm_token="reviewer", stdin=FakeStdin("reviewer\n", tty=False))
    with pytest.raises(OwnerOnlyError, match="did not match"):
        require_owner("x", confirm_token="reviewer", stdin=FakeStdin("nope\n"),
                      stdout=open("/dev/null", "w"))


def test_cli_approve_non_tty_refused(tmp_path):
    make_draft(tmp_path)
    # pytest's stdin is not a TTY
    assert main(["role", "approve", "reviewer", "--no-profile"]) == 3
    assert roles.list_roles() == []


def test_draft_drops_version(tmp_path):
    role = make_draft(tmp_path, version=99)
    assert role.version is None
    assert "version" not in yaml.safe_load(roles.draft_path("reviewer").read_text())
    assert owner_approve("reviewer", create_profile=False).version == 1


def test_cli_draft_and_missing(tmp_path, capsys):
    f = tmp_path / "r.yaml"
    f.write_text(yaml.safe_dump(role_data()))
    assert main(["role", "draft", str(f)]) == 0
    assert "draft saved: reviewer (inactive until the owner approves)" in capsys.readouterr().out
    assert main(["role", "diff", "ghost"]) == 4


def test_retire(tmp_path):
    make_draft(tmp_path)
    owner_approve("reviewer", create_profile=False)
    roles.retire_role("reviewer")
    assert (paths.role_history_dir("reviewer") / "v1-retired.yaml").is_file()
    with pytest.raises(NotFoundError):
        roles.load_role("reviewer")
    with pytest.raises(NotFoundError):
        roles.retire_role("reviewer")


@pytest.mark.hermes
def test_profile_created(tmp_path, hermes_home):
    make_draft(tmp_path, env_keys=["SECRET_TOKEN"], harness="hermes", model="claude-sonnet-5-5",
               provider="anthropic")
    owner_approve("reviewer", create_profile=True)
    home = tmp_path / "home" / ".hermes" / "profiles" / "orch-reviewer"
    soul = (home / "SOUL.md").read_text()
    assert "Careful and blunt." in soul and "Review the diff." in soul
    env = home / ".env"
    if env.exists():
        assert "SECRET_TOKEN" not in env.read_text()


def test_worker_preset_sonnet_from_codex(tmp_path):
    make_draft(tmp_path, access="test-only", test_commands=["pytest"])
    owner_approve("reviewer", create_profile=False)
    draft = roles.draft_worker_change("reviewer", preset="sonnet")
    assert draft.harness == "hermes" and draft.provider == "anthropic"
    assert draft.model == "claude-sonnet-5-5"
    assert "ANTHROPIC_TOKEN" in draft.env_keys
    active = roles.load_role("reviewer")
    assert draft.access == active.access == "test-only"
    assert draft.soul == active.soul and draft.instructions == active.instructions
    assert draft.test_commands == active.test_commands


def test_worker_preset_devin_from_sonnet_drops_hermes_fields(tmp_path):
    make_draft(tmp_path, harness="hermes", model="claude-sonnet-5-5", provider="anthropic",
               skills=["web"], env_keys=["ANTHROPIC_TOKEN", "OTHER_KEY"])
    owner_approve("reviewer", create_profile=False)
    draft = roles.draft_worker_change("reviewer", preset="devin")
    assert draft.harness == "devin" and draft.model == "swe-2-flash-medium"
    assert draft.provider is None and draft.skills == ()
    assert "ANTHROPIC_TOKEN" not in draft.env_keys
    assert draft.env_keys == ("OTHER_KEY",)


def test_worker_change_active_unchanged_until_approve(tmp_path):
    make_draft(tmp_path)
    owner_approve("reviewer", create_profile=False)
    roles.draft_worker_change("reviewer", harness="devin", model="m1", effort="high")
    active = roles.load_role("reviewer")
    assert active.harness == "codex" and active.version == 1
    new = owner_approve("reviewer", create_profile=False)
    assert new.version == 2 and new.harness == "devin" and new.effort == "high"


def test_worker_change_errors(tmp_path):
    with pytest.raises(NotFoundError):
        roles.draft_worker_change("ghost", preset="codex")
    make_draft(tmp_path)
    owner_approve("reviewer", create_profile=False)
    with pytest.raises(ValidationError):
        roles.draft_worker_change("reviewer", preset="nope")
    with pytest.raises(ValidationError):
        roles.draft_worker_change("reviewer", harness="devin", provider="anthropic")


def test_cli_worker_and_presets(tmp_path, capsys):
    make_draft(tmp_path)
    owner_approve("reviewer", create_profile=False)
    capsys.readouterr()
    assert main(["role", "worker", "reviewer", "--preset", "devin"]) == 0
    assert ("draft saved: reviewer uses devin/swe-2-flash-medium "
            "(approve with: orch role approve reviewer)") in capsys.readouterr().out
    assert main(["role", "worker", "reviewer", "--preset", "nope"]) == 1
    assert main(["role", "presets", "--json"]) == 0
    assert set(json.loads(capsys.readouterr().out.splitlines()[-1])) == {"codex", "devin", "sonnet"}


def test_approve_creates_profile_only_for_hermes_roles(monkeypatch, tmp_path):
    from orch import profiles
    made = []
    monkeypatch.setattr(profiles, "ensure_profile", lambda role: made.append(role.name))
    for name, harness in (("cx", "codex"), ("hx", "hermes")):
        data = {"name": name, "description": "d", "harness": harness, "access": "read-only",
                "soul": "s", "instructions": "i"}
        if harness == "hermes":
            data.update(model="claude-sonnet-5-5", provider="anthropic")
        else:
            data["model"] = "gpt-6-luna"
        roles._save_draft_data(data)
        roles.approve_draft(name)
    assert made == ["hx"]
