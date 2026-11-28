import argparse
from pathlib import Path

from orch.cli import build_parser

SKILL = Path(__file__).resolve().parent.parent / "skill" / "orch" / "SKILL.md"


def _commands() -> list[str]:
    def subparsers(p):
        for a in p._actions:
            if isinstance(a, argparse._SubParsersAction):
                return a
        return None

    out: list[str] = []
    top = subparsers(build_parser())
    for area, area_parser in top.choices.items():
        inner = subparsers(area_parser)
        if inner is None:
            out.append(f"orch {area}")
        else:
            out.extend(f"orch {area} {cmd}" for cmd in inner.choices)
    return out


def test_skill_frontmatter():
    text = SKILL.read_text()
    assert text.startswith("---\n")
    front = text.split("---\n")[1]
    assert "name: orch" in front.splitlines()
    assert "description:" in front
    assert len(text.splitlines()) <= 180


def test_skill_mentions_every_command():
    text = SKILL.read_text()
    cmds = _commands()
    assert "orch task accept" in cmds and "orch doctor" in cmds
    missing = [c for c in cmds if c not in text]
    assert not missing, missing
