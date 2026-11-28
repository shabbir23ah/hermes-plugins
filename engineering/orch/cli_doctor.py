"""orch doctor: environment and configuration checks."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys

from orch import notify, paths, pipelines, projects, roles, sandbox
from orch.errors import OrchError
from orch.hermes import hermes_bin, run_hermes

EXIT_FAILED = 5


def _check(name: str, ok: bool, detail: str) -> dict:
    return {"name": name, "ok": ok, "detail": detail}


def _check_hermes() -> dict:
    if shutil.which(hermes_bin()) is None:
        return _check("hermes", False, f"{hermes_bin()} not found on PATH")
    try:
        proc = run_hermes(["--version"], check=False, timeout=30)
    except Exception as e:  # noqa: BLE001 - report any failure to run
        return _check("hermes", False, f"hermes --version failed: {e}")
    out = (proc.stdout or proc.stderr).strip().splitlines()
    if proc.returncode != 0:
        return _check("hermes", False, f"hermes --version exited {proc.returncode}")
    return _check("hermes", True, out[0] if out else "ok")


def _check_codex() -> dict:
    name = os.environ.get("ORCH_CODEX_BIN", "codex")
    found = shutil.which(name)
    if found is None:
        return _check("codex", False, f"{name} not found on PATH")
    return _check("codex", True, found)


def _check_devin() -> dict:
    name = os.environ.get("ORCH_DEVIN_BIN", "devin")
    found = shutil.which(name)
    if found is None:
        return _check("devin", False, f"{name} not found on PATH")
    return _check("devin", True, found)


def _check_sandbox() -> dict:
    ok = os.access(sandbox.SANDBOX_EXEC, os.X_OK) and os.path.isfile(sandbox.SANDBOX_EXEC)
    return _check("sandbox-exec", ok, sandbox.SANDBOX_EXEC if ok else f"{sandbox.SANDBOX_EXEC} not executable")


def _check_orch_home() -> dict:
    home = paths.orch_home()
    probe = home
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    ok = probe.is_dir() and os.access(probe, os.W_OK | os.X_OK)
    if not ok:
        detail = f"{home} is not writable"
    elif home.exists():
        detail = str(home)
    else:
        detail = f"{home} (not created yet; {probe} writable)"
    return _check("orch_home writable", ok, detail)


def _load_roles() -> tuple[list[roles.Role], list[str]]:
    """Return valid roles and per-file problem lines."""
    good: list[roles.Role] = []
    problems: list[str] = []
    d = paths.roles_dir()
    files = sorted(d.glob("*.yaml")) if d.is_dir() else []
    for f in files:
        probs = roles.role_problems_for_file(f, require_version=True)
        if probs:
            problems.append(f"{f.stem}: " + "; ".join(probs))
            continue
        try:
            good.append(roles.load_role_file(f, require_version=True))
        except OrchError as e:
            problems.append(f"{f.stem}: {e}")
    return good, problems


def _check_roles(good: list[roles.Role], problems: list[str]) -> dict:
    if problems:
        return _check("roles valid", False, " | ".join(problems))
    return _check("roles valid", True, f"{len(good)} active role(s)")


def _check_profiles(good: list[roles.Role]) -> dict:
    missing = [
        r.name for r in good
        if r.harness == "hermes" and not (paths.profiles_root() / r.profile_name).is_dir()
    ]
    if missing:
        return _check("hermes profiles", False, "missing profile dir for role(s): " + ", ".join(missing))
    n = sum(1 for r in good if r.harness == "hermes")
    return _check("hermes profiles", True, f"{n} hermes role(s) have profiles")


def _check_env_keys(good: list[roles.Role]) -> dict:
    wanted = {r.name: r.env_keys for r in good if r.env_keys}
    if not wanted:
        return _check("env keys", True, "no role needs env keys")
    secrets = sandbox.owner_secrets()
    unresolved: list[str] = []
    for name, keys in wanted.items():
        for key in keys:
            if key not in os.environ and key not in secrets:
                unresolved.append(f"{name}:{key}")
    if unresolved:
        return _check("env keys", False, "unresolvable (role:key): " + ", ".join(unresolved))
    names = sorted({k for keys in wanted.values() for k in keys})
    return _check("env keys", True, "all resolvable: " + ", ".join(names))


def _project_list() -> tuple[list[projects.Project], str | None]:
    try:
        return projects.list_projects(), None
    except (sqlite3.Error, OSError, OrchError) as e:
        return [], str(e)


def _check_pipelines(plist: list[projects.Project], err: str | None) -> dict:
    if err:
        return _check("pipelines valid", False, f"cannot read projects: {err}")
    bad: list[str] = []
    total = 0
    for p in plist:
        d = paths.pipelines_dir(p.slug)
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.yaml")):
            total += 1
            try:
                probs = pipelines.pipeline_problems(p.slug, f.stem)
            except OrchError as e:
                probs = [str(e)]
            if probs:
                bad.append(f"{p.slug}/{f.stem}: " + "; ".join(probs))
    if bad:
        return _check("pipelines valid", False, " | ".join(bad))
    return _check("pipelines valid", True, f"{total} pipeline(s) across {len(plist)} project(s)")


def _check_boards(plist: list[projects.Project], err: str | None) -> dict:
    if err:
        return _check("project boards", True, f"projects unavailable: {err}")
    unbound = [p.slug for p in plist if not p.board_slug]
    if unbound:
        return _check("project boards", True, f"unbound: {', '.join(unbound)}")
    return _check("project boards", True, f"all {len(plist)} project(s) bound")


def _check_notify() -> dict:
    try:
        cfg = notify.load_config()
    except OrchError as e:
        return _check("notify config", False, str(e))
    channels = []
    if cfg["macos"] and sys.platform == "darwin":
        channels.append("macos")
    if cfg["hermes"]:
        channels.append(f"hermes:{cfg['hermes_target']}")
    detail = ", ".join(channels) if channels else "no channel enabled"
    return _check("notify config", True, f"{detail}; events: {', '.join(cfg['events']) or 'none'}")


def run_checks() -> tuple[list[dict], bool]:
    """Return (checks, failed). Codex and devin are only fatal when an active role uses them."""
    good, problems = _load_roles()
    plist, perr = _project_list()
    codex = _check_codex()
    devin = _check_devin()
    uses_codex = any(r.harness == "codex" for r in good)
    uses_devin = any(r.harness == "devin" for r in good)
    checks = [
        _check_hermes(),
        codex,
        devin,
        _check_sandbox(),
        _check_orch_home(),
        _check_roles(good, problems),
        _check_profiles(good),
        _check_env_keys(good),
        _check_pipelines(plist, perr),
        _check_boards(plist, perr),
        _check_notify(),
    ]
    failed = any(not c["ok"] for c in checks if c["name"] not in ("codex", "devin"))
    if (uses_codex and not codex["ok"]) or (uses_devin and not devin["ok"]):
        failed = True
    return checks, failed


def _doctor(args) -> int:
    checks, failed = run_checks()
    if args.json:
        print(json.dumps(checks))
    else:
        for c in checks:
            print(f"[{'ok' if c['ok'] else 'FAIL'}] {c['name']}: {c['detail']}")
    return EXIT_FAILED if failed else 0


def register(subparsers) -> None:
    p = subparsers.add_parser("doctor", help="check the environment and configuration")
    p.add_argument("--json", action="store_true", help="machine output")
    p.set_defaults(func=_doctor)
