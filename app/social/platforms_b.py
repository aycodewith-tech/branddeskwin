"""Platform adapters, part 2: Telegram, Discord, Mastodon, Bluesky, TikTok,
YouTube, and a generic webhook bridge (Zapier / Make / n8n / your own API)."""
from __future__ import annotations

from .base import Adapter, http


# --------------------------------------------------------------------------- #
# Telegram (Bot API) - full control, easiest to test end-to-end
# --------------------------------------------------------------------------- #
class TelegramAdapter(Adapter):
    platform = "telegram"
    label = "Telegram (Bot)"
    capabilities = ("post", "delete_post", "dm", "get_profile")
    auth_fields = [
        {"key": "bot_token", "label": "Bot token", "required": True,
         "hint": "From @BotFather: 12345:AA..."},
        {"key": "chat_id", "label": "Default channel / chat id", "required": True,
         "hint": "@yourchannel or -1001234567890"},
    ]
    docs = "https://core.telegram.org/bots/api"
    notes = "Post = sendMessage to the channel. DM = sendMessage to a user id."

    def signup_url(self):
        return "https://telegram.org/"

    def _url(self, method):
        return f"https://api.telegram.org/bot{self.c('bot_token')}/{method}"

    def post(self, text, media=None, **kw):
        if m := self._need("bot_token", "chat_id"):
            return m
        chat = kw.get("chat_id") or self.c("chat_id")
        if media:
            return http("POST", self._url("sendPhoto"),
                        payload={"chat_id": chat, "photo": media[0],
                                 "caption": text[:1024]})
        return http("POST", self._url("sendMessage"),
                    payload={"chat_id": chat, "text": text[:4096]})

    def dm(self, target, text):
        if m := self._need("bot_token"):
            return m
        return http("POST", self._url("sendMessage"),
                    payload={"chat_id": target, "text": text[:4096]})

    def delete_post(self, post_id):
        if m := self._need("bot_token", "chat_id"):
            return m
        return http("POST", self._url("deleteMessage"),
                    payload={"chat_id": self.c("chat_id"),
                             "message_id": int(post_id)})

    def get_profile(self):
        if m := self._need("bot_token"):
            return m
        return http("GET", self._url("getMe"))


# --------------------------------------------------------------------------- #
# Discord
# --------------------------------------------------------------------------- #
class DiscordAdapter(Adapter):
    platform = "discord"
    label = "Discord"
    capabilities = ("post", "delete_post", "dm", "get_profile")
    auth_fields = [
        {"key": "bot_token", "label": "Bot token", "required": True},
        {"key": "channel_id", "label": "Channel id", "required": True,
         "hint": "Right-click channel -> Copy ID (enable Developer Mode)"},
    ]
    docs = "https://discord.com/developers/docs"
    notes = "Needs the MESSAGE CONTENT intent for reading; posting works with a plain bot."

    def signup_url(self):
        return "https://discord.com/register"

    def _h(self):
        return {"Authorization": f"Bot {self.c('bot_token')}"}

    def post(self, text, media=None, **kw):
        if m := self._need("bot_token", "channel_id"):
            return m
        body = {"content": text[:2000]}
        if media:
            body["embeds"] = [{"image": {"url": media[0]}}]
        return http("POST",
                    f"https://discord.com/api/v10/channels/{self.c('channel_id')}/messages",
                    headers=self._h(), payload=body)

    def delete_post(self, post_id):
        if m := self._need("bot_token", "channel_id"):
            return m
        return http("DELETE",
                    f"https://discord.com/api/v10/channels/{self.c('channel_id')}"
                    f"/messages/{post_id}", headers=self._h())

    def dm(self, target, text):
        """target = a user id; opens a DM channel first."""
        if m := self._need("bot_token"):
            return m
        ch = http("POST", "https://discord.com/api/v10/users/@me/channels",
                  headers=self._h(), payload={"recipient_id": str(target)})
        if not ch.get("ok"):
            return ch
        cid = (ch.get("data") or {}).get("id")
        return http("POST", f"https://discord.com/api/v10/channels/{cid}/messages",
                    headers=self._h(), payload={"content": text[:2000]})

    def get_profile(self):
        if m := self._need("bot_token"):
            return m
        return http("GET", "https://discord.com/api/v10/users/@me", headers=self._h())


