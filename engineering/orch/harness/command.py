"""Generic command harness: runs role.command, prompt on stdin, result on stdout."""

from __future__ import annotations

from pathlib import Path

from orch.harness.base import Launch
from orch.roles import Role


class CommandHarness:
    name = "command"

    def build(self, role: Role, prompt: str, *, cwd: Path, run_dir: Path) -> Launch:
        Path(run_dir).mkdir(parents=True, exist_ok=True)
        return Launch(argv=list(role.command), cwd=Path(cwd), stdin_text=prompt, result_file=None, run_dir=Path(run_dir))
