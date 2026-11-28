"""CTO final acceptance: accept, reject or cancel a task. Never pushes or merges."""

from __future__ import annotations

import json
import time
from pathlib import Path

from orch import chain, gitutil, notify, paths, policy, runs
from orch.errors import PreconditionError
from orch.hermes import run_hermes


def _comment(state: dict, text: str) -> None:
    run_hermes(["comment", state["task_id"], text], board=state["board"])


def _require_review(state: dict, action: str) -> None:
    if state["status"] != "review":
        raise PreconditionError(f"cannot {action}: task is {state['status']}, not review")


def accept(task_id: str, *, note: str = "") -> dict:
    with runs.task_lock(task_id):
        state = runs.load_state(task_id)
        _require_review(state, "accept")
        ok, why = chain.chain_valid(task_id)
        if not ok:
            raise PreconditionError(f"cannot accept: {why}")

        wt = Path(state["worktree"])
        head = gitutil.head(wt)
        found = policy.check(
            policy.load_policy(state["project"]), wt, state["base_ref"], head, state["branch"],
        )
        if found:
            raise PreconditionError("cannot accept: policy: " + "; ".join(found))

        record = {
            "commit": head,
            "spec_version": state["spec_version"],
            "pipeline": state["pipeline"],
            "runs": [v.run_id for v in chain.chain(task_id) if v.run_id],
            "note": note,
            "accepted_at": int(time.time()),
        }
        run_dir = paths.run_dir(task_id)
        runs._write_json(run_dir / "acceptance.json", record)

        summary = (
            f"{state['title']}: accepted at {head[:10]} on branch {state['branch']}. "
            f"Not pushed. Runs: {', '.join(record['runs'])}"
        )
        run_hermes(
            ["complete", task_id, "--result", f"accepted at {head[:10]}",
             "--summary", summary, "--metadata", json.dumps(record)],
            board=state["board"],
        )
        state["accepted"] = record
        state["status"] = "done"
        runs.save_state(state)
        notify.send("done", state)
        return state


def reject(task_id: str, findings: list[str]) -> dict:
    with runs.task_lock(task_id):
        state = runs.load_state(task_id)
        _require_review(state, "reject")
        board = state["board"]
        run_hermes(["reopen-review", task_id, "--reason", "; ".join(findings)[:500]], board=board)
        run_hermes(["claim", task_id, "--ttl", "604800"], board=board)
        state["last_findings"] = list(findings)
        state["stage_index"] = 0
        state["rework_count"] += 1
        state["status"] = "running"
        runs.save_state(state)
        _comment(state, "[orch] CTO rejected: " + "; ".join(findings))
        return state


def cancel(task_id: str, reason: str) -> dict:
    with runs.task_lock(task_id):
        state = runs.load_state(task_id)
        if state["status"] in ("done", "cancelled"):
            raise PreconditionError(f"cannot cancel: task is {state['status']}")
        _comment(state, f"[orch] CTO cancelled: {reason}")
        run_hermes(["archive", task_id], board=state["board"])
        state["status"] = "cancelled"
        runs.save_state(state)
        return state
