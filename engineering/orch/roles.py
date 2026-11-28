"""Role schema, loading and validation."""

from __future__ import annotations

import difflib
import os
import re
import shutil
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml

from orch import paths
from orch.errors import NotFoundError, ValidationError

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
ENV_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
HARNESSES = ("codex", "devin", "hermes", "command")
EFFORTS = ("low", "medium", "high", "xhigh")
ACCESS_LEVELS = ("read-only", "test-only", "write")

_KNOWN_KEYS = (
    "name", "version", "description", "harness", "model", "provider", "effort",
    "access", "soul", "instructions", "skills", "env_keys", "test_commands",
    "command", "max_attempts", "timeout_s",
)


@dataclass(frozen=True)
class Role:
    name: str
    version: int | None
    description: str
    harness: str
    model: str | None
    provider: str | None
    effort: str
    access: str
    soul: str
    instructions: str
    skills: tuple[str, ...]
    env_keys: tuple[str, ...]
    test_commands: tuple[str, ...]
    command: tuple[str, ...]
    max_attempts: int
    timeout_s: int

    @property
    def profile_name(self) -> str:
        return f"orch-{self.name}"

    def to_dict(self) -> dict:
        out: dict[str, Any] = {}
        for key in _KNOWN_KEYS:
            value = getattr(self, key)
            if value is None:
                continue
            out[key] = list(value) if isinstance(value, tuple) else value
        return out


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _str_list(data: dict, key: str, problems: list[str], item_re: re.Pattern | None = None) -> list[str]:
    """Return the list value (or []) and record problems for bad shape/items."""
    if key not in data or data[key] is None:
        return []
    value = data[key]
    if not isinstance(value, list):
        problems.append(f"{key}: must be a list of strings")
        return []
    ok = True
    for item in value:
        if not isinstance(item, str) or not item.strip():
            problems.append(f"{key}: items must be non-empty strings")
            ok = False
            break
    if ok and item_re is not None:
        for item in value:
            if not item_re.match(item):
                problems.append(f"{key}: invalid entry {item!r}")
    return value if ok else []


def validate_role_dict(
    data: object, *, expected_name: str | None = None, require_version: bool = False
) -> list[str]:
    if not isinstance(data, dict):
        return ["role must be a mapping of keys to values"]
    problems: list[str] = []

    for key in data:
        if key not in _KNOWN_KEYS:
            problems.append(f"{key}: unknown key")

    # name
    name = data.get("name")
    if not isinstance(name, str) or not name:
        problems.append("name: required string")
    elif not NAME_RE.match(name):
        problems.append("name: must match ^[a-z0-9][a-z0-9-]{1,40}$")
    elif expected_name is not None and name != expected_name:
        problems.append(f"name: {name!r} must equal file name {expected_name!r}")

    # version
    if data.get("version") is None:
        if require_version:
            problems.append("version: required (>= 1) for active roles")
    elif not _is_int(data["version"]) or data["version"] < 1:
        problems.append("version: must be an integer >= 1")

    # description
    desc = data.get("description")
    if not isinstance(desc, str) or not desc.strip():
        problems.append("description: required string")
    elif len(desc) > 200 or "\n" in desc or "\r" in desc:
        problems.append("description: must be a single line of 1..200 chars")

    # harness
    harness = data.get("harness")
    if harness not in HARNESSES:
        problems.append(f"harness: must be one of {', '.join(HARNESSES)}")
        harness = None

    # model
    model = data.get("model")
    if model is not None and (not isinstance(model, str) or not model.strip()):
        problems.append("model: must be a non-empty string")
    elif model is None and harness in ("codex", "devin", "hermes"):
        problems.append(f"model: required when harness is {harness}")

    # provider
    provider = data.get("provider")
    if provider is not None:
        if not isinstance(provider, str) or not provider.strip():
            problems.append("provider: must be a non-empty string")
        elif harness is not None and harness != "hermes":
            problems.append("provider: only allowed when harness is hermes")

    # effort
    effort = data.get("effort")
    if effort is not None and effort not in EFFORTS:
        problems.append(f"effort: must be one of {', '.join(EFFORTS)}")

    # access
    access = data.get("access")
    if access not in ACCESS_LEVELS:
        problems.append(f"access: must be one of {', '.join(ACCESS_LEVELS)}")
        access = None

    # soul / instructions
    for key in ("soul", "instructions"):
        v = data.get(key)
        if not isinstance(v, str) or not v.strip():
            problems.append(f"{key}: required non-empty string")

    # lists
    skills = _str_list(data, "skills", problems)
    if skills and harness is not None and harness != "hermes":
        problems.append("skills: only allowed when harness is hermes")
    _str_list(data, "env_keys", problems, ENV_KEY_RE)
    tests = _str_list(data, "test_commands", problems)
    # A test-only role may leave test_commands empty: each task's brief then supplies them
    # (briefs.effective_role refuses to run a test-only role that ends up with none).
    if access is not None and access != "test-only" and tests:
        problems.append("test_commands: only allowed when access is test-only")
    command = _str_list(data, "command", problems)
    if harness == "command" and not command and not any(p.startswith("command:") for p in problems):
        problems.append("command: required non-empty when harness is command")
    elif harness is not None and harness != "command" and command:
        problems.append("command: only allowed when harness is command")

    # ints
    for key, lo, hi in (("max_attempts", 1, 10), ("timeout_s", 60, 14400)):
        v = data.get(key)
        if v is not None and (not _is_int(v) or not lo <= v <= hi):
            problems.append(f"{key}: must be an integer between {lo} and {hi}")

    return problems


