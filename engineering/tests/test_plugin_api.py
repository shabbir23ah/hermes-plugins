import importlib.util
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from orch import roles, runs  # noqa: E402

PLUGIN = Path(__file__).resolve().parents[1] / "hermes-plugin" / "orch" / "dashboard"


def load_plugin(name="orch_plugin_api"):
    spec = importlib.util.spec_from_file_location(name, PLUGIN / "plugin_api.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(load_plugin().router, prefix="/api/plugins/orch")
    return TestClient(app)


def url(path):
    return "/api/plugins/orch" + path


ROLE = {
    "name": "reviewer", "description": "Reviews", "harness": "codex", "model": "gpt-5",
    "access": "read-only", "soul": "s", "instructions": "i",
}


def test_manifest():
    m = json.loads((PLUGIN / "manifest.json").read_text())
    assert m["name"] == "orch" and m["api"] == "plugin_api.py" and m["tab"] == {"hidden": True}


def test_get_roles_empty(client):
    r = client.get(url("/roles"))
    assert r.status_code == 200 and r.json() == []
    assert client.get(url("/roles/drafts")).json() == []
    assert "codex" in client.get(url("/roles/presets")).json()


def test_draft_invalid_lists_all_problems(client):
    r = client.post(url("/roles/drafts"), json={"role": {"name": "x", "harness": "nope"}})
    assert r.status_code == 400
    body = r.json()
    assert body["code"] == 1 and len(body["problems"]) >= 4
    assert all(p in body["error"] for p in body["problems"])
    assert roles.list_drafts() == []


def test_draft_then_approve_flow(client, monkeypatch):
    monkeypatch.setattr("orch.profiles.ensure_profile", lambda role: None)
    assert client.post(url("/roles/drafts"), json={"role": ROLE}).status_code == 200
    assert [d["name"] for d in client.get(url("/roles/drafts")).json()] == ["reviewer"]
    assert "reviewer" in client.get(url("/roles/reviewer/diff")).json()["diff"]
    r = client.post(url("/roles/reviewer/approve"), json={"confirm": "nope"})
    assert r.status_code == 403 and r.json()["code"] == 3
    assert roles.list_roles() == []
    r = client.post(url("/roles/reviewer/approve"), json={"confirm": "reviewer"})
    assert r.status_code == 200 and r.json()["version"] == 1
    r = client.post(url("/roles/reviewer/retire"), json={"confirm": "bad"})
    assert r.status_code == 403
    assert client.post(url("/roles/reviewer/retire"), json={"confirm": "reviewer"}).status_code == 200


def test_not_found_and_bad_body(client):
    assert client.get(url("/tasks/t_nope")).status_code == 404
    assert client.get(url("/roles/ghost/diff")).status_code == 404
    r = client.post(url("/roles/reviewer/approve"), json={})
    assert r.status_code == 400 and "confirm" in r.json()["error"]
    r = client.post(url("/roles/reviewer/approve"), content="not json")
    assert r.status_code == 400


def test_tasks_and_notify_and_policy(client):
    assert client.get(url("/notify")).json()["macos"] is True
    r = client.post(url("/notify"), json={"config": {"events": ["bogus"]}})
    assert r.status_code == 400
    r = client.post(url("/policy"), json={"project": "demo", "policy": {"max_changed_files": 3}})
    assert r.status_code == 200 and r.json()["max_changed_files"] == 3
    assert client.get(url("/policy?project=demo")).json()["max_changed_files"] == 3
    r = client.post(url("/tasks/t_nope/cancel"), json={"reason": "x"})
    assert r.status_code == 404


def test_resume_wrong_confirm_403(client):
    runs.save_state({
        "task_id": "t_1", "status": "blocked", "stages": ["w"], "stage_index": 0,
        "attempts": {"w": 1}, "board": "b", "runs": [],
    })
    r = client.post(url("/tasks/t_1/resume"), json={"confirm": "x"})
    assert r.status_code == 403


def test_role_profile_409(client):
    for method, path, kw in (
        ("get", "/roles?profile=orch-reviewer", {}),
        ("post", "/roles/drafts?profile=orch-x", {"json": {"role": ROLE}}),
        ("post", "/notify?profile=orch-x", {"content": "garbage"}),
    ):
        r = getattr(client, method)(url(path), **kw)
        assert r.status_code == 409 and r.json() == {"error": "role profile"}
    assert client.get(url("/roles?profile=default")).status_code == 200


def test_orch_not_installed_503(monkeypatch):
    real_import = __import__

    def fake_import(name, *a, **kw):
        if name == "orch" or name.startswith("orch."):
            raise ImportError("no orch here")
        return real_import(name, *a, **kw)

    saved = {k: v for k, v in sys.modules.items() if k == "orch" or k.startswith("orch.")}
    for k in saved:
        monkeypatch.delitem(sys.modules, k)
    monkeypatch.setattr("builtins.__import__", fake_import)
    mod = load_plugin("orch_plugin_api_503")
    monkeypatch.undo()
    sys.modules.update(saved)

    app = FastAPI()
    app.include_router(mod.router)
    c = TestClient(app)
    for r in (c.get("/roles"), c.post("/notify", json={"config": {}})):
        assert r.status_code == 503
        assert r.json()["error"].startswith("orch not installed: ImportError: no orch here")


def test_new_task_start_flag_and_edit_route(client, monkeypatch):
    seen = {}

    def fake_create(**kw):
        seen.update(kw)
        return {"task_id": "t_1", "title": kw["title"], "status": "draft" if not kw["start"] else "running",
                "stages": [], "runs": []}

    monkeypatch.setattr("orch.tasks.create_task", fake_create)
    base = {"project": "demo", "title": "T", "pipeline": "std"}
    r = client.post(url("/tasks"), json={**base, "start": False})
    assert r.status_code == 200 and seen["start"] is False and r.json()["status"] == "draft"
    r = client.post(url("/tasks"), json=base)
    assert r.status_code == 200 and seen["start"] is True
    r = client.post(url("/tasks"), json={**base, "start": "no"})
    assert r.status_code == 400 and "start" in r.json()["error"]

    runs.save_state({
        "task_id": "t_2", "status": "draft", "stages": ["w"], "stage_index": 0,
        "attempts": {"w": 0}, "board": "b", "runs": [],
    })
    r = client.post(url("/tasks/t_2/edit"), json={"changes": {"status": "running"}})
    assert r.status_code == 400 and "unknown key" in r.json()["error"]
    assert client.post(url("/tasks/t_2/edit"), json={}).status_code == 400


def test_briefs_on_create_and_edit(client, monkeypatch):
    seen = {}

    def fake_create(**kw):
        seen.update(kw)
        return {"task_id": "t_1", "title": kw["title"], "status": "draft", "stages": [], "runs": []}

    monkeypatch.setattr("orch.tasks.create_task", fake_create)
    base = {"project": "demo", "title": "T", "pipeline": "std"}
    r = client.post(url("/tasks"), json={**base, "briefs": {"dev": {"text": "x"}}})
    assert r.status_code == 200 and seen["briefs"] == {"dev": {"text": "x"}}
    r = client.post(url("/tasks"), json={**base, "briefs": "nope"})
    assert r.status_code == 400 and "briefs" in r.json()["error"]

    edits = {}
    monkeypatch.setattr("orch.tasks.update_draft", lambda tid, **kw: edits.update(kw) or {
        "task_id": tid, "status": "draft", "stages": [], "runs": []})
    r = client.post(url("/tasks/t_2/edit"), json={"changes": {"briefs": {"qa": {"test_commands": ["t"]}}}})
    assert r.status_code == 200 and edits == {"briefs": {"qa": {"test_commands": ["t"]}}}


def test_invalid_briefs_are_400_with_problems(client, monkeypatch):
    from orch.errors import ValidationError

    def boom(**kw):
        raise ValidationError("dev: brief file not found at 0123456789: docs/x.md")

    monkeypatch.setattr("orch.tasks.create_task", boom)
    r = client.post(url("/tasks"), json={"project": "demo", "title": "T", "pipeline": "std",
                                         "briefs": {"dev": {"file": "docs/x.md"}}})
    assert r.status_code == 400 and r.json()["code"] == 1
    assert "docs/x.md" in r.json()["error"]
