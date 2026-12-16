"""Shared constants for the Bleed application and core engine."""
from __future__ import annotations

APP_NAME = "Bleed"
APP_VERSION = "1.1"
APP_DISPLAY_VERSION = "v1.1"
APP_WINDOW_TITLE = "Bleed"
APP_MUTEX_NAME = "Global\\BleedOptimizerSingleInstanceMutex"

# Exact public identifiers.
DISCORD_CLIENT_ID = "1582415427181486112"
DISCORD_ASSET_KEY = "bleed_logo"
WEBSITE_URL = "https://" + "getbleed.surge.sh/"
QUICK_LAUNCH_URL = "https://" + "getbleed.surge.sh/run.ps1"
GITHUB_REPO_URL = "https://" + "github.com/NiriXD/bleed"
REPO_SLUG = "NiriXD/bleed"
GITHUB_RELEASES_API = "https://" + "api.github.com/repos/NiriXD/bleed/releases/latest"
GITHUB_REPO_API = "https://" + "api.github.com/repos/NiriXD/bleed"
DOWNLOAD_URL = "https://" + "github.com/NiriXD/bleed/releases/latest/download/bleed.exe"

# Palette.
BG = "#07070A"
GLASS = "#111117"
BORDER = "#22222E"
CRIMSON = "#E11D48"
CRIMSON_HOVER = "#FB7185"
EMERALD = "#10B981"

# Named background workers tracked by WorkerRegistry.
THREAD_NAMES = (
    "detection",
    "tweak_apply",
    "tweak_revert",
    "preset_apply",
    "profile_import",
    "category_reset",
    "revert_all",
    "restore_point",
    "update_check",
    "discord_rpc",
    "diagnostics",
)
