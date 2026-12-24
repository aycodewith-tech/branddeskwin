"""REST API for the BrandDesk AI dashboard (stdlib only)."""
from __future__ import annotations

import json
from typing import Any

from . import __version__, agents, llm, orchestrator, providers, settings, store
from .social import engine, registry, vault

ROUTES: dict[str, dict[str, Any]] = {}


def route(method: str, path: str):
    def deco(fn):
        ROUTES[f"{method.upper()} {path}"] = fn
        return fn
    return deco


def dispatch(method: str, path: str, query: dict, body: dict) -> tuple[int, dict]:
    fn = ROUTES.get(f"{method.upper()} {path}")
    if fn is None:
        return 404, {"ok": False, "error": f"no route {method} {path}"}
    try:
        out = fn(query, body or {})
    except Exception as exc:
        import traceback
        return 500, {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                     "trace": traceback.format_exc()[-1500:]}
    if isinstance(out, tuple):
        return out
    return 200, out


# --------------------------------------------------------------------------- #
# health / state
# --------------------------------------------------------------------------- #
@route("GET", "/api/health")
def health(q, b):
    from . import crypto
    return {"ok": True, "app": "BrandDesk AI", "version": __version__,
            "time": store.now(), "vault_backend": crypto.backend(),
            "model_refs": len(providers.enabled_model_refs()),
            "active_agents": len([a for a in agents.list_agents()
                                  if a.get("status") == "active"]),
            "accounts": vault.stats()["total"]}


@route("GET", "/api/state")
def state(q, b):
    from . import crypto
    cfg = settings.load()
    return {
        "ok": True, "version": __version__, "time": store.now(),
        "company": {"name": agents.company_name()},
        "settings": cfg,
        "agents": agents.list_agents(),
        "roles": agents.catalog(),
        "accounts": vault.list_accounts(),
        "account_stats": vault.stats(),
        "platforms": registry.platforms(),
        "providers": providers.public_config(),
        "models": providers.enabled_model_refs(),
        "pending_actions": engine.pending_count(),
        "recent_actions": engine.list_actions(limit=15),
        "activity": store.q("SELECT * FROM activity ORDER BY id DESC LIMIT 40"),
        "usage": llm.usage_summary(),
        "threads": orchestrator.list_threads(20),
        "vault_backend": crypto.backend(),
        "db_path": str(__import__("app.paths", fromlist=["paths"]).DB_FILE),
    }


# --------------------------------------------------------------------------- #
# providers
# --------------------------------------------------------------------------- #
@route("GET", "/api/providers")
def get_providers(q, b):
    return {"ok": True, **providers.public_config(),
            "models": providers.enabled_model_refs()}


@route("POST", "/api/providers")
def post_provider(q, b):
    pid = (b.get("id") or "").strip().lower()
    if not pid:
        return 400, {"ok": False, "error": "provider id required"}
    p = providers.update(pid, b)
    # auto-discover right away when a key/base url made it possible
    if b.get("auto_discover") and p.get("base_url"):
        disc = providers.discover(pid)
        p = providers.get(pid) or p
        return {"ok": True, "provider": providers.public_config()["providers"],
                "discovery": disc}
    return {"ok": True, "providers": providers.public_config()["providers"]}


@route("POST", "/api/providers/discover")
def post_discover(q, b):
    pid = (b.get("id") or "").strip()
    res = providers.discover(pid)
    res["provider"] = next((p for p in providers.public_config()["providers"]
                            if p["id"] == pid), None)
    return res


@route("POST", "/api/providers/ping")
def post_ping(q, b):
    pid = (b.get("id") or "").strip()
    res = llm.ping(pid)
    res["provider_id"] = pid
    return res


@route("POST", "/api/providers/delete")
def post_provider_delete(q, b):
    pid = (b.get("id") or "").strip()
    return {"ok": providers.remove(pid), "providers":
            providers.public_config()["providers"]}


@route("GET", "/api/models")
def get_models(q, b):
    return {"ok": True, "models": providers.enabled_model_refs()}


# --------------------------------------------------------------------------- #
# company / agents
# --------------------------------------------------------------------------- #
@route("GET", "/api/roles")
def get_roles(q, b):
    return {"ok": True, "roles": agents.catalog()}


