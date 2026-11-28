"""Codex CLI harness (`codex exec`).

Effort levels map 1:1 onto codex `model_reasoning_effort`; `xhigh` maps to codex `xhigh`.

Codex's own `--sandbox read-only|workspace-write` uses macOS `sandbox-exec`, which cannot nest
inside orch's `sandbox-exec` wrapper (`sandbox_apply: Operation not permitted`, exit 71). So we
always pass `--sandbox danger-full-access` (documented by Codex for externally sandboxed
environments); orch's OS sandbox and `check_after` are the real limits. `SANDBOX` documents the
mapping Codex's own sandbox would have used and is intentionally NOT passed.

The result file lives in `run_dir/tmp`, which is inside the worker's write allowlist.
"""

from __future__ import annotations

import os
from pathlib import Path

from orch import contract
from orch.harness.base import Launch
from orch.roles import Role

SANDBOX = {"read-only": "read-only", "test-only": "read-only", "write": "workspace-write"}


class CodexHarness:
    name = "codex"

    def build(self, role: Role, prompt: str, *, cwd: Path, run_dir: Path) -> Launch:
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        schema = contract.write_schema(run_dir / "schema.json")
        (run_dir / "prompt.md").write_text(prompt, encoding="utf-8")
        (run_dir / "tmp").mkdir(parents=True, exist_ok=True)
        final = run_dir / "tmp" / "final.txt"
        codex_bin = os.environ.get("ORCH_CODEX_BIN", "codex")
        argv = [
            codex_bin, "exec", "--skip-git-repo-check", "--ephemeral", "--color", "never",
            "-m", role.model, "-c", f'model_reasoning_effort="{role.effort}"',
            "--sandbox", "danger-full-access", "-C", str(cwd),
            "--output-schema", str(schema), "-o", str(final), "-",
        ]
        return Launch(argv=argv, cwd=Path(cwd), stdin_text=prompt, result_file=final, run_dir=run_dir)
