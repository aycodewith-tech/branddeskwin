"""Unified LLM router.

One `chat()` call works against every provider kind:
    openai    -> /chat/completions          (most providers + all local servers)
    anthropic -> /messages                  (Claude)
    gemini    -> /models/{model}:generateContent
    demo      -> offline, deterministic, no network

`model_ref` is "provider_id:model_name" (e.g. "deepseek:deepseek-chat").
"""
from __future__ import annotations

import json
import time
from typing import Any

from . import providers, store


class LLMError(RuntimeError):
    pass


def split_ref(model_ref: str, default_provider: str = "demo") -> tuple[str, str]:
    if not model_ref:
        return default_provider, "demo-agent"
    if ":" in model_ref:
        pid, model = model_ref.split(":", 1)
        return pid.strip(), model.strip()
    # bare model name -> find a provider that owns it
    for entry in providers.enabled_model_refs():
        if entry["model"] == model_ref:
            return entry["provider"], entry["model"]
    return default_provider, model_ref.strip()


# --------------------------------------------------------------------------- #
# request builders
# --------------------------------------------------------------------------- #
def _build_openai(p: dict, model: str, messages: list[dict], temperature: float,
                  max_tokens: int, stream: bool) -> tuple[str, dict, dict]:
    base = (p.get("base_url") or "").rstrip("/")
    url = f"{base}/chat/completions"
    q = p.get("query") or {}
    if q:
        url += "?" + "&".join(f"{k}={v}" for k, v in q.items())
    body: dict[str, Any] = {
        "model": model, "messages": messages,
        "temperature": temperature, "stream": False,
    }
    if max_tokens:
        body["max_tokens"] = max_tokens
    headers = {}
    if p.get("api_key"):
        headers["Authorization"] = f"Bearer {p['api_key']}"
    headers.update(p.get("extra_headers") or {})
    return url, headers, body


def _build_anthropic(p: dict, model: str, messages: list[dict], temperature: float,
                     max_tokens: int, stream: bool) -> tuple[str, dict, dict]:
    base = (p.get("base_url") or "https://api.anthropic.com/v1").rstrip("/")
    url = f"{base}/messages"
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    convo = [{"role": ("assistant" if m["role"] == "assistant" else "user"),
              "content": m["content"]} for m in messages if m["role"] != "system"]
    if not convo:
        convo = [{"role": "user", "content": "(no message)"}]
    body: dict[str, Any] = {
        "model": model, "messages": convo,
        "max_tokens": max_tokens or 1024, "temperature": temperature,
    }
    if system:
        body["system"] = system
    headers = {"x-api-key": p.get("api_key", ""), "anthropic-version": "2023-06-01"}
    headers.update(p.get("extra_headers") or {})
    return url, headers, body


def _build_gemini(p: dict, model: str, messages: list[dict], temperature: float,
                  max_tokens: int, stream: bool) -> tuple[str, dict, dict]:
    base = (p.get("base_url") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    url = f"{base}/models/{model}:generateContent?key={p.get('api_key','')}"
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = []
    for m in messages:
        if m["role"] == "system":
            continue
        contents.append({
            "role": "model" if m["role"] == "assistant" else "user",
            "parts": [{"text": m["content"]}],
        })
    if not contents:
        contents = [{"role": "user", "parts": [{"text": "(no message)"}]}]
    body: dict[str, Any] = {
        "contents": contents,
        "generationConfig": {"temperature": temperature},
    }
    if max_tokens:
        body["generationConfig"]["maxOutputTokens"] = max_tokens
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    return url, {}, body


_BUILDERS = {"openai": _build_openai, "anthropic": _build_anthropic,
             "gemini": _build_gemini}


# --------------------------------------------------------------------------- #
# response parsers
# --------------------------------------------------------------------------- #
def _parse_openai(data: dict) -> tuple[str, int]:
    choices = data.get("choices") or []
    text = ""
    if choices:
        msg = choices[0].get("message") or {}
        text = msg.get("content") or ""
        if not text:
            text = msg.get("reasoning_content") or ""
        if not text:
            text = choices[0].get("text") or ""
    usage = data.get("usage") or {}
    tokens = int(usage.get("total_tokens") or 0)
    return text.strip(), tokens


def _parse_anthropic(data: dict) -> tuple[str, int]:
    parts = []
    for blk in data.get("content") or []:
        if isinstance(blk, dict) and blk.get("type") == "text":
            parts.append(blk.get("text", ""))
    usage = data.get("usage") or {}
    tokens = int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)
    return "\n".join(parts).strip(), tokens


def _parse_gemini(data: dict) -> tuple[str, int]:
    texts = []
    for cand in data.get("candidates") or []:
        content = cand.get("content") or {}
        for part in content.get("parts") or []:
            if "text" in part:
                texts.append(part["text"])
    meta = data.get("usageMetadata") or {}
    tokens = int(meta.get("totalTokenCount") or 0)
    return "\n".join(texts).strip(), tokens


