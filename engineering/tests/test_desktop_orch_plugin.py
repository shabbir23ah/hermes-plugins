import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = ROOT / "desktop-plugin" / "orch"
ALLOWED = {"@hermes/plugin-sdk", "react", "react/jsx-runtime"}

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def test_logic_unit_tests():
    r = subprocess.run(
        ["node", "--test", str(PLUGIN_DIR / "test" / "logic.test.mjs")],
        capture_output=True, text=True, timeout=120,
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_built_plugin_imports_and_size():
    p = PLUGIN_DIR / "plugin.js"
    assert p.exists()
    text = p.read_text(encoding="utf-8")
    specs = set(re.findall(r'from "([^"]+)"', text))
    assert specs <= ALLOWED, specs - ALLOWED
    assert 'var ID = "orch"' in text
    assert "Engineering" in text
    assert "/orch" in text
    assert p.stat().st_size < 512 * 1024


def test_built_plugin_parses_as_esm():
    text = (PLUGIN_DIR / "plugin.js").read_text(encoding="utf-8")
    r = subprocess.run(
        ["node", "--input-type=module", "--check"],
        input=text, capture_output=True, text=True, timeout=60,
    )
    assert r.returncode == 0, r.stderr


def test_old_plugin_removed():
    assert not (ROOT / "desktop-plugin" / "project-kanban").exists()
