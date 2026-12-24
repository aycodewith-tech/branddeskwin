"""Platform adapters, part 1: X/Twitter, Facebook Page, Instagram, Threads, LinkedIn."""
from __future__ import annotations

from .base import Adapter, http

X_BASE = "https://api.x.com/2"
GRAPH = "https://graph.facebook.com/v21.0"


# --------------------------------------------------------------------------- #
# X / Twitter
# --------------------------------------------------------------------------- #
class XAdapter(Adapter):
    platform = "x"
    label = "X (Twitter)"
    capabilities = ("post", "delete_post", "like", "comment", "follow", "dm",
                    "get_profile")
    auth_fields = [
        {"key": "bearer_token", "label": "OAuth 2.0 user access token",
         "hint": "Required. user-context token with tweet.read/write, users.read, "
                 "like.write, follows.write, dm.write", "required": True},
        {"key": "user_id", "label": "Your numeric user id",
         "hint": "Needed for like/follow. Find it from your @handle via GET /2/users/by/username/<handle>",
         "required": False},
    ]
    docs = "https://developer.x.com/en/docs/x-api"
    notes = ("X API v2 uses OAuth 2.0 user context tokens for write actions. "
             "Free tier allows posting; likes/follows/DMs need Basic+ or your own app.")

    def _h(self):
        return {"Authorization": f"Bearer {self.c('bearer_token')}"}

    def signup_url(self):
        return "https://x.com/i/flow/signup"

    def get_profile(self):
        if m := self._need("bearer_token"):
            return m
        handle = self.account.get("handle", "").lstrip("@")
        r = http("GET", f"{X_BASE}/users/by/username/{handle}",
                 headers=self._h(),
                 query={"user.fields": "public_metrics,description,profile_image_url"})
        return r

    def post(self, text, media=None, **kw):
        if m := self._need("bearer_token"):
            return m
        return http("POST", f"{X_BASE}/tweets", headers=self._h(),
                    payload={"text": text[:280]})

    def delete_post(self, post_id):
        if m := self._need("bearer_token"):
            return m
        return http("DELETE", f"{X_BASE}/tweets/{post_id}", headers=self._h())

    def like(self, target):
        if m := self._need("bearer_token", "user_id"):
            return m
        return http("POST", f"{X_BASE}/users/{self.c('user_id')}/likes",
                    headers=self._h(), payload={"tweet_id": str(target)})

    def comment(self, target, text):
        if m := self._need("bearer_token"):
            return m
        return http("POST", f"{X_BASE}/tweets", headers=self._h(),
                    payload={"text": text[:280],
                             "reply": {"in_reply_to_tweet_id": str(target)}})

    def follow(self, target):
        if m := self._need("bearer_token", "user_id"):
            return m
        return http("POST", f"{X_BASE}/users/{self.c('user_id')}/following",
                    headers=self._h(), payload={"target_user_id": str(target)})

    def dm(self, target, text):
        if m := self._need("bearer_token"):
            return m
        return http("POST",
                    f"{X_BASE}/dm_conversations/with/{target}/messages",
                    headers=self._h(), payload={"text": text[:1000]})


