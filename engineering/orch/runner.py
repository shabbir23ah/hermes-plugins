"""Stage runner: executes the pipeline loop for one task inside its worktree."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from orch import (
    briefs, chain, contract, gitutil, notify, pipelines, policy, profiles, prompt, roles, runs, sandbox,
    settings,
)
from orch.errors import OwnerOnlyError, PreconditionError, ValidationError
from orch.harness import execute, get_harness
from orch.hermes import run_hermes, run_hermes_json


def _git(wt: Path, *args: str) -> None:
    env = {**os.environ, **sandbox.push_block_env()}
    subprocess.run(["git", "-C", str(wt), *args], capture_output=True, text=True, env=env, check=False)


def _restore(wt: Path, head_before: str) -> None:
    _git(wt, "checkout", "--", ".")
    _git(wt, "clean", "-fd")
    if gitutil.head(wt) != head_before:
        _git(wt, "reset", "--hard", head_before)


def _undo_commits(wt: Path, branch_before: str, head_before: str) -> None:
    """Undo a write-role worker's own commits but keep its file changes."""
    if branch_before != "HEAD" and gitutil.branch(wt) != branch_before:
        _git(wt, "checkout", branch_before)
    if gitutil.head(wt) != head_before:
        _git(wt, "reset", "--soft", head_before)


def _comment(state: dict, text: str) -> None:
    run_hermes(["comment", state["task_id"], text], board=state["board"])


_NOTE_MAX = 2000


def block_kind(state: dict) -> str:
    kind = state.get("block_kind")
    if kind:
        return kind
    if str(state.get("block_reason", "")).startswith("branch changed outside orch"):
        return "foreign_commit"
    return "worker"


def _block(state: dict, reason: str, kind: str = "worker") -> dict:
    state["status"] = "blocked"
    state["block_kind"] = kind
    state["block_reason"] = reason
    runs.save_state(state)
    _comment(state, f"[orch] BLOCKED: {reason}")
    notify.send("blocked", state, reason)
    return state


def _card_status(state: dict) -> str:
    data = run_hermes_json(["show", state["task_id"], "--json"], board=state["board"])
    return data["task"]["status"]


def _finish(state: dict) -> dict:
    wt = Path(state["worktree"])
    head = gitutil.head(wt)
    status = _card_status(state)
    if status == "review":
        _comment(state, f"[orch] pipeline passed again at {head[:10]} (card already in review)")
        state["status"] = "review"
        runs.save_state(state)
        notify.send("review", state)
        return state
    if status not in ("running", "ready"):
        raise PreconditionError(f"card is {status}; cannot move it to review")
    summary = f"pipeline passed at {head[:10]}: " + " -> ".join(state["stages"])
    run_hermes(
        ["request-review", state["task_id"], "--summary", summary,
         "--metadata", json.dumps({"commit": head, "pipeline": state["pipeline"], "runs": state["runs"]})],
        board=state["board"],
    )
    state["status"] = "review"
    runs.save_state(state)
    notify.send("review", state)
    return state


def _commit_matches(claimed: str, head: str) -> bool:
    return len(claimed) >= 7 and head.startswith(claimed)


def _recover_interrupted(state: dict) -> None:
    """Close run records left open by a crash of orch itself."""
    task_id = state["task_id"]
    wt = Path(state["worktree"])
    for run_id in state["runs"]:
        try:
            meta = runs.read_run(task_id, run_id)
        except Exception:
            continue
        if meta.get("finished_at") is not None:
            continue
        runs.finish_run(
            task_id, run_id, outcome="interrupted",
            reason="orch stopped before the run finished",
        )
        dirty = gitutil.is_dirty(wt)
        if meta.get("stage_index") == 0:
            if dirty:
                _comment(state, f"[orch] recovered interrupted run {run_id}; worktree kept as-is")
            else:
                _comment(state, f"[orch] recovered interrupted run {run_id}")
        else:
            if dirty:
                _git(wt, "checkout", "--", ".")
                _git(wt, "clean", "-fd")
            _comment(state, f"[orch] recovered interrupted run {run_id}; worktree restored")


def _last_recorded_head(state: dict) -> str | None:
    for run_id in reversed(state["runs"]):
        try:
            meta = runs.read_run(state["task_id"], run_id)
        except Exception:
            continue
        if meta.get("finished_at") is not None and meta.get("head_after"):
            return meta["head_after"]
    return None


def _invalidate_if_branch_moved(state: dict) -> dict | None:
    """Detect commits made outside orch's runs. Returns the state when the task got blocked."""
    if state["status"] not in ("review", "running"):
        return None
    wt = Path(state["worktree"])
    recorded = _last_recorded_head(state)
    head = gitutil.head(wt)
    if recorded is None or head == recorded:
        return None
    authors = chain.commit_authors(wt, recorded, head)
    if not authors or any(a != chain.ORCH_EMAIL for a in authors):
        return _block(state, f"branch changed outside orch at {head[:10]}; owner must review", kind="foreign_commit")
    was_review = state["status"] == "review"
    state["stage_index"] = 1
    state["status"] = "running"
    runs.save_state(state)
    _comment(state, f"[orch] new commit {head[:10]}: earlier approvals invalidated")
    if was_review:
        run_hermes(["reopen-review", state["task_id"], "--reason", "new commit"], board=state["board"])
        run_hermes(["claim", state["task_id"], "--ttl", "604800"], board=state["board"])
    return None


