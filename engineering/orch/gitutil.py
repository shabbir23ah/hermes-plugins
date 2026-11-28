"""Small git helpers. Every call blocks pushes via the sandbox env."""

from __future__ import annotations

import fnmatch
import os
import subprocess
from pathlib import Path

from orch.errors import PreconditionError
from orch.sandbox import push_block_env


def _run(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, **push_block_env()}
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), *args],
            text=True, capture_output=True, env=env,
        )
    except FileNotFoundError:
        raise PreconditionError("git not found") from None
    if check and proc.returncode != 0:
        msg = proc.stderr.strip() or proc.stdout.strip()
        raise PreconditionError(f"git {' '.join(args[:2])} failed in {repo}: {msg}"[:500])
    return proc


def head(repo: Path) -> str:
    return _run(repo, "rev-parse", "HEAD").stdout.strip()


def branch(repo: Path) -> str:
    return _run(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


def is_dirty(repo: Path) -> bool:
    return bool(_run(repo, "status", "--porcelain").stdout.strip())


JUNK_GLOBS = (
    "__pycache__/*", "*/__pycache__/*", "*.pyc", "*.pyo",
    ".pytest_cache/*", "*/.pytest_cache/*", ".DS_Store", "*/.DS_Store",
)


def is_junk(path: str) -> bool:
    return any(fnmatch.fnmatch(path, g) for g in JUNK_GLOBS)


def commit_all(repo: Path, message: str) -> str:
    _run(repo, "add", "-A")
    added = _run(repo, "diff", "--cached", "--name-only", "--diff-filter=A", "-z").stdout
    junk = [p for p in added.split("\0") if p and is_junk(p)]
    if junk:
        _run(repo, "rm", "--cached", "-q", "--ignore-unmatch", "--", *junk)
    if _run(repo, "diff", "--cached", "--quiet", check=False).returncode == 0:
        return head(repo)
    _run(repo, "-c", "user.name=orch", "-c", "user.email=orch@localhost",
         "commit", "-q", "-m", message)
    return head(repo)


def diff(repo: Path, base: str, head: str) -> str:
    return _run(repo, "diff", f"{base}..{head}").stdout


def diff_stat(repo: Path, base: str, head: str) -> str:
    return _run(repo, "diff", "--stat", f"{base}..{head}").stdout


def changed_files(repo: Path, base: str, head: str) -> list[str]:
    out = _run(repo, "diff", "--name-only", f"{base}..{head}").stdout
    return [line for line in out.splitlines() if line]


def file_at(repo: Path, rev: str, path: str) -> str | None:
    proc = _run(repo, "show", f"{rev}:{path}", check=False)
    return proc.stdout if proc.returncode == 0 else None
