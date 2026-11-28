"""Deterministic prompt builder for pipeline workers."""

from __future__ import annotations

from dataclasses import dataclass

from orch.roles import Role

MAX_DIFF_CHARS = 200_000

RULES_WRITER = (
    "Edit files only inside the current working directory. Do NOT run git commit, "
    "git push, or change branches; the orchestrator commits for you. Keep the change "
    "scoped to the task. If you cannot continue without a decision, set verdict "
    "\"blocked\" and ask in \"question\"."
)
RULES_REVIEWER = (
    "Do NOT modify any file. Review the exact head commit shown above. Report "
    "\"pass\" only if the change fully meets the task and your instructions; otherwise "
    "\"changes\" with concrete, actionable findings. If you need a decision, set "
    "verdict \"blocked\" and ask in \"question\"."
)
TEST_COMMANDS_HEADING = "## Test commands (run each exactly, report output as evidence)"
CONTRACT_TEXT = (
    "End your reply with ONE JSON object (in a ```json fenced block) with exactly "
    "these keys: verdict (\"pass\"|\"changes\"|\"blocked\"), commit (the head sha "
    "above; writers may use \"\"), summary (string), findings (array of strings), "
    "evidence (array of strings: commands you ran and their outcome), question "
    "(string or null)."
)


@dataclass(frozen=True)
class PromptInput:
    role: Role
    task_title: str
    task_body: str
    acceptance: tuple[str, ...]
    project_context: str
    base_ref: str
    head: str
    diff: str
    diff_stat: str
    prior_findings: tuple[str, ...]
    answers: tuple[tuple[str, str], ...]  # (question, answer)
    is_writer: bool
    brief: str = ""
    brief_source: str = ""  # e.g. "docs/p.md#todo-3 at 0123456789"; empty for plain text


def build_prompt(p: PromptInput) -> str:
    role = p.role
    lines: list[str] = [
        f"# ROLE: {role.name} (v{role.version})",
        "## Soul",
        role.soul,
        "## Instructions",
        role.instructions,
        "## Task",
        f"### {p.task_title}",
        p.task_body,
        "### Acceptance criteria",
    ]
    if p.acceptance:
        lines.extend(f"- {item}" for item in p.acceptance)
    else:
        lines.append("- (none given)")
    if p.brief:
        lines.append(f"## Your brief for this stage ({role.name})")
        if p.brief_source:
            lines.append(f"(from {p.brief_source})")
        lines.append(p.brief)
    lines += [
        "## Project context",
        p.project_context or "(none)",
        "## Revision",
        f"base: {p.base_ref}",
        f"head: {p.head}",
        p.diff_stat or "(no changes yet)",
    ]
    if role.test_commands:
        lines.append(TEST_COMMANDS_HEADING)
        for cmd in role.test_commands:
            rendered = cmd.replace("{base}", p.base_ref).replace("{head}", p.head)
            lines.append(f"- {rendered}")
    if not p.is_writer:
        diff = p.diff
        if len(diff) > MAX_DIFF_CHARS:
            diff = diff[:MAX_DIFF_CHARS] + "\n... [diff truncated]"
        lines += ["## Diff (base..head)", "```diff", diff, "```"]
    if p.is_writer and p.prior_findings:
        lines.append("## Findings to fix")
        lines.extend(f"- {item}" for item in p.prior_findings)
    if p.answers:
        lines.append("## Answers from the CTO")
        for question, answer in p.answers:
            lines.append(f"Q: {question}")
            lines.append(f"A: {answer}")
    lines += [
        "## Rules",
        RULES_WRITER if p.is_writer else RULES_REVIEWER,
        "## Output contract",
        CONTRACT_TEXT,
    ]
    return "\n".join(lines) + "\n"