def role_from_dict(data: dict, **kw: Any) -> Role:
    problems = validate_role_dict(data, **kw)
    if problems:
        raise ValidationError("invalid role: " + "; ".join(problems))
    return Role(
        name=data["name"],
        version=data.get("version"),
        description=data["description"],
        harness=data["harness"],
        model=data.get("model"),
        provider=data.get("provider"),
        effort=data.get("effort") or "medium",
        access=data["access"],
        soul=data["soul"],
        instructions=data["instructions"],
        skills=tuple(data.get("skills") or ()),
        env_keys=tuple(data.get("env_keys") or ()),
        test_commands=tuple(data.get("test_commands") or ()),
        command=tuple(data.get("command") or ()),
        max_attempts=int(data.get("max_attempts") or 3),
        timeout_s=int(data.get("timeout_s") or 1800),
    )


def _read_yaml(path: Path) -> object:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ValidationError(f"invalid role: {path.name}: YAML parse error: {e}") from e
    except OSError as e:
        raise NotFoundError(f"cannot read {path}: {e}") from e


def role_problems_for_file(path: Path, *, require_version: bool = False) -> list[str]:
    try:
        data = _read_yaml(path)
    except ValidationError as e:
        return [str(e).removeprefix("invalid role: ")]
    return validate_role_dict(data, expected_name=path.stem, require_version=require_version)


def load_role_file(path: Path, *, require_version: bool = False) -> Role:
    data = _read_yaml(Path(path))
    return role_from_dict(data, expected_name=Path(path).stem, require_version=require_version)  # type: ignore[arg-type]


def load_role(name: str) -> Role:
    path = paths.roles_dir() / f"{name}.yaml"
    if not NAME_RE.match(name) or not path.is_file():
        raise NotFoundError(f"role not found: {name}")
    return load_role_file(path, require_version=True)


def list_roles() -> list[Role]:
    d = paths.roles_dir()
    if not d.is_dir():
        return []
    roles = [
        load_role_file(p, require_version=True)
        for p in d.glob("*.yaml")
        if p.is_file()
    ]
    return sorted(roles, key=lambda r: r.name)


def dump_role_yaml(role: Role) -> str:
    return yaml.safe_dump(role.to_dict(), sort_keys=False, allow_unicode=True)


# ---- drafts and approval -------------------------------------------------

def draft_path(name: str) -> Path:
    return paths.drafts_dir() / f"{name}.yaml"


def save_draft(src: Path) -> Role:
    return _save_draft_data(_read_yaml(Path(src)))


