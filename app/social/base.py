"""Adapter contract shared by every social platform."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any

CAPS = ("post", "delete_post", "like", "comment", "follow", "dm",
        "update_profile", "create_account", "get_profile")


class NotSupported(Exception):
    pass


def http(method: str, url: str, headers: dict | None = None,
         payload: Any = None, form: dict | None = None,
         query: dict | None = None, timeout: int = 45) -> dict:
    """Shared JSON/form HTTP helper. Never raises."""
    if query:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(
            {k: v for k, v in query.items() if v not in (None, "")})
    hdrs = {"User-Agent": "BrandDeskAI/1.0"}
    hdrs.update(headers or {})
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif payload is not None:
        data = json.dumps(payload).encode()
        hdrs.setdefault("Content-Type", "application/json")
    hdrs.setdefault("Accept", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            try:
                return {"ok": True, "status": resp.status, "data": json.loads(raw)}
            except Exception:
                return {"ok": True, "status": resp.status, "data": raw[:2000]}
    except Exception as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")[:900]  # type: ignore
        except Exception:
            pass
        return {"ok": False, "status": getattr(exc, "code", 0),
                "error": f"{type(exc).__name__}: {exc}" + (f" | {body}" if body else "")}


class Adapter:
    """Base platform adapter. Subclasses override what they truly support."""

    platform = "generic"
    label = "Generic"
    capabilities: tuple[str, ...] = ()
    auth_fields: list[dict] = []      # [{"key","label","hint","required"}]
    supports_auto_create = False      # can really register an account via API
    docs = ""
    notes = ""

    def __init__(self, account: dict, creds: dict):
        self.account = account or {}
        self.creds = creds or {}

    # -- helpers ---------------------------------------------------------- #
    def c(self, key: str, default: str = "") -> str:
        return str(self.creds.get(key) or default)

    def missing(self, *keys: str) -> list[str]:
        return [k for k in keys if not self.creds.get(k)]

    def _no(self, cap: str) -> dict:
        return {"ok": False, "error": f"{self.label} does not support '{cap}' via API.",
                "unsupported": True}

    def _need(self, *keys: str) -> dict | None:
        m = self.missing(*keys)
        if m:
            return {"ok": False,
                    "error": f"missing credential(s) for {self.label}: {', '.join(m)}"}
        return None

    # -- capability surface ------------------------------------------------ #
    def post(self, text: str, media: list | None = None, **kw) -> dict:
        return self._no("post")

    def delete_post(self, post_id: str) -> dict:
        return self._no("delete_post")

    def like(self, target: str) -> dict:
        return self._no("like")

    def comment(self, target: str, text: str) -> dict:
        return self._no("comment")

    def follow(self, target: str) -> dict:
        return self._no("follow")

    def dm(self, target: str, text: str) -> dict:
        return self._no("dm")

    def update_profile(self, fields: dict) -> dict:
        return self._no("update_profile")

    def create_account(self, fields: dict) -> dict:
        return {
            "ok": False,
            "error": (f"{self.label} does not allow API account creation. "
                      f"Use the guided sign-up link, then add the account here."),
            "unsupported": True,
            "guided_url": self.signup_url(),
        }

    def get_profile(self) -> dict:
        return self._no("get_profile")

    def signup_url(self) -> str:
        return ""

    # -- metadata ---------------------------------------------------------- #
    @classmethod
    def describe(cls) -> dict:
        return {
            "platform": cls.platform, "label": cls.label,
            "capabilities": list(cls.capabilities),
            "auth_fields": cls.auth_fields,
            "supports_auto_create": cls.supports_auto_create,
            "docs": cls.docs, "notes": cls.notes,
        }