# --------------------------------------------------------------------------- #
# Mastodon (federated) - supports real API account creation
# --------------------------------------------------------------------------- #
class MastodonAdapter(Adapter):
    platform = "mastodon"
    label = "Mastodon / Fediverse"
    capabilities = ("post", "delete_post", "like", "comment", "follow", "dm",
                    "update_profile", "create_account", "get_profile")
    supports_auto_create = True
    auth_fields = [
        {"key": "instance", "label": "Instance URL", "required": True,
         "hint": "https://mastodon.social"},
        {"key": "access_token", "label": "Access token", "required": True,
         "hint": "Preferences -> Development -> New application -> token"},
        {"key": "account_id", "label": "Your account id", "required": False,
         "hint": "Needed for follow; GET /api/v1/accounts/verify_credentials"},
    ]
    docs = "https://docs.joinmastodon.org/api/"
    notes = ("The ONLY platform here that can really create an account through its "
             "API (POST /api/v1/accounts). DMs are statuses with visibility=direct.")

    def signup_url(self):
        return (self.c("instance") or "https://mastodon.social") + "/auth/sign_up"

    def _base(self):
        return (self.c("instance") or "").rstrip("/")

    def _h(self):
        return {"Authorization": f"Bearer {self.c('access_token')}"}

    def post(self, text, media=None, **kw):
        if m := self._need("instance", "access_token"):
            return m
        return http("POST", f"{self._base()}/api/v1/statuses", headers=self._h(),
                    payload={"status": text[:500]})

    def delete_post(self, post_id):
        if m := self._need("instance", "access_token"):
            return m
        return http("DELETE", f"{self._base()}/api/v1/statuses/{post_id}",
                    headers=self._h())

    def like(self, target):
        if m := self._need("instance", "access_token"):
            return m
        return http("POST", f"{self._base()}/api/v1/statuses/{target}/favourite",
                    headers=self._h())

    def comment(self, target, text):
        if m := self._need("instance", "access_token"):
            return m
        return http("POST", f"{self._base()}/api/v1/statuses", headers=self._h(),
                    payload={"status": text[:500], "in_reply_to_id": str(target)})

    def dm(self, target, text):
        if m := self._need("instance", "access_token"):
            return m
        return http("POST", f"{self._base()}/api/v1/statuses", headers=self._h(),
                    payload={"status": f"@{target} {text}"[:500],
                             "visibility": "direct"})

    def follow(self, target):
        if m := self._need("instance", "access_token"):
            return m
        aid = self.c("account_id") or target
        return http("POST", f"{self._base()}/api/v1/accounts/{aid}/follow",
                    headers=self._h())

    def update_profile(self, fields):
        if m := self._need("instance", "access_token"):
            return m
        payload = {k: v for k, v in (fields or {}).items()
                   if k in ("display_name", "note", "locked", "bot")}
        return http("PATCH", f"{self._base()}/api/v1/accounts/update_credentials",
                    headers=self._h(), payload=payload)

    def create_account(self, fields):
        """Registers a brand-new account on the instance (real API call)."""
        base = (self.c("instance") or fields.get("instance") or "").rstrip("/")
        if not base:
            return {"ok": False, "error": "instance URL is required"}
        app = http("POST", f"{base}/api/v1/apps", payload={
            "client_name": "BrandDesk AI", "redirect_uris": "urn:ietf:wg:oauth:2.0:oob",
            "scopes": "read write follow", "website": "https://branddesk.local"})
        if not app.get("ok"):
            return app
        return http("POST", f"{base}/api/v1/accounts", payload={
            "username": fields.get("username"), "email": fields.get("email"),
            "password": fields.get("password"), "agreement": "true",
            "locale": fields.get("locale", "en"), "reason": "brand account"})

    def get_profile(self):
        if m := self._need("instance", "access_token"):
            return m
        return http("GET", f"{self._base()}/api/v1/accounts/verify_credentials",
                    headers=self._h())