# --------------------------------------------------------------------------- #
# Facebook Page (Meta Graph API)
# --------------------------------------------------------------------------- #
class FacebookAdapter(Adapter):
    platform = "facebook"
    label = "Facebook Page"
    capabilities = ("post", "delete_post", "like", "comment", "get_profile",
                    "update_profile")
    auth_fields = [
        {"key": "access_token", "label": "Page access token",
         "hint": "Long-lived Page token with pages_manage_posts, pages_read_engagement",
         "required": True},
        {"key": "page_id", "label": "Page ID", "hint": "Numeric id of the Page",
         "required": True},
    ]
    docs = "https://developers.facebook.com/docs/pages-api"
    notes = ("Individual Facebook profiles cannot be automated (against Meta ToS). "
             "Manage a branded Page instead.")

    def signup_url(self):
        return "https://www.facebook.com/pages/create"

    def _h(self):
        return {}

    def get_profile(self):
        if m := self._need("access_token", "page_id"):
            return m
        return http("GET", f"{GRAPH}/{self.c('page_id')}",
                    query={"fields": "name,fan_count,about,link",
                           "access_token": self.c("access_token")})

    def post(self, text, media=None, **kw):
        if m := self._need("access_token", "page_id"):
            return m
        payload = {"message": text, "access_token": self.c("access_token")}
        if media:
            payload["link"] = media[0]
        return http("POST", f"{GRAPH}/{self.c('page_id')}/feed", payload=payload)

    def delete_post(self, post_id):
        if m := self._need("access_token"):
            return m
        return http("DELETE", f"{GRAPH}/{post_id}",
                    query={"access_token": self.c("access_token")})

    def like(self, target):
        if m := self._need("access_token"):
            return m
        return http("POST", f"{GRAPH}/{target}/likes",
                    query={"access_token": self.c("access_token")})

    def comment(self, target, text):
        if m := self._need("access_token"):
            return m
        return http("POST", f"{GRAPH}/{target}/comments",
                    payload={"message": text,
                             "access_token": self.c("access_token")})

    def update_profile(self, fields):
        if m := self._need("access_token", "page_id"):
            return m
        allowed = {k: v for k, v in (fields or {}).items()
                   if k in ("about", "description", "website", "phone", "hours")}
        allowed["access_token"] = self.c("access_token")
        return http("POST", f"{GRAPH}/{self.c('page_id')}", payload=allowed)


# --------------------------------------------------------------------------- #
# Instagram (Business / Creator via Graph API)
# --------------------------------------------------------------------------- #
class InstagramAdapter(Adapter):
    platform = "instagram"
    label = "Instagram (Business)"
    capabilities = ("post", "comment", "get_profile", "update_profile")
    auth_fields = [
        {"key": "access_token", "label": "Instagram Graph access token",
         "hint": "Connected Instagram Business account token", "required": True},
        {"key": "ig_user_id", "label": "Instagram Business user ID",
         "hint": "Numeric IG user id linked to your Page", "required": True},
    ]
    docs = "https://developers.facebook.com/docs/instagram-api"
    notes = ("Posts must be images/videos on a public URL. IG does not allow "
             "API likes/follows/DMs for third-party apps.")

    def signup_url(self):
        return "https://www.instagram.com/accounts/emailsignup/"

    def get_profile(self):
        if m := self._need("access_token", "ig_user_id"):
            return m
        return http("GET", f"{GRAPH}/{self.c('ig_user_id')}",
                    query={"fields": "username,followers_count,media_count,biography",
                           "access_token": self.c("access_token")})

    def post(self, text, media=None, **kw):
        if m := self._need("access_token", "ig_user_id"):
            return m
        if not media:
            return {"ok": False,
                    "error": "Instagram requires at least one public image/video URL "
                             "in `media`. Single image -> feed post, video -> Reel."}
        url = str(media[0])
        is_video = url.lower().split("?")[0].endswith((".mp4", ".mov"))
        create = http("POST", f"{GRAPH}/{self.c('ig_user_id')}/media",
                      payload={"access_token": self.c("access_token"),
                               "caption": text,
                               ("media_type" if is_video else "image_url"):
                                   ("REELS" if is_video else url),
                               **({"video_url": url} if is_video else {})})
        if not create.get("ok"):
            return create
        creation_id = ((create.get("data") or {}).get("id"))
        if not creation_id:
            return create
        return http("POST", f"{GRAPH}/{self.c('ig_user_id')}/media_publish",
                    payload={"access_token": self.c("access_token"),
                             "creation_id": creation_id})

    def comment(self, target, text):
        if m := self._need("access_token"):
            return m
        return http("POST", f"{GRAPH}/{target}/comments",
                    payload={"access_token": self.c("access_token"), "message": text})

    def update_profile(self, fields):
        if m := self._need("access_token", "ig_user_id"):
            return m
        allowed = {k: v for k, v in (fields or {}).items() if k == "biography"}
        allowed["access_token"] = self.c("access_token")
        return http("POST", f"{GRAPH}/{self.c('ig_user_id')}", payload=allowed)

    def signup_url(self):
        return "https://www.instagram.com/accounts/emailsignup/"


