# BrandDesk AI

**A multi-agent brand & social-media account manager.** You run a virtual agency:
hire AI employees, give each one a job in the company, bind each to the model you
want (DeepSeek, Kimi, GPT, Claude, Gemini, Grok, Llama, anything), talk to one
agent or the whole company at once, and let them manage every social account you
own — behind a human approval gate.

The backend runs on plain Python 3 (standard library only). The **desktop window**
needs `pywebview` (which drives the Microsoft Edge WebView2 runtime that is already
on every Windows 10/11 box) — without it BrandDesk opens in your normal browser
instead, so it never stops working. No Node, no Docker.

---

## Quick start
Download the Zip file and extract it and open the folder in terminal
```bat
python run.py
```

BrandDesk opens **in its own desktop window** — a real application window with the
brand icon and a proper title bar, not a browser tab. The same dashboard is still
served locally at **http://127.0.0.1:8765/** .

Three ways to launch it:

| Way | What happens |
|---|---|
| **`BrandDesk AI`** shortcut on your Desktop | silent start, no console window (`pythonw BrandDesk.pyw`) |
| **`START_BrandDesk.bat`** | same window, keeps a console for error messages |
| `python run.py` | the window, with a console you can watch |

Optional flags:

```bat
python run.py --port 9000                :: choose a port
python run.py --maximized                :: start maximised
python run.py --on-top                   :: keep above other windows
python run.py --width 1600 --height 1000 :: window size
python run.py --debug                    :: devtools + verbose window logging
python run.py --browser                  :: old behaviour: just open your browser
python run.py --browser --no-browser     :: serve only, open nothing
python run.py --selftest                 :: run the 73-check end-to-end self test
```

**It works immediately with no API key** — six agents are pre-hired and run on a
built-in offline demo model, so you can try the whole flow (hire, chat, roundtable,
queue an action, approve it) before you paste a single key.

---

## 1 · Bring your own models

**Providers** tab → paste a key (and base URL if you use a private gateway).

| Provider | Kind | Endpoint | Notes |
|---|---|---|---|
| **DeepSeek** | openai | `https://api.deepseek.com/v1` | `deepseek-v4.1-flash`, `deepseek-v4-pro`, `deepseek-chat`, `deepseek-reasoner` |
| **Kimi / Moonshot** | openai | `https://api.moonshot.ai/v1` (also `.cn`) | `kimi-k3.1-pro`, `kimi-k3`, `kimi-k2.7-code`, `moonshot-v1-128k` |
| OpenAI | openai | `https://api.openai.com/v1` | GPT-5.x / GPT-6.x |
| Anthropic | anthropic | `https://api.anthropic.com/v1` | Claude Opus/Sonnet 5.x |
| Google Gemini | gemini | `https://generativelanguage.googleapis.com/v1beta` | Gemini 3.x / 4.x |
| xAI | openai | `https://api.x.ai/v1` | Grok 4.x |
| Groq | openai | `https://api.groq.com/openai/v1` | fast Llama / Kimi / DeepSeek |
| Mistral | openai | `https://api.mistral.ai/v1` | Mistral Large 4, Medium 3.5 |
| OpenRouter | openai | `https://openrouter.ai/api/v1` | 490+ models behind one key |
| Together · Fireworks · Perplexity · DeepInfra · Cerebras · SambaNova · Nebius | openai | preconfigured | |
| Alibaba Qwen (DashScope) | openai | `https://dashscope-intl.aliyuncs.com/compatible-mode/v1` | Qwen 4 / 3.8 |
| Zhipu GLM | openai | `https://open.bigmodel.cn/api/paas/v4` | GLM 5.x |
| MiniMax | openai | `https://api.minimax.chat/v1` | |
| Ollama · LM Studio · vLLM | openai | `localhost:11434` / `:1234` / `:8000` | fully local, no key |
| Azure OpenAI | openai | `.../openai/deployments/<deployment>` | |
| **Custom endpoint** | openai | any URL | any OpenAI-compatible gateway |

