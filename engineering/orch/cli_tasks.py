from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import yaml

from orch import accept, background, briefs, chain, owner, runner, runs, settings, tasks
from orch.errors import NotFoundError, OwnerOnlyError, PreconditionError, ValidationError


def _load_briefs(path: str | None) -> dict | None:
    if path is None:
        return None
    f = Path(path)
    if not f.is_file():
        raise NotFoundError(f"briefs file not found: {f}")
    try:
        data = yaml.safe_load(f.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ValidationError(f"briefs: YAML parse error: {e}") from e
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValidationError("briefs: file must hold a mapping of stage role -> brief")
    return data


def _new(args) -> int:
    brief_input = _load_briefs(args.briefs)
    state = tasks.create_task(
        title=args.title, body=args.body, acceptance=args.acceptance or [],
        pipeline=args.pipeline, project=args.project, cwd=args.cwd, start=not args.draft,
        briefs=brief_input,
    )
    if args.json:
        print(json.dumps(state))
    else:
        print(f"created {state['task_id']} on board {state['board']}" + (" (draft)" if args.draft else ""))
    return 0


def _start(args) -> int:
    state = runs.load_state(args.task_id)
    if state["status"] not in ("draft", "running"):
        raise PreconditionError(f"task is {state['status']}, not draft or running")
    out = background.start_run(args.task_id)
    print(f"{args.task_id} started in background" if out["started"] else f"{args.task_id} not started: {out['reason']}")
    return 0


def _edit(args) -> int:
    changes = {}
    if args.title is not None:
        changes["title"] = args.title
    if args.body is not None:
        changes["body"] = args.body
    if args.acceptance:
        changes["acceptance"] = args.acceptance
    if args.pipeline is not None:
        changes["pipeline"] = args.pipeline
    if args.briefs is not None:
        changes["briefs"] = _load_briefs(args.briefs)
    state = tasks.update_draft(args.task_id, **changes)
    print(f"{state['task_id']} edited (status={state['status']})")
    return 0


def _run_metas(state: dict) -> list[dict]:
    metas = []
    for rid in state["runs"]:
        try:
            metas.append(runs.read_run(state["task_id"], rid))
        except Exception:
            metas.append({"run_id": rid, "outcome": None})
    return metas


def _show(args) -> int:
    state = runs.load_state(args.task_id)
    metas = _run_metas(state)
    if args.json:
        print(json.dumps({**state, "run_details": metas}))
        return 0
    stage = state["stages"][state["stage_index"]] if state["stage_index"] < len(state["stages"]) else "-"
    print(f"{state['task_id']}  {state['title']}")
    print(f"status={state['status']}  pipeline={state['pipeline']} ({' -> '.join(state['stages'])})")
    print(f"stage={state['stage_index']}/{len(state['stages'])} ({stage})  rework={state['rework_count']}")
    print(f"board={state['board']}  branch={state['branch']}  worktree={state['worktree']}")
    if state["pending_question"]:
        print(f"question: {state['pending_question']}")
    for role in state["stages"]:
        b = briefs.brief_for(role, state)
        if not b:
            continue
        print(f"brief {role}: {briefs.describe(b)}")
        for cmd in b.get("test_commands") or ():
            print(f"  test: {cmd}")
    if metas:
        print("runs:")
        for m in metas:
            print(f"  {m['run_id']}  {m.get('outcome') or 'running'}")
    return 0


def _list(args) -> int:
    states = tasks.all_states(args.project)
    if args.json:
        print(json.dumps(states))
    else:
        for s in states:
            print(f"{s['task_id']}  {s['status']}  {s['project']}  {s['pipeline']}  {s['title']}")
    return 0


def _run(args) -> int:
    state = runner.run_task(args.task_id, max_steps=args.max_steps)
    metas = _run_metas(state)
    last = metas[-1] if metas else None
    if args.json:
        print(json.dumps({**state, "last_run": last}))
        return 0
    line = f"{state['task_id']} status={state['status']}"
    if last:
        line += f" last_run={last['run_id']} outcome={last.get('outcome') or 'running'}"
    print(line)
    if state["pending_question"]:
        print(f"question: {state['pending_question']['question']}")
    return 0


def _answer(args) -> int:
    state = runner.answer(args.task_id, args.text)
    print(f"{state['task_id']} status={state['status']}")
    return 0


def _resume(args) -> int:
    runs.load_state(args.task_id)  # not found -> exit 4 before asking for confirmation
    if owner.is_worker_env():
        raise OwnerOnlyError("workers cannot resume tasks")
    if owner.is_agent_env():
        state = runner.resume(args.task_id, by="cto", note=args.note or "")
        background.start_run(args.task_id)
        limit = settings.cto_resume_limit()
        count = f"{state['cto_resumes']}/{limit}" if limit is not None else f"{state['cto_resumes']}, no limit"
        print(f"{state['task_id']} status=running (resumed by Hermes {count})")
        return 0
    owner.require_owner("resume task", confirm_token=args.task_id)
    state = runner.resume(args.task_id, by="owner", note=args.note or "")
    print(f"{state['task_id']} status={state['status']}")
    return 0


def _chain(args) -> int:
    verdicts = chain.chain(args.task_id)
    ok, reason = chain.chain_valid(args.task_id)
    if args.json:
        print(json.dumps({"valid": ok, "reason": reason, "stages": [asdict(v) for v in verdicts]}))
        return 0
    for v in verdicts:
        commit = v.commit[:10] if v.commit else "-"
        print(f"{v.stage_index}  {v.role}  run={v.run_id or '-'}  outcome={v.outcome or '-'}  "
              f"commit={commit}  {'valid' if v.valid else 'INVALID'}")
    print(f"chain: {reason}" if ok else f"chain invalid: {reason}")
    return 0


def _accept(args) -> int:
    state = accept.accept(args.task_id, note=args.note)
    commit = state["accepted"]["commit"]
    print(f"accepted {state['task_id']} at {commit[:10]} (branch {state['branch']}, not pushed)")
    return 0


def _reject(args) -> int:
    state = accept.reject(args.task_id, args.finding)
    print(f"{state['task_id']} status={state['status']}")
    return 0


def _cancel(args) -> int:
    state = accept.cancel(args.task_id, args.reason)
    print(f"{state['task_id']} status={state['status']}")
    return 0


def register(subparsers) -> None:
    p = subparsers.add_parser("task", help="create and inspect tasks")
    sub = p.add_subparsers(dest="task_cmd", required=True)

    n = sub.add_parser("new", help="create a task (Kanban card + worktree)")
    n.add_argument("--title", required=True)
    n.add_argument("--body", required=True)
    n.add_argument("--acceptance", action="append", default=[])
    n.add_argument("--pipeline", required=True)
    n.add_argument("--project")
    n.add_argument("--cwd")
    n.add_argument("--json", action="store_true", help="machine output")
    n.add_argument("--briefs", metavar="FILE.yaml", help="per-stage briefs (text or file, test_commands)")
    n.add_argument("--draft", action="store_true", help="save the task without starting it")
    n.set_defaults(func=_new)

    st = sub.add_parser("start", help="start a draft (or restart a running task) in the background")
    st.add_argument("task_id")
    st.set_defaults(func=_start)

    ed = sub.add_parser("edit", help="edit a draft before it starts")
    ed.add_argument("task_id")
    ed.add_argument("--title")
    ed.add_argument("--body")
    ed.add_argument("--acceptance", action="append", default=[])
    ed.add_argument("--pipeline")
    ed.add_argument("--briefs", metavar="FILE.yaml", help="replace the per-stage briefs")
    ed.set_defaults(func=_edit)

    sh = sub.add_parser("show", help="show task state and runs")
    sh.add_argument("task_id")
    sh.add_argument("--json", action="store_true", help="machine output")
    sh.set_defaults(func=_show)

    ls = sub.add_parser("list", help="list tasks")
    ls.add_argument("--project")
    ls.add_argument("--json", action="store_true", help="machine output")
    ls.set_defaults(func=_list)

    r = sub.add_parser("run", help="run the pipeline stages for a task")
    r.add_argument("task_id")
    r.add_argument("--max-steps", type=int, default=30)
    r.add_argument("--json", action="store_true", help="machine output")
    r.set_defaults(func=_run)

    a = sub.add_parser("answer", help="answer a worker's question")
    a.add_argument("task_id")
    a.add_argument("text")
    a.set_defaults(func=_answer)

    rs = sub.add_parser(
        "resume",
        help="resume a blocked task (owner, or Hermes with --note; max 2 Hermes resumes)",
    )
    rs.add_argument("task_id")
    rs.add_argument("--note", default="", help="what changed / what to do differently (required for Hermes)")
    rs.set_defaults(func=_resume)

    ch = sub.add_parser("chain", help="show which stage approvals are valid for the current commit")
    ch.add_argument("task_id")
    ch.add_argument("--json", action="store_true", help="machine output")
    ch.set_defaults(func=_chain)

    ac = sub.add_parser("accept", help="CTO: accept a task in review (does not push or merge)")
    ac.add_argument("task_id")
    ac.add_argument("--note", default="")
    ac.set_defaults(func=_accept)

    rj = sub.add_parser("reject", help="CTO: send a task in review back to the writer")
    rj.add_argument("task_id")
    rj.add_argument("--finding", action="append", required=True)
    rj.set_defaults(func=_reject)

    cn = sub.add_parser("cancel", help="CTO: cancel a task")
    cn.add_argument("task_id")
    cn.add_argument("--reason", required=True)
    cn.set_defaults(func=_cancel)
