"""orch notify: check that owner notifications work."""

from __future__ import annotations

import json
import os

from orch import notify, paths


def _sample_state() -> dict:
    return {
        "task_id": "t_sample", "project": "sample", "title": "Sample task",
        "worktree": str(paths.orch_home()), "branch": "sample/t_sample-sample-task",
    }


def _test(args) -> int:
    cfg = notify.load_config()  # unknown keys / bad values -> ValidationError
    if os.environ.get("ORCH_NOTIFY") == "0":
        channels: list[str] = []
        note = "disabled by ORCH_NOTIFY=0"
    else:
        channels = notify.send(args.event, _sample_state(), "this is a test")
        note = ""
        if args.event not in cfg["events"]:
            note = f"event {args.event!r} is not enabled in notify.yaml"
    if args.json:
        print(json.dumps({"event": args.event, "channels": channels, "note": note}))
    else:
        print(f"sent via: {', '.join(channels) if channels else 'nothing'}" + (f" ({note})" if note else ""))
    return 0


def register(subparsers) -> None:
    p = subparsers.add_parser("notify", help="owner notifications")
    sub = p.add_subparsers(dest="notify_cmd", required=True)
    t = sub.add_parser("test", help="send a sample notification")
    t.add_argument("--event", choices=notify.EVENTS, default="review")
    t.add_argument("--json", action="store_true", help="machine output")
    t.set_defaults(func=_test)