### Auto **and** manual model config — both, per provider

* **🔍 Discover models** calls the provider's live `GET /models` with your key and
  fills the list automatically (verified: returns 490 models from OpenRouter).
* **Manual model ids** — type `my-model-1, my-model-2` to declare models yourself.
  This is how you use private gateways that don't implement `/models`, or fine-tunes.
* **Base URL** is editable per provider — point any of them at a proxy or a mirror.
* Built-in offline fallback lists mean the model picker is populated before you
  even have a key.
* **⚡ Test** sends a 1-token round trip and reports latency, proving the key works.

Every agent can run a **different** model: the copywriter on DeepSeek, the analyst
on Claude, the community manager on a cheap local Llama. Change it per agent in one
dropdown on the **Company** tab.

---

## 2 · The company

14 job roles you can hire into, **👥 Company** tab:

| Department | Roles |
|---|---|
| Leadership | CEO / Brand Director |
| Strategy | Content Strategist |
| Creative | Copywriter, Visual / Creative Director |
| Operations | Social Media Manager |
| Engagement | Community Manager, Customer Support Agent |
| Growth | Growth / Outreach Specialist, SEO & Hashtag Analyst, Ads / Paid Media Manager, Partnerships Manager |
| Insights | Data & Analytics Analyst |
| Governance | Brand Guardian / Compliance, PR & Crisis Manager |

Each employee has its own name, emoji, department, skills, **model binding**,
creativity (temperature), and **editable system prompt** (leave blank to use the
standard job description, or override it with your own instructions).
You can let someone go and re-hire them later — history is kept.

---

## 3 · Talking to your team

**💬 Chat** tab, three modes:

| Mode | What happens |
|---|---|
| **Auto-route** | Scores every active agent against the request (skills + role keywords + routing hints) and sends it to the 1–3 best people. "Write 3 Instagram captions with hashtags" → Copywriter + Hashtag Analyst. |
| **Everyone (roundtable)** | All active agents answer **in parallel**, then a moderator (your CEO agent) folds the answers into one **decision brief**: decision → key points → next actions with owners → what needs your approval. |
| **One agent** | Direct message with a single employee. Each agent keeps its own history. |

Conversations are persisted (SQLite) and you can reopen any past thread.

---

## 4 · Social media accounts

**📱 Accounts** tab — add as many accounts as you like, across as many platforms.

| Platform | post | delete | like | comment | follow | DM | update profile | create account |
|---|---|---|---|---|---|---|---|---|
| X (Twitter) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | – | – |
| Facebook Page | ✅ | ✅ | ✅ | ✅ | – | – | ✅ | – |
| Instagram Business | ✅ | – | – | ✅ | – | – | ✅ | – |
| Threads | ✅ | ✅ | – | – | – | – | – | – |
| LinkedIn | ✅ | ✅ | – | ✅ | – | – | – | – |
| Telegram (Bot) | ✅ | ✅ | – | – | – | ✅ | – | – |
| Discord | ✅ | ✅ | – | – | – | ✅ | – | – |
| Mastodon | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Bluesky | ✅ | – | ✅ | ✅ | ✅ | ✅ | – | ✅ |
| TikTok | ✅ | – | – | – | – | – | – | – |
| YouTube | – | – | – | ✅ | – | – | ✅ | – |
| **Custom / Webhook bridge** | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

* **Add / edit / remove** accounts, with per-platform credential forms that tell you
  exactly which token you need and link to the docs.
* **Verify** actually calls the platform's profile endpoint with the stored token.
* Credentials are **encrypted at rest** (`cryptography.Fernet` when installed,
  otherwise a built-in HMAC-CTR authenticated cipher) and are **never** sent back to
  the browser — the UI only ever sees `ab12...9f34`.
* Capabilities are honest: if Instagram can't do likes over its API, BrandDesk
  refuses the action *before* it is queued and tells you what that platform can do.