# --------------------------------------------------------------------------- #
# Threads (Meta)
# --------------------------------------------------------------------------- #
class ThreadsAdapter(Adapter):
    platform = "threads"
    label = "Threads"
    capabilities = ("post", "delete_post", "get_profile")
    auth_fields = [
        {"key": "access_token", "label": "Threads access token", "required": True,
         "hint": "threads_basic + threads_content_publish"},
        {"key": "threads_user_id", "label": "Threads user ID", "required": True},
    ]
    docs = "https://developers.facebook.com/docs/threads"

    def signup_url(self):
        return "https://www.threads.net/"

    def post(self, text, media=None, **kw):
        if m := self._need("access_token", "threads_user_id"):
            return m
        create = http("POST", f"{GRAPH}/{self.c('threads_user_id')}/threads",
                      payload={"access_token": self.c("access_token"),
                               "media_type": "TEXT", "text": text[:500]})
        if not create.get("ok"):
            return create
        cid = (create.get("data") or {}).get("id")
        return http("POST", f"{GRAPH}/{self.c('threads_user_id')}/threads_publish",
                    payload={"access_token": self.c("access_token"),
                             "creation_id": cid})

    def delete_post(self, post_id):
        if m := self._need("access_token"):
            return m
        return http("DELETE", f"{GRAPH}/{post_id}",
                    query={"access_token": self.c("access_token")})

    def get_profile(self):
        if m := self._need("access_token", "threads_user_id"):
            return m
        return http("GET", f"{GRAPH}/{self.c('threads_user_id')}",
                    query={"fields": "username,threads_profile_picture_url",
                           "access_token": self.c("access_token")})


# --------------------------------------------------------------------------- #
# LinkedIn
# --------------------------------------------------------------------------- #
class LinkedInAdapter(Adapter):
    platform = "linkedin"
    label = "LinkedIn"
    capabilities = ("post", "comment", "delete_post", "get_profile")
    auth_fields = [
        {"key": "access_token", "label": "OAuth 2.0 access token", "required": True,
         "hint": "Scopes: w_member_social, r_liteprofile (or w_organization_social)"},
        {"key": "author_urn", "label": "Author URN", "required": True,
         "hint": "urn:li:person:XXXX or urn:li:organization:XXXX"},
    ]
    docs = "https://learn.microsoft.com/linkedin/marketing/"

    def signup_url(self):
        return "https://www.linkedin.com/signup"

    def _h(self):
        return {"Authorization": f"Bearer {self.c('access_token')}",
                "X-Restli-Protocol-Version": "2.0.0",
                "LinkedIn-Version": "202405"}

    def post(self, text, media=None, **kw):
        if m := self._need("access_token", "author_urn"):
            return m
        payload = {
            "author": self.c("author_urn"),
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": {
                    "shareCommentary": {"text": text},
                    "shareMediaCategory": "ARTICLE" if media else "NONE",
                    **({"media": [{"status": "READY", "originalUrl": media[0]}]}
                       if media else {}),
                }
            },
            "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"},
        }
        return http("POST", "https://api.linkedin.com/v2/ugcPosts",
                    headers=self._h(), payload=payload)

    def comment(self, target, text):
        if m := self._need("access_token", "author_urn"):
            return m
        payload = {"actor": self.c("author_urn"),
                   "object": target,
                   "message": {"text": text}}
        return http("POST", "https://api.linkedin.com/v2/socialActions/"
                            f"{target}/comments", headers=self._h(), payload=payload)

    def delete_post(self, post_id):
        if m := self._need("access_token"):
            return m
        return http("DELETE", f"https://api.linkedin.com/v2/ugcPosts/{post_id}",
                    headers=self._h())

    def get_profile(self):
        if m := self._need("access_token"):
            return m
        return http("GET", "https://api.linkedin.com/v2/userinfo", headers=self._h())
