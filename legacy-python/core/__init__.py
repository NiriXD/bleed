"""Core helpers for the bleed application.

This package is intentionally safe to import on non-Windows platforms.
Windows-specific behavior is guarded inside individual modules.
"""

from __future__ import annotations

from .constants import (
    APP_VERSION,
    BG,
    BORDER,
    CRIMSON,
    CRIMSON_HOVER,
    DISCORD_ASSET_KEY,
    DISCORD_CLIENT_ID,
    EMERALD,
    GITHUB_RELEASES_API,
    GITHUB_REPO_API,
    GITHUB_REPO_URL,
    GLASS,
    QUICK_LAUNCH_URL,
    REPO_SLUG,
    WEBSITE_URL,
)

__all__ = [
    "APP_VERSION",
    "DISCORD_CLIENT_ID",
    "DISCORD_ASSET_KEY",
    "WEBSITE_URL",
    "QUICK_LAUNCH_URL",
    "GITHUB_REPO_URL",
    "GITHUB_RELEASES_API",
    "GITHUB_REPO_API",
    "REPO_SLUG",
    "BG",
    "GLASS",
    "BORDER",
    "CRIMSON",
    "CRIMSON_HOVER",
    "EMERALD",
]