### Creating a brand-new account
* **Mastodon** and **Bluesky** expose real API sign-up (`POST /api/v1/accounts`,
  `com.atproto.server.createAccount`) — BrandDesk has a guided form for these.
* Everywhere else (X, Instagram, TikTok…), programmatic sign-up is not offered by
  the platform. BrandDesk says so plainly, gives you the sign-up link, and then
  manages the account normally once you add it.
* **Custom / Webhook bridge** forwards *any* action (`{platform, action, account,
  payload}`) to a URL of your choice — Zapier, Make, n8n, or your own scraper/RPA
  service — so you can drive platforms that have no public API.

---

## 5 · The safety model (this is the important part)

**Nothing is ever posted, liked, followed, commented or DMed without your click.**

1. **Approval queue** — every action becomes a row with `status=pending`. It has to
   be **✓ Approved** in the UI (or via `POST /api/actions/approve`).
2. **Dry-run** (default **ON**) — when approved, the action is fully *validated*
   (adapter exists? required fields? credentials present?) and then **simulated**.
   Nothing is sent to the network. Turn it off in **Settings** when you're ready.
3. **Rate limits** — per action type, per platform, per hour
   (post 30, like 200, comment 40, follow 60, dm 50, …). Configurable; enforced at
   execution time, so you cannot flood a platform by accident.
4. **Risk labels** — `low` (like/follow/profile), `medium` (post/comment),
   `high` (dm / create account).
5. **Audit trail** — every queue/approve/reject/execute is written to the
   `activity` table and `logs/branddesk.log`.
6. **Credentials never leave the machine** — only masked values reach the browser.

### Please read before you go live
* Automating personal accounts breaks the Terms of Service of most large platforms.
  Use **official APIs** (Pages, Business accounts, bots), and prefer a
  webhook bridge over account automation for anything that has no API.
* Keep the rate limits conservative. Growth comes from good content, not from
  like-spam — your Growth Specialist agent is instructed to say so too.

---

## 6 · AI-assisted publishing

