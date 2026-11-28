from __future__ import annotations

import json
import sys

from orch import pipelines


def _set(args) -> int:
    stages = [s.strip() for s in args.stages.split(",")]
    p = pipelines.save_pipeline(args.project, args.name, stages, args.description or "")
    print(f"saved {p.project}/{p.name}: {' -> '.join(p.stages)}")
    return 0


def _show(args) -> int:
    p = pipelines.load_pipeline(args.project, args.name)
    if args.json:
        print(json.dumps(p.to_dict()))
    else:
        print(f"{p.project}/{p.name}: {' -> '.join(p.stages)}")
        if p.description:
            print(p.description)
    return 0


def _list(args) -> int:
    items = pipelines.list_pipelines(args.project)
    if args.json:
        print(json.dumps([p.to_dict() for p in items]))
    else:
        for p in items:
            print(f"{p.name}  {' -> '.join(p.stages)}")
    return 0


def _validate(args) -> int:
    problems = pipelines.pipeline_problems(args.project, args.name)
    if problems:
        for p in problems:
            print(f"- {p}", file=sys.stderr)
        return 1
    print("ok")
    return 0


def register(subparsers) -> None:
    p = subparsers.add_parser("pipeline", help="per-project pipelines")
    sub = p.add_subparsers(dest="pipeline_cmd", required=True)

    st = sub.add_parser("set", help="create or replace a pipeline")
    st.add_argument("project")
    st.add_argument("name")
    st.add_argument("--stages", required=True, help="comma-separated role names")
    st.add_argument("--description", default="")
    st.set_defaults(func=_set)

    sh = sub.add_parser("show", help="show one pipeline")
    sh.add_argument("project")
    sh.add_argument("name")
    sh.add_argument("--json", action="store_true", help="machine output")
    sh.set_defaults(func=_show)

    ls = sub.add_parser("list", help="list a project's pipelines")
    ls.add_argument("project")
    ls.add_argument("--json", action="store_true", help="machine output")
    ls.set_defaults(func=_list)

    va = sub.add_parser("validate", help="validate a saved pipeline")
    va.add_argument("project")
    va.add_argument("name")
    va.set_defaults(func=_validate)
