"""Owner standing rules: per-project policy checks on a task's changes."""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from orch import gitutil, paths
from orch.errors import ValidationError
from orch.pipelines import _check_project

MANIFEST_VERSION_RE = re.compile(r"""['"]version['"]\s*:\s*['"]([^'"]+)['"]""")
_KNOWN_KEYS = (
    "forbid_paths", "forbid_manifest_version_change", "protected_branches", "max_changed_files",
)
_DEFAULT_PROTECTED = ("main", "master")


@dataclass(frozen=True)
class Policy:
    forbid_paths: tuple[str, ...] = ()
    forbid_manifest_version_change: bool = False
    protected_branches: tuple[str, ...] = _DEFAULT_PROTECTED
    max_changed_files: int | None = None

    def to_dict(self) -> dict:
        return {
            "forbid_paths": list(self.forbid_paths),
            "forbid_manifest_version_change": self.forbid_manifest_version_change,
            "protected_branches": list(self.protected_branches),
            "max_changed_files": self.max_changed_files,
        }


def _str_list(data: dict, key: str, default: tuple[str, ...]) -> tuple[str, ...]:
    if key not in data:
        return default
    value = data[key]
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ValidationError(f"policy: {key} must be a list of non-empty strings")
    return tuple(value)


def load_policy(project: str) -> Policy:
    _check_project(project)
    path = paths.policy_file(project)
    if not path.exists():
        return Policy()
    try:
        data = yaml.safe_load(path.read_text())
    except (yaml.YAMLError, OSError) as exc:
        raise ValidationError(f"policy file {path} is not valid YAML: {exc}") from None
    if data is None:
        return Policy()
    if not isinstance(data, dict):
        raise ValidationError(f"policy file {path} must be a mapping of keys to values")
    for key in data:
        if key not in _KNOWN_KEYS:
            raise ValidationError(f"policy: {key}: unknown key")

    manifest = data.get("forbid_manifest_version_change", False)
    if not isinstance(manifest, bool):
        raise ValidationError("policy: forbid_manifest_version_change must be true or false")
    max_files = data.get("max_changed_files")
    if max_files is not None and (
        isinstance(max_files, bool) or not isinstance(max_files, int) or max_files < 0
    ):
        raise ValidationError("policy: max_changed_files must be a non-negative integer")
    return Policy(
        forbid_paths=_str_list(data, "forbid_paths", ()),
        forbid_manifest_version_change=manifest,
        protected_branches=_str_list(data, "protected_branches", _DEFAULT_PROTECTED),
        max_changed_files=max_files,
    )


def _manifest_version(text: str | None) -> str | None:
    if text is None:
        return None
    m = MANIFEST_VERSION_RE.search(text)
    return m.group(1) if m else None


def check(policy: Policy, repo: Path, base: str, head: str, branch: str) -> list[str]:
    violations: list[str] = []
    if branch in policy.protected_branches:
        violations.append(f"task branch {branch} is protected")

    changed = gitutil.changed_files(repo, base, head)
    for f in changed:
        for g in policy.forbid_paths:
            if fnmatch.fnmatch(f, g) or fnmatch.fnmatch("/" + f, g):
                violations.append(f"forbidden path changed: {f} (rule {g})")
                break

    if policy.forbid_manifest_version_change:
        for f in changed:
            if f.rsplit("/", 1)[-1] != "__manifest__.py":
                continue
            old = _manifest_version(gitutil.file_at(repo, base, f))
            new = _manifest_version(gitutil.file_at(repo, head, f))
            if old != new:
                violations.append(f"manifest version changed in {f}: {old} -> {new}")

    if policy.max_changed_files is not None and len(changed) > policy.max_changed_files:
        violations.append(
            f"too many changed files: {len(changed)} > {policy.max_changed_files}"
        )
    return violations
