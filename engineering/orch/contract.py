"""Worker result contract: schema, extraction and validation."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from orch.errors import ValidationError

VERDICTS = ("pass", "changes", "blocked")

_KEYS = ("verdict", "commit", "summary", "findings", "evidence", "question")
_COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
_FENCE_RE = re.compile(r"```json[ \t]*\r?\n?(.*?)```", re.DOTALL)
_MAX_SUMMARY = 4000
_MAX_ITEMS = 100
_MAX_ITEM_CHARS = 2000

RESULT_SCHEMA: dict = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "verdict": {"type": "string", "enum": list(VERDICTS)},
        "commit": {"type": "string"},
        "summary": {"type": "string"},
        "findings": {"type": "array", "items": {"type": "string"}},
        "evidence": {"type": "array", "items": {"type": "string"}},
        "question": {"type": ["string", "null"]},
    },
    "required": list(_KEYS),
}


class ContractError(ValidationError):
    pass


@dataclass(frozen=True)
class Result:
    verdict: str
    commit: str
    summary: str
    findings: tuple[str, ...]
    evidence: tuple[str, ...]
    question: str | None

    def to_dict(self) -> dict:
        return {
            "verdict": self.verdict,
            "commit": self.commit,
            "summary": self.summary,
            "findings": list(self.findings),
            "evidence": list(self.evidence),
            "question": self.question,
        }


def extract_json(text: str) -> dict:
    """Return the worker's result object: last ```json block, else last {...} object."""
    fences = _FENCE_RE.findall(text)
    if fences:
        try:
            data = json.loads(fences[-1])
        except json.JSONDecodeError as exc:
            raise ContractError(f"invalid JSON in last fenced block: {exc}") from exc
        if not isinstance(data, dict):
            raise ContractError("last fenced JSON block is not an object")
        return data

    decoder = json.JSONDecoder()
    found: dict | None = None
    pos = text.find("{")
    while pos != -1:
        try:
            obj, end = decoder.raw_decode(text, pos)
        except json.JSONDecodeError:
            pos = text.find("{", pos + 1)
            continue
        if isinstance(obj, dict):
            found = obj
            pos = text.find("{", end)  # skip nested objects of this one
        else:
            pos = text.find("{", pos + 1)
    if found is None:
        raise ContractError("no JSON object found in worker output")
    return found


def _check_str_list(data: dict, key: str, problems: list[str]) -> None:
    value = data[key]
    if not isinstance(value, list):
        problems.append(f"{key} must be a list of strings")
        return
    if len(value) > _MAX_ITEMS:
        problems.append(f"{key} has more than {_MAX_ITEMS} items")
    for i, item in enumerate(value):
        if not isinstance(item, str):
            problems.append(f"{key}[{i}] must be a string")
        elif len(item) > _MAX_ITEM_CHARS:
            problems.append(f"{key}[{i}] is longer than {_MAX_ITEM_CHARS} chars")


def parse_result(text: str) -> Result:
    data = extract_json(text)
    problems: list[str] = []

    missing = [k for k in _KEYS if k not in data]
    extra = sorted(str(k) for k in data if k not in _KEYS)
    if missing:
        problems.append("missing keys: " + ", ".join(missing))
    if extra:
        problems.append("unexpected keys: " + ", ".join(extra))

    verdict = data.get("verdict")
    if "verdict" in data and verdict not in VERDICTS:
        problems.append(f"verdict must be one of {', '.join(VERDICTS)}")

    commit = data.get("commit")
    if "commit" in data and not (
        isinstance(commit, str) and (commit == "" or _COMMIT_RE.match(commit))
    ):
        problems.append("commit must be empty or 7-40 lowercase hex chars")

    summary = data.get("summary")
    if "summary" in data:
        if not isinstance(summary, str) or not summary.strip():
            problems.append("summary must be a non-empty string")
        elif len(summary) > _MAX_SUMMARY:
            problems.append(f"summary is longer than {_MAX_SUMMARY} chars")

    for key in ("findings", "evidence"):
        if key in data:
            _check_str_list(data, key, problems)

    question = data.get("question")
    if "question" in data and question is not None:
        if not isinstance(question, str) or not question.strip():
            problems.append("question must be null or a non-empty string")
        elif verdict != "blocked":
            problems.append('a non-empty question requires verdict "blocked"')

    if problems:
        raise ContractError("; ".join(problems))

    return Result(
        verdict=data["verdict"],
        commit=data["commit"],
        summary=data["summary"],
        findings=tuple(data["findings"]),
        evidence=tuple(data["evidence"]),
        question=data["question"],
    )


def write_schema(path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(RESULT_SCHEMA, fh, indent=2)
    return path
