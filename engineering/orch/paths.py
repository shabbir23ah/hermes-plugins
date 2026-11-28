"""All filesystem locations. Functions never create anything."""

from __future__ import annotations

import os
from pathlib import Path


def orch_home() -> Path:
    env = os.environ.get("ORCH_HOME")
    if env:
        return Path(env)
    return Path.home() / ".hermes" / "orch"


def notify_file() -> Path:
    return orch_home() / "notify.yaml"


def settings_file() -> Path:
    return orch_home() / "settings.yaml"


def roles_dir() -> Path:
    return orch_home() / "roles"


def drafts_dir() -> Path:
    return orch_home() / "roles" / "drafts"


def role_history_dir(name: str) -> Path:
    return orch_home() / "roles" / "history" / name


def project_dir(slug: str) -> Path:
    return orch_home() / "projects" / slug


def pipelines_dir(slug: str) -> Path:
    return project_dir(slug) / "pipelines"


def policy_file(slug: str) -> Path:
    return project_dir(slug) / "policy.yaml"


def runs_dir() -> Path:
    return orch_home() / "runs"


def run_dir(task_id: str) -> Path:
    return runs_dir() / task_id


def hermes_home() -> Path:
    env = os.environ.get("HERMES_HOME")
    if env:
        return Path(env)
    return Path.home() / ".hermes"


def profiles_root() -> Path:
    return Path.home() / ".hermes" / "profiles"
