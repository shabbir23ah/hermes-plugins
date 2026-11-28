"""Per-task stage briefs: what each stage of a task's pipeline must do.

Roles are general experts. A task carries one optional brief per stage: free text or a
markdown file in the project repo (read at the task's base commit), plus, for test-only
stages, the exact test commands. Briefs are resolved once and stored in ``state["briefs"]``.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from orch import gitutil
from orch.errors import ValidationError
from orch.roles import Role

TEXT_MAX = 20_000
RESOLVED_MAX = 40_000
TEST_COMMANDS_MAX = 20
_INNER_KEYS = ("text", "file", "test_commands")
_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
_FENCE_RE = re.compile(r"^ {0,3}(```|~~~)")


def slugify(heading: str) -> str:
    return re.sub(r"[^a-z0-9-]", "", heading.strip().lower().replace(" ", "-"))


def _check_file(role: str, value: Any) -> tuple[str, str | None]:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{role}: file must be a non-empty string")
    path, sep, anchor = value.strip().partition("#")
    if sep and not anchor:
        raise ValidationError(f"{role}: file anchor after '#' is empty")
    if (
        not path or path.startswith("/") or "\\" in path or "\0" in path
        or any(seg in ("", "..") for seg in path.split("/"))
    ):
        raise ValidationError(f"{role}: file must be a relative path inside the repo (no '..'): {path!r}")
    if not path.endswith(".md"):
        raise ValidationError(f"{role}: file must be a markdown file ending in .md: {path!r}")
    return path, (anchor if sep else None)


def validate_briefs(raw: object, *, stages: list[str] | tuple[str, ...], roles_by_name: dict[str, Role]) -> dict:
    """Return a normalised input mapping {stage: {text|file, test_commands}} or raise."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValidationError("briefs: must be a mapping of stage role -> brief")
    out: dict[str, dict] = {}
    for role, entry in raw.items():
        if not isinstance(role, str) or role not in stages:
            raise ValidationError(f"briefs: {role!r} is not a stage of this pipeline ({', '.join(stages)})")
        if entry is None:
            continue
        if not isinstance(entry, dict):
            raise ValidationError(f"{role}: brief must be a mapping with text, file and/or test_commands")
        unknown = [k for k in entry if k not in _INNER_KEYS]
        if unknown:
            raise ValidationError(f"{role}: unknown key {', '.join(sorted(map(str, unknown)))}")
        item: dict[str, Any] = {}
        text, file = entry.get("text"), entry.get("file")
        if text is not None and file is not None:
            raise ValidationError(f"{role}: give either text or file, not both")
        if text is not None:
            if not isinstance(text, str) or not text.strip():
                raise ValidationError(f"{role}: text must be a non-empty string")
            if len(text) > TEXT_MAX:
                raise ValidationError(f"{role}: text is at most {TEXT_MAX} characters")
            item["text"] = text.strip()
        if file is not None:
            path, anchor = _check_file(role, file)
            item["file"] = path
            item["anchor"] = anchor
        cmds = entry.get("test_commands")
        if cmds is not None:
            if not isinstance(cmds, list) or not all(isinstance(c, str) and c.strip() for c in cmds):
                raise ValidationError(f"{role}: test_commands must be a list of non-empty strings")
            if len(cmds) > TEST_COMMANDS_MAX:
                raise ValidationError(f"{role}: at most {TEST_COMMANDS_MAX} test commands")
            if cmds:
                r = roles_by_name.get(role)
                if r is None:
                    raise ValidationError(f"{role}: role not found, cannot check test_commands")
                if r.access != "test-only":
                    raise ValidationError(f"{role}: test_commands are only allowed for test-only roles")
                item["test_commands"] = [c.strip() for c in cmds]
        if item:
            out[role] = item
    return out


def extract_section(markdown: str, anchor: str, *, role: str = "") -> str:
    """The section of `markdown` whose heading slug equals `anchor`."""
    lines = markdown.splitlines()
    headings: list[tuple[int, int, str]] = []  # (line index, level, slug)
    fence = False
    for idx, line in enumerate(lines):
        if _FENCE_RE.match(line):
            fence = not fence
            continue
        if fence:
            continue
        m = _HEADING_RE.match(line)
        if m:
            headings.append((idx, len(m.group(1)), slugify(m.group(2))))
    prefix = f"{role}: " if role else ""
    for pos, (idx, level, slug) in enumerate(headings):
        if slug != anchor:
            continue
        end = len(lines)
        for nidx, nlevel, _ in headings[pos + 1:]:
            if nlevel <= level:
                end = nidx
                break
        return "\n".join(lines[idx:end]).strip()
    slugs = list(dict.fromkeys(s for _, _, s in headings if s))[:10]
    avail = ", ".join(slugs) if slugs else "(no headings)"
    raise ValidationError(f"{prefix}anchor #{anchor} not found; available: {avail}")


def resolve_briefs(
    raw: object, *, repo_dir: Path, ref: str, stages: list[str] | tuple[str, ...],
    roles_by_name: dict[str, Role],
) -> dict:
    """Validate `raw` and return the stored form, with files read at `ref`."""
    clean = validate_briefs(raw, stages=stages, roles_by_name=roles_by_name)
    out: dict[str, dict] = {}
    for role, item in clean.items():
        source, file, anchor, text = "none", None, None, ""
        if "text" in item:
            source, text = "text", item["text"]
        elif "file" in item:
            source, file, anchor = "file", item["file"], item.get("anchor")
            content = gitutil.file_at(repo_dir, ref, file)
            if content is None:
                raise ValidationError(f"{role}: brief file not found at {ref[:10]}: {file}")
            text = extract_section(content, anchor, role=role) if anchor else content.strip()
            if not text:
                raise ValidationError(f"{role}: brief file {file} is empty")
            if len(text) > RESOLVED_MAX:
                raise ValidationError(
                    f"{role}: brief from {file} is {len(text)} characters (max {RESOLVED_MAX}); "
                    "point to a narrower #anchor"
                )
        out[role] = {
            "source": source, "file": file, "anchor": anchor, "text": text,
            "test_commands": list(item.get("test_commands", [])),
        }
    return out


def brief_for(role_name: str, state: dict) -> dict | None:
    b = (state.get("briefs") or {}).get(role_name)
    return b if isinstance(b, dict) else None


def effective_role(role: Role, state: dict) -> Role:
    """The role as it runs for this task: task test commands applied; test-only needs some."""
    b = brief_for(role.name, state)
    cmds = tuple(b.get("test_commands") or ()) if b else ()
    if cmds and role.access == "test-only":
        role = replace(role, test_commands=cmds)
    if role.access == "test-only" and not role.test_commands:
        raise ValidationError(
            f"{role.name}: no test commands; add them to this task's {role.name} brief"
        )
    return role


def describe(brief: dict) -> str:
    """Short source label: 'text <first 80 chars>' / 'file path#anchor' / 'none'."""
    source = brief.get("source", "none")
    if source == "file":
        return "file " + str(brief.get("file")) + (f"#{brief['anchor']}" if brief.get("anchor") else "")
    if source == "text":
        first = " ".join(str(brief.get("text", "")).split())
        return "text " + (first[:80])
    return "none"
