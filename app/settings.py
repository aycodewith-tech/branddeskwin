"""Global settings (safety defaults are deliberately conservative)."""
from __future__ import annotations

from . import store
from .paths import SETTINGS_FILE

DEFAULTS: dict = {
    "company_name": "My Brand",
    "dry_run": True,            # simulate every action instead of touching the network
    "require_approval": True,   # human must approve before anything is executed
    "window_hours": 1,          # rate-limit window
    "rate_limits": {            # max executions per type per window
        "post": 30, "delete_post": 30, "like": 200, "comment": 40,
        "follow": 60, "dm": 50, "update_profile": 10, "create_account": 3,
    },
    "default_agent_id": "",
    "orchestrator_model": "",
    "language": "en",
}

_DOC = {}


def load() -> dict:
    global _DOC
    data = store.read_json(SETTINGS_FILE) or {}
    merged = dict(DEFAULTS)
    merged.update(data)
    rl = dict(DEFAULTS["rate_limits"])
    rl.update(data.get("rate_limits") or {})
    merged["rate_limits"] = rl
    _DOC = merged
    return merged


def save(patch: dict) -> dict:
    data = load()
    for k, v in (patch or {}).items():
        if k == "rate_limits" and isinstance(v, dict):
            rl = dict(data["rate_limits"])
            for kk, vv in v.items():
                try:
                    rl[kk] = int(vv)
                except Exception:
                    pass
            data["rate_limits"] = rl
        elif k == "dry_run" or k == "require_approval":
            data[k] = bool(v)
        else:
            data[k] = v
    store.write_json(SETTINGS_FILE, data)
    return data


def set_key(key: str, value) -> dict:
    return save({key: value})
