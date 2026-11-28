"""orch settings: show the owner's settings (read-only; the owner changes them in Desktop)."""

from __future__ import annotations

import json

from orch import settings


def _show(args) -> int:
    cfg = settings.load()
    if args.json:
        print(json.dumps(cfg))
    else:
        limit = cfg["cto_resume_limit"]
        print(f"cto_resume_limit: {'unlimited' if limit is None else limit}")
    return 0


def register(subparsers) -> None:
    p = subparsers.add_parser("settings", help="owner settings (read-only)")
    sub = p.add_subparsers(dest="settings_cmd", required=True)
    s = sub.add_parser("show", help="show the current settings")
    s.add_argument("--json", action="store_true", help="machine output")
    s.set_defaults(func=_show)
