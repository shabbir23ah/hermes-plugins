"""Owner settings (orch_home/settings.yaml). Read-only for agents; the UI writes it."""

from __future__ import annotations

import yaml

from orch import paths
from orch.errors import ValidationError

DEFAULTS: dict = {"cto_resume_limit": 2}
_LIMIT_MSG = "settings: cto_resume_limit must be a whole number 0-100, or empty for unlimited"


def load() -> dict:
    cfg = dict(DEFAULTS)
    path = paths.settings_file()
    if not path.exists():
        return cfg
    try:
        data = yaml.safe_load(path.read_text())
    except (yaml.YAMLError, OSError) as exc:
        raise ValidationError(f"settings file {path} is not valid YAML: {exc}") from None
    if data is None:
        return cfg
    if not isinstance(data, dict):
        raise ValidationError(f"settings file {path} must be a mapping of keys to values")
    for key in data:
        if key not in DEFAULTS:
            raise ValidationError(f"settings: unknown key {key!r}")
    if "cto_resume_limit" in data:
        v = data["cto_resume_limit"]
        if v is not None and (isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 100):
            raise ValidationError(_LIMIT_MSG)
        cfg["cto_resume_limit"] = v
    return cfg


def cto_resume_limit() -> int | None:
    return load()["cto_resume_limit"]
