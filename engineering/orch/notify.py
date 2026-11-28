"""Owner notifications: macOS banner and optional `hermes send`. Never raises into a run."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import yaml

from orch import gitutil, paths
from orch.errors import ValidationError
from orch.hermes import hermes_bin

EVENTS = ("review", "done", "blocked", "question", "resumed")
_KNOWN_KEYS = ("macos", "hermes", "hermes_target", "events")
_SECRET_RE = re.compile(r"[A-Za-z0-9_\-]{32,}")
_MAX_BODY = 240


def _defaults() -> dict:
    return {"macos": True, "hermes": False, "hermes_target": "telegram", "events": list(EVENTS)}


def load_config() -> dict:
    cfg = _defaults()
    path = paths.notify_file()
    if not path.exists():
        return cfg
    try:
        data = yaml.safe_load(path.read_text())
    except (yaml.YAMLError, OSError) as exc:
        raise ValidationError(f"notify file {path} is not valid YAML: {exc}") from None
    if data is None:
        return cfg
    if not isinstance(data, dict):
        raise ValidationError(f"notify file {path} must be a mapping of keys to values")
    for key in data:
        if key not in _KNOWN_KEYS:
            raise ValidationError(f"notify: {key}: unknown key")
    for key in ("macos", "hermes"):
        if key in data:
            if not isinstance(data[key], bool):
                raise ValidationError(f"notify: {key} must be true or false")
            cfg[key] = data[key]
    if "hermes_target" in data:
        target = data["hermes_target"]
        if not isinstance(target, str) or not target.strip():
            raise ValidationError("notify: hermes_target must be a non-empty string")
        cfg["hermes_target"] = target.strip()
    if "events" in data:
        events = data["events"]
        if events is None:
            events = []
        if not isinstance(events, list) or not all(isinstance(e, str) for e in events):
            raise ValidationError("notify: events must be a list of event names")
        for e in events:
            if e not in EVENTS:
                raise ValidationError(f"notify: events: unknown event {e!r} (use {', '.join(EVENTS)})")
        cfg["events"] = list(events)
    return cfg


def _head10(state: dict) -> str:
    try:
        return gitutil.head(Path(state["worktree"]))[:10]
    except Exception:  # noqa: BLE001 - notification text must never fail a run
        return ""


def _clean(text: str) -> str:
    text = _SECRET_RE.sub("[redacted]", text)
    if len(text) > _MAX_BODY:
        text = text[: _MAX_BODY - 1] + "…"
    return text


def message(event: str, state: dict, detail: str = "") -> tuple[str, str]:
    if event not in EVENTS:
        raise ValueError(f"unknown notify event: {event}")
    title = f"orch · {state['project']}"
    name, task_id = state["title"], state["task_id"]
    if event == "review":
        body = f"Ready for CTO review: {name} ({task_id}) at {_head10(state)}"
    elif event == "done":
        body = (
            f"Accepted: {name} ({task_id}) at {_head10(state)}, "
            f"branch {state['branch']}, not pushed"
        )
    elif event == "blocked":
        body = f"Blocked: {name} ({task_id}): {detail}"
    elif event == "resumed":
        body = f"Resumed {name} ({task_id}) {detail}"
    else:
        body = f"Question on {name} ({task_id}): {detail}"
    return _clean(title), _clean(body)


def _applescript_quote(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _log(event: str, task_id: str, channel: str, result: str) -> None:
    try:
        path = paths.orch_home() / "notify.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        result = " ".join(result.split())[:200]
        with path.open("a") as fh:
            fh.write(f"{stamp} {event} {task_id} {channel} {result}\n")
    except Exception:  # noqa: BLE001 - logging is best effort
        pass


def _is_darwin() -> bool:
    return sys.platform == "darwin"


def _send_macos(title: str, body: str) -> None:
    script = (
        f'display notification "{_applescript_quote(body)}" '
        f'with title "{_applescript_quote(title)}"'
    )
    proc = subprocess.run(
        ["osascript", "-e", script], capture_output=True, text=True, timeout=10, check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"osascript exited {proc.returncode}: {(proc.stderr or '').strip()}")


def _send_hermes(target: str, body: str) -> None:
    # Owner's normal env on purpose: `hermes send` needs Hermes' own config.
    proc = subprocess.run(
        [hermes_bin(), "send", "-t", target, "-q", body],
        capture_output=True, text=True, timeout=30, check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"hermes send exited {proc.returncode}: {(proc.stderr or '').strip()}")


def send(event: str, state: dict, detail: str = "") -> list[str]:
    """Notify the owner; return the channels that succeeded. Never raises."""
    task_id = str(state.get("task_id", "")) if isinstance(state, dict) else ""
    try:
        if os.environ.get("ORCH_NOTIFY") == "0":
            return []
        cfg = load_config()
        if event not in cfg["events"]:
            return []
        title, body = message(event, state, detail)
    except Exception as exc:  # noqa: BLE001
        _log(event, task_id, "config", f"error: {exc}")
        return []

    ok: list[str] = []
    if cfg["macos"] and _is_darwin():
        try:
            _send_macos(title, body)
            ok.append("macos")
            _log(event, task_id, "macos", "ok")
        except Exception as exc:  # noqa: BLE001
            _log(event, task_id, "macos", f"error: {exc}")
    if cfg["hermes"]:
        try:
            _send_hermes(cfg["hermes_target"], f"{title}: {body}")
            ok.append("hermes")
            _log(event, task_id, "hermes", "ok")
        except Exception as exc:  # noqa: BLE001
            _log(event, task_id, "hermes", f"error: {exc}")
    return ok
