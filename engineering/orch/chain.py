"""Approval chain: which stage verdicts still apply to the worktree's current commit."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from orch import gitutil, runs

ORCH_EMAIL = "orch@localhost"


@dataclass(frozen=True)
class StageVerdict:
    stage_index: int
    role: str
    run_id: str | None
    outcome: str | None
    commit: str | None
    valid: bool


def commit_authors(wt: Path, base: str, head: str) -> list[str]:
    """Author emails of the commits in base..head."""
    out = gitutil._run(wt, "log", "--format=%ae", f"{base}..{head}").stdout
    return [line.strip() for line in out.splitlines() if line.strip()]


def _evaluate(task_id: str) -> list[tuple[StageVerdict, str]]:
    state = runs.load_state(task_id)
    wt = Path(state["worktree"])
    head = gitutil.head(wt)
    metas = [runs.read_run(task_id, rid) for rid in state["runs"]]
    results: list[tuple[StageVerdict, str]] = []

    def latest(stage: int, outcome: str | None = None) -> tuple[int, dict] | None:
        for n in range(len(metas) - 1, -1, -1):
            m = metas[n]
            if m.get("stage_index") == stage and (outcome is None or m.get("outcome") == outcome):
                return n, m
        return None

    for i, role in enumerate(state["stages"]):
        if i == 0:
            found = latest(0)
            if found is None:
                results.append((StageVerdict(0, role, None, None, None, False), "no run yet"))
                continue
            _, m = found
            why = ""
            if m.get("outcome") != "pass":
                why = f"latest run {m['run_id']} outcome is {m.get('outcome')}"
            elif head == state["base_ref"]:
                why = "no commits on the branch"
            else:
                authors = commit_authors(wt, state["base_ref"], head)
                if not authors:
                    why = "head is not ahead of base"
                elif any(a != ORCH_EMAIL for a in authors):
                    why = "branch contains commits not made by orch"
            results.append((
                StageVerdict(0, role, m["run_id"], m.get("outcome"), m.get("head_after"), not why),
                why,
            ))
            continue

        found = latest(i, "pass")
        if found is None:
            results.append((StageVerdict(i, role, None, None, None, False), "no passing run"))
            continue
        n, m = found
        approved = m.get("head_before")
        why = ""
        if approved != head:
            why = f"approved {str(approved)[:10]} but head is {head[:10]}"
        elif any(x.get("stage_index") == 0 for x in metas[n + 1:]):
            why = "writer ran after this approval"
        results.append((StageVerdict(i, role, m["run_id"], m.get("outcome"), approved, not why), why))
    return results


def chain(task_id: str) -> list[StageVerdict]:
    return [v for v, _ in _evaluate(task_id)]


def chain_valid(task_id: str) -> tuple[bool, str]:
    for v, why in _evaluate(task_id):
        if not v.valid:
            return False, f"{v.role}: {why}"
    return True, "ok"
