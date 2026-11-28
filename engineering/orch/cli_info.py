from __future__ import annotations

import json

from orch import __version__, paths


def _info(args) -> int:
    data = {
        "version": __version__,
        "orch_home": str(paths.orch_home()),
        "hermes_home": str(paths.hermes_home()),
    }
    if args.json:
        print(json.dumps(data))
    else:
        for key, value in data.items():
            print(f"{key}: {value}")
    return 0


def register(subparsers) -> None:
    p = subparsers.add_parser("info", help="show version and locations")
    p.add_argument("--json", action="store_true", help="machine output")
    p.set_defaults(func=_info)
