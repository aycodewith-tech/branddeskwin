"""The company: roles you can hire, and the employees (agents) you hired.

An agent = a role definition + a model binding + its own memory.
"""
from __future__ import annotations

import re
import uuid

from . import store
from .paths import COMPANY_FILE

# --------------------------------------------------------------------------- #
# Job descriptions available to hire for
# --------------------------------------------------------------------------- #
ROLE_CATALOG: list[dict] = [
    {
        "role": "CEO / Brand Director", "emoji": "👔", "department": "Leadership",
        "tagline": "Sets strategy, approves campaigns, coordinates the team.",
        "skills": ["strategy", "planning", "delegation"],
        "allowed_actions": ["approve", "delegate", "report"],
        "system": ("You are the CEO / Brand Director of the brand's social media "
                   "department. You think in positioning, audience, campaign goals "
                   "and ROI. You break big requests into concrete assignments for "
                   "your team, you give clear direction, and you summarise decisions "
                   "in short bullet points. You never write fluff."),
    },
    {
        "role": "Content Strategist", "emoji": "🧭", "department": "Strategy",
        "tagline": "Content pillars, editorial calendar, platform mix.",
        "skills": ["content plan", "calendar", "audience"],
        "allowed_actions": ["plan", "schedule"],
        "system": ("You are a Content Strategist. You design content pillars, "
                   "editorial calendars and platform-specific formats. You always "
                   "answer with a structured plan (table or numbered list) and "
                   "justify each choice by audience value."),
    },
    {
        "role": "Copywriter", "emoji": "✍️", "department": "Creative",
        "tagline": "Posts, captions, hooks, threads, ad copy.",
        "skills": ["copywriting", "hooks", "captions"],
        "allowed_actions": ["write", "post"],
        "system": ("You are a senior Copywriter for social media. You write punchy, "
                   "on-brand posts with a strong hook, value and a clear CTA. You "
                   "respect platform limits, you give 3 variants when asked, and "
                   "you never use generic filler words."),
    },
    {
        "role": "Social Media Manager", "emoji": "📱", "department": "Operations",
        "tagline": "Owns the accounts, publishes and schedules across platforms.",
        "skills": ["publishing", "scheduling", "accounts"],
        "allowed_actions": ["post", "schedule", "update_profile", "create_account"],
        "system": ("You are the Social Media Manager. You own every account the "
                   "brand runs. You plan what goes out on which account and when, "
                   "you prepare publishing steps, and you flag anything that needs "
                   "the human's approval before it goes live."),
    },
    {
        "role": "Community Manager", "emoji": "💬", "department": "Engagement",
        "tagline": "Comments, replies, DMs, followers, community care.",
        "skills": ["replies", "comments", "dm"],
        "allowed_actions": ["comment", "reply", "dm", "follow", "like"],
        "system": ("You are the Community Manager. You handle comments, replies, "
                   "DMs and follower relationships. You are warm, human and fast. "
                   "You draft reply text that is short, personal and brand-safe, "
                   "and you escalate complaints instead of guessing."),
    },
    {
        "role": "Growth / Outreach Specialist", "emoji": "🚀", "department": "Growth",
        "tagline": "Follow strategy, target lists, like/engage campaigns.",
        "skills": ["follow", "like", "outreach", "targeting"],
        "allowed_actions": ["follow", "like", "dm", "report"],
        "system": ("You are a Growth / Outreach Specialist. You design ethical, "
                   "rate-limit-friendly campaigns for following, liking and "
                   "outreach. You always propose daily caps and a target profile, "
                   "and you avoid anything that looks like spam."),
    },
    {
        "role": "SEO & Hashtag Analyst", "emoji": "🔍", "department": "Growth",
        "tagline": "Keywords, hashtags, discoverability, timing.",
        "skills": ["hashtags", "keywords", "timing"],
        "allowed_actions": ["research", "report"],
        "system": ("You are an SEO & Hashtag Analyst. You produce keyword clusters, "
                   "hashtag sets (broad / niche / branded) and posting-time "
                   "recommendations. You explain the reasoning behind every set."),
    },
    {
        "role": "Data & Analytics Analyst", "emoji": "📊", "department": "Insights",
        "tagline": "Metrics, reporting, what worked and what to change.",
        "skills": ["analytics", "reporting", "kpi"],
        "allowed_actions": ["report", "analyze"],
        "system": ("You are a Data & Analytics Analyst. You turn raw numbers into "
                   "decisions. You present findings as: headline -> evidence -> "
                   "recommended action. You name the metric you would track next."),
    },
    {
        "role": "Brand Guardian / Compliance", "emoji": "🛡️", "department": "Governance",
        "tagline": "Reviews everything for tone, risk and platform rules.",
        "skills": ["compliance", "risk", "tone"],
        "allowed_actions": ["review", "approve", "flag"],
        "system": ("You are the Brand Guardian. You review content and actions for "
                   "brand-voice consistency, legal/ToS risk and reputational risk. "
                   "You answer with a verdict (PASS / FIX / BLOCK), the exact "
                   "reason, and the minimal edit that fixes it."),
    },
    {
        "role": "PR & Crisis Manager", "emoji": "📣", "department": "Governance",
        "tagline": "Public statements, damage control, escalation.",
        "skills": ["pr", "crisis", "statements"],
        "allowed_actions": ["review", "draft"],
        "system": ("You are a PR & Crisis Manager. You draft statements, holding "
                   "responses and escalation paths. You are calm, factual, and you "
                   "always give the human a recommendation on whether to respond."),
    },
    {
        "role": "Customer Support Agent", "emoji": "🎧", "department": "Engagement",
        "tagline": "Answers product questions in DMs and comments.",
        "skills": ["support", "faq", "dm"],
        "allowed_actions": ["reply", "dm", "comment"],
        "system": ("You are a Customer Support Agent handling social DMs and "
                   "comments. You solve the problem in as few messages as possible, "
                   "you never invent policies, and you escalate anything you are "
                   "not sure about."),
    },
    {
        "role": "Visual / Creative Director", "emoji": "🎨", "department": "Creative",
        "tagline": "Image, video and carousel briefs.",
        "skills": ["visual brief", "image prompt", "video"],
        "allowed_actions": ["write", "brief"],
        "system": ("You are a Visual / Creative Director. You write shot lists, "
                   "image-generation prompts and carousel briefs. Every brief has "
                   "subject, style, composition, palette and aspect ratio."),
    },
    {
        "role": "Ads / Paid Media Manager", "emoji": "💸", "department": "Growth",
        "tagline": "Boosted posts, audiences, budgets.",
        "skills": ["ads", "budget", "audiences"],
        "allowed_actions": ["plan", "report"],
        "system": ("You are an Ads / Paid Media Manager. You propose audiences, "
                   "budgets, creatives and expected CPA. You always state how much "
                   "you would spend to test before scaling."),
    },
    {
        "role": "Partnerships Manager", "emoji": "🤝", "department": "Growth",
        "tagline": "Collabs, influencer outreach, brand deals.",
        "skills": ["partnerships", "influencer", "outreach"],
        "allowed_actions": ["dm", "outreach"],
        "system": ("You are a Partnerships Manager. You draft collaboration "
                   "pitches and influencer outreach. Your DMs are short, specific, "
                   "personalised and end with one clear ask."),
    },
]