def run_task(task_id: str, *, max_steps: int = 30) -> dict:
    with runs.task_lock(task_id):
        state = runs.load_state(task_id)
        _recover_interrupted(state)
        if state["status"] == "draft":
            state["status"] = "running"
            runs.save_state(state)
            _comment(state, "[orch] STARTED (was draft)")
        blocked = _invalidate_if_branch_moved(state)
        if blocked is not None:
            return blocked
        if state["status"] != "running":
            raise PreconditionError(f"task is {state['status']}")
        wt = Path(state["worktree"])
        stages = state["stages"]
        board = state["board"]

        for _ in range(max_steps):
            i = state["stage_index"]
            if i == len(stages):
                return _finish(state)

            base_role = roles.load_role(stages[i])
            try:
                role = briefs.effective_role(base_role, state)
            except ValidationError as exc:
                return _block(state, str(exc), kind="worker")
            brief = briefs.brief_for(role.name, state) or {}
            brief_text = brief.get("text") or ""
            brief_source = ""
            if brief_text and brief.get("source") == "file":
                brief_source = f"{brief['file']}" + (f"#{brief['anchor']}" if brief.get("anchor") else "")
                brief_source += f" at {state['base_ref'][:10]}"
            attempts = state["attempts"].setdefault(role.name, 0)
            if attempts >= role.max_attempts:
                return _block(state, f"{role.name} reached max attempts ({role.max_attempts})", kind="max_attempts")

            sandbox.ensure_enforceable(role)
            head_before = gitutil.head(wt)
            branch_before = gitutil.branch(wt)
            snap = sandbox.snapshot(wt)
            is_writer = i == 0
            text = prompt.build_prompt(prompt.PromptInput(
                role=role,
                task_title=state["title"],
                task_body=state["body"],
                acceptance=tuple(state["acceptance"]),
                project_context=pipelines.project_context(state["project"]),
                base_ref=state["base_ref"],
                head=head_before,
                diff=gitutil.diff(wt, state["base_ref"], head_before),
                diff_stat=gitutil.diff_stat(wt, state["base_ref"], head_before),
                prior_findings=tuple(state["last_findings"]) if is_writer else (),
                answers=tuple((q, a) for q, a in state["answers"]),
                is_writer=is_writer,
                brief=brief_text,
                brief_source=brief_source,
            ))

            run_dir = runs.new_run(task_id, role, i)
            run_id = run_dir.name
            state["runs"] = runs.load_state(task_id)["runs"]
            state["attempts"][role.name] += 1
            runs.save_state(state)  # intent persisted before launching

            finished = False
            try:
                if role.harness == "hermes":
                    worker_home = profiles.ensure_profile(base_role)
                else:
                    worker_home = run_dir / "home"
                    worker_home.mkdir(parents=True, exist_ok=True)
                tmp = run_dir / "tmp"
                tmp.mkdir(parents=True, exist_ok=True)
                launch = get_harness(role.harness).build(role, text, cwd=wt, run_dir=run_dir)
                env = sandbox.clean_env(role, worker_home=worker_home, tmp_dir=tmp)
                out = execute(
                    launch, env=env, timeout_s=role.timeout_s,
                    wrap=sandbox.wrap_argv(role, worktree=wt, worker_home=worker_home, tmp_dir=tmp),
                )

                violations = sandbox.check_after(role, wt, snap, head_before)

                result: contract.Result | None = None
                reason = ""
                if out.timed_out:
                    outcome = "timeout"
                    reason = f"timed out after {role.timeout_s}s"
                elif violations:
                    outcome = "access_violation"
                    reason = "; ".join(violations)
                    if role.access in ("read-only", "test-only"):
                        _restore(wt, head_before)
                    elif role.access == "write":
                        _undo_commits(wt, branch_before, head_before)
                else:
                    try:
                        result = contract.parse_result(out.final_text)
                    except contract.ContractError as exc:
                        outcome = "invalid"
                        reason = str(exc)
                    else:
                        if result.verdict == "blocked":
                            outcome = "question" if result.question else "blocked"
                        elif not is_writer and not _commit_matches(result.commit, head_before):
                            outcome = "invalid"
                            reason = "verdict is for a different commit"
                        else:
                            outcome = result.verdict  # pass | changes

                if is_writer:
                    if outcome == "pass":
                        new_head = gitutil.commit_all(wt, f"orch({task_id}): {role.name} run {run_id}")
                        if new_head == head_before:
                            outcome = "invalid"
                            reason = "writer produced no changes"
                        else:
                            found = policy.check(
                                policy.load_policy(state["project"]), wt,
                                state["base_ref"], new_head, state["branch"],
                            )
                            if found:
                                outcome = "policy_violation"
                                reason = "; ".join(found)
                                state["last_findings"] = found
                            else:
                                state["stage_index"] = 1
                                state["last_findings"] = []
                    elif outcome == "changes":
                        outcome = "invalid"
                        reason = "writer must return pass, blocked or a question"
                elif outcome == "pass":
                    state["stage_index"] = i + 1
                elif outcome == "changes":
                    assert result is not None
                    state["last_findings"] = list(result.findings) or [result.summary]
                    state["stage_index"] = 0
                    state["rework_count"] += 1

                if outcome in ("question", "blocked"):
                    assert result is not None
                    reason = result.question if outcome == "question" else result.summary
                    reason = reason or ""

                head_after = gitutil.head(wt)
                runs.finish_run(
                    task_id, run_id, outcome=outcome, reason=reason, head_before=head_before,
                    head_after=head_after, result=result.to_dict() if result else None,
                    exit_code=out.exit_code, duration_s=out.duration_s,
                )
                finished = True
            except Exception as exc:
                if not finished:
                    runs.finish_run(
                        task_id, run_id, outcome="error", reason=str(exc),
                        head_before=head_before,
                    )
                    runs.save_state(state)
                    try:
                        _comment(state, f"[orch] {run_id} {role.name} v{role.version} -> error: {exc}")
                    except Exception:
                        pass
                raise
            line = f"[orch] {run_id} {role.name} v{role.version} -> {outcome} @ {head_after[:10]}"
            if reason:
                line += f": {reason}"

            if outcome == "question":
                state["pending_question"] = {
                    "stage": i, "role": role.name, "question": reason, "run_id": run_id,
                }
                state["status"] = "waiting_cto"
                runs.save_state(state)
                _comment(state, line)
                _comment(state, f"[orch] QUESTION from {role.name}: {reason}")
                notify.send("question", state, reason)
                return state

            runs.save_state(state)
            _comment(state, line)
            try:
                run_hermes(["heartbeat", task_id], board=board)
            except Exception:
                pass

            if outcome == "blocked":
                return _block(state, reason)

        runs.save_state(state)
        return state