@route("GET", "/api/agents")
def get_agents(q, b):
    return {"ok": True, "agents": agents.list_agents(), "org": agents.org_chart()}


@route("POST", "/api/agents")
def post_agent(q, b):
    name = (b.get("name") or "").strip()
    role = (b.get("role") or "").strip()
    if not name or not role:
        return 400, {"ok": False, "error": "name and role are required"}
    a = agents.hire(
        name=name, role=role,
        model_ref=b.get("model_ref") or "demo:demo-agent",
        system_prompt=b.get("system_prompt") or None,
        temperature=float(b.get("temperature", 0.7) or 0.7),
        reports_to=b.get("reports_to") or None,
        notes=b.get("notes") or "",
    )
    return {"ok": True, "agent": a, "agents": agents.list_agents()}


@route("PATCH", "/api/agents")
def patch_agent(q, b):
    aid = b.get("id")
    if not aid:
        return 400, {"ok": False, "error": "agent id required"}
    patch = {k: v for k, v in b.items() if k != "id"}
    a = agents.update_agent(aid, patch)
    if not a:
        return 404, {"ok": False, "error": "agent not found"}
    return {"ok": True, "agent": a, "agents": agents.list_agents()}


@route("POST", "/api/agents/fire")
def post_fire(q, b):
    return {"ok": agents.fire(b.get("id", "")), "agents": agents.list_agents()}


@route("POST", "/api/agents/rehire")
def post_rehire(q, b):
    return {"ok": agents.rehire(b.get("id", "")), "agents": agents.list_agents()}


@route("POST", "/api/company")
def post_company(q, b):
    if b.get("name"):
        agents.set_company_name(b["name"])
        settings.save({"company_name": b["name"]})
    return {"ok": True, "name": agents.company_name()}


# --------------------------------------------------------------------------- #
# chat
# --------------------------------------------------------------------------- #
@route("POST", "/api/chat")
def post_chat(q, b):
    message = (b.get("message") or "").strip()
    if not message:
        return 400, {"ok": False, "error": "message is required"}
    target = b.get("target") or "auto"
    thread_id = b.get("thread_id") or None

    if target == "all":
        res = orchestrator.roundtable(message, synthesize=True, thread_id=thread_id)
    elif target == "auto":
        res = orchestrator.smart_chat(message, thread_id)
    else:
        res = orchestrator.chat_one(target, message, thread_id)
    res.setdefault("ok", True)
    res["target"] = target
    if res.get("thread_id"):
        res["messages"] = orchestrator.thread_messages(res["thread_id"])
    return res


@route("GET", "/api/threads")
def get_threads(q, b):
    return {"ok": True, "threads": orchestrator.list_threads(int(q.get("limit", 40)))}


@route("POST", "/api/threads/new")
def post_thread_new(q, b):
    tid = orchestrator.new_thread(b.get("title") or "New conversation",
                                  b.get("kind") or "direct")
    return {"ok": True, "thread_id": tid, "threads": orchestrator.list_threads()}


@route("GET", "/api/thread")
def get_thread(q, b):
    tid = q.get("id") or ""
    return {"ok": True, "thread_id": tid,
            "messages": orchestrator.thread_messages(tid)}


# --------------------------------------------------------------------------- #
# social accounts
# --------------------------------------------------------------------------- #
@route("GET", "/api/platforms")
def get_platforms(q, b):
    return {"ok": True, "platforms": registry.platforms()}


@route("GET", "/api/accounts")
def get_accounts(q, b):
    return {"ok": True, "accounts": vault.list_accounts(), "stats": vault.stats()}


@route("POST", "/api/accounts")
def post_account(q, b):
    if not b.get("platform"):
        return 400, {"ok": False, "error": "platform is required"}
    try:
        acct = vault.add_account(
            platform=b["platform"], handle=b.get("handle", ""),
            display_name=b.get("display_name", ""),
            creds=b.get("credentials") or {}, notes=b.get("notes", ""),
            owner_agent_id=b.get("owner_agent_id", ""),
            status=b.get("status", "active"), brand=b.get("brand", ""))
    except ValueError as exc:
        return 400, {"ok": False, "error": str(exc)}
    return {"ok": True, "account": acct, "accounts": vault.list_accounts()}


