"""Per-project pipelines and project context."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from orch import paths, roles
from orch.errors import NotFoundError, ValidationError

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_KNOWN_KEYS = ("name", "description", "stages")
MAX_STAGES = 8


@dataclass(frozen=True)
class Pipeline:
    project: str
    name: str
    description: str
    stages: tuple[str, ...]

    def to_dict(self) -> dict:
        return {
            "project": self.project,
            "name": self.name,
            "description": self.description,
            "stages": list(self.stages),
        }


def _check_project(project: str) -> None:
    if not isinstance(project, str) or not PROJECT_RE.match(project):
        raise ValidationError(f"invalid project slug: {project!r} (must match ^[a-z0-9][a-z0-9_-]{{0,63}}$)")


def _check_name(name: str) -> None:
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise ValidationError(f"invalid pipeline name: {name!r} (must match ^[a-z0-9][a-z0-9-]{{1,40}}$)")


def _path(project: str, name: str) -> Path:
    return paths.pipelines_dir(project) / f"{name}.yaml"


def validate_pipeline_dict(data: object, *, expected_name: str | None = None) -> list[str]:
    if not isinstance(data, dict):
        return ["pipeline must be a mapping of keys to values"]
    problems: list[str] = []

    for key in data:
        if key not in _KNOWN_KEYS:
            problems.append(f"{key}: unknown key")

    name = data.get("name")
    if not isinstance(name, str) or not name:
        problems.append("name: required string")
    elif not NAME_RE.match(name):
        problems.append("name: must match ^[a-z0-9][a-z0-9-]{1,40}$")
    elif expected_name is not None and name != expected_name:
        problems.append(f"name: {name!r} must equal file name {expected_name!r}")

    desc = data.get("description")
    if desc is not None and (not isinstance(desc, str) or len(desc) > 200):
        problems.append("description: must be a string of at most 200 chars")

    stages = data.get("stages")
    if not isinstance(stages, list) or not stages:
        problems.append("stages: required non-empty list of role names")
        return problems
    if len(stages) > MAX_STAGES:
        problems.append(f"stages: at most {MAX_STAGES} stages")
    seen: set[str] = set()
    for i, stage in enumerate(stages):
        if not isinstance(stage, str) or not stage:
            problems.append(f"stages[{i}]: must be a role name string")
            continue
        if stage in seen:
            problems.append(f"stages[{i}]: duplicate stage: {stage}")
            continue
        seen.add(stage)
        try:
            role = roles.load_role(stage)
        except NotFoundError:
            problems.append(f"stages[{i}]: role not found: {stage}")
            continue
        except ValidationError as e:
            problems.append(f"stages[{i}]: role invalid: {stage}: {e}")
            continue
        if i == 0 and role.access != "write":
            problems.append(f"stages[0]: role {stage} must have access write (has {role.access})")
        elif i > 0 and role.access == "write":
            problems.append(f"stages[{i}]: role {stage} must not have access write")
    return problems


def _read(path: Path) -> object:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ValidationError(f"invalid pipeline: {path.name}: YAML parse error: {e}") from e
    except OSError as e:
        raise NotFoundError(f"cannot read {path}: {e}") from e


def pipeline_problems(project: str, name: str) -> list[str]:
    """Problems for an existing pipeline file. NotFoundError if absent."""
    _check_project(project)
    path = _path(project, name)
    if not NAME_RE.match(name) or not path.is_file():
        raise NotFoundError(f"pipeline not found: {project}/{name}")
    try:
        data = _read(path)
    except ValidationError as e:
        return [str(e).removeprefix("invalid pipeline: ")]
    return validate_pipeline_dict(data, expected_name=name)


def _build(project: str, data: dict) -> Pipeline:
    return Pipeline(
        project=project,
        name=data["name"],
        description=data.get("description") or "",
        stages=tuple(data["stages"]),
    )


def load_pipeline(project: str, name: str) -> Pipeline:
    _check_project(project)
    path = _path(project, name)
    if not isinstance(name, str) or not NAME_RE.match(name) or not path.is_file():
        raise NotFoundError(f"pipeline not found: {project}/{name}")
    data = _read(path)
    problems = validate_pipeline_dict(data, expected_name=name)
    if problems:
        raise ValidationError(f"invalid pipeline {project}/{name}: " + "; ".join(problems))
    return _build(project, data)  # type: ignore[arg-type]


def list_pipelines(project: str) -> list[Pipeline]:
    _check_project(project)
    d = paths.pipelines_dir(project)
    if not d.is_dir():
        return []
    return [load_pipeline(project, p.stem) for p in sorted(d.glob("*.yaml")) if p.is_file()]


def save_pipeline(project: str, name: str, stages: list[str], description: str = "") -> Pipeline:
    _check_project(project)
    _check_name(name)
    data: dict[str, Any] = {"name": name}
    if description:
        data["description"] = description
    data["stages"] = list(stages)
    problems = validate_pipeline_dict(data, expected_name=name)
    if problems:
        raise ValidationError("invalid pipeline: " + "; ".join(problems))
    dest = _path(project, name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    os.replace(tmp, dest)
    return _build(project, data)


def project_context(project: str) -> str:
    _check_project(project)
    path = paths.project_dir(project) / "context.md"
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")
