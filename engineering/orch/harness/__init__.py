"""Worker harness adapters."""

from __future__ import annotations

from orch.errors import ValidationError
from orch.harness.base import Harness, Launch, RunOutput, execute
from orch.harness.codex import CodexHarness
from orch.harness.command import CommandHarness
from orch.harness.devin import DevinHarness
from orch.harness.hermes_profile import HermesHarness

__all__ = ["Harness", "Launch", "RunOutput", "execute", "get_harness"]


def get_harness(name: str) -> Harness:
    harnesses = {
        "codex": CodexHarness,
        "devin": DevinHarness,
        "hermes": HermesHarness,
        "command": CommandHarness,
    }
    try:
        return harnesses[name]()
    except KeyError:
        raise ValidationError(
            f"unknown harness: {name!r} (expected one of {', '.join(harnesses)})"
        ) from None