# --------------------------------------------------------------------------- #
# Bluesky / AT Protocol
# --------------------------------------------------------------------------- #
class BlueskyAdapter(Adapter):
    platform = "bluesky"
    label = "Bluesky"
    capabilities = ("post", "like", "comment", "follow", "dm",
                    "create_account", "get_profile")
    supports_auto_create = True
    auth_fields = [
        {"key": "identifier", "label": "Handle or email", "required": True,
         "hint": "brand.bsky.social"},
        {"key": "password", "label": "App password", "required": True,
         "hint": "Settings -> App Passwords (never your main password)"},
        {"key": "pds", "label": "PDS host", "required": False,
         "hint": "default https://bsky.social"},
    ]
    docs = "https://docs.bsky.app/"
    notes = ("Can create a real account via com.atproto.server.createAccount "
             "(invite code may be required by the PDS).")

    def signup_url(self):
        return "https://bsky.app/"

    def _pds(self):
        return (self.c("pds") or "https://bsky.social").rstrip("/")

    def _session(self):
        r = http("POST", f"{self._pds()}/xrpc/com.atproto.server.createSession",
                 payload={"identifier": self.c("identifier"),
                          "password": self.c("password")})
        if not r.get("ok"):
            return r, None
        return r, r.get("data") or {}

    def get_profile(self):
        if m := self._need("identifier", "password"):
            return m
        res, sess = self._session()
        return sess and {"ok": True, "data": sess} or res

    def post(self, text, media=None, **kw):
        if m := self._need("identifier", "password"):
            return m
        res, sess = self._session()
        if not sess:
            return res
        record = {"$type": "app.bsky.feed.post", "text": text[:300],
                  "createdAt": _iso_now()}
        return http("POST", f"{self._pds()}/xrpc/com.atproto.repo.createRecord",
                    headers={"Authorization": f"Bearer {sess['accessJwt']}"},
                    payload={"repo": sess["did"], "collection": "app.bsky.feed.post",
                             "record": record})

    def like(self, target):
        if m := self._need("identifier", "password"):
            return m
        res, sess = self._session()
        if not sess:
            return res
        record = {"$type": "app.bsky.feed.like",
                  "subject": {"uri": target, "cid": kw_cid(target)},
                  "createdAt": _iso_now()}
        return http("POST", f"{self._pds()}/xrpc/com.atproto.repo.createRecord",
                    headers={"Authorization": f"Bearer {sess['accessJwt']}"},
                    payload={"repo": sess["did"], "collection": "app.bsky.feed.like",
                             "record": record})

    def follow(self, target):
        if m := self._need("identifier", "password"):
            return m
        res, sess = self._session()
        if not sess:
            return res
        record = {"$type": "app.bsky.graph.follow", "subject": target,
                  "createdAt": _iso_now()}
        return http("POST", f"{self._pds()}/xrpc/com.atproto.repo.createRecord",
                    headers={"Authorization": f"Bearer {sess['accessJwt']}"},
                    payload={"repo": sess["did"], "collection": "app.bsky.graph.follow",
                             "record": record})

    def comment(self, target, text):
        if m := self._need("identifier", "password"):
            return m
        res, sess = self._session()
        if not sess:
            return res
        record = {"$type": "app.bsky.feed.post", "text": text[:300],
                  "reply": {"root": {"uri": target, "cid": kw_cid(target)},
                            "parent": {"uri": target, "cid": kw_cid(target)}},
                  "createdAt": _iso_now()}
        return http("POST", f"{self._pds()}/xrpc/com.atproto.repo.createRecord",
                    headers={"Authorization": f"Bearer {sess['accessJwt']}"},
                    payload={"repo": sess["did"], "collection": "app.bsky.feed.post",
                             "record": record})

    def dm(self, target, text):
        if m := self._need("identifier", "password"):
            return m
        res, sess = self._session()
        if not sess:
            return res
        return http("POST", f"{self._pds()}/xrpc/chat.bsky.convo.sendMessage",
                    headers={"Authorization": f"Bearer {sess['accessJwt']}"},
                    payload={"convoId": target,
                             "message": {"text": text[:1000], "createdAt": _iso_now()}})

    def create_account(self, fields):
        pds = (self.c("pds") or fields.get("pds") or "https://bsky.social").rstrip("/")
        return http("POST", f"{pds}/xrpc/com.atproto.server.createAccount",
                    payload={"handle": fields.get("handle"), "email": fields.get("email"),
                             "password": fields.get("password"),
                             **({"inviteCode": fields["invite_code"]}
                                if fields.get("invite_code") else {})})


def _iso_now() -> str:
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def kw_cid(uri: str) -> str:
    """Bluesky likes/replies need the record CID; caller may pass 'uri|cid'."""
    return uri.split("|")[1] if "|" in uri else ""


# --------------------------------------------------------------------------- #
# TikTok (Content Posting API)
# --------------------------------------------------------------------------- #
class TikTokAdapter(Adapter):
    platform = "tiktok"
    label = "TikTok"
    capabilities = ("post", "get_profile")
    auth_fields = [
        {"key": "access_token", "label": "Access token", "required": True,
         "hint": "Scopes: user.info.basic, video.publish"},
        {"key": "open_id", "label": "Open ID", "required": False},
    ]
    docs = "https://developers.tiktok.com/doc/content-posting-api-get-started"
    notes = "Requires a video URL. TikTok must approve your app for direct posting."

    def signup_url(self):
        return "https://www.tiktok.com/signup"

    def post(self, text, media=None, **kw):
        if m := self._need("access_token"):
            return m
        if not media:
            return {"ok": False, "error": "TikTok requires a video URL in `media`."}
        return http("POST",
                    "https://open.tiktokapis.com/v2/post/publish/video/init/",
                    headers={"Authorization": f"Bearer {self.c('access_token')}"},
                    payload={"post_info": {"title": text[:150],
                                           "privacy_level": "PUBLIC_TO_EVERYONE"},
                             "source_info": {"source": "PULL_FROM_URL",
                                             "video_url": str(media[0])}})

    def get_profile(self):
        if m := self._need("access_token"):
            return m
        return http("GET", "https://open.tiktokapis.com/v2/user/info/",
                    headers={"Authorization": f"Bearer {self.c('access_token')}"},
                    query={"fields": "open_id,display_name,follower_count"})