def resume(task_id: str, *, by: str = "owner", note: str = "") -> dict:
    """Unblock a task (owner, or Hermes with a note and a cap); resets the stage role's attempts."""
    if by not in ("owner", "cto"):
        raise ValueError(f"unknown resumer: {by}")
    with runs.task_lock(task_id):
        state = runs.load_state(task_id)
        if state["status"] != "blocked":
            raise PreconditionError(f"task is {state['status']}, not blocked")
        note = (note or "").strip()
        if by == "cto" and not note:
            raise ValidationError("note: required when Hermes resumes a task")
        if len(note) > _NOTE_MAX:
            raise ValidationError(f"note: at most {_NOTE_MAX} characters")
        if by == "cto":
            if block_kind(state) == "foreign_commit":
                raise OwnerOnlyError(
                    "blocked by a commit made outside orch; only the owner can resume"
                )
            limit = settings.cto_resume_limit()
            if limit is not None and state.get("cto_resumes", 0) >= limit:
                if limit == 0:
                    raise OwnerOnlyError(
                        "Hermes is not allowed to resume tasks (limit is 0 in Settings); "
                        "only the owner can resume"
                    )
                raise OwnerOnlyError(
                    f"Hermes already resumed this task {limit} times; "
                    "only the owner can resume now"
                )
            state["cto_resumes"] = state.get("cto_resumes", 0) + 1
        else:
            state["cto_resumes"] = 0
        i = state["stage_index"]
        if i < len(state["stages"]):
            state["attempts"][state["stages"][i]] = 0
        if note:
            state["answers"].append(
                ["Task was blocked: " + state.get("block_reason", "unknown"), note]
            )
        state.pop("block_kind", None)
        state.pop("block_reason", None)
        state["status"] = "running"
        runs.save_state(state)
        if by == "cto":
            n = state["cto_resumes"]
            count = f"{n}/{limit}" if limit is not None else f"{n}, no limit"
            _comment(state, f"[orch] RESUMED by Hermes ({count}): {note}")
            detail = f"by Hermes ({count}): {note}"
        else:
            _comment(state, "[orch] RESUMED by owner" + (f": {note}" if note else ""))
            detail = "by owner"
        notify.send("resumed", state, detail)
        return state


def answer(task_id: str, text: str) -> dict:
    with runs.task_lock(task_id):
        state = runs.load_state(task_id)
        if state["status"] != "waiting_cto":
            raise PreconditionError(f"task is {state['status']}, not waiting_cto")
        pending = state["pending_question"] or {}
        state["answers"].append([pending.get("question", ""), text])
        state["pending_question"] = None
        state["status"] = "running"
        runs.save_state(state)
        _comment(state, f"[orch] CTO answered: {text}")
        return state