_PARSERS = {"openai": _parse_openai, "anthropic": _parse_anthropic,
            "gemini": _parse_gemini}


# --------------------------------------------------------------------------- #
# offline demo responder
# --------------------------------------------------------------------------- #
_DEMO_TEMPLATES = [
    "**{role}** here (offline demo model — no API key configured).\n\n"
    "You asked: \"{msg}\"\n\n"
    "Here is how I would approach it in my role:\n"
    "1. Clarify the brand goal and the audience for this request.\n"
    "2. Draft the deliverable ({role} output) and check it against brand voice.\n"
    "3. Hand the concrete steps to the right teammate and log them for approval.\n\n"
    "_Add a real provider key in **Providers** (DeepSeek, Kimi, OpenAI, Claude, "
    "Gemini, Groq, OpenRouter, Ollama...) and I will answer with a live model._",
]


def _demo_chat(messages: list[dict], agent_name: str, role: str) -> tuple[str, int]:
    last_user = ""
    for m in reversed(messages):
        if m["role"] == "user":
            last_user = m["content"]
            break
    tmpl = _DEMO_TEMPLATES[0]
    text = tmpl.format(role=role or agent_name or "Agent", msg=last_user[:400])
    return text, len(text.split()) * 2


# --------------------------------------------------------------------------- #
# main entry point
# --------------------------------------------------------------------------- #
def chat(messages: list[dict], model_ref: str, temperature: float = 0.7,
         max_tokens: int = 1200, timeout: int = 90, agent_name: str = "",
         role: str = "", retries: int = 1) -> dict:
    """Call the model. Always returns a dict, never raises."""
    pid, model = split_ref(model_ref)
    p = providers.get(pid)
    if p is None:
        return {"ok": False, "error": f"provider '{pid}' is not configured",
                "text": "", "provider": pid, "model": model, "tokens": 0}
    kind = p.get("kind", "openai")

    if kind == "demo":
        text, tokens = _demo_chat(messages, agent_name, role)
        return {"ok": True, "text": text, "provider": pid, "model": model,
                "tokens": tokens, "kind": "demo", "demo": True}

    if p.get("requires_key") and not p.get("api_key"):
        return {"ok": False, "text": "", "provider": pid, "model": model, "tokens": 0,
                "error": f"{p.get('label', pid)} has no API key. Add one in Providers."}
    if not p.get("base_url"):
        return {"ok": False, "text": "", "provider": pid, "model": model, "tokens": 0,
                "error": f"{p.get('label', pid)} has no base URL configured."}

    builder = _BUILDERS.get(kind, _build_openai)
    parser = _PARSERS.get(kind, _parse_openai)
    url, headers, body = builder(p, model, messages, temperature, max_tokens, False)

    last_error = ""
    for attempt in range(retries + 1):
        res = providers.http_json(url, method="POST", headers=headers,
                                  payload=body, timeout=timeout)
        if res.get("ok"):
            data = res.get("data") or {}
            text, tokens = parser(data)
            if text:
                store.x("INSERT INTO usage (provider, model, tokens, created_at) VALUES (?,?,?,?)",
                        (pid, model, tokens, store.now()))
                return {"ok": True, "text": text, "provider": pid, "model": model,
                        "tokens": tokens, "kind": kind}
            last_error = f"empty response from {pid}: {json.dumps(data)[:300]}"
        else:
            last_error = str(res.get("error"))
            # don't retry auth / bad-request errors
            if res.get("status") in (400, 401, 403, 404):
                break
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))

    return {"ok": False, "error": last_error, "text": "", "provider": pid,
            "model": model, "tokens": 0}


def ping(provider_id: str) -> dict:
    """Send a 1-token request through a provider to prove the key works."""
    cfg = providers.load()["providers"].get(provider_id)
    if not cfg:
        return {"ok": False, "error": "unknown provider"}
    models = cfg.get("models") or []
    model = models[0] if models else ""
    if not model and cfg.get("kind") != "demo":
        disc = providers.discover(provider_id)
        if disc.get("ok") and disc.get("models"):
            model = disc["models"][0]
    if not model:
        return {"ok": False, "error": "no model available - run Discover models first"}
    t0 = time.time()
    res = chat([{"role": "user", "content": "Reply with the single word: pong"}],
               f"{provider_id}:{model}", temperature=0, max_tokens=16, timeout=40)
    ms = int((time.time() - t0) * 1000)
    res["latency_ms"] = ms
    return res


def usage_summary() -> list[dict]:
    return store.q("""SELECT provider, model, COUNT(*) AS calls, SUM(tokens) AS tokens
                      FROM usage GROUP BY provider, model ORDER BY tokens DESC""")
