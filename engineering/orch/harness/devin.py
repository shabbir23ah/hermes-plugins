"""Devin CLI harness (`devin -p`).

Devin permission modes: `auto` allows read-only tools only; `accept-edits` adds workspace
edits but rejects shell commands needing confirmation (so tests cannot run); `dangerous`
allows all tools, including shell. Access levels map as read-only -> `auto`, and both
test-only and write -> `dangerous`. The macOS sandbox (write allowlist) and `check_after`
are the real limits on what a worker can change; `dangerous` only lets the worker run tests
and shell commands inside them.

`effort` is ignored for devin: pick the effort through the model name (e.g. `swe-2-max`).
"""

from __future__ import annotations

import os
from pathlib import Path

from orch.harness.base import Launch
from orch.roles import Role

MODE = {"read-only": "auto", "test-only": "dangerous", "write": "dangerous"}


class DevinHarness:
    name = "devin"

    def build(self, role: Role, prompt: str, *, cwd: Path, run_dir: Path) -> Launch:
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        prompt_file = run_dir / "prompt.md"
        prompt_file.write_text(prompt, encoding="utf-8")
        devin_bin = os.environ.get("ORCH_DEVIN_BIN", "devin")
        argv = [
            devin_bin, "--model", role.model, "--permission-mode", MODE[role.access],
            "--respect-workspace-trust", "false", "--prompt-file", str(prompt_file), "-p",
        ]
        return Launch(argv=argv, cwd=Path(cwd), stdin_text=None, result_file=None, run_dir=run_dir)
