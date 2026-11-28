"""Service layer: one function per UI action. Plain dicts in/out, raises OrchError subclasses.

Owner-only actions (approve/retire role, resume task) are gated by a typed confirmation
instead of a TTY: the UI asks the owner to type the role name / task id, and the
service checks it matches. They still refuse inside agent/worker processes.
"""

from __future__ import annotations

import os
import threading
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

import yaml

from orch import (
    accept as accept_mod,
    background,
    chain,
    gitutil,
    notify,
    paths,
    pipelines,
    policy,
    projects,
    roles,
    runner,
    runs,
    settings,
    tasks,
)
from orch.errors import OrchError, OwnerOnlyError, PreconditionError, ValidationError

_AGENT_ENV = ("ORCH_WORKER", "HERMES_KANBAN_TASK")
_STDOUT_TAIL = 2000
_config_lock = threading.Lock()


class RoleValidationError(ValidationError):
    """Role validation failure carrying every problem found."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__("invalid role: " + "; ".join(problems))


# ---- helpers -------------------------------------------------------------

def _tid(task_id: str) -> str:
    return background.check_task_id(task_id)


def _refuse_agents(action: str) -> None:
    if any(os.environ.get(k) for k in _AGENT_ENV):
        raise OwnerOnlyError(f"{action} must be done by the owner, not from a worker or agent")


def _owner_confirmed(action: str, expected: str, confirm: object) -> None:
    _refuse_agents(action)
    if not isinstance(confirm, str) or confirm != expected:
        raise OwnerOnlyError(f"{action}: confirmation did not match (type {expected!r} to confirm)")


def _tail(path: Path, limit: int) -> str:
    try:
        data = path.read_bytes()
    except OSError:
        return ""
    return data[-limit * 4:].decode("utf-8", errors="replace")[-limit:]


def _head10(state: dict) -> str:
    try:
        return gitutil.head(Path(state["worktree"]))[:10]
    except Exception:  # noqa: BLE001 - a missing worktree must not break listings
        return ""


def _tolerant(directory: Path, loader: Callable[[str], Any]) -> list[dict]:
    """Load every *.yaml in a directory; a broken file becomes {"name", "error"}."""
    if not directory.is_dir():
        return []
    out: list[dict] = []
    for p in sorted(directory.glob("*.yaml")):
        if not p.is_file():
            continue
        try:
            out.append(loader(p.stem))
        except OrchError as e:
            out.append({"name": p.stem, "error": str(e)})
    return out


def _write_validated(path: Path, data: dict, validate: Callable[[], Any]) -> Any:
    """Atomically write YAML, then run the existing loader; roll back if it rejects it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    with _config_lock:
        previous = path.read_bytes() if path.exists() else None
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
        try:
            return validate()
        except Exception:
            if previous is None:
                path.unlink(missing_ok=True)
            else:
                tmp.write_bytes(previous)
                os.replace(tmp, path)
            raise


# ---- summaries -----------------------------------------------------------

def task_summary(state: dict) -> dict:
    i = state.get("stage_index", 0)
    stages = state.get("stages", [])
    try:
        active = bool(background.is_active(state["task_id"]))
    except Exception:  # noqa: BLE001 - a listing must not fail on a pid check
        active = False
    return {
        "task_id": state["task_id"],
        "title": state.get("title", ""),
        "status": state.get("status", ""),
        "stage_index": i,
        "stage_role": stages[i] if 0 <= i < len(stages) else None,
        "stages": list(stages),
        "rework_count": state.get("rework_count", 0),
        "pending_question": state.get("pending_question"),
        "updated_at": state.get("updated_at"),
        "branch": state.get("branch"),
        "head10": _head10(state),
        "cto_resumes": state.get("cto_resumes", 0),
        "cto_resume_limit": settings.cto_resume_limit(),
        "block_kind": state.get("block_kind"),
        "run_count": len(state.get("runs", [])),
        "active": active,
    }


# ---- read ----------------------------------------------------------------

def list_projects() -> list[dict]:
    return [p.to_dict() for p in projects.list_projects()]


def list_roles() -> list[dict]:
    return _tolerant(paths.roles_dir(), lambda n: roles.load_role(n).to_dict())


