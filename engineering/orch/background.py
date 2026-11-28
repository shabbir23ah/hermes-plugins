"""Run a task's pipeline in a detached process so the UI never blocks."""

from __future__ import annotations

import fcntl
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import orch
from orch import paths, runs
from orch.errors import ValidationError

_TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")
_LOG_TAIL = 4000
_STARTUP_GRACE_S = 15  # the child takes a moment to import and take the task lock
_children: dict[str, subprocess.Popen] = {}


def check_task_id(task_id: str) -> str:
    if not isinstance(task_id, str) or not _TASK_ID_RE.match(task_id) or ".." in task_id:
        raise ValidationError(f"invalid task id: {task_id!r}")
    return task_id


def _repo_root() -> Path:
    return Path(orch.__file__).resolve().parents[1]


def _lock_held(task_id: str) -> bool:
    lock = paths.run_dir(task_id) / ".lock"
    if not lock.exists():
        return False
    with open(lock, "a") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return True
        fcntl.flock(fh, fcntl.LOCK_UN)
    return False


def _reap() -> None:
    """Collect finished children we spawned so they do not linger as zombies."""
    for tid in [t for t, p in _children.items() if p.poll() is not None]:
        del _children[tid]


def _pid_alive(pid: int) -> bool:
    _reap()
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _read_pid(task_id: str) -> int | None:
    try:
        return int((paths.run_dir(task_id) / "background.pid").read_text().strip())
    except (OSError, ValueError):
        return None


def _child_env(root: Path) -> dict[str, str]:
    env = {
        k: v for k, v in os.environ.items()
        if not k.startswith(("HERMES_SESSION", "HERMES_KANBAN_")) and k != "ORCH_WORKER"
    }
    env["PYTHONPATH"] = str(root)
    return env


def _active(task_id: str) -> bool:
    """Running = pid alive and (lock held, or the child is still starting up)."""
    pid = _read_pid(task_id)
    if pid is None or not _pid_alive(pid):
        return False
    if _lock_held(task_id):
        return True
    try:
        age = time.time() - (paths.run_dir(task_id) / "background.pid").stat().st_mtime
    except OSError:
        return False
    return age < _STARTUP_GRACE_S


def start_run(task_id: str) -> dict:
    check_task_id(task_id)
    runs.load_state(task_id)  # NotFoundError for unknown tasks
    if _lock_held(task_id) or _active(task_id):
        return {"started": False, "pid": _read_pid(task_id), "reason": "already running"}
    root = _repo_root()
    run_dir = paths.run_dir(task_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    with open(run_dir / "background.log", "ab") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "orch.cli", "task", "run", task_id],
            cwd=root, env=_child_env(root), stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
        )
    _children[task_id] = proc
    (run_dir / "background.pid").write_text(str(proc.pid), encoding="utf-8")
    return {"started": True, "pid": proc.pid, "reason": ""}


def is_active(task_id: str) -> bool:
    """Cheap check (pid/lock only, no log read) for listings."""
    check_task_id(task_id)
    return _read_pid(task_id) is not None and _active(task_id)


def run_status(task_id: str) -> dict:
    check_task_id(task_id)
    pid = _read_pid(task_id)
    running = pid is not None and _active(task_id)
    try:
        data = (paths.run_dir(task_id) / "background.log").read_bytes()
        tail = data[-_LOG_TAIL * 4:].decode("utf-8", errors="replace")[-_LOG_TAIL:]
    except OSError:
        tail = ""
    return {"running": running, "pid": pid if running else None, "log_tail": tail}
