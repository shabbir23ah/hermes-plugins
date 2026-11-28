"""Hermes dashboard-plugin backend for orch: REST under /api/plugins/orch/*.

orch is not installed in the Hermes venv; the sibling file ``orch_src.txt`` holds the
absolute path of the hermes-orch repo, which is put on ``sys.path``.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

_src_file = Path(__file__).resolve().with_name("orch_src.txt")
if _src_file.is_file():
    _src = _src_file.read_text(encoding="utf-8").strip()
    if _src:
        sys.path.insert(0, _src)

try:
    from orch import errors as _errors
    from orch import service as _service
    _IMPORT_ERROR: str | None = None
except Exception as _exc:  # noqa: BLE001 - routes must still mount and report the reason
    _errors = _service = None  # type: ignore[assignment]
    _IMPORT_ERROR = f"{type(_exc).__name__}: {_exc}"

router = APIRouter()


def _err(status: int, message: str, **extra: Any) -> JSONResponse:
    return JSONResponse({"error": message, **extra}, status_code=status)


class _BadBody(Exception):
    pass


async def _body(request: Request) -> dict:
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        raise _BadBody("request body must be JSON") from None
    if not isinstance(data, dict):
        raise _BadBody("request body must be a JSON object")
    return data


def _need(data: dict, key: str, default: Any = None) -> Any:
    if default is None and key not in data:
        raise _BadBody(f"{key}: required")
    return data.get(key, default)


def _flag(data: dict, key: str, default: bool) -> bool:
    value = data.get(key, default)
    if not isinstance(value, bool):
        raise _BadBody(f"{key}: must be true or false")
    return value


async def _run(request: Request, work: Callable[[], Any]) -> JSONResponse:
    profile = request.query_params.get("profile") or ""
    if profile.startswith("orch-"):
        return _err(409, "role profile")
    if _service is None:
        return _err(503, f"orch not installed: {_IMPORT_ERROR}")
    try:
        result = await run_in_threadpool(work)
    except _errors.OrchError as e:
        if isinstance(e, _errors.NotFoundError):
            status = 404
        elif isinstance(e, _errors.OwnerOnlyError):
            status = 403
        else:
            status = 400
        extra: dict[str, Any] = {"code": e.code}
        problems = getattr(e, "problems", None)
        if problems:
            extra["problems"] = list(problems)
        return _err(status, str(e), **extra)
    except _BadBody as e:
        return _err(400, str(e), code=1)
    except Exception as e:  # noqa: BLE001
        return _err(500, f"{type(e).__name__}: {e}")
    return JSONResponse(result)


async def _with_body(request: Request, make: Callable[[dict], Callable[[], Any]]) -> JSONResponse:
    """Parse the JSON body, build the work closure from it, run it."""
    try:
        data = await _body(request)
        work = make(data)
    except _BadBody as e:
        profile = request.query_params.get("profile") or ""
        if profile.startswith("orch-"):
            return _err(409, "role profile")
        if _service is None:
            return _err(503, f"orch not installed: {_IMPORT_ERROR}")
        return _err(400, str(e), code=1)
    return await _run(request, work)


# ---- reads -----------------------------------------------------------------

@router.get("/projects")
async def projects(request: Request):
    return await _run(request, lambda: _service.list_projects())


@router.get("/overview")
async def overview(request: Request, project: str = ""):
    return await _run(request, lambda: _service.overview(project))


@router.get("/tasks/{task_id}")
async def task_detail(request: Request, task_id: str):
    return await _run(request, lambda: _service.task_detail(task_id))


@router.get("/roles")
async def roles(request: Request):
    return await _run(request, lambda: _service.list_roles())


@router.get("/roles/drafts")
async def role_drafts(request: Request):
    return await _run(request, lambda: _service.list_drafts())


@router.get("/roles/presets")
async def role_presets(request: Request):
    return await _run(request, lambda: _service.presets())


@router.get("/roles/{name}/diff")
async def role_diff(request: Request, name: str):
    return await _run(request, lambda: _service.role_diff(name))


@router.get("/pipelines")
async def pipelines(request: Request, project: str = ""):
    return await _run(request, lambda: _service.list_pipelines(project))


@router.get("/policy")
async def get_policy(request: Request, project: str = ""):
    return await _run(request, lambda: _service.get_policy(project))


@router.get("/notify")
async def get_notify(request: Request):
    return await _run(request, lambda: _service.get_notify())


@router.get("/settings")
async def get_settings(request: Request):
    return await _run(request, lambda: _service.get_settings())


# ---- tasks -----------------------------------------------------------------

@router.post("/tasks")
async def new_task(request: Request):
    return await _with_body(request, lambda d: lambda: _service.new_task(
        _need(d, "project"), _need(d, "title"), _need(d, "body", ""),
        _need(d, "acceptance", []), _need(d, "pipeline"), _flag(d, "start", True),
        d.get("briefs"),
    ))


@router.post("/tasks/{task_id}/edit")
async def edit_task(request: Request, task_id: str):
    return await _with_body(request, lambda d: lambda: _service.update_draft(task_id, _need(d, "changes")))


@router.post("/tasks/{task_id}/start")
async def start_task(request: Request, task_id: str):
    return await _run(request, lambda: _service.start_task(task_id))


@router.post("/tasks/{task_id}/answer")
async def answer(request: Request, task_id: str):
    return await _with_body(request, lambda d: lambda: _service.answer(task_id, _need(d, "text")))


@router.post("/tasks/{task_id}/accept")
async def accept(request: Request, task_id: str):
    return await _with_body(request, lambda d: lambda: _service.accept(task_id, _need(d, "note", "")))


@router.post("/tasks/{task_id}/reject")
async def reject(request: Request, task_id: str):
    return await _with_body(request, lambda d: lambda: _service.reject(task_id, _need(d, "findings")))


@router.post("/tasks/{task_id}/cancel")
async def cancel(request: Request, task_id: str):
    return await _with_body(request, lambda d: lambda: _service.cancel(task_id, _need(d, "reason")))


@router.post("/tasks/{task_id}/resume")
async def resume(request: Request, task_id: str):
    return await _with_body(request, lambda d: lambda: _service.resume(
        task_id, _need(d, "confirm"), _need(d, "note", "")))


# ---- roles -----------------------------------------------------------------

@router.post("/roles/drafts")
async def save_role_draft(request: Request):
    return await _with_body(request, lambda d: lambda: _service.save_role_draft(_need(d, "role")))


@router.post("/roles/{name}/approve")
async def approve_role(request: Request, name: str):
    return await _with_body(request, lambda d: lambda: _service.approve_role(name, _need(d, "confirm")))


@router.post("/roles/{name}/retire")
async def retire_role(request: Request, name: str):
    return await _with_body(request, lambda d: lambda: _service.retire_role(name, _need(d, "confirm")))


@router.post("/roles/{name}/worker")
async def draft_worker(request: Request, name: str):
    return await _with_body(request, lambda d: lambda: _service.draft_worker(
        name, preset=d.get("preset"), harness=d.get("harness"), model=d.get("model"),
        provider=d.get("provider"), effort=d.get("effort"),
    ))


# ---- pipelines / projects / settings -----------------------------------------

@router.post("/pipelines")
async def save_pipeline(request: Request):
    return await _with_body(request, lambda d: lambda: _service.save_pipeline(
        _need(d, "project"), _need(d, "name"), _need(d, "stages"), _need(d, "description", ""),
    ))


@router.post("/projects/{slug}/board")
async def ensure_board(request: Request, slug: str):
    return await _run(request, lambda: _service.ensure_board(slug))


@router.post("/policy")
async def save_policy(request: Request):
    return await _with_body(request, lambda d: lambda: _service.save_policy(
        _need(d, "project"), _need(d, "policy"),
    ))


@router.post("/notify")
async def save_notify(request: Request):
    return await _with_body(request, lambda d: lambda: _service.save_notify(_need(d, "config")))


@router.post("/settings")
async def save_settings(request: Request):
    return await _with_body(request, lambda d: lambda: _service.save_settings(_need(d, "settings")))
