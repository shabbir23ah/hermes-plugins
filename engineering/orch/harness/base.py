"""Harness protocol and the shared process runner."""

from __future__ import annotations

import os
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from orch.roles import Role


@dataclass(frozen=True)
class Launch:
    argv: list[str]
    cwd: Path
    stdin_text: str | None
    result_file: Path | None  # file the worker writes its final message to; None = parse stdout
    run_dir: Path | None = None  # where stdout.log / stderr.log go (set by Harness.build)


@dataclass(frozen=True)
class RunOutput:
    exit_code: int | None
    timed_out: bool
    stdout: str
    stderr: str
    final_text: str
    duration_s: float


class Harness(Protocol):
    name: str

    def build(self, role: Role, prompt: str, *, cwd: Path, run_dir: Path) -> Launch: ...


def _killpg(pid: int, sig: int) -> None:
    try:
        os.killpg(pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def execute(
    launch: Launch,
    *,
    env: dict[str, str],
    timeout_s: int,
    wrap: list[str] | None = None,
) -> RunOutput:
    """Run a launch to completion (or timeout) in its own process group.

    stdout.log / stderr.log are written to ``launch.run_dir``.
    """
    argv = list(wrap or []) + list(launch.argv)
    run_dir = launch.run_dir
    if run_dir is None:
        run_dir = launch.result_file.parent if launch.result_file else Path(tempfile.mkdtemp(prefix="orch-run-"))
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)

    start = time.monotonic()
    timed_out = False
    exit_code: int | None
    try:
        proc = subprocess.Popen(
            argv,
            cwd=launch.cwd,
            env=env,
            stdin=subprocess.PIPE if launch.stdin_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
    except OSError as exc:
        stdout, stderr, exit_code = "", f"failed to start {argv[0]!r}: {exc}\n", 127
    else:
        try:
            stdout, stderr = proc.communicate(input=launch.stdin_text, timeout=timeout_s)
            exit_code = proc.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            exit_code = None
            _killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
            _killpg(proc.pid, signal.SIGKILL)  # also reaps stragglers holding the pipes
            try:
                stdout, stderr = proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                stdout, stderr = "", ""
        finally:
            if proc.poll() is None:
                _killpg(proc.pid, signal.SIGKILL)
                proc.wait()
    duration = time.monotonic() - start

    stdout = stdout or ""
    stderr = stderr or ""
    (run_dir / "stdout.log").write_text(stdout, encoding="utf-8")
    (run_dir / "stderr.log").write_text(stderr, encoding="utf-8")

    final_text = stdout
    if launch.result_file is not None and Path(launch.result_file).is_file():
        final_text = Path(launch.result_file).read_text(encoding="utf-8")

    return RunOutput(
        exit_code=exit_code,
        timed_out=timed_out,
        stdout=stdout,
        stderr=stderr,
        final_text=final_text,
        duration_s=duration,
    )
