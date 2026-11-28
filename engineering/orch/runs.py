"""Durable task state and run records (JSON files, atomic writes)."""

from __future__ import annotations

import fcntl
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from orch import paths
from orch.errors import NotFoundError, PreconditionError
from orch.roles import Role


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=False), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path, what: str) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise NotFoundError(what) from None


def _state_path(task_id: str) -> Path:
    return paths.run_dir(task_id) / "state.json"


def load_state(task_id: str) -> dict:
    return _read_json(_state_path(task_id), f"task not found: {task_id}")


def save_state(state: dict) -> None:
    state["updated_at"] = int(time.time())
    _write_json(_state_path(state["task_id"]), state)


def new_run(task_id: str, role: Role, stage_index: int) -> Path:
    state = load_state(task_id)
    run_id = f"{len(state['runs']) + 1:03d}-{role.name}"
    d = paths.run_dir(task_id) / run_id
    d.mkdir(parents=True, exist_ok=True)
    state["runs"].append(run_id)
    save_state(state)
    _write_json(d / "meta.json", {
        "run_id": run_id,
        "stage_index": stage_index,
        "role": role.name,
        "role_version": role.version,
        "harness": role.harness,
        "access": role.access,
        "started_at": int(time.time()),
        "finished_at": None,
        "outcome": None,
    })
    return d


def read_run(task_id: str, run_id: str) -> dict:
    return _read_json(paths.run_dir(task_id) / run_id / "meta.json", f"run not found: {task_id}/{run_id}")


def finish_run(task_id: str, run_id: str, **fields: Any) -> dict:
    meta = read_run(task_id, run_id)
    meta.update(fields)
    meta["finished_at"] = int(time.time())
    _write_json(paths.run_dir(task_id) / run_id / "meta.json", meta)
    return meta


@contextmanager
def task_lock(task_id: str) -> Iterator[None]:
    d = paths.run_dir(task_id)
    d.mkdir(parents=True, exist_ok=True)
    fh = open(d / ".lock", "w")
    try:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise PreconditionError("task is already running") from None
        yield
    finally:
        fh.close()  # closing releases the flock
