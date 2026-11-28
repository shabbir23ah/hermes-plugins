"""Owner-only gate: refuses agents and non-interactive callers."""

from __future__ import annotations

import os
import sys

from orch.errors import OwnerOnlyError

AGENT_ENV_MARKERS = ("HERMES_SESSION_ID", "HERMES_AGENT", "HERMES_KANBAN_TASK", "ORCH_WORKER")


def is_worker_env() -> bool:
    """True when running inside an orch worker / role profile (never allowed to resume)."""
    if os.environ.get("ORCH_WORKER") or os.environ.get("HERMES_KANBAN_TASK"):
        return True
    if os.environ.get("HERMES_SESSION_PROFILE", "").startswith("orch-"):
        return True
    home = os.environ.get("HERMES_HOME", "")
    return bool(home) and os.path.basename(home.rstrip("/")).startswith("orch-")


def is_agent_env() -> bool:
    """True for a Hermes agent session (the CTO) that is not a worker."""
    if is_worker_env():
        return False
    return any(os.environ.get(m) for m in ("HERMES_SESSION_ID", "HERMES_AGENT"))


def require_owner(action: str, *, confirm_token: str, stdin=None, stdout=None) -> None:
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    refusal = OwnerOnlyError(f"{action} must be done by the owner in an interactive terminal")
    if any(os.environ.get(m) for m in AGENT_ENV_MARKERS):
        raise refusal
    isatty = getattr(stdin, "isatty", None)
    if isatty is None or not isatty():
        raise refusal
    stdout.write(f"Type '{confirm_token}' to confirm {action}: ")
    stdout.flush()
    line = stdin.readline()
    if line.strip() != confirm_token:
        raise OwnerOnlyError("confirmation did not match")
