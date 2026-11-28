"""Desktop project -> its own Kanban board. Reads projects.db read-only."""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from orch import paths
from orch.errors import NotFoundError, PreconditionError
from orch.hermes import run_hermes, run_hermes_json


@dataclass(frozen=True)
class Project:
    id: str
    slug: str
    name: str
    board_slug: str | None
    primary_path: str | None
    folders: tuple[str, ...]  # primary first, then by path
    archived: bool = False

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "slug": self.slug,
            "name": self.name,
            "board_slug": self.board_slug,
            "primary_path": self.primary_path,
            "folders": list(self.folders),
        }


def _load(include_archived: bool) -> list[Project]:
    db = paths.hermes_home() / "projects.db"
    if not db.exists():
        return []
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT id, slug, name, board_slug, primary_path, archived FROM projects"
        ).fetchall()
        folders: dict[str, list[str]] = {}
        for pid, path in conn.execute(
            "SELECT project_id, path FROM project_folders ORDER BY is_primary DESC, path"
        ):
            folders.setdefault(pid, []).append(path)
    finally:
        conn.close()
    out = [
        Project(
            id=r[0], slug=r[1], name=r[2], board_slug=r[3] or None,
            primary_path=r[4] or None, folders=tuple(folders.get(r[0], ())),
            archived=bool(r[5]),
        )
        for r in rows
        if include_archived or not r[5]
    ]
    return sorted(out, key=lambda p: p.slug)


def list_projects(include_archived: bool = False) -> list[Project]:
    return _load(include_archived)


def get_project(slug_or_id: str) -> Project:
    for p in _load(True):
        if slug_or_id in (p.slug, p.id):
            return p
    raise NotFoundError(f"project not found: {slug_or_id}")


def project_for_path(path: str | Path) -> Project | None:
    target = Path(path).resolve()
    best: tuple[int, Project] | None = None
    for p in _load(False):  # sorted by slug, so strict > keeps slug tie-break
        for folder in p.folders:
            f = Path(folder).resolve()
            if target == f or f in target.parents:
                depth = len(f.parts)
                if best is None or depth > best[0]:
                    best = (depth, p)
    return best[1] if best else None


def _board_slugs() -> set[str]:
    # `hermes kanban boards list --json` returns a JSON list of dicts, each with
    # a "slug" key (plus name, default_workdir, counts, ...). A dict wrapping a
    # list is tolerated too.
    data = run_hermes_json(["kanban", "boards", "list", "--json"])
    if isinstance(data, dict):
        data = data.get("boards", [])
    return {b["slug"] for b in data if isinstance(b, dict) and "slug" in b}


def ensure_board(slug_or_id: str) -> str:
    p = get_project(slug_or_id)
    board = p.board_slug or p.slug
    if board not in _board_slugs():
        cmd = ["kanban", "boards", "create", board, "--name", p.name]
        if p.primary_path:
            cmd += ["--default-workdir", p.primary_path]
        run_hermes(cmd)
    if p.board_slug != board:
        run_hermes(["project", "bind-board", p.slug, board])
    return board


def resolve(*, project: str | None = None, cwd: str | None = None) -> Project:
    if project:
        return get_project(project)
    where = cwd or os.getcwd()
    p = project_for_path(where)
    if p is None:
        raise PreconditionError(
            f"no Desktop project owns {where}; pass --project or ask the owner "
            "which project this belongs to"
        )
    return p
