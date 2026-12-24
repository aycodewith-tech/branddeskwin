"""Conversation engine: talk to ONE agent, or to the WHOLE company.

    chat_one()    -> direct message with a single employee (keeps its own history)
    roundtable()  -> every active agent answers the same question in parallel,
                     then a moderator (CEO by default) synthesises the answer
    auto_route()  -> picks the agents whose role/skills best match the request
"""
from __future__ import annotations

import json
import threading
import uuid

from . import agents, llm, store

MAX_HISTORY = 12


# --------------------------------------------------------------------------- #
# threads
# --------------------------------------------------------------------------- #
def new_thread(title: str, kind: str = "direct") -> str:
    tid = uuid.uuid4().hex[:12]
    store.x("INSERT INTO threads (id, title, kind, created_at, updated_at) VALUES (?,?,?,?,?)",
            (tid, title[:120], kind, store.now(), store.now()))
    return tid


def list_threads(limit: int = 60) -> list[dict]:
    return store.q("SELECT * FROM threads ORDER BY updated_at DESC LIMIT ?", (limit,))


def thread_messages(thread_id: str, limit: int = 200) -> list[dict]:
    rows = store.q(
        "SELECT * FROM messages WHERE thread_id=? ORDER BY id ASC LIMIT ?",
        (thread_id, limit))
    return rows


def _touch(thread_id: str) -> None:
    store.x("UPDATE threads SET updated_at=? WHERE id=?", (store.now(), thread_id))