def _save_draft_data(data: object) -> Role:
    if isinstance(data, dict):
        data = {k: v for k, v in data.items() if k != "version"}
    role = role_from_dict(data)  # type: ignore[arg-type]
    dest = draft_path(role.name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(dest, dump_role_yaml(role))
    return role


def load_draft(name: str) -> Role:
    path = draft_path(name)
    if not NAME_RE.match(name) or not path.is_file():
        raise NotFoundError(f"draft not found: {name}")
    return load_role_file(path)


def list_drafts() -> list[Role]:
    d = paths.drafts_dir()
    if not d.is_dir():
        return []
    return sorted((load_role_file(p) for p in d.glob("*.yaml") if p.is_file()), key=lambda r: r.name)


def diff_draft(name: str) -> str:
    draft = load_draft(name)
    try:
        active = dump_role_yaml(load_role(name))
    except NotFoundError:
        active = ""
    return "".join(difflib.unified_diff(
        active.splitlines(keepends=True),
        dump_role_yaml(draft).splitlines(keepends=True),
        fromfile=f"active/{name}.yaml",
        tofile=f"draft/{name}.yaml",
    ))


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def approve_draft(name: str, *, create_profile: bool = True) -> Role:
    draft = load_draft(name)
    try:
        prev = load_role(name)
    except NotFoundError:
        prev = None
    active_path = paths.roles_dir() / f"{name}.yaml"
    if prev is not None:
        hist = paths.role_history_dir(name)
        hist.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(active_path, hist / f"v{prev.version}.yaml")
    role = replace(draft, version=prev.version + 1 if prev else 1)
    active_path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(active_path, dump_role_yaml(role))
    draft_path(name).unlink()
    if create_profile and role.harness == "hermes":
        # Only Hermes-harness roles run inside a Hermes profile; codex/devin/command
        # roles get a fresh per-run home, so a profile for them would be dead clutter.
        from orch.profiles import ensure_profile

        ensure_profile(role)
    return role


WORKER_PRESETS: dict[str, dict[str, Any]] = {
    "codex": {"harness": "codex", "model": "gpt-6-luna"},
    "devin": {"harness": "devin", "model": "swe-2-flash-medium"},
    "sonnet": {
        "harness": "hermes",
        "model": "claude-sonnet-5-5",
        "provider": "anthropic",
        "env_keys": ["ANTHROPIC_TOKEN"],
    },
}


def draft_worker_change(
    name: str,
    *,
    preset: str | None = None,
    harness: str | None = None,
    model: str | None = None,
    provider: str | None = None,
    effort: str | None = None,
) -> Role:
    """Draft a harness/model/effort change for an active role (needs owner approval)."""
    if preset is not None and preset not in WORKER_PRESETS:
        raise ValidationError(
            f"unknown preset: {preset!r} (choose from {', '.join(WORKER_PRESETS)})"
        )
    data = load_role(name).to_dict()
    old_harness = data["harness"]

    if preset is not None:
        spec = WORKER_PRESETS[preset]
        for key, value in spec.items():
            if key == "env_keys":
                data["env_keys"] = list(dict.fromkeys([*data.get("env_keys", []), *value]))
            else:
                data[key] = value
    for key, value in (("harness", harness), ("model", model), ("provider", provider), ("effort", effort)):
        if value is not None:
            data[key] = value

    new_harness = data.get("harness")
    if new_harness != old_harness:
        if old_harness == "hermes":
            data.pop("provider", None)
            data.pop("skills", None)
            if provider is not None:  # explicit provider on a non-hermes harness: let validation reject it
                data["provider"] = provider
            keys = [k for k in data.get("env_keys", []) if k != "ANTHROPIC_TOKEN"]
            if keys:
                data["env_keys"] = keys
            else:
                data.pop("env_keys", None)
        if old_harness == "command":
            data.pop("command", None)
    return _save_draft_data(data)


def retire_role(name: str) -> None:
    role = load_role(name)
    hist = paths.role_history_dir(name)
    hist.mkdir(parents=True, exist_ok=True)
    os.replace(paths.roles_dir() / f"{name}.yaml", hist / f"v{role.version}-retired.yaml")
