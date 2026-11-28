from __future__ import annotations

import json

from orch import policy, projects


def _list(args) -> int:
    items = projects.list_projects()
    if args.json:
        print(json.dumps([p.to_dict() for p in items]))
    else:
        for p in items:
            print(f"{p.slug}  {p.name}  {p.board_slug or '-'}  {p.primary_path or '-'}")
    return 0


def _resolve(args) -> int:
    p = projects.resolve(project=args.project, cwd=args.cwd)
    if args.json:
        print(json.dumps(p.to_dict()))
    else:
        print(f"{p.slug}  {p.name}  board={p.board_slug or '-'}  {p.primary_path or '-'}")
    return 0


def _ensure_board(args) -> int:
    board = projects.ensure_board(args.project)
    print(f"{args.project} -> board {board}")
    return 0


def _policy(args) -> int:
    pol = policy.load_policy(args.project)
    if args.json:
        print(json.dumps(pol.to_dict()))
    else:
        d = pol.to_dict()
        for key in d:
            print(f"{key}: {json.dumps(d[key])}")
    return 0


def register(subparsers) -> None:
    p = subparsers.add_parser("project", help="Desktop projects and their boards")
    sub = p.add_subparsers(dest="project_cmd", required=True)

    ls = sub.add_parser("list", help="list Desktop projects")
    ls.add_argument("--json", action="store_true", help="machine output")
    ls.set_defaults(func=_list)

    rs = sub.add_parser("resolve", help="find the project for --project or a path")
    rs.add_argument("--project")
    rs.add_argument("--cwd")
    rs.add_argument("--json", action="store_true", help="machine output")
    rs.set_defaults(func=_resolve)

    eb = sub.add_parser("ensure-board", help="create and bind the project's board")
    eb.add_argument("project")
    eb.set_defaults(func=_ensure_board)

    po = sub.add_parser("policy", help="show the project's effective standing rules")
    po.add_argument("project")
    po.add_argument("--json", action="store_true", help="machine output")
    po.set_defaults(func=_policy)
