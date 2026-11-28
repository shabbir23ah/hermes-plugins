"""OS-enforced access levels, clean worker environment and push blocking."""

from __future__ import annotations

import difflib
import json
import os
import subprocess
import sys
from pathlib import Path

from orch import paths
from orch.errors import OrchError, PreconditionError
from orch.roles import Role

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
BASE_ENV_KEYS = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "SHELL")


class AccessViolation(OrchError):
    code = 5


def owner_secrets(path: Path | None = None) -> dict[str, str]:
    """Parse KEY=VALUE lines from the owner's Hermes .env. Values are never logged."""
    env_file = path if path is not None else paths.hermes_home() / ".env"
    out: dict[str, str] = {}
    try:
        text = env_file.read_text()
    except OSError:
        return out
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            out[key] = value
    return out


def push_block_env() -> dict[str, str]:
    return {
        "GIT_CONFIG_COUNT": "2",
        "GIT_CONFIG_KEY_0": "url.orch-push-blocked://.pushInsteadOf",
        "GIT_CONFIG_VALUE_0": "",
        "GIT_CONFIG_KEY_1": "core.hooksPath",
        "GIT_CONFIG_VALUE_1": "/dev/null",
    }


def clean_env(
    role: Role, *, worker_home: Path, tmp_dir: Path, extra: dict[str, str] | None = None
) -> dict[str, str]:
    env: dict[str, str] = {}
    for key in BASE_ENV_KEYS:
        if key in os.environ:
            env[key] = os.environ[key]
    env["TMPDIR"] = str(tmp_dir) + "/"
    env["ORCH_WORKER"] = "1"
    env["TERM"] = "dumb"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPYCACHEPREFIX"] = str(tmp_dir / "pycache")
    secrets: dict[str, str] | None = None
    for key in role.env_keys:
        if key in os.environ:
            env[key] = os.environ[key]
            continue
        if secrets is None:
            secrets = owner_secrets()
        if key not in secrets:
            raise PreconditionError(f"role {role.name} needs env key {key} which is not set")
        env[key] = secrets[key]
    if role.harness == "hermes":
        env["HERMES_HOME"] = str(worker_home)
    elif role.harness == "codex" and "CODEX_HOME" in os.environ:
        env["CODEX_HOME"] = os.environ["CODEX_HOME"]
    env.update(push_block_env())
    if extra:
        env.update(extra)
    return env


def devin_dirs() -> list[Path]:
    home = Path.home()
    return [home / ".devin", home / ".config" / "devin", home / ".local" / "share" / "devin"]


def write_allowlist(role: Role, *, worktree: Path, worker_home: Path, tmp_dir: Path) -> list[Path]:
    allowed = [tmp_dir, worker_home, Path.home() / ".cache"]
    if role.access in ("write", "test-only"):
        allowed.append(worktree)
    if role.harness == "codex":
        allowed.append(Path.home() / ".codex")
    out = {p.resolve() for p in allowed}
    if role.harness == "devin":
        for d in devin_dirs():
            out.add(d.resolve())  # sandbox-exec matches the real path
            if d.is_symlink():
                out.add(d.absolute())
    return sorted(out)


def _esc(p: Path) -> str:
    return str(p).replace("\\", "\\\\").replace('"', '\\"')


def sandbox_profile(allow: list[Path]) -> str:
    items = [f'(subpath "{_esc(p)}")' for p in allow]
    items += ['(literal "/dev/null")', '(literal "/dev/tty")', '(subpath "/dev/fd")']
    return f"(version 1)(allow default)(deny file-write* (require-not (require-any {' '.join(items)})))"


def wrap_argv(role: Role, *, worktree: Path, worker_home: Path, tmp_dir: Path) -> list[str]:
    allow = write_allowlist(role, worktree=worktree, worker_home=worker_home, tmp_dir=tmp_dir)
    return [SANDBOX_EXEC, "-p", sandbox_profile(allow)]


def ensure_enforceable(role: Role) -> None:
    if sys.platform != "darwin" or not os.access(SANDBOX_EXEC, os.X_OK):
        raise PreconditionError(
            "cannot enforce access level on this machine; refusing to run role " + role.name
        )
    if role.harness == "devin" and not (Path.home() / ".config" / "devin" / "api_key").exists():
        raise PreconditionError(
            "devin is not logged in for this user (missing ~/.config/devin/api_key); "
            "run `devin auth login` once"
        )


def _git(worktree: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=worktree, capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        raise PreconditionError(f"git {' '.join(args)} failed in {worktree}: {proc.stderr.strip()}")
    return proc.stdout


def _state(worktree: Path) -> dict[str, str]:
    return {
        "status": _git(worktree, "status", "--porcelain=v1", "--untracked-files=all"),
        "head": _git(worktree, "rev-parse", "HEAD").strip(),
        "branch": _git(worktree, "rev-parse", "--abbrev-ref", "HEAD").strip(),
    }


def snapshot(worktree: Path) -> str:
    return json.dumps(_state(worktree))


def check_after(role: Role, worktree: Path, before: str, head_before: str) -> list[str]:
    """Return access violations since `before` (empty list = ok)."""
    old = json.loads(before)
    new = _state(worktree)
    problems: list[str] = []
    head_was = head_before or old.get("head", "")
    if role.access in ("read-only", "test-only"):
        if new["status"] != old["status"]:
            diff = list(
                difflib.unified_diff(
                    old["status"].splitlines(), new["status"].splitlines(), lineterm="", n=0
                )
            )
            diff = [d for d in diff if not d.startswith(("---", "+++", "@@"))]
            problems.append(
                f"files changed by a {role.access} role: " + "\n".join(diff[:20])
            )
        if new["head"] != head_was:
            problems.append(f"HEAD moved from {head_was} to {new['head']}")
    else:
        if new["head"] != head_was:
            problems.append("write role must not commit (HEAD moved)")
        if new["branch"] != old.get("branch"):
            problems.append(f"branch changed from {old.get('branch')} to {new['branch']}")
    return problems
