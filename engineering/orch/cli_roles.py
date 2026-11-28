from __future__ import annotations

import json
import sys
from pathlib import Path

from orch import roles
from orch.owner import require_owner
from orch.errors import NotFoundError


def _list(args) -> int:
    items = roles.list_roles()
    if args.json:
        print(json.dumps([r.to_dict() for r in items]))
    else:
        for r in items:
            print(f"{r.name}  v{r.version}  {r.harness}/{r.access}  {r.description}")
    return 0


def _show(args) -> int:
    role = roles.load_role(args.name)
    if args.json:
        print(json.dumps(role.to_dict()))
    else:
        print(roles.dump_role_yaml(role), end="")
    return 0


def _validate(args) -> int:
    path = Path(args.file)
    if not path.is_file():
        raise NotFoundError(f"file not found: {path}")
    problems = roles.role_problems_for_file(path)
    if problems:
        for p in problems:
            print(f"- {p}", file=sys.stderr)
        return 1
    print("ok")
    return 0


def _draft(args) -> int:
    path = Path(args.file)
    if not path.is_file():
        raise NotFoundError(f"file not found: {path}")
    role = roles.save_draft(path)
    print(f"draft saved: {role.name} (inactive until the owner approves)")
    return 0


def _drafts(args) -> int:
    items = roles.list_drafts()
    if args.json:
        print(json.dumps([r.to_dict() for r in items]))
    else:
        for r in items:
            print(f"{r.name}  {r.harness}/{r.access}  {r.description}")
    return 0


def _diff(args) -> int:
    print(roles.diff_draft(args.name), end="")
    return 0


def _approve(args) -> int:
    roles.load_draft(args.name)
    require_owner(f"approve role {args.name}", confirm_token=args.name)
    role = roles.approve_draft(args.name, create_profile=not args.no_profile)
    print(f"approved {role.name} v{role.version}")
    return 0


def _worker(args) -> int:
    role = roles.draft_worker_change(
        args.name, preset=args.preset, harness=args.harness, model=args.model,
        provider=args.provider, effort=args.effort,
    )
    print(
        f"draft saved: {role.name} uses {role.harness}/{role.model or '-'} "
        f"(approve with: orch role approve {role.name})"
    )
    return 0


def _presets(args) -> int:
    if args.json:
        print(json.dumps(roles.WORKER_PRESETS))
    else:
        for name, spec in roles.WORKER_PRESETS.items():
            extra = f"  provider={spec['provider']}" if spec.get("provider") else ""
            print(f"{name}  {spec['harness']}/{spec['model']}{extra}")
    return 0


def _retire(args) -> int:
    roles.load_role(args.name)
    require_owner(f"retire role {args.name}", confirm_token=args.name)
    roles.retire_role(args.name)
    print(f"retired {args.name}")
    return 0


def register(subparsers) -> None:
    p = subparsers.add_parser("role", help="inspect and validate roles")
    sub = p.add_subparsers(dest="role_cmd", required=True)

    ls = sub.add_parser("list", help="list active roles")
    ls.add_argument("--json", action="store_true", help="machine output")
    ls.set_defaults(func=_list)

    sh = sub.add_parser("show", help="show one active role")
    sh.add_argument("name")
    sh.add_argument("--json", action="store_true", help="machine output")
    sh.set_defaults(func=_show)

    va = sub.add_parser("validate", help="validate a role file")
    va.add_argument("file")
    va.set_defaults(func=_validate)

    dr = sub.add_parser("draft", help="save a role file as an inactive draft")
    dr.add_argument("file")
    dr.set_defaults(func=_draft)

    ds = sub.add_parser("drafts", help="list drafts")
    ds.add_argument("--json", action="store_true", help="machine output")
    ds.set_defaults(func=_drafts)

    df = sub.add_parser("diff", help="diff a draft against the active role")
    df.add_argument("name")
    df.set_defaults(func=_diff)

    ap = sub.add_parser("approve", help="approve a draft (owner only)")
    ap.add_argument("name")
    ap.add_argument("--no-profile", action="store_true", help="skip Hermes profile creation")
    ap.set_defaults(func=_approve)

    wk = sub.add_parser("worker", help="draft a worker/model change for a role")
    wk.add_argument("name")
    grp = wk.add_mutually_exclusive_group(required=True)
    grp.add_argument("--preset", help="worker preset (see: orch role presets)")
    grp.add_argument("--harness", help="harness: codex, devin, hermes or command")
    wk.add_argument("--model")
    wk.add_argument("--provider")
    wk.add_argument("--effort")
    wk.set_defaults(func=_worker)

    pr = sub.add_parser("presets", help="list worker presets")
    pr.add_argument("--json", action="store_true", help="machine output")
    pr.set_defaults(func=_presets)

    rt = sub.add_parser("retire", help="retire an active role (owner only)")
    rt.add_argument("name")
    rt.set_defaults(func=_retire)