# --------------------------------------------------------------------------- #
# YouTube (Data API v3)
# --------------------------------------------------------------------------- #
class YouTubeAdapter(Adapter):
    platform = "youtube"
    label = "YouTube"
    capabilities = ("comment", "get_profile", "update_profile")
    auth_fields = [
        {"key": "access_token", "label": "OAuth access token", "required": True,
         "hint": "Scopes: youtube.force-ssl"},
        {"key": "channel_id", "label": "Channel ID", "required": False},
    ]
    docs = "https://developers.google.com/youtube/v3/docs"
    notes = ("Community posts / uploads need the resumable upload endpoint and a "
             "verified channel - use the guided upload flow or a webhook bridge.")

    def signup_url(self):
        return "https://www.youtube.com/create_channel"

    def _h(self):
        return {"Authorization": f"Bearer {self.c('access_token')}"}

    def comment(self, target, text):
        if m := self._need("access_token"):
            return m
        return http("POST", "https://www.googleapis.com/youtube/v3/commentThreads",
                    headers=self._h(), query={"part": "snippet"},
                    payload={"snippet": {"videoId": target,
                                         "topLevelComment": {
                                             "snippet": {"textOriginal": text}}}})

    def get_profile(self):
        if m := self._need("access_token"):
            return m
        q = {"part": "snippet,statistics"}
        if self.c("channel_id"):
            q["id"] = self.c("channel_id")
        else:
            q["mine"] = "true"
        return http("GET", "https://www.googleapis.com/youtube/v3/channels",
                    headers=self._h(), query=q)

    def update_profile(self, fields):
        if m := self._need("access_token"):
            return m
        return http("PUT", "https://www.googleapis.com/youtube/v3/channels",
                    headers=self._h(), query={"part": "brandingSettings"},
                    payload={"id": self.c("channel_id"),
                             "brandingSettings": {"channel": fields or {}}})


# --------------------------------------------------------------------------- #
# Generic webhook bridge - drive ANY network via Zapier / Make / n8n / your API
# --------------------------------------------------------------------------- #
class WebhookAdapter(Adapter):
    platform = "webhook"
    label = "Custom / Webhook bridge"
    capabilities = ("post", "delete_post", "like", "comment", "follow", "dm",
                    "update_profile", "create_account", "get_profile")
    auth_fields = [
        {"key": "endpoint", "label": "Webhook URL", "required": True,
         "hint": "Receives {platform, action, account, payload} as JSON"},
        {"key": "secret", "label": "Shared secret (optional)", "required": False,
         "hint": "Sent as X-BrandDesk-Secret"},
    ]
    docs = "https://zapier.com/webhooks"
    notes = ("Universal escape hatch: forwards every action to your own automation. "
             "Use it for platforms without a public API (Snapchat, Pinterest, "
             "Xiaohongshu, Weibo, ...) or to reach a no-code scenario.")

    def _send(self, action: str, **payload):
        if m := self._need("endpoint"):
            return m
        hdrs = {"X-BrandDesk-Action": action,
                "X-BrandDesk-Account": str(self.account.get("handle", ""))}
        if self.c("secret"):
            hdrs["X-BrandDesk-Secret"] = self.c("secret")
        return http("POST", self.c("endpoint"), headers=hdrs,
                    payload={"platform": self.account.get("platform"),
                             "action": action, "account": self.account.get("handle"),
                             "payload": payload})

    def post(self, text, media=None, **kw):
        return self._send("post", text=text, media=media or [])

    def delete_post(self, post_id):
        return self._send("delete_post", post_id=post_id)

    def like(self, target):
        return self._send("like", target=target)

    def comment(self, target, text):
        return self._send("comment", target=target, text=text)

    def follow(self, target):
        return self._send("follow", target=target)

    def dm(self, target, text):
        return self._send("dm", target=target, text=text)

    def update_profile(self, fields):
        return self._send("update_profile", fields=fields)

    def create_account(self, fields):
        return self._send("create_account", fields=fields)

    def get_profile(self):
        return self._send("get_profile")