def list_drafts() -> list[dict]:
    return _tolerant(paths.drafts_dir(), lambda n: roles.load_draft(n).to_dict())


def role_diff(name: str) -> dict:
    return {"name": name, "diff": roles.diff_draft(name)}


def presets() -> dict:
    return {k: dict(v) for k, v in roles.WORKER_PRESETS.items()}


def list_pipelines(project: str) -> list[dict]:
    pipelines._check_project(project)
    return _tolerant(
        paths.pipelines_dir(project), lambda n: pipelines.load_pipeline(project, n).to_dict()
    )


def get_policy(project: str) -> dict:
    return policy.load_policy(project).to_dict()


def get_notify() -> dict:
    return notify.load_config()


def get_settings() -> dict:
    return settings.load()


def overview(project: str) -> dict:
    proj = projects.get_project(project)
    return {
        "project": proj.to_dict(),
        "board": proj.board_slug,
        "tasks": [task_summary(s) for s in tasks.all_states(proj.slug)],
        "pipelines": list_pipelines(proj.slug),
        "roles": list_roles(),
        "drafts": list_drafts(),
    }


def task_detail(task_id: str) -> dict:
    _tid(task_id)
    state = runs.load_state(task_id)
    run_list = []
    for rid in state.get("runs", []):
        try:
            meta = runs.read_run(task_id, rid)
        except OrchError:
            meta = {"run_id": rid, "outcome": None}
        meta["stdout_tail"] = _tail(paths.run_dir(task_id) / rid / "stdout.log", _STDOUT_TAIL)
        run_list.append(meta)

    try:
        ok, reason = chain.chain_valid(task_id)
        stages = [asdict(v) for v in chain.chain(task_id)]
        chain_info: dict = {"valid": ok, "reason": reason, "stages": stages}
    except Exception as e:  # noqa: BLE001
        chain_info = {"valid": False, "reason": str(e), "stages": []}

    try:
        wt = Path(state["worktree"])
        violations = policy.check(
            policy.load_policy(state["project"]), wt, state["base_ref"],
            gitutil.head(wt), state["branch"],
        )
        policy_info: dict = {"violations": violations}
    except Exception as e:  # noqa: BLE001
        policy_info = {"violations": [], "error": str(e)}

    return {
        **state,
        "briefs": state.get("briefs") or {},
        "summary": task_summary(state),
        "runs": run_list,
        "chain": chain_info,
        "background": background.run_status(task_id),
        "policy": policy_info,
    }


# ---- roles ---------------------------------------------------------------

def save_role_draft(data: dict) -> dict:
    if not isinstance(data, dict):
        raise RoleValidationError(["role must be a mapping of keys to values"])
    data = {k: v for k, v in data.items() if k != "version"}
    problems = roles.validate_role_dict(data)
    if problems:
        raise RoleValidationError(problems)
    return roles._save_draft_data(data).to_dict()


def approve_role(name: str, confirm: str) -> dict:
    roles.load_draft(name)  # NotFoundError first
    _owner_confirmed(f"approve role {name}", name, confirm)
    return roles.approve_draft(name).to_dict()


def retire_role(name: str, confirm: str) -> dict:
    roles.load_role(name)
    _owner_confirmed(f"retire role {name}", name, confirm)
    roles.retire_role(name)
    return {"name": name, "retired": True}


def draft_worker(
    name: str, preset: str | None = None, harness: str | None = None, model: str | None = None,
    provider: str | None = None, effort: str | None = None,
) -> dict:
    if preset is None and harness is None:
        raise ValidationError("worker: give a preset or a harness")
    return roles.draft_worker_change(
        name, preset=preset, harness=harness, model=model, provider=provider, effort=effort,
    ).to_dict()


# ---- pipelines / projects ------------------------------------------------

def save_pipeline(project: str, name: str, stages: list[str], description: str = "") -> dict:
    if not isinstance(stages, list):
        raise ValidationError("stages: must be a list of role names")
    return pipelines.save_pipeline(project, name, list(stages), description or "").to_dict()


def ensure_board(project: str) -> dict:
    return {"project": project, "board": projects.ensure_board(project)}