def _save_message(thread_id: str, role: str, content: str, agent: dict | None = None,
                  model: str = "", provider: str = "", tokens: int = 0) -> None:
    store.x(
        """INSERT INTO messages (thread_id, agent_id, agent_name, role, content,
                                 model, provider, tokens, created_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (thread_id, (agent or {}).get("id", ""), (agent or {}).get("name", ""),
         role, content, model, provider, tokens, store.now()))
    _touch(thread_id)


def _history(thread_id: str, agent_id: str, limit: int = MAX_HISTORY) -> list[dict]:
    """Last N turns of the conversation, seen from one agent's point of view."""
    rows = store.q(
        """SELECT role, agent_id, agent_name, content FROM messages
           WHERE thread_id=? AND role IN ('user','assistant')
           ORDER BY id DESC LIMIT ?""", (thread_id, limit))
    rows.reverse()
    out = []
    for r in rows:
        if r["role"] == "user":
            out.append({"role": "user", "content": r["content"]})
        elif r["agent_id"] == agent_id:
            out.append({"role": "assistant", "content": r["content"]})
    return out


def _build_prompt(agent: dict, user_message: str, history: list[dict],
                  company: str) -> list[dict]:
    sys_prompt = (
        f"You are {agent['name']}, the {agent['role']} at {company}.\n"
        f"Department: {agent.get('department','')}.  "
        f"Specialities: {', '.join(agent.get('skills') or [])}.\n"
        f"{agent.get('system_prompt','')}\n\n"
        "Rules:\n"
        "- Answer as this role only. Stay in character.\n"
        "- Be concrete and actionable; prefer short structured answers.\n"
        "- If a social-media action is needed (post, DM, comment, follow, like, "
        "account update) say exactly which action and on which account, because "
        "it must be approved before it runs.\n"
        "- If the human's request is unclear, ask one short question."
    )
    msgs = [{"role": "system", "content": sys_prompt}]
    msgs.extend(history)
    msgs.append({"role": "user", "content": user_message})
    return msgs


# --------------------------------------------------------------------------- #
# single-agent chat
# --------------------------------------------------------------------------- #
def chat_one(agent_id: str, message: str, thread_id: str | None = None,
             save_user: bool = True) -> dict:
    agent = agents.get_agent(agent_id)
    if not agent:
        return {"ok": False, "error": f"no agent with id '{agent_id}'"}
    if agent.get("status") == "fired":
        return {"ok": False, "error": f"{agent['name']} is no longer employed here."}

    if not thread_id:
        thread_id = new_thread(f"{agent['name']} · {message[:40]}", "direct")

    history = _history(thread_id, agent_id)
    if save_user:
        _save_message(thread_id, "user", message)

    prompt = _build_prompt(agent, message, history, agents.company_name())
    res = llm.chat(
        prompt,
        model_ref=agent.get("model_ref") or "demo:demo-agent",
        temperature=float(agent.get("temperature", 0.7)),
        agent_name=agent["name"], role=agent["role"],
    )
    if not res.get("ok"):
        msg = (f"⚠️ **{agent['name']}** could not answer: {res.get('error')}\n\n"
               f"Model: `{agent.get('model_ref')}`")
        _save_message(thread_id, "assistant", msg, agent, agent.get("model_ref", ""),
                      res.get("provider", ""), 0)
        return {"ok": False, "error": res.get("error"), "thread_id": thread_id,
                "agent": agent, "text": msg}

    _save_message(thread_id, "assistant", res["text"], agent,
                  res.get("model", ""), res.get("provider", ""), res.get("tokens", 0))
    return {"ok": True, "thread_id": thread_id, "agent": agent, "text": res["text"],
            "model": res.get("model"), "provider": res.get("provider"),
            "tokens": res.get("tokens", 0), "demo": res.get("demo", False)}


# --------------------------------------------------------------------------- #
# roundtable: ask every agent
# --------------------------------------------------------------------------- #
def roundtable(message: str, agent_ids: list[str] | None = None,
               synthesize: bool = True, thread_id: str | None = None) -> dict:
    if agent_ids:
        team = [a for a in (agents.get_agent(i) for i in agent_ids) if a]
    else:
        team = [a for a in agents.list_agents(include_fired=False)
                if a.get("status") == "active"]
    if not team:
        return {"ok": False, "error": "no active agents to ask. Hire someone first."}

    if not thread_id:
        thread_id = new_thread(f"Roundtable · {message[:40]}", "roundtable")
    _save_message(thread_id, "user", f"[to the whole company] {message}")

    replies: list[dict] = []
    lock = threading.Lock()

    def work(agent: dict) -> None:
        try:
            res = llm.chat(
                _build_prompt(agent, message, [], agents.company_name()),
                model_ref=agent.get("model_ref") or "demo:demo-agent",
                temperature=float(agent.get("temperature", 0.7)),
                agent_name=agent["name"], role=agent["role"],
            )
            out = {"agent_id": agent["id"], "name": agent["name"],
                   "role": agent["role"], "emoji": agent.get("emoji", "🤖"),
                   "model_ref": agent.get("model_ref"),
                   "ok": bool(res.get("ok")),
                   "text": res.get("text") or "",
                   "error": None if res.get("ok") else res.get("error"),
                   "tokens": res.get("tokens", 0)}
        except Exception as exc:  # pragma: no cover
            out = {"agent_id": agent["id"], "name": agent["name"],
                   "role": agent["role"], "emoji": agent.get("emoji", "🤖"),
                   "model_ref": agent.get("model_ref"), "ok": False, "text": "",
                   "error": f"{type(exc).__name__}: {exc}", "tokens": 0}
        with lock:
            replies.append(out)

    threads = [threading.Thread(target=work, args=(a,), daemon=True) for a in team]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=180)

    order = {a["id"]: i for i, a in enumerate(team)}
    replies.sort(key=lambda r: order.get(r["agent_id"], 99))

    for r in replies:
        agent = agents.get_agent(r["agent_id"])
        body = r["text"] if r["ok"] else f"⚠️ could not answer: {r['error']}"
        _save_message(thread_id, "assistant", body, agent, str(r.get("model_ref") or ""),
                      "", r.get("tokens", 0))

    synthesis = ""
    if synthesize and len([r for r in replies if r["ok"]]) > 1:
        synthesis = _synthesise(message, replies)

    return {"ok": True, "thread_id": thread_id, "replies": replies,
            "synthesis": synthesis, "agents_asked": len(team)}


def _synthesise(message: str, replies: list[dict]) -> str:
    """Moderator pass: fold the team's answers into one decision."""
    moderator = None
    for a in agents.list_agents(include_fired=False):
        if a.get("status") == "active" and "CEO" in a.get("role", ""):
            moderator = a
            break
    if moderator is None:
        moderator = next((a for a in agents.list_agents(include_fired=False)
                          if a.get("status") == "active"), None)

    transcript = "\n\n".join(
        f"### {r['name']} ({r['role']})\n{r['text'][:900]}"
        for r in replies if r["ok"])
    prompt = [
        {"role": "system", "content":
            "You are the moderator of a brand social-media team. You read every "
            "teammate's answer and produce ONE short decision brief:\n"
            "1. Decision (1-2 lines)\n2. Key points (max 5 bullets)\n"
            "3. Next actions (owner -> action)\n4. Anything needing human approval\n"
            "Be terse and concrete."},
        {"role": "user", "content":
            f"Request from the human:\n{message}\n\nTeam answers:\n{transcript}"},
    ]
    res = llm.chat(prompt,
                   model_ref=(moderator or {}).get("model_ref", "demo:demo-agent"),
                   temperature=0.3, agent_name="Moderator", role="Moderator")
    if res.get("ok"):
        return res["text"]
    # offline fallback digest
    lines = [f"- **{r['name']}** ({r['role']}): {r['text'][:220].replace(chr(10),' ')}…"
             for r in replies if r["ok"]]
    return "**Team digest** (moderator model unavailable)\n" + "\n".join(lines)


