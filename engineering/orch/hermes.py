"""The only place that runs the `hermes` CLI."""

from __future__ import annotations

import json
import os
import subprocess
from typing import Any

from orch.errors import OrchError, PreconditionError


class HermesError(OrchError):
    code = 5

    def __init__(self, returncode: int, stdout: str, stderr: str):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        msg = f"hermes exited {returncode}: {stderr.strip() or stdout.strip()}"
        super().__init__(msg[:500])


def hermes_bin() -> str:
    return os.environ.get("ORCH_HERMES_BIN", "hermes")


def run_hermes(
    args: list[str],
    *,
    board: str | None = None,
    check: bool = True,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    """Run hermes. With `board`, runs `hermes kanban --board BOARD <args>`."""
    cmd = [hermes_bin()]
    if board is not None:
        cmd += ["kanban", "--board", board]
    cmd += list(args)
    try:
        proc = subprocess.run(
            cmd,
            text=True,
            capture_output=True,
            env=os.environ.copy(),
            timeout=timeout,
        )
    except FileNotFoundError:
        raise PreconditionError("hermes CLI not found") from None
    if check and proc.returncode != 0:
        raise HermesError(proc.returncode, proc.stdout, proc.stderr)
    return proc


def run_hermes_json(args: list[str], *, board: str | None = None) -> Any:
    return json.loads(run_hermes(args, board=board).stdout)