# ---- tasks ---------------------------------------------------------------

def new_task(
    project: str, title: str, body: str, acceptance: list[str], pipeline: str, start: bool = True,
    briefs: dict | None = None,
) -> dict:
    if not isinstance(title, str) or not title.strip():
        raise ValidationError("title: required")
    if not isinstance(body, str):
        raise ValidationError("body: must be a string")
    if not isinstance(acceptance, list) or not all(isinstance(a, str) for a in acceptance):
        raise ValidationError("acceptance: must be a list of strings")
    if not isinstance(start, bool):
        raise ValidationError("start: must be true or false")
    if briefs is not None and not isinstance(briefs, dict):
        raise ValidationError("briefs: must be a mapping of stage role -> brief")
    state = tasks.create_task(
        title=title.strip(), body=body, acceptance=acceptance, pipeline=pipeline, project=project,
        start=start, briefs=briefs or None,
    )
    return task_summary(state)


def start_task(task_id: str) -> dict:
    _tid(task_id)
    state = runs.load_state(task_id)
    if state["status"] not in ("draft", "running"):
        raise PreconditionError(f"task is {state['status']}, not draft or running")
    return background.start_run(task_id)


_DRAFT_KEYS = ("title", "body", "acceptance", "pipeline", "briefs")


def update_draft(task_id: str, data: dict) -> dict:
    _tid(task_id)
    if not isinstance(data, dict):
        raise ValidationError("changes must be a mapping of keys to values")
    unknown = [k for k in data if k not in _DRAFT_KEYS]
    if unknown:
        raise ValidationError(f"unknown key: {', '.join(sorted(map(str, unknown)))}")
    return task_summary(tasks.update_draft(task_id, **data))


def answer(task_id: str, text: str) -> dict:
    _tid(task_id)
    if not isinstance(text, str) or not text.strip():
        raise ValidationError("text: required")
    return task_summary(runner.answer(task_id, text))


def accept(task_id: str, note: str = "") -> dict:
    return task_summary(accept_mod.accept(_tid(task_id), note=note or ""))


def reject(task_id: str, findings: list[str]) -> dict:
    if (
        not isinstance(findings, list) or not findings
        or not all(isinstance(f, str) and f.strip() for f in findings)
    ):
        raise ValidationError("findings: required non-empty list of strings")
    return task_summary(accept_mod.reject(_tid(task_id), findings))


def cancel(task_id: str, reason: str) -> dict:
    if not isinstance(reason, str) or not reason.strip():
        raise ValidationError("reason: required")
    return task_summary(accept_mod.cancel(_tid(task_id), reason))


def resume(task_id: str, confirm: str, note: str = "") -> dict:
    _tid(task_id)
    runs.load_state(task_id)
    _owner_confirmed("resume task", task_id, confirm)
    if not isinstance(note, str):
        raise ValidationError("note: must be a string")
    return task_summary(runner.resume(task_id, by="owner", note=note))


# ---- standing rules / notifications --------------------------------------

def save_policy(project: str, data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValidationError("policy must be a mapping of keys to values")
    pipelines._check_project(project)
    _write_validated(
        paths.policy_file(project), data, lambda: policy.load_policy(project)
    )
    return policy.load_policy(project).to_dict()


def save_notify(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValidationError("notify config must be a mapping of keys to values")
    _write_validated(paths.notify_file(), data, notify.load_config)
    return notify.load_config()


def save_settings(data: dict) -> dict:
    _refuse_agents("change settings")
    if not isinstance(data, dict):
        raise ValidationError("settings must be a mapping of keys to values")
    _write_validated(paths.settings_file(), data, settings.load)
    return settings.load()


__all__ = [
    "RoleValidationError", "accept", "answer", "approve_role", "cancel",
    "draft_worker", "ensure_board", "get_notify", "get_policy", "get_settings", "list_drafts",
    "list_pipelines", "list_projects", "list_roles", "new_task", "overview", "presets",
    "reject", "resume", "retire_role", "role_diff", "save_notify", "save_pipeline",
    "save_policy", "save_role_draft", "save_settings", "start_task", "task_detail", "task_summary", "update_draft",
]
