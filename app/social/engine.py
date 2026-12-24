"""Action engine - the only place that is allowed to touch a social platform.

Every request (post / like / comment / follow / dm / update_profile /
create_account / delete_post) becomes an ACTION row that must be APPROVED by a
human, is rate-limited per platform, is simulated while `dry_run` is on, and is
written to an audit trail.
"""
from __future__ import annotations

import json
import uuid

from .. import settings, store
from . import registry, vault

ACTION_TYPES = ("post", "delete_post", "like", "comment", "follow", "dm",
                "update_profile", "create_account")

RISK = {
    "post": "medium", "delete_post": "medium", "like": "low", "comment": "medium",
    "follow": "low", "dm": "high", "update_profile": "low", "create_account": "high",
}

REQUIRED = {
    "post": ["text"], "comment": ["target", "text"], "dm": ["target", "text"],
    "like": ["target"], "follow": ["target"], "delete_post": ["target"],
    "update_profile": ["fields"], "create_account": ["fields"],
}


# --------------------------------------------------------------------------- #
# queue
# --------------------------------------------------------------------------- #
def create_action(type_: str, account_id: str, payload: dict,
                  agent_id: str = "", note: str = "",
                  auto_execute: bool | None = None) -> dict:
    type_ = (type_ or "").lower().strip()
    if type_ not in ACTION_TYPES:
        return {"ok": False, "error": f"unknown action type '{type_}'. "
                                      f"Valid: {', '.join(ACTION_TYPES)}"}
    acct = vault.get_raw(account_id) if account_id else None
    if account_id and not acct:
        return {"ok": False, "error": f"no account with id '{account_id}'"}

    missing = [k for k in REQUIRED.get(type_, []) if not (payload or {}).get(k)]
    if missing:
        return {"ok": False, "error": f"'{type_}' needs: {', '.join(missing)}"}

    if acct:
        caps = registry.capabilities(acct["platform"])
        if type_ not in caps:
            return {"ok": False,
                    "error": f"{registry.label(acct['platform'])} does not support "
                             f"'{type_}' over its API.",
                    "unsupported": True,
                    "supported": list(caps)}

    aid = "act_" + uuid.uuid4().hex[:10]
    store.x("""INSERT INTO actions (id, type, platform, account_id, account_handle,
                                    agent_id, payload, status, risk, result, note,
                                    created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (aid, type_, (acct or {}).get("platform", (payload or {}).get("platform", "")),
             account_id, (acct or {}).get("handle", ""), agent_id,
             json.dumps(payload or {}, ensure_ascii=False), "pending",
             RISK.get(type_, "medium"), "", note or "", store.now()))
    store.log_activity("action", f"Queued {type_} on "
                                 f"{(acct or {}).get('handle') or account_id or 'n/a'}",
                       {"action_id": aid, "type": type_, "risk": RISK.get(type_)})

    cfg = settings.load()
    should_run = (auto_execute if auto_execute is not None
                  else not cfg["require_approval"])
    row = get_action(aid)
    if should_run:
        return execute_action(aid, approved_by="auto")
    return {"ok": True, "action": row, "status": "pending",
            "message": f"Queued for approval ({RISK.get(type_,'medium')} risk). "
                       f"Approve it to execute."}


def get_action(action_id: str) -> dict | None:
    rows = store.q("SELECT * FROM actions WHERE id=?", (action_id,))
    return _decode(rows[0]) if rows else None


def list_actions(status: str | None = None, limit: int = 100) -> list[dict]:
    if status:
        rows = store.q("SELECT * FROM actions WHERE status=? ORDER BY created_at DESC "
                       "LIMIT ?", (status, limit))
    else:
        rows = store.q("SELECT * FROM actions ORDER BY created_at DESC LIMIT ?", (limit,))
    return [_decode(r) for r in rows]


def _decode(row: dict) -> dict:
    for k in ("payload", "result"):
        try:
            row[k] = json.loads(row.get(k) or "{}") if row.get(k) else {}
        except Exception:
            row[k] = {"raw": row.get(k)}
    return row


def decide(action_id: str, approve: bool, by: str = "human") -> dict:
    row = get_action(action_id)
    if not row:
        return {"ok": False, "error": "no such action"}
    if row["status"] != "pending":
        return {"ok": False, "error": f"action is already '{row['status']}'"}
    if not approve:
        store.x("UPDATE actions SET status=?, decided_at=?, note=? WHERE id=?",
                ("rejected", store.now(), f"rejected by {by}", action_id))
        store.log_activity("action", f"Rejected {row['type']} ({action_id})",
                           {"action_id": action_id})
        return {"ok": True, "action": get_action(action_id)}
    return execute_action(action_id, approved_by=by)


# --------------------------------------------------------------------------- #
# rate limiting
# --------------------------------------------------------------------------- #
def rate_check(type_: str, platform: str) -> dict:
    cfg = settings.load()
    limit = int(cfg["rate_limits"].get(type_, 50))
    window = int(cfg.get("window_hours", 1))
    # NOTE: timestamps are stored in LOCAL time (store.now()), so the cutoff is
    # computed in Python too - mixing in SQLite's UTC datetime('now') would be
    # wrong by the UTC offset and silently disable the limiter.
    import time as _time
    cutoff = _time.strftime("%Y-%m-%d %H:%M:%S",
                            _time.localtime(_time.time() - window * 3600))
    rows = store.q(
        """SELECT COUNT(*) AS n FROM actions
           WHERE type=? AND platform=? AND status='executed'
             AND executed_at >= ?""",
        (type_, platform, cutoff))
    used = int(rows[0]["n"]) if rows else 0
    return {"allowed": used < limit, "used": used, "limit": limit,
            "window_hours": window, "remaining": max(0, limit - used)}


# --------------------------------------------------------------------------- #
# execution
# --------------------------------------------------------------------------- #
def execute_action(action_id: str, approved_by: str = "human") -> dict:
    row = get_action(action_id)
    if not row:
        return {"ok": False, "error": "no such action"}
    if row["status"] not in ("pending", "approved"):
        return {"ok": False, "error": f"action is '{row['status']}', cannot execute"}

    cfg = settings.load()
    acct = vault.get_raw(row["account_id"]) if row.get("account_id") else None
    platform = row.get("platform") or (acct or {}).get("platform", "")

    rl = rate_check(row["type"], platform)
    if not rl["allowed"]:
        result = {"ok": False, "error": f"rate limit reached: {rl['used']}/{rl['limit']} "
                                        f"{row['type']} per {rl['window_hours']}h on {platform}"}
        return _finalise(action_id, "blocked", result, approved_by)

    # ---- DRY RUN ---------------------------------------------------------
    if cfg.get("dry_run", True):
        sim = _simulate(row, acct)
        return _finalise(action_id, "executed", sim, approved_by)

    # ---- LIVE ------------------------------------------------------------
    if acct is None:
        return _finalise(action_id, "failed",
                         {"ok": False, "error": "no account attached to this action"},
                         approved_by)

    adapter = registry.build(acct, acct.get("credentials") or {})
    if adapter is None:
        return _finalise(action_id, "failed",
                         {"ok": False, "error": f"no adapter for '{acct['platform']}'"},
                         approved_by)

    payload = row.get("payload") or {}
    try:
        t = row["type"]
        if t == "post":
            res = adapter.post(payload.get("text", ""), payload.get("media"))
        elif t == "delete_post":
            res = adapter.delete_post(payload.get("target") or payload.get("post_id"))
        elif t == "like":
            res = adapter.like(payload.get("target"))
        elif t == "comment":
            res = adapter.comment(payload.get("target"), payload.get("text", ""))
        elif t == "follow":
            res = adapter.follow(payload.get("target"))
        elif t == "dm":
            res = adapter.dm(payload.get("target"), payload.get("text", ""))
        elif t == "update_profile":
            res = adapter.update_profile(payload.get("fields") or {})
        elif t == "create_account":
            res = adapter.create_account(payload.get("fields") or {})
        else:
            res = {"ok": False, "error": f"no handler for '{t}'"}
    except Exception as exc:
        res = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    status = "executed" if res.get("ok") else "failed"
    vault._set_error(acct["id"], None if res.get("ok") else str(res.get("error"))[:300])
    return _finalise(action_id, status, res, approved_by)


def _finalise(action_id: str, status: str, result: dict, approved_by: str) -> dict:
    row = get_action(action_id)
    payload = row.get("payload") or {}
    out = dict(result or {})
    out.setdefault("approved_by", approved_by)
    if status == "executed" and "dry_run" not in out and result.get("dry_run"):
        out["dry_run"] = True
    store.x("""UPDATE actions SET status=?, result=?, decided_at=COALESCE(decided_at, ?),
                                   executed_at=? WHERE id=?""",
            (status, json.dumps(out, ensure_ascii=False), store.now(),
             store.now(), action_id))
    store.log_activity("action", f"{row['type']} -> {status}",
                       {"action_id": action_id, "result_ok": out.get("ok")})
    return {"ok": out.get("ok", False), "action": get_action(action_id),
            "status": status, "result": out}


def _simulate(row: dict, acct: dict | None) -> dict:
    """Validate everything a live call would need, without sending anything."""
    adapter_cls = registry.adapter_class((acct or {}).get("platform", ""))
    cred_fields = [f["key"] for f in (adapter_cls.auth_fields if adapter_cls else [])
                   if f.get("required")]
    have = set(((acct or {}).get("credentials") or {}).keys())
    missing = [k for k in cred_fields if k not in have]
    payload = row.get("payload") or {}
    return {
        "ok": True,
        "dry_run": True,
        "simulated": True,
        "would_call": f"{registry.label((acct or {}).get('platform','?'))} :: "
                      f"{row['type']}",
        "account": (acct or {}).get("handle", ""),
        "payload": payload,
        "preflight": {
            "adapter_found": adapter_cls is not None,
            "credentials_present": not missing,
            "missing_credentials": missing,
        },
        "note": ("DRY RUN - nothing was sent to the platform. Turn off Dry run in "
                 "Settings to execute for real."),
    }


def approve(action_id: str, by: str = "human") -> dict:
    return decide(action_id, True, by)


def reject(action_id: str, by: str = "human") -> dict:
    return decide(action_id, False, by)


def pending_count() -> int:
    rows = store.q("SELECT COUNT(*) AS n FROM actions WHERE status='pending'")
    return int(rows[0]["n"]) if rows else 0