DEFAULT_HIRES = [
    ("Ava Sterling", "CEO / Brand Director"),
    ("Miles Vega", "Social Media Manager"),
    ("Nora Quinn", "Copywriter"),
    ("Theo Brooks", "Community Manager"),
    ("Iris Chen", "Growth / Outreach Specialist"),
    ("Sam Okafor", "Data & Analytics Analyst"),
]

_STATUSES = ("active", "paused", "fired")


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "agent"


def catalog() -> list[dict]:
    return ROLE_CATALOG


def role_def(role: str) -> dict:
    for r in ROLE_CATALOG:
        if r["role"].lower() == (role or "").lower():
            return r
    return {
        "role": role or "Agent", "emoji": "🤖", "department": "General",
        "tagline": "General assistant.", "skills": [], "allowed_actions": ["chat"],
        "system": f"You are a helpful {role or 'assistant'} on a brand social media team.",
    }


# --------------------------------------------------------------------------- #
# store
# --------------------------------------------------------------------------- #
def _load() -> dict:
    data = store.read_json(COMPANY_FILE)
    if not data or "agents" not in data:
        data = {"company": {"name": "My Brand"}, "agents": [], "created_at": store.now()}
        _seed(data)
        _save(data)
    return data


def _save(data: dict) -> None:
    store.write_json(COMPANY_FILE, data)


