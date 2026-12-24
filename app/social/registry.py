"""Platform registry - maps a platform id to its adapter class."""
from __future__ import annotations

from . import platforms_a, platforms_b

_ADAPTERS = {
    platforms_a.XAdapter.platform: platforms_a.XAdapter,
    platforms_a.FacebookAdapter.platform: platforms_a.FacebookAdapter,
    platforms_a.InstagramAdapter.platform: platforms_a.InstagramAdapter,
    platforms_a.ThreadsAdapter.platform: platforms_a.ThreadsAdapter,
    platforms_a.LinkedInAdapter.platform: platforms_a.LinkedInAdapter,
    platforms_b.TelegramAdapter.platform: platforms_b.TelegramAdapter,
    platforms_b.DiscordAdapter.platform: platforms_b.DiscordAdapter,
    platforms_b.MastodonAdapter.platform: platforms_b.MastodonAdapter,
    platforms_b.BlueskyAdapter.platform: platforms_b.BlueskyAdapter,
    platforms_b.TikTokAdapter.platform: platforms_b.TikTokAdapter,
    platforms_b.YouTubeAdapter.platform: platforms_b.YouTubeAdapter,
    platforms_b.WebhookAdapter.platform: platforms_b.WebhookAdapter,
}


def platforms() -> list[dict]:
    return [cls.describe() for cls in _ADAPTERS.values()]


def adapter_class(platform: str):
    return _ADAPTERS.get((platform or "").lower())


def build(account: dict, creds: dict):
    cls = adapter_class(account.get("platform", ""))
    if cls is None:
        return None
    return cls(account, creds)


def label(platform: str) -> str:
    cls = adapter_class(platform)
    return cls.label if cls else platform


def capabilities(platform: str) -> tuple:
    cls = adapter_class(platform)
    return cls.capabilities if cls else ()
