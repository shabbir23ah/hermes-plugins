"""Hermes profile harness (`hermes -p orch-<role> chat --oneshot`).

The answer is read from stdout; a leading `session_id: ...` line is ignored by
contract.extract_json.
"""

from __future__ import annotations

from pathlib import Path

from orch.harness.base import Launch
from orch.hermes import hermes_bin
from orch.roles import Role

TOOLSETS = {"read-only": "file", "test-only": "terminal,file", "write": "terminal,file"}


class HermesHarness:
    name = "hermes"

    def build(self, role: Role, prompt: str, *, cwd: Path, run_dir: Path) -> Launch:
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        prompt_file = run_dir / "prompt.md"
        prompt_file.write_text(prompt, encoding="utf-8")
        argv = [
            hermes_bin(), "-p", role.profile_name, "chat", "-Q", "--oneshot",
            "--query-file", str(prompt_file),
            "-m", role.model, "--reasoning", role.effort,
            "-t", TOOLSETS[role.access], "--max-turns", "150",
        ]
        if role.provider:
            argv += ["--provider", role.provider]
        argv += [x for s in role.skills for x in ("-s", s)]
        return Launch(argv=argv, cwd=Path(cwd), stdin_text=None, result_file=None, run_dir=run_dir)