@route("PATCH", "/api/accounts")
def patch_account(q, b):
    aid = b.get("id")
    if not aid:
        return 400, {"ok": False, "error": "account id required"}
    acct = vault.update_account(aid, {k: v for k, v in b.items() if k != "id"})
    if not acct:
        return 404, {"ok": False, "error": "account not found"}
    return {"ok": True, "account": acct, "accounts": vault.list_accounts()}


@route("POST", "/api/accounts/delete")
def post_account_delete(q, b):
    return {"ok": vault.remove_account(b.get("id", "")),
            "accounts": vault.list_accounts()}


@route("POST", "/api/accounts/verify")
def post_account_verify(q, b):
    """Live profile fetch to prove the stored credentials work."""
    acct = vault.get_raw(b.get("id", ""))
    if not acct:
        return 404, {"ok": False, "error": "account not found"}
    adapter = registry.build(acct, acct.get("credentials") or {})
    if adapter is None:
        return {"ok": False, "error": "no adapter"}
    res = adapter.get_profile()
    vault._set_error(acct["id"], None if res.get("ok") else str(res.get("error"))[:300])
    return res


# --------------------------------------------------------------------------- #
# actions
# --------------------------------------------------------------------------- #
@route("GET", "/api/actions")
def get_actions(q, b):
    return {"ok": True, "actions": engine.list_actions(q.get("status") or None,
                                                       int(q.get("limit", 100))),
            "pending": engine.pending_count()}


@route("POST", "/api/actions")
def post_action(q, b):
    res = engine.create_action(
        type_=b.get("type", ""), account_id=b.get("account_id", ""),
        payload=b.get("payload") or {}, agent_id=b.get("agent_id", ""),
        note=b.get("note", ""), auto_execute=b.get("auto_execute"))
    if not res.get("ok") and "action" not in res:
        return 400, res
    res["actions"] = engine.list_actions(limit=50)
    return res


@route("POST", "/api/actions/approve")
def post_approve(q, b):
    res = engine.approve(b.get("id", ""), by=b.get("by", "human"))
    res["actions"] = engine.list_actions(limit=50)
    res["pending"] = engine.pending_count()
    return res


@route("POST", "/api/actions/reject")
def post_reject(q, b):
    res = engine.reject(b.get("id", ""), by=b.get("by", "human"))
    res["actions"] = engine.list_actions(limit=50)
    res["pending"] = engine.pending_count()
    return res


@route("POST", "/api/compose")
def post_compose(q, b):
    """AI writes the post with a chosen agent, then queues it for approval."""
    brief = (b.get("brief") or "").strip()
    if not brief:
        return 400, {"ok": False, "error": "brief is required"}
    account_id = b.get("account_id", "")
    agent_id = b.get("agent_id") or ""
    if not agent_id:
        writer = next((a for a in agents.list_agents(include_fired=False)
                       if "Copywriter" in a.get("role", "")), None)
        agent_id = (writer or {}).get("id", "")
    if not agent_id:
        return 400, {"ok": False, "error": "no copywriter agent available"}

    acct = vault.get_raw(account_id) if account_id else None
    platform = registry.label((acct or {}).get("platform", "")) if acct else "social media"
    prompt = (f"Write ONE ready-to-publish {platform} post.\n"
              f"Brief: {brief}\n"
              f"Return only the post text, no preamble, no markdown fences.")
    res = orchestrator.chat_one(agent_id, prompt, thread_id=None)
    if not res.get("ok"):
        return {"ok": False, "error": res.get("error"), "thread_id": res.get("thread_id")}
    text = res["text"].strip()
    action = engine.create_action("post", account_id, {"text": text},
                                  agent_id=agent_id,
                                  note=f"AI draft by {res['agent']['name']}") \
        if account_id else None
    return {"ok": True, "draft": text, "agent": res["agent"],
            "thread_id": res.get("thread_id"), "action": action}


# --------------------------------------------------------------------------- #
# activity / settings
# --------------------------------------------------------------------------- #
@route("GET", "/api/activity")
def get_activity(q, b):
    return {"ok": True, "activity": store.q(
        "SELECT * FROM activity ORDER BY id DESC LIMIT ?", (int(q.get("limit", 100)),))}


@route("GET", "/api/settings")
def get_settings(q, b):
    return {"ok": True, "settings": settings.load()}


@route("POST", "/api/settings")
def post_settings(q, b):
    cfg = settings.save(b)
    return {"ok": True, "settings": cfg}