**⚡ Actions** tab → write a brief ("Announce our summer sale, 20% off, code
SUMMER20, ends Friday"), pick the account and the writer, and the Copywriter agent
writes a ready-to-publish post with its own model. BrandDesk then queues it for
approval. You can also queue any action by hand.

---

## Project layout

```
BrandDeskAI/
├─ run.py                     launcher (+ --selftest)
├─ START_BrandDesk.bat        double-click launcher
├─ app/
│  ├─ providers.py            25 providers, endpoints, live model discovery, manual override
│  ├─ llm.py                  unified router: openai / anthropic / gemini / offline-demo wire formats
│  ├─ agents.py               14 job roles, hiring, per-agent model binding
│  ├─ orchestrator.py         single chat, roundtable, moderator, auto-routing
│  ├─ settings.py             dry-run, approval, rate limits
│  ├─ crypto.py               encrypted vault (Fernet or stdlib fallback)
│  ├─ store.py                SQLite + JSON persistence, audit log
│  ├─ api.py / server.py      REST API + HTTP server (stdlib, threaded)
│  ├─ selftest.py             73-check end-to-end test
│  ├─ web/index.html          single-page dashboard
│  └─ social/
│     ├─ base.py              adapter contract
│     ├─ platforms_a.py       X, Facebook, Instagram, Threads, LinkedIn
│     ├─ platforms_b.py       Telegram, Discord, Mastodon, Bluesky, TikTok, YouTube, Webhook
│     ├─ registry.py          platform registry
│     ├─ vault.py             encrypted multi-account store
│     └─ engine.py            approval queue + rate limiter + dry-run executor
├─ config/                    providers.json, company.json, settings.json, .masterkey
├─ data/                      branddesk.db, accounts.vault (encrypted)
├─ logs/                      branddesk.log
└─ tests/                     check_discovery.py (live network test), refresh_known_models.py
```

## API cheat-sheet

## The desktop window

Inside the window the page gets a small native bridge (`window.pywebview.api`),
so the app behaves like a normal Windows program:

| Control | How |
|---|---|
| **Always on top** | click the **🖥 Desktop window** badge in the header |
| **Fullscreen** | `F11` |
| **Maximise / restore** | `Ctrl+Shift+M` |
| **Reload** | `F5` |
| **Minimise / maximise / close** | the normal title-bar buttons, or the badge menu |
| **External links** | open in your real browser, never inside the app window |

Everything the bridge exposes: `app_info()`, `minimize()`, `maximize()`,
`restore()`, `toggle_maximize()`, `toggle_fullscreen()`, `set_on_top(bool)`,
`close()`, `open_external(url)`, `pick_folder(start)`.

**A note on why it is built this way.** The JS bridge runs on a WebView2 callback
thread, *not* on the WinForms UI thread. Touching WinForms properties from there
deadlocks — measured: `window.on_top = True` never returned and froze the window,
and `window.destroy()` closed the app without ever answering JavaScript. So every
window control goes straight to `user32` (ShowWindow / SetWindowPos / PostMessage)
through `ctypes`, and each call is additionally run on a worker thread with a join
timeout, so a stuck OS call can never freeze the UI. Verified: every control answers
in 3–23 ms (see `tests\window_check.py`).

If pywebview or the WebView2 runtime is missing, BrandDesk says so and falls back to
browser mode automatically — you never get a dead app.

---

```
GET    /api/state                       everything the dashboard needs
GET    /api/health
POST   /api/providers                   {id, base_url, api_key, manual_models, enabled}
POST   /api/providers/discover          {id}          -> live /models
POST   /api/providers/ping              {id}          -> 1-token key test
GET    /api/roles | /api/agents         role catalogue / employees
POST   /api/agents                      {name, role, model_ref, system_prompt, temperature}
PATCH  /api/agents                      {id, ...}
POST   /api/agents/fire | /rehire       {id}
POST   /api/chat                        {message, target: "auto"|"all"|<agent_id>, thread_id}
GET    /api/threads | /api/thread?id=
GET    /api/platforms | /api/accounts
POST   /api/accounts                    {platform, handle, display_name, credentials, ...}
PATCH  /api/accounts                    {id, ...}
POST   /api/accounts/delete | /verify   {id}
POST   /api/actions                     {type, account_id, payload, note}
GET    /api/actions?status=pending
POST   /api/actions/approve | /reject   {id}
POST   /api/compose                     {brief, account_id, agent_id}
GET    /api/activity | /api/settings
POST   /api/settings                    {dry_run, require_approval, rate_limits}
```

## Tests

```bat
python run.py --selftest            :: 73 backend checks, no network needed
python tests\window_check.py        :: 11 checks against the REAL desktop window
python tests\check_discovery.py     :: live /models discovery over the internet
python tests\probe_all.py           :: per-control bridge probe (hang detector)
python tests\ui_check.py            :: 26 UI checks in a real browser
```

`window_check.py` opens the real window and proves every control by reading the
window state back with Win32 rather than trusting the return value — minimise is
confirmed with `IsIconic`, always-on-top with `WS_EX_TOPMOST`, fullscreen with the
window rect versus the monitor rect, the folder picker by finding the real `#32770`
dialog, and `close()` by the process actually exiting.

## Using it from your own code

```python
from app import agents, orchestrator
from app.social import engine, vault

agent = agents.hire("Zoe", "Copywriter", model_ref="deepseek:deepseek-v4.1-flash")
print(orchestrator.chat_one(agent["id"], "Write a launch post.")["text"])

acct = vault.add_account("telegram", "@mychannel",
                         creds={"bot_token": "...", "chat_id": "@mychannel"})
engine.create_action("post", acct["id"], {"text": "Hello from BrandDesk"})
# -> pending. Nothing happens until:  engine.approve(action_id)
```
