from dataclasses import replace

from orch.prompt import (
    CONTRACT_TEXT,
    MAX_DIFF_CHARS,
    RULES_REVIEWER,
    RULES_WRITER,
    PromptInput,
    build_prompt,
)
from orch.roles import Role


def make_role():
    return Role(
        name="dev", version=3, description="d", harness="command", model=None,
        provider=None, effort="medium", access="write", soul="SOUL", instructions="INSTR",
        skills=(), env_keys=(), test_commands=(), command=("true",), max_attempts=2,
        timeout_s=60,
    )


def make_input(**over):
    base = PromptInput(
        role=make_role(), task_title="Title", task_body="Body", acceptance=("a1", "a2"),
        project_context="ctx", base_ref="main", head="abc1234", diff="+x\n",
        diff_stat=" f.py | 1 +", prior_findings=(), answers=(), is_writer=True,
    )
    return replace(base, **over)


def test_writer_has_no_diff_section():
    out = build_prompt(make_input())
    assert "## Diff" not in out
    assert RULES_WRITER in out and RULES_REVIEWER not in out
    assert out.startswith("# ROLE: dev (v3)\n## Soul\nSOUL\n## Instructions\nINSTR\n## Task\n### Title\nBody\n")
    assert "### Acceptance criteria\n- a1\n- a2\n## Project context\nctx\n## Revision\nbase: main\nhead: abc1234\n f.py | 1 +\n" in out
    assert out.rstrip("\n").endswith(CONTRACT_TEXT)


def test_reviewer_has_diff_section():
    out = build_prompt(make_input(is_writer=False))
    assert "## Diff (base..head)\n```diff\n+x\n\n```\n## Rules\n" + RULES_REVIEWER in out
    assert RULES_WRITER not in out


def test_truncation_marker():
    out = build_prompt(make_input(is_writer=False, diff="x" * 250_000))
    assert "\n... [diff truncated]\n```" in out
    assert "x" * MAX_DIFF_CHARS in out and "x" * (MAX_DIFF_CHARS + 1) not in out
    short = build_prompt(make_input(is_writer=False, diff="x" * MAX_DIFF_CHARS))
    assert "[diff truncated]" not in short


def test_deterministic():
    p = make_input(prior_findings=("f",), answers=(("q", "a"),))
    assert build_prompt(p) == build_prompt(replace(p))


def test_findings_only_for_writer_with_findings():
    assert "## Findings to fix" not in build_prompt(make_input())
    assert "## Findings to fix" not in build_prompt(
        make_input(is_writer=False, prior_findings=("f",))
    )
    out = build_prompt(make_input(prior_findings=("fix a", "fix b")))
    assert "## Findings to fix\n- fix a\n- fix b\n" in out


def test_answers_defaults_and_empties():
    out = build_prompt(make_input(answers=(("which?", "this"),)))
    assert "## Answers from the CTO\nQ: which?\nA: this\n## Rules" in out
    out = build_prompt(make_input(acceptance=(), project_context="", diff_stat=""))
    assert "- (none given)" in out
    assert "## Project context\n(none)" in out
    assert "(no changes yet)" in out
    assert "## Answers" not in out


def test_test_commands_section_substituted_and_ordered():
    role = replace(make_role(), test_commands=("pytest -q {head}", "git diff {base}..{head} --stat"))
    out = build_prompt(make_input(role=role, is_writer=False))
    section = (
        "## Test commands (run each exactly, report output as evidence)\n"
        "- pytest -q abc1234\n"
        "- git diff main..abc1234 --stat\n"
    )
    assert section in out
    assert "{base}" not in out and "{head}" not in out
    assert out.index("## Revision") < out.index(section) < out.index("## Diff")


def test_test_commands_section_for_writer_before_rules():
    role = replace(make_role(), test_commands=("make test",))
    out = build_prompt(make_input(role=role))
    assert out.index("## Revision") < out.index("## Test commands") < out.index("## Rules")


def test_test_commands_section_absent_without_commands():
    assert "## Test commands" not in build_prompt(make_input())
    assert "## Test commands" not in build_prompt(make_input(is_writer=False))


def test_brief_section_after_acceptance_and_default_identical():
    plain = build_prompt(make_input())
    assert build_prompt(make_input(brief="", brief_source="x.md")) == plain
    out = build_prompt(make_input(brief="Do the thing\nsecond line"))
    assert "### Acceptance criteria\n- a1\n- a2\n## Your brief for this stage (dev)\nDo the thing\nsecond line\n## Project context\n" in out
    assert out.replace("## Your brief for this stage (dev)\nDo the thing\nsecond line\n", "", 1) == plain


def test_brief_file_source_line():
    out = build_prompt(make_input(brief="TEXT", brief_source="docs/p.md#todo-3 at 0123456789"))
    assert "## Your brief for this stage (dev)\n(from docs/p.md#todo-3 at 0123456789)\nTEXT\n## Project context" in out