# --------------------------------------------------------------------------- #
# auto routing
# --------------------------------------------------------------------------- #
ROUTE_HINTS = {
    "copy": ["Copywriter"], "caption": ["Copywriter"], "post": ["Copywriter", "Social Media Manager"],
    "write": ["Copywriter"], "hook": ["Copywriter"],
    "schedule": ["Social Media Manager", "Content Strategist"],
    "publish": ["Social Media Manager"], "account": ["Social Media Manager"],
    "comment": ["Community Manager"], "reply": ["Community Manager"],
    "dm": ["Community Manager", "Partnerships Manager"], "message": ["Community Manager"],
    "follow": ["Growth / Outreach Specialist"], "like": ["Growth / Outreach Specialist"],
    "growth": ["Growth / Outreach Specialist", "Ads / Paid Media Manager"],
    "outreach": ["Partnerships Manager"], "collab": ["Partnerships Manager"],
    "influencer": ["Partnerships Manager"],
    "hashtag": ["SEO & Hashtag Analyst"], "seo": ["SEO & Hashtag Analyst"],
    "keyword": ["SEO & Hashtag Analyst"],
    "analytics": ["Data & Analytics Analyst"], "report": ["Data & Analytics Analyst"],
    "metric": ["Data & Analytics Analyst"], "kpi": ["Data & Analytics Analyst"],
    "risk": ["Brand Guardian / Compliance", "PR & Crisis Manager"],
    "crisis": ["PR & Crisis Manager", "Brand Guardian / Compliance"],
    "compliance": ["Brand Guardian / Compliance"], "legal": ["Brand Guardian / Compliance"],
    "support": ["Customer Support Agent"], "refund": ["Customer Support Agent"],
    "design": ["Visual / Creative Director"], "image": ["Visual / Creative Director"],
    "video": ["Visual / Creative Director"], "visual": ["Visual / Creative Director"],
    "ad": ["Ads / Paid Media Manager"], "budget": ["Ads / Paid Media Manager"],
    "strategy": ["CEO / Brand Director"], "plan": ["Content Strategist", "CEO / Brand Director"],
}


def auto_route(message: str) -> list[dict]:
    """Keyword+skill scoring to pick the 1-3 agents who should answer."""
    text = (message or "").lower()
    scores: dict[str, int] = {}
    active = [a for a in agents.list_agents(include_fired=False)
              if a.get("status") == "active"]
    for a in active:
        s = 0
        for skill in a.get("skills") or []:
            if skill.lower() in text:
                s += 3
        for word in a.get("role", "").lower().replace("/", " ").split():
            if len(word) > 3 and word in text:
                s += 2
        scores[a["id"]] = s
    for kw, roles in ROUTE_HINTS.items():
        if kw in text:
            for a in active:
                if a["role"] in roles:
                    scores[a["id"]] = scores.get(a["id"], 0) + 2
    ranked = sorted(active, key=lambda a: -scores.get(a["id"], 0))
    picked = [a for a in ranked if scores.get(a["id"], 0) > 0][:3]
    if not picked:
        # default: a small stand-up with leadership + creative + community
        wanted = ("CEO / Brand Director", "Copywriter", "Social Media Manager")
        picked = [a for a in active if a["role"] in wanted][:3] or active[:2]
    return picked


def smart_chat(message: str, thread_id: str | None = None) -> dict:
    """Route the message to the right agent(s) and answer."""
    picked = auto_route(message)
    if len(picked) == 1:
        return chat_one(picked[0]["id"], message, thread_id)
    res = roundtable(message, [a["id"] for a in picked], synthesize=True,
                     thread_id=thread_id)
    res["routed_to"] = [{"id": a["id"], "name": a["name"], "role": a["role"]}
                        for a in picked]
    return res
