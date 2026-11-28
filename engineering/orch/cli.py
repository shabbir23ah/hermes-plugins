"""orch command line entry point."""

from __future__ import annotations

import argparse
import importlib
import sys

from orch import __version__
from orch.errors import OrchError

# Names of modules `orch.cli_<name>`, each exposing `register(subparsers)`.
_AREAS: tuple[str, ...] = ("info", "roles", "pipelines", "projects", "tasks", "doctor", "notify", "settings")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="orch")
    parser.add_argument("--version", action="version", version=f"orch {__version__}")
    subparsers = parser.add_subparsers(dest="area", required=True)
    for name in _AREAS:
        importlib.import_module(f"orch.cli_{name}").register(subparsers)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except OrchError as e:
        print(f"orch: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    raise SystemExit(main())
