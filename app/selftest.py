"""End-to-end self test - proves every subsystem works without any API key.

    python run.py --selftest
"""
from __future__ import annotations

import json
import sys
import threading
import time
import urllib.request

PASS, FAIL = "  \033[92mPASS\033[0m", "  \033[91mFAIL\033[0m"
_results = {"pass": 0, "fail": 0}


def check(name: str, cond: bool, detail: str = "") -> bool:
    if cond:
        _results["pass"] += 1
        print(f"{PASS}  {name}" + (f"  · {detail}" if detail else ""))
    else:
        _results["fail"] += 1
        print(f"{FAIL}  {name}" + (f"  · {detail}" if detail else ""))
    return bool(cond)


def main() -> int:
    print("\n=== BrandDesk AI · self test ===\n")
    from . import agents, crypto, llm, orchestrator, providers, settings, store
    from .social import engine, registry, vault

    cleanup_agents, cleanup_accounts, cleanup_actions = [], [], []

    # ---------------- 1. providers -------------------------------------- #
    print("[1] AI providers")
    cfg = providers.load()
    pid_list = list(cfg["providers"].keys())
    for must in ("demo", "deepseek", "kimi", "openai", "anthropic", "gemini",
                 "groq", "mistral", "xai", "openrouter", "together", "ollama",
                 "custom"):
        check(f"provider registered: {must}", must in pid_list)
    check("deepseek endpoint", cfg["providers"]["deepseek"]["base_url"]
          == "https://api.deepseek.com/v1",
          cfg["providers"]["deepseek"]["base_url"])
    check("kimi (moonshot) endpoint", "moonshot" in cfg["providers"]["kimi"]["base_url"],
          cfg["providers"]["kimi"]["base_url"])
    check("kimi fallback models include k3 + k2", any(
        m.startswith("kimi-k3") for m in cfg["providers"]["kimi"]["models"])
        and any(m.startswith("kimi-k2") for m in cfg["providers"]["kimi"]["models"]),
        str(cfg["providers"]["kimi"]["models"][:4]))
    check("deepseek fallback models include v4", any(
        "v4" in m for m in cfg["providers"]["deepseek"]["models"]),
        str(cfg["providers"]["deepseek"]["models"]))
    check("25+ providers available", len(pid_list) >= 25, f"{len(pid_list)} providers")

    # manual endpoint + manual model override
    providers.update("deepseek", {"api_key": "sk-test-manual", "manual_models":
                                  "deepseek-chat, deepseek-reasoner, my-private-ft"})
    p = providers.get("deepseek")
    check("manual model ids accepted", "my-private-ft" in p["models"], str(p["models"]))
    providers.update("deepseek", {"api_key": "", "manual_models": ""})
    check("api key masked in public config",
          providers.public_config()["providers"][0].get("has_key") is not None)
    check("model refs resolve", any(m["ref"].startswith("demo:")
                                    for m in providers.enabled_model_refs()))

    # ---------------- 2. crypto / vault --------------------------------- #
    print("\n[2] Encrypted vault")
    blob = crypto.encrypt_json({"hello": "secret-token-123"})
    check("encrypt/decrypt round trip",
          crypto.decrypt_json(blob) == {"hello": "secret-token-123"})
    check("ciphertext does not contain plaintext", "secret-token-123" not in blob)
    check("tamper is detected",
          crypto.decrypt_json(blob[:-6] + "AAAAAA") is None)
    print(f"       backend: {crypto.backend()}")

    # ---------------- 3. company / agents -------------------------------- #
    print("\n[3] Company & agents")
    before = len(agents.list_agents())
    check("default team seeded", before >= 5, f"{before} agents")
    a = agents.hire("Test Bot", "Copywriter", model_ref="demo:demo-agent")
    cleanup_agents.append(a["id"])
    check("hire an agent", agents.get_agent(a["id"]) is not None, a["name"])
    check("role catalogue", len(agents.catalog()) >= 12,
          f"{len(agents.catalog())} job roles")
    check("per-agent model binding",
          agents.update_agent(a["id"], {"model_ref": "demo:demo-agent"}) is not None)
    check("org chart groups by department", len(agents.org_chart()) >= 3,
          ", ".join(agents.org_chart().keys()))

    # ---------------- 4. chat -------------------------------------------- #
    print("\n[4] Chat")
    r1 = orchestrator.chat_one(a["id"], "Write a launch post for our new app.")
    check("single-agent chat (offline demo model)", r1.get("ok"),
          f"{(r1.get('text') or '')[:52]}...")
    r2 = orchestrator.roundtable("What should we post this week?")
    names = [x["name"] for x in r2.get("replies", [])]
    check("roundtable asks every active agent", r2.get("ok") and len(names) >= 5,
          f"{len(names)} answered")
    check("moderator produces a decision brief", bool(r2.get("synthesis")))
    routed = orchestrator.auto_route("write 3 instagram captions with hashtags")
    check("auto-route picks relevant agents", len(routed) >= 1,
          ", ".join(x["role"] for x in routed))
    hist = orchestrator.thread_messages(r1["thread_id"])
    check("conversation history persisted", len(hist) >= 2, f"{len(hist)} messages")

    # ---------------- 5. social accounts --------------------------------- #
    print("\n[5] Social accounts")
    plats = registry.platforms()
    check("12 platforms registered", len(plats) >= 12, f"{len(plats)} platforms")
    check("mastodon can create accounts via API",
          any(p["platform"] == "mastodon" and p["supports_auto_create"] for p in plats))
    acct = vault.add_account("x", "branddesk_demo", "BrandDesk Demo",
                             creds={"bearer_token": "TESTTOKEN1234567890",
                                    "user_id": "42"},
                             notes="self-test account")
    cleanup_accounts.append(acct["id"])
    check("add an account", vault.get_raw(acct["id"]) is not None, acct["id"])
    check("credentials are masked for the UI",
          "TESTTOKEN1234567890" not in json.dumps(vault.list_accounts()))
    vault_file = __import__("app.paths", fromlist=["paths"]).VAULT_FILE
    check("vault on disk is encrypted",
          "TESTTOKEN1234567890" not in vault_file.read_text(encoding="utf-8"))
    acct2 = vault.add_account("instagram", "branddesk.ig", "BrandDesk IG")
    cleanup_accounts.append(acct2["id"])
    check("multiple accounts, different platforms", vault.stats()["total"] >= 2,
          f"{vault.stats()['total']} accounts")
    upd = vault.update_account(acct["id"], {"display_name": "BrandDesk Updated"})
    check("update an account", upd and upd["display_name"] == "BrandDesk Updated")

    # ---------------- 6. actions / approval / dry run --------------------- #
    print("\n[6] Actions, approval & safety")
    res = engine.create_action("post", acct["id"], {"text": "Hello world from BrandDesk"})
    act_id = (res.get("action") or {}).get("id")
    cleanup_actions.append(act_id)
    check("post action queued (not executed)", res.get("status") == "pending",
          str(res.get("status")))
    check("pending counter", engine.pending_count() >= 1)
    dec = engine.approve(act_id)
    check("approval executes the action", dec.get("status") == "executed",
          str(dec.get("status")))
    check("dry-run really simulated it",
          bool((dec.get("result") or {}).get("dry_run")))
    check("preflight reports credentials present",
          (dec.get("result") or {}).get("preflight", {}).get("credentials_present") is True)

    bad = engine.create_action("like", acct2["id"], {"target": "123"})
    check("unsupported capability is refused", bad.get("ok") is False and
          "does not support" in (bad.get("error") or ""), (bad.get("error") or "")[:60])

    miss = engine.create_action("comment", acct["id"], {"target": "99"})
    check("missing required field is refused", miss.get("ok") is False,
          (miss.get("error") or "")[:60])

    rej = engine.create_action("follow", acct["id"], {"target": "someone"})
    rej_id = (rej.get("action") or {}).get("id")
    cleanup_actions.append(rej_id)
    rj = engine.reject(rej_id)
    check("rejection works", (rj.get("action") or {}).get("status") == "rejected")

    rl = engine.rate_check("post", "x")
    check("rate limiter reports headroom", rl["used"] >= 1 and rl["limit"] > 0,
          f"{rl['used']}/{rl['limit']} per {rl['window_hours']}h")

    # ---------------- 7. every adapter method exists ---------------------- #
    print("\n[7] Adapter surface")
    for cls in [registry.adapter_class(p["platform"]) for p in plats]:
        a_obj = cls({"platform": cls.platform, "handle": "demo"}, {})
        missing_caps = [c for c in cls.capabilities
                        if not callable(getattr(a_obj, c, None))]
        check(f"{cls.label}: capabilities implemented",
              not missing_caps, "missing: " + ",".join(missing_caps) if missing_caps else "")
    wh = registry.adapter_class("webhook")({"platform": "webhook"}, {})
    check("webhook bridge supports every action",
          set(engine.ACTION_TYPES).issubset(set(wh.capabilities)))

    # ---------------- 8. live HTTP server --------------------------------- #
    print("\n[8] HTTP server & API")
    from . import server
    port = server._free_port(8791)
    httpd = server.ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    time.sleep(0.4)
    base = f"http://127.0.0.1:{port}"

    def get(path):
        with urllib.request.urlopen(base + path, timeout=15) as r:
            return r.status, r.read()

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"},
                                     method="POST")
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, json.loads(r.read())

    st, health = get("/api/health")
    check("GET /api/health", st == 200 and json.loads(health)["ok"])
    st, page = get("/")
    check("dashboard HTML served", st == 200 and b"BrandDesk" in page,
          f"{len(page)} bytes")
    st, st_json = get("/api/state")
    state = json.loads(st_json)
    check("GET /api/state returns the full picture",
          state["ok"] and len(state["agents"]) >= 5 and len(state["platforms"]) >= 12,
          f"{len(state['agents'])} agents, {len(state['platforms'])} platforms, "
          f"{len(state['providers']['providers'])} providers")
    st, chat = post("/api/chat", {"message": "Give me one post idea.", "target": "all"})
    check("POST /api/chat (roundtable)", chat.get("ok") and chat.get("replies"),
          f"{len(chat.get('replies', []))} replies")
    st, ch2 = post("/api/chat", {"message": "hello", "target": "auto"})
    check("POST /api/chat (auto-route)", ch2.get("ok"))
    st, acc = post("/api/accounts", {"platform": "telegram", "handle": "@branddesk_test",
                                     "credentials": {"bot_token": "123:TEST",
                                                     "chat_id": "@chan"}})
    check("POST /api/accounts", acc.get("ok"))
    cleanup_accounts.append(acc["account"]["id"])
    st, act = post("/api/actions", {"type": "post", "account_id": acc["account"]["id"],
                                    "payload": {"text": "API smoke test"}})
    check("POST /api/actions queues", act.get("ok") and act.get("status") == "pending")
    if act.get("action"):
        cleanup_actions.append(act["action"]["id"])
        st, ap = post("/api/actions/approve", {"id": act["action"]["id"]})
        check("POST /api/actions/approve executes", ap.get("status") == "executed")
    st, prov = post("/api/providers", {"id": "deepseek", "api_key": "",
                                       "base_url": "https://api.deepseek.com/v1"})
    check("POST /api/providers (manual endpoint config)", prov.get("ok"))
    st, settings_res = post("/api/settings", {"dry_run": True, "require_approval": True})
    check("POST /api/settings", settings_res.get("settings", {}).get("dry_run") is True)
    httpd.shutdown()
    httpd.server_close()

    # ---------------- cleanup -------------------------------------------- #
    print("\n[cleanup]")
    for i in cleanup_actions:
        if i:
            store.x("DELETE FROM actions WHERE id=?", (i,))
    for i in cleanup_accounts:
        vault.remove_account(i)
    for i in cleanup_agents:
        agents.fire(i)
        data = store.read_json(__import__("app.paths", fromlist=["paths"]).COMPANY_FILE)
        data["agents"] = [x for x in data["agents"] if x["id"] != i]
        store.write_json(__import__("app.paths", fromlist=["paths"]).COMPANY_FILE, data)
    store.x("DELETE FROM messages WHERE thread_id IN "
            "(SELECT id FROM threads WHERE kind='roundtable')")
    print("  test data removed")

    total = _results["pass"] + _results["fail"]
    print(f"\n=== {_results['pass']}/{total} checks passed ===")
    if _results["fail"]:
        print("\033[91mSome checks failed.\033[0m")
        return 1
    print("\033[92mAll good — BrandDesk AI is ready.\033[0m  Run:  python run.py\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
