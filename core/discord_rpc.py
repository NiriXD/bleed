"""Discord RPC facade.

This module re-exports the existing app implementation when available and
exposes the exact constants required by the core package.
"""

from __future__ import annotations

from typing import Any

from .constants import (
    DISCORD_ASSET_KEY,
    DISCORD_CLIENT_ID,
    GITHUB_REPO_URL,
    QUICK_LAUNCH_URL,
    WEBSITE_URL,
)

# Exact constants required.
DISCORD_CLIENT_ID = DISCORD_CLIENT_ID
DISCORD_ASSET_KEY = DISCORD_ASSET_KEY
WEBSITE_URL = WEBSITE_URL
QUICK_LAUNCH_URL = QUICK_LAUNCH_URL
GITHUB_REPO_URL = GITHUB_REPO_URL

try:
    from app.discord_rpc import DiscordRPC as _AppDiscordRPC  # type: ignore
except Exception:
    _AppDiscordRPC = None


if _AppDiscordRPC is not None:
    DiscordRPC = _AppDiscordRPC
else:
    class DiscordRPC:  # Fallback stub to keep imports working off-app contexts.
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.client_id = str(kwargs.get("client_id", DISCORD_CLIENT_ID))
            self.enabled = False

        def start(self) -> None:
            return None

        def set_enabled(self, enabled: bool) -> None:
            self.enabled = bool(enabled)

        def update(self, **kwargs: Any) -> None:
            return None

        def shutdown(self) -> None:
            return None


def create_rpc(*args: Any, **kwargs: Any) -> DiscordRPC:
    """Factory for the Discord RPC client."""
    if "client_id" not in kwargs and not args:
        kwargs["client_id"] = DISCORD_CLIENT_ID
    return DiscordRPC(*args, **kwargs)


__all__ = [
    "DiscordRPC",
    "create_rpc",
    "DISCORD_CLIENT_ID",
    "DISCORD_ASSET_KEY",
    "WEBSITE_URL",
    "QUICK_LAUNCH_URL",
    "GITHUB_REPO_URL",
]
