"""Hermes profile creation for roles. Writes SOUL.md only; never secrets or config."""

from __future__ import annotations

from pathlib import Path

from orch import paths
from orch.hermes import run_hermes
from orch.roles import Role


def ensure_profile(role: Role) -> Path:
    home = paths.profiles_root() / role.profile_name
    if not home.exists():
        run_hermes([
            "profile", "create", role.profile_name,
            "--no-alias", "--no-skills", "--description", role.description,
        ])
    else:
        run_hermes(["profile", "describe", role.profile_name, "--text", role.description])
    (home / "SOUL.md").write_text(
        "# Soul\n\n" + role.soul.strip() + "\n\n# Instructions\n\n"
        + role.instructions.strip() + "\n",
        encoding="utf-8",
    )
    return home