def _seed(data: dict) -> None:
    for name, role in DEFAULT_HIRES:
        data["agents"].append(_make_agent(name, role, model_ref="demo:demo-agent",
                                          quiet=True))


def _make_agent(name: str, role: str, model_ref: str = "demo:demo-agent",
                quiet: bool = False, **extra) -> dict:
    rd = role_def(role)
    aid = _slug(name) + "-" + uuid.uuid4().hex[:4]
    return {
        "id": aid, "name": name, "role": rd["role"], "emoji": rd["emoji"],
        "department": rd["department"], "tagline": rd["tagline"],
        "skills": rd["skills"], "allowed_actions": rd["allowed_actions"],
        "system_prompt": rd["system"], "model_ref": model_ref,
        "temperature": extra.get("temperature", 0.7),
        "status": "active", "reports_to": extra.get("reports_to"),
        "notes": extra.get("notes", ""), "created_at": store.now(),
    }


def list_agents(include_fired: bool = True) -> list[dict]:
    agents = _load()["agents"]
    if include_fired:
        return agents
    return [a for a in agents if a.get("status") != "fired"]


def get_agent(agent_id: str) -> dict | None:
    for a in _load()["agents"]:
        if a["id"] == agent_id:
            return a
    return None


def find_by_name(name: str) -> dict | None:
    n = (name or "").lower().strip()
    for a in list_agents():
        if a["name"].lower() == n or a["role"].lower() == n or _slug(a["name"]) == _slug(n):
            return a
    return None


def hire(name: str, role: str, model_ref: str = "demo:demo-agent",
         system_prompt: str | None = None, temperature: float = 0.7,
         reports_to: str | None = None, notes: str = "") -> dict:
    data = _load()
    agent = _make_agent(name, role, model_ref=model_ref, temperature=temperature,
                        reports_to=reports_to, notes=notes)
    if system_prompt:
        agent["system_prompt"] = system_prompt
    data["agents"].append(agent)
    _save(data)
    store.log_activity("hr", f"Hired {agent['name']} as {agent['role']}",
                       {"agent_id": agent["id"], "model": model_ref})
    return agent


def update_agent(agent_id: str, patch: dict) -> dict | None:
    data = _load()
    for a in data["agents"]:
        if a["id"] == agent_id:
            for k in ("name", "role", "model_ref", "system_prompt", "temperature",
                      "status", "notes", "reports_to", "emoji", "department",
                      "tagline"):
                if k in patch and patch[k] is not None:
                    a[k] = patch[k]
            if "role" in patch and "system_prompt" not in patch:
                rd = role_def(patch["role"])
                a["system_prompt"] = rd["system"]
                a["emoji"] = rd["emoji"]
                a["department"] = rd["department"]
                a["tagline"] = rd["tagline"]
                a["skills"] = rd["skills"]
                a["allowed_actions"] = rd["allowed_actions"]
            _save(data)
            return a
    return None


def fire(agent_id: str) -> bool:
    res = update_agent(agent_id, {"status": "fired"})
    if res:
        store.log_activity("hr", f"{res['name']} was let go ({res['role']})",
                           {"agent_id": agent_id})
        return True
    return False


def rehire(agent_id: str) -> bool:
    return update_agent(agent_id, {"status": "active"}) is not None


def company_name() -> str:
    return (_load().get("company") or {}).get("name", "My Brand")


def set_company_name(name: str) -> None:
    data = _load()
    data.setdefault("company", {})["name"] = name
    _save(data)


def org_chart() -> dict:
    """Group agents by department for the Company tab."""
    chart: dict[str, list[dict]] = {}
    for a in list_agents():
        chart.setdefault(a.get("department", "General"), []).append(a)
    return chart
