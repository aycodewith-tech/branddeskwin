"""Encrypted vault of social accounts.

The vault file holds every brand account (any number, any platform) together
with its credentials. Credentials are encrypted with the local master key, and
are never sent to the browser - the API only returns masked values.
"""
from __future__ import annotations

import threading
import uuid

from .. import crypto, store
from ..paths import VAULT_FILE
from . import registry

_lock = threading.RLock()


def _empty() -> dict:
    return {"version": 1, "updated_at": store.now(), "accounts": []}


def _load() -> dict:
    with _lock:
        if not VAULT_FILE.exists():
            data = _empty()
            _save(data)
            return data
        blob = VAULT_FILE.read_text(encoding="utf-8").strip()
        if not blob:
            return _empty()
        data = crypto.decrypt_json(blob)
        if not isinstance(data, dict) or "accounts" not in data:
            return _empty()
        return data


def _save(data: dict) -> None:
    data["updated_at"] = store.now()
    with _lock:
        VAULT_FILE.write_text(crypto.encrypt_json(data), encoding="utf-8")


# --------------------------------------------------------------------------- #
# CRUD
# --------------------------------------------------------------------------- #
def add_account(platform: str, handle: str, display_name: str = "",
                creds: dict | None = None, notes: str = "",
                owner_agent_id: str = "", status: str = "active",
                brand: str = "") -> dict:
    platform = (platform or "").lower().strip()
    if not registry.adapter_class(platform):
        raise ValueError(f"unknown platform '{platform}'")
    data = _load()
    acct = {
        "id": "acc_" + uuid.uuid4().hex[:10],
        "platform": platform,
        "platform_label": registry.label(platform),
        "handle": (handle or "").strip(),
        "display_name": display_name or (handle or "").strip(),
        "brand": brand,
        "status": status,
        "notes": notes,
        "owner_agent_id": owner_agent_id,
        "credentials": creds or {},
        "capabilities": list(registry.capabilities(platform)),
        "created_at": store.now(),
        "last_action_at": None,
        "last_error": None,
    }
    data["accounts"].append(acct)
    _save(data)
    store.log_activity("account", f"Added {acct['platform_label']} account "
                                  f"@{acct['handle'] or acct['display_name']}",
                       {"account_id": acct["id"]})
    return public(acct)


def update_account(account_id: str, patch: dict) -> dict | None:
    data = _load()
    for a in data["accounts"]:
        if a["id"] == account_id:
            for k in ("handle", "display_name", "notes", "status", "brand",
                      "owner_agent_id"):
                if k in patch and patch[k] is not None:
                    a[k] = patch[k]
            if patch.get("credentials"):
                creds = dict(a.get("credentials") or {})
                for ck, cv in patch["credentials"].items():
                    if cv:            # empty string = keep existing secret
                        creds[ck] = cv
                a["credentials"] = creds
            if "platform" in patch and patch["platform"]:
                a["platform"] = patch["platform"].lower()
                a["platform_label"] = registry.label(a["platform"])
                a["capabilities"] = list(registry.capabilities(a["platform"]))
            _save(data)
            store.log_activity("account", f"Updated account {a['display_name']}",
                               {"account_id": account_id})
            return public(a)
    return None


def remove_account(account_id: str) -> bool:
    data = _load()
    before = len(data["accounts"])
    data["accounts"] = [a for a in data["accounts"] if a["id"] != account_id]
    if len(data["accounts"]) != before:
        _save(data)
        store.log_activity("account", f"Removed account {account_id}",
                           {"account_id": account_id})
        return True
    return False


def get_raw(account_id: str) -> dict | None:
    for a in _load()["accounts"]:
        if a["id"] == account_id:
            return a
    return None


def find_by_handle(handle: str, platform: str | None = None) -> dict | None:
    h = (handle or "").lower().lstrip("@").strip()
    for a in _load()["accounts"]:
        if a["handle"].lower().lstrip("@") == h:
            if platform is None or a["platform"] == platform.lower():
                return a
    return None


def _set_error(account_id: str, error: str | None) -> None:
    data = _load()
    for a in data["accounts"]:
        if a["id"] == account_id:
            a["last_error"] = error
            a["last_action_at"] = store.now()
    _save(data)


# --------------------------------------------------------------------------- #
# public (masked) views
# --------------------------------------------------------------------------- #
def public(acct: dict) -> dict:
    creds = acct.get("credentials") or {}
    masked = {k: crypto.mask(v) for k, v in creds.items()}
    out = {k: v for k, v in acct.items() if k != "credentials"}
    out["credentials_masked"] = masked
    out["credential_keys"] = list(creds.keys())
    out["connected"] = bool(creds) and not acct.get("last_error")
    cls = registry.adapter_class(acct["platform"])
    out["auth_fields"] = cls.auth_fields if cls else []
    out["supports_auto_create"] = bool(cls.supports_auto_create) if cls else False
    return out


def list_accounts(include_paused: bool = True) -> list[dict]:
    accounts = _load()["accounts"]
    if not include_paused:
        accounts = [a for a in accounts if a.get("status") == "active"]
    return [public(a) for a in sorted(accounts, key=lambda x: (x["platform"],
                                                               x["handle"]))]


def stats() -> dict:
    accounts = _load()["accounts"]
    by_platform: dict[str, int] = {}
    for a in accounts:
        by_platform[a["platform"]] = by_platform.get(a["platform"], 0) + 1
    return {"total": len(accounts), "by_platform": by_platform,
            "active": len([a for a in accounts if a.get("status") == "active"])}
