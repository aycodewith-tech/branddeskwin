"""AI provider registry.

Every provider is described by a *kind* (wire protocol) plus a base URL:

    openai     -> POST {base}/chat/completions   (OpenAI, DeepSeek, Kimi/Moonshot,
                                                  Groq, Mistral, xAI, OpenRouter,
                                                  Together, Fireworks, Perplexity,
                                                  DeepInfra, Cerebras, SambaNova,
                                                  Nebius, Qwen/DashScope, Zhipu/GLM,
                                                  MiniMax, Yi, Ollama, LM Studio,
                                                  vLLM, Azure OpenAI, any compatible)
    anthropic  -> POST {base}/messages           (Claude)
    gemini     -> POST {base}/models/{m}:generateContent  (Google)
    demo       -> offline, no network (built-in echo agent so the app is usable
                  before you add a single key)

Two ways to get a model list per provider:
    * AUTO   - call the live /models endpoint with your key ("Discover models")
    * MANUAL - type your own comma-separated model ids (works for any endpoint,
               including private gateways that do not implement /models)
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from . import store
from .paths import PROVIDERS_FILE

# --------------------------------------------------------------------------- #
# Provider presets.  "known" models are an OFFLINE fallback so the UI is still
# usable before discovery succeeds / without a key.
# --------------------------------------------------------------------------- #
PRESETS: list[dict[str, Any]] = [
    {
        "id": "demo", "label": "Demo (offline, no key)", "kind": "demo",
        "base_url": "", "requires_key": False,
        "known": ["demo-agent"],
        "note": "Built-in offline responder. Use it to test the whole company "
                "before you add any API key.",
    },
    {
        "id": "deepseek", "label": "DeepSeek", "kind": "openai",
        "base_url": "https://api.deepseek.com/v1", "requires_key": True,
        "known": ["deepseek-v4.1-flash", "deepseek-v4-pro", "deepseek-v4-flash",
                  "deepseek-chat", "deepseek-reasoner"],
        "docs": "https://platform.deepseek.com/api_keys",
    },
    {
        "id": "kimi", "label": "Kimi (Moonshot AI)", "kind": "openai",
        "base_url": "https://api.moonshot.ai/v1", "requires_key": True,
        "known": ["kimi-k3.1-pro", "kimi-k3", "kimi-k2.7-code", "kimi-k2.6",
                  "kimi-k2.5", "kimi-latest", "moonshot-v1-128k",
                  "moonshot-v1-32k", "moonshot-v1-8k"],
        "docs": "https://platform.moonshot.ai/console/api-keys",
        "alt_base_url": "https://api.moonshot.cn/v1",
    },
    {
        "id": "openai", "label": "OpenAI", "kind": "openai",
        "base_url": "https://api.openai.com/v1", "requires_key": True,
        "known": ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.2-astra", "gpt-5.6-sol",
                  "gpt-5.5", "gpt-5.4", "gpt-5.2", "gpt-5.1", "gpt-5",
                  "gpt-4.1", "gpt-4o"],
    },
    {
        "id": "anthropic", "label": "Anthropic (Claude)", "kind": "anthropic",
        "base_url": "https://api.anthropic.com/v1", "requires_key": True,
        "known": ["claude-opus-5.6", "claude-sonnet-5.6", "claude-haiku-5.5",
                  "claude-mythos-5.2", "claude-opus-5", "claude-sonnet-5",
                  "claude-sonnet-4.6", "claude-sonnet-4.5"],
    },
    {
        "id": "gemini", "label": "Google Gemini", "kind": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "requires_key": True,
        "known": ["gemini-4-neon", "gemini-4-argon", "gemini-4-carbon",
                  "gemini-3.8-flash", "gemini-3.5-flash",
                  "gemini-3.1-pro-preview", "gemini-2.5-pro"],
    },
    {
        "id": "groq", "label": "Groq", "kind": "openai",
        "base_url": "https://api.groq.com/openai/v1", "requires_key": True,
        "known": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant",
                  "kimi-k2-instruct", "deepseek-r1-distill-llama-70b",
                  "qwen-3-32b"],
    },
    {
        "id": "mistral", "label": "Mistral AI", "kind": "openai",
        "base_url": "https://api.mistral.ai/v1", "requires_key": True,
        "known": ["mistral-large-4-0", "mistral-medium-3-5", "mistral-5-flash",
                  "mistral-5-nano", "codestral-latest"],
    },
    {
        "id": "xai", "label": "xAI (Grok)", "kind": "openai",
        "base_url": "https://api.x.ai/v1", "requires_key": True,
        "known": ["grok-4.7", "grok-4.6", "grok-4.5", "grok-4.20", "grok-4.20-multi-agent"],
    },
    {
        "id": "openrouter", "label": "OpenRouter (400+ models)", "kind": "openai",
        "base_url": "https://openrouter.ai/api/v1", "requires_key": True,
        "known": ["deepseek/deepseek-v4.1-flash", "deepseek/deepseek-v4-pro",
                  "moonshotai/kimi-k3.1-pro", "moonshotai/kimi-k3",
                  "openai/gpt-6.2-sol", "anthropic/claude-sonnet-5.6",
                  "google/gemini-3.8-flash", "meta-llama/llama-3.3-70b-instruct"],
        "extra_headers": {"HTTP-Referer": "https://branddesk.local",
                          "X-Title": "BrandDesk AI"},
    },
    {
        "id": "together", "label": "Together AI", "kind": "openai",
        "base_url": "https://api.together.xyz/v1", "requires_key": True,
        "known": ["deepseek-ai/DeepSeek-V4", "moonshotai/Kimi-K3",
                  "meta-llama/Llama-3.3-70B-Instruct-Turbo",
                  "Qwen/Qwen3-235B-A22B"],
    },
    {
        "id": "fireworks", "label": "Fireworks AI", "kind": "openai",
        "base_url": "https://api.fireworks.ai/inference/v1", "requires_key": True,
        "known": ["accounts/fireworks/models/deepseek-v4",
                  "accounts/fireworks/models/kimi-k3",
                  "accounts/fireworks/models/llama-v3p3-70b-instruct"],
    },
    {
        "id": "perplexity", "label": "Perplexity", "kind": "openai",
        "base_url": "https://api.perplexity.ai", "requires_key": True,
        "known": ["sonar", "sonar-pro", "sonar-reasoning", "sonar-reasoning-pro"],
    },
    {
        "id": "deepinfra", "label": "DeepInfra", "kind": "openai",
        "base_url": "https://api.deepinfra.com/v1/openai", "requires_key": True,
        "known": ["deepseek-ai/DeepSeek-V4", "moonshotai/Kimi-K3",
                  "meta-llama/Meta-Llama-3.1-70B-Instruct"],
    },
    {
        "id": "cerebras", "label": "Cerebras", "kind": "openai",
        "base_url": "https://api.cerebras.ai/v1", "requires_key": True,
        "known": ["llama-3.3-70b", "llama3.1-8b", "qwen-3-32b"],
    },
    {
        "id": "sambanova", "label": "SambaNova", "kind": "openai",
        "base_url": "https://api.sambanova.ai/v1", "requires_key": True,
        "known": ["Meta-Llama-3.3-70B-Instruct", "DeepSeek-R1", "Kimi-K2-Instruct"],
    },
    {
        "id": "nebius", "label": "Nebius AI Studio", "kind": "openai",
        "base_url": "https://api.studio.nebius.ai/v1", "requires_key": True,
        "known": ["deepseek-ai/DeepSeek-V4", "moonshotai/Kimi-K3",
                  "meta-llama/Llama-3.3-70B-Instruct"],
    },
    {
        "id": "qwen", "label": "Alibaba Qwen (DashScope)", "kind": "openai",
        "base_url": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        "requires_key": True,
        "known": ["qwen4-max", "qwen3.8-max-0902", "qwen3.8-omni-flash",
                  "qwen4-35b-a3b", "qwen-max", "qwen-plus"],
    },
    {
        "id": "zhipu", "label": "Zhipu GLM", "kind": "openai",
        "base_url": "https://open.bigmodel.cn/api/paas/v4", "requires_key": True,
        "known": ["glm-5.4", "glm-5.3-prime", "glm-5.3-flash", "glm-4.6"],
    },
    {
        "id": "minimax", "label": "MiniMax", "kind": "openai",
        "base_url": "https://api.minimax.chat/v1", "requires_key": True,
        "known": ["MiniMax-M2", "MiniMax-Text-01", "abab6.5s-chat"],
    },
    {
        "id": "ollama", "label": "Ollama (local)", "kind": "openai",
        "base_url": "http://localhost:11434/v1", "requires_key": False,
        "known": ["llama3.2", "qwen3", "deepseek-r1", "kimi-k2", "mistral"],
        "note": "Local models. Start with:  ollama serve",
    },
    {
        "id": "lmstudio", "label": "LM Studio (local)", "kind": "openai",
        "base_url": "http://localhost:1234/v1", "requires_key": False,
        "known": [], "note": "Enable the local server in LM Studio.",
    },
    {
        "id": "vllm", "label": "vLLM / any local OpenAI server", "kind": "openai",
        "base_url": "http://localhost:8000/v1", "requires_key": False,
        "known": [],
    },
    {
        "id": "azure", "label": "Azure OpenAI", "kind": "openai",
        "base_url": "https://YOUR-RESOURCE.openai.azure.com/openai/deployments/YOUR-DEPLOYMENT",
        "requires_key": True, "known": [], "query": {"api-version": "2024-06-01"},
        "note": "Set base to .../openai/deployments/<deployment>; the model name field is ignored.",
    },
    {
        "id": "custom", "label": "Custom OpenAI-compatible endpoint", "kind": "openai",
        "base_url": "http://localhost:8080/v1", "requires_key": False,
        "known": [], "note": "Any endpoint that speaks /chat/completions.",
    },
]


def _defaults() -> dict:
    cfg = {"providers": {}, "updated_at": store.now()}
    for p in PRESETS:
        cfg["providers"][p["id"]] = {
            "id": p["id"], "label": p["label"], "kind": p["kind"],
            "base_url": p.get("base_url", ""),
            "api_key": "", "enabled": p["id"] == "demo",
            "models": list(p.get("known", [])),
            "discovered_models": [], "manual_models": [],
            "extra_headers": dict(p.get("extra_headers", {}) or {}),
            "query": dict(p.get("query", {}) or {}),
            "requires_key": p.get("requires_key", True),
            "docs": p.get("docs", ""), "note": p.get("note", ""),
            "last_discovery": None, "discovery_error": None,
        }
    return cfg


def load() -> dict:
    cfg = store.read_json(PROVIDERS_FILE)
    if not cfg or "providers" not in cfg:
        cfg = _defaults()
        save(cfg)
        return cfg
    # migrate: make sure every preset exists
    base = _defaults()
    for pid, p in base["providers"].items():
        if pid not in cfg["providers"]:
            cfg["providers"][pid] = p
    return cfg


def save(cfg: dict) -> None:
    cfg["updated_at"] = store.now()
    store.write_json(PROVIDERS_FILE, cfg)


def catalog() -> list[dict]:
    """Preset metadata for the UI (no secrets)."""
    out = []
    for p in PRESETS:
        out.append({k: v for k, v in p.items() if k != "known"})
    return out


def get(provider_id: str) -> dict | None:
    return load()["providers"].get(provider_id)


def update(provider_id: str, patch: dict) -> dict:
    cfg = load()
    p = cfg["providers"].get(provider_id)
    if p is None:
        p = {
            "id": provider_id, "label": patch.get("label", provider_id),
            "kind": patch.get("kind", "openai"), "base_url": "",
            "api_key": "", "enabled": True, "models": [],
            "discovered_models": [], "manual_models": [], "extra_headers": {},
            "query": {}, "requires_key": False,
        }
        cfg["providers"][provider_id] = p
    for k in ("label", "kind", "base_url", "api_key", "enabled",
              "extra_headers", "query", "note", "docs", "requires_key"):
        if k in patch and patch[k] is not None:
            p[k] = patch[k]
    if "manual_models" in patch:
        raw = patch["manual_models"]
        if isinstance(raw, str):
            raw = [m.strip() for m in raw.replace("\n", ",").split(",")]
        p["manual_models"] = [m for m in raw if m]
    _recompute_models(p)
    save(cfg)
    return p


def _recompute_models(p: dict) -> None:
    seen, models = set(), []
    for src in ("manual_models", "discovered_models", "models"):
        for m in p.get(src) or []:
            if m and m not in seen:
                seen.add(m)
                models.append(m)
    p["models"] = models


def remove(provider_id: str) -> bool:
    cfg = load()
    if provider_id in cfg["providers"] and provider_id != "demo":
        del cfg["providers"][provider_id]
        save(cfg)
        return True
    return False


# --------------------------------------------------------------------------- #
# HTTP helper
# --------------------------------------------------------------------------- #
def http_json(url: str, method: str = "GET", headers: dict | None = None,
              payload: dict | None = None, timeout: int = 40) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    hdrs = {"User-Agent": "BrandDeskAI/1.0", "Accept": "application/json"}
    hdrs.update(headers or {})
    if data is not None:
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            try:
                return {"ok": True, "status": resp.status, "data": json.loads(raw), "raw": raw}
            except Exception:
                return {"ok": True, "status": resp.status, "data": None, "raw": raw}
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")[:800]
        except Exception:
            pass
        return {"ok": False, "status": exc.code, "error": f"HTTP {exc.code}: {body}", "data": None}
    except Exception as exc:  # network unreachable, DNS, timeout...
        return {"ok": False, "status": 0, "error": f"{type(exc).__name__}: {exc}", "data": None}


def _auth_headers(p: dict) -> dict:
    kind = p.get("kind", "openai")
    key = p.get("api_key") or ""
    if kind == "anthropic":
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}
    if kind == "gemini":
        return {}
    h = {"Authorization": f"Bearer {key}"} if key else {}
    h.update(p.get("extra_headers") or {})
    return h


# --------------------------------------------------------------------------- #
# AUTO model discovery
# --------------------------------------------------------------------------- #
def discover(provider_id: str) -> dict:
    """Call the provider's live /models endpoint and store the result."""
    cfg = load()
    p = cfg["providers"].get(provider_id)
    if not p:
        return {"ok": False, "error": f"unknown provider '{provider_id}'"}
    kind = p.get("kind", "openai")
    base = (p.get("base_url") or "").rstrip("/")
    if kind == "demo":
        p["discovered_models"] = ["demo-agent"]
        _recompute_models(p)
        save(cfg)
        return {"ok": True, "models": p["models"], "source": "builtin"}
    if not base:
        return {"ok": False, "error": "no base_url configured for this provider"}

    if kind == "anthropic":
        res = http_json(f"{base}/models?limit=100", headers=_auth_headers(p))
    elif kind == "gemini":
        key = p.get("api_key") or ""
        res = http_json(f"{base}/models?key={key}&pageSize=200")
    else:
        q = "&".join(f"{k}={v}" for k, v in (p.get("query") or {}).items())
        url = f"{base}/models" + (f"?{q}" if q else "")
        res = http_json(url, headers=_auth_headers(p))

    if not res.get("ok"):
        p["discovery_error"] = res.get("error")
        save(cfg)
        return {"ok": False, "error": res.get("error")}

    data = res.get("data") or {}
    models: list[str] = []
    if isinstance(data, dict):
        items = data.get("data") or data.get("models") or []
        for it in items:
            if isinstance(it, dict):
                mid = it.get("id") or it.get("name") or it.get("model")
                if mid and kind == "gemini":
                    mid = str(mid).split("/")[-1]
                if mid:
                    models.append(str(mid))
            elif isinstance(it, str):
                models.append(it)
    elif isinstance(data, list):
        for it in data:
            models.append(it if isinstance(it, str) else str(it.get("id", "")))

    models = sorted(set(m for m in models if m))
    p["discovered_models"] = models
    p["discovery_error"] = None
    p["last_discovery"] = store.now()
    _recompute_models(p)
    save(cfg)
    store.log_activity("provider", f"Discovered {len(models)} models for {p['label']}",
                       {"provider": provider_id})
    return {"ok": True, "models": p["models"], "discovered": len(models), "source": "live"}


def enabled_model_refs() -> list[dict]:
    """Every usable provider:model pair, for the agent model picker."""
    cfg = load()
    out = []
    for pid, p in cfg["providers"].items():
        if not p.get("enabled"):
            continue
        if p.get("requires_key") and not p.get("api_key"):
            continue
        for m in p.get("models") or []:
            out.append({
                "ref": f"{pid}:{m}", "provider": pid,
                "provider_label": p.get("label", pid),
                "model": m, "kind": p.get("kind", "openai"),
            })
    return out


def public_config() -> dict:
    """Providers with API keys masked - safe to send to the browser."""
    cfg = load()
    out = []
    for pid, p in cfg["providers"].items():
        d = {k: v for k, v in p.items() if k != "api_key"}
        key = p.get("api_key") or ""
        d["has_key"] = bool(key)
        d["api_key_masked"] = (key[:4] + "..." + key[-4:]) if len(key) > 8 else ("*" * len(key))
        out.append(d)
    out.sort(key=lambda x: (x["id"] != "demo", x.get("label", "")))
    return {"providers": out, "presets": catalog(), "updated_at": cfg.get("updated_at")}
