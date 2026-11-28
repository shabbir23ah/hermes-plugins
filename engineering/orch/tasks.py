"""Task creation: one Kanban card per feature, claimed into a git worktree."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

from orch import briefs as briefs_mod
from orch import gitutil, paths, pipelines, projects, roles, runs
from orch.errors import NotFoundError, PreconditionError, ValidationError
from orch.hermes import run_hermes, run_hermes_json


def _is_git_repo(path: Path) -> bool:
    try:
        gitutil.head(path)
    except PreconditionError:
        return False
    return True


def _roles_by_name(stages: list[str]) -> dict:
    out = {}
    for name in stages:
        try:
            out[name] = roles.load_role(name)
        except (NotFoundError, ValidationError):
            pass
    return out


def create_task(
    *,
    title: str,
    body: str,
    acceptance: list[str],
    pipeline: str,
    project: str | None = None,
    cwd: str | None = None,
    start: bool = True,
    briefs: dict | None = None,
) -> dict:
    proj = projects.resolve(project=project, cwd=cwd)
    board = projects.ensure_board(proj.slug)
    pl = pipelines.load_pipeline(proj.slug, pipeline)
    if not proj.primary_path or not Path(proj.primary_path).is_dir() or not _is_git_repo(Path(proj.primary_path)):
        raise PreconditionError(f"project {proj.slug} primary path is not a git repo: {proj.primary_path}")

    stages = list(pl.stages)
    if briefs:  # fail before the card exists (files are re-read at the worktree's base later)
        briefs_mod.resolve_briefs(
            briefs, repo_dir=Path(proj.primary_path), ref=gitutil.head(Path(proj.primary_path)),
            stages=stages, roles_by_name=_roles_by_name(stages),
        )
    chain = " -> ".join(stages)
    body_text = body
    if acceptance:
        body_text += "\n\nAcceptance:\n" + "\n".join(f"- {a}" for a in acceptance)
    body_text += f"\n\nPipeline: {pipeline} ({chain})\nManaged by orch."
    key = "orch:" + hashlib.sha256(f"{proj.slug}|{pipeline}|{title}|{body}".encode()).hexdigest()[:24]

    card = run_hermes_json(
        ["create", title, "--body", body_text, "--project", proj.slug,
         "--workspace", "worktree", "--idempotency-key", key, "--json"],
        board=board,
    )
    task_id = card["id"]

    # Idempotent re-run: the card was already created, claimed and recorded.
    try:
        return runs.load_state(task_id)
    except NotFoundError:
        pass

    claimed = run_hermes(["claim", task_id, "--ttl", "604800"], board=board)
    worktree = ""
    for line in claimed.stdout.splitlines():
        if line.startswith("Workspace: "):
            worktree = line[len("Workspace: "):].strip()
            break
    if not worktree or not Path(worktree).is_dir():
        raise PreconditionError(f"claim did not yield a worktree directory (got {worktree!r})")

    base_ref = gitutil.head(Path(worktree))
    resolved = briefs_mod.resolve_briefs(
        briefs, repo_dir=Path(worktree), ref=base_ref, stages=stages, roles_by_name=_roles_by_name(stages),
    ) if briefs else {}
    branch = gitutil.branch(Path(worktree))
    now = int(time.time())
    state = {
        "task_id": task_id, "board": board, "project": proj.slug, "pipeline": pipeline,
        "stages": stages, "title": title, "body": body, "acceptance": list(acceptance),
        "spec_version": 1, "repo": proj.primary_path, "worktree": worktree, "branch": branch,
        "base_ref": base_ref, "briefs": resolved, "status": "running" if start else "draft",
        "stage_index": 0,
        "attempts": {role: 0 for role in stages}, "rework_count": 0,
        "pending_question": None, "answers": [], "last_findings": [], "runs": [],
        "accepted": None, "created_at": now, "updated_at": now,
    }
    runs.save_state(state)
    run_hermes(
        ["comment", task_id,
         f"[orch] created: pipeline {pipeline} = {chain}; base {base_ref[:10]}"
         + ("" if start else " (draft)")],
        board=board,
    )
    return state


def update_draft(
    task_id: str,
    *,
    title: str | None = None,
    body: str | None = None,
    acceptance: list[str] | None = None,
    pipeline: str | None = None,
    briefs: dict | None = None,
) -> dict:
    """Edit a task that has not started yet."""
    with runs.task_lock(task_id):
        state = runs.load_state(task_id)
        if state.get("status") != "draft":
            raise PreconditionError("only drafts can be edited")
        if title is not None:
            if not isinstance(title, str) or not title.strip():
                raise ValidationError("title: required")
            state["title"] = title.strip()
        if body is not None:
            if not isinstance(body, str):
                raise ValidationError("body: must be a string")
            state["body"] = body
        if acceptance is not None:
            if not isinstance(acceptance, list) or not all(isinstance(a, str) for a in acceptance):
                raise ValidationError("acceptance: must be a list of strings")
            state["acceptance"] = list(acceptance)
        if pipeline is not None:
            pl = pipelines.load_pipeline(state["project"], pipeline)
            state["pipeline"] = pipeline
            state["stages"] = list(pl.stages)
            state["attempts"] = {role: 0 for role in pl.stages}
            state["stage_index"] = 0
            state["briefs"] = {r: b for r, b in (state.get("briefs") or {}).items() if r in pl.stages}
        if briefs is not None:
            state["briefs"] = briefs_mod.resolve_briefs(
                briefs, repo_dir=Path(state["worktree"]), ref=state["base_ref"],
                stages=state["stages"], roles_by_name=_roles_by_name(state["stages"]),
            )
        state["updated_at"] = int(time.time())
        runs.save_state(state)
        run_hermes(["comment", task_id, "[orch] draft edited"], board=state["board"])
        return state


def all_states(project: str | None = None) -> list[dict]:
    out = []
    root = paths.runs_dir()
    if root.is_dir():
        for d in root.iterdir():
            if not (d / "state.json").is_file():
                continue
            state = runs.load_state(d.name)
            if project is None or state.get("project") == project:
                out.append(state)
    return sorted(out, key=lambda s: (s.get("created_at", 0), s["task_id"]))
