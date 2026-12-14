"""Export / import shareable .bleed tweak profiles (JSON).

A profile stores the app version, the exported tweak selection (ids + names +
impact) and a few key settings, so friends can load each other's presets in one
click. Importing validates the schema and returns the tweak ids to apply.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .tweaks_database import TWEAK_BY_ID

FORMAT_ID = "bleed-profile"
FORMAT_VERSION = 1


def build_profile(
    applied_ids: list[str],
    config: dict[str, Any] | None = None,
    name: str = "Bleed profile",
    author: str = "",
    hardware: str = "",
) -> dict[str, Any]:
    tweaks = []
    for tid in applied_ids:
        meta = TWEAK_BY_ID.get(tid)
        tweaks.append(
            {
                "id": tid,
                "name": meta["name"] if meta else tid,
                "impact": meta["impact"] if meta else "unknown",
                "category": meta["category"] if meta else "",
            }
        )
    return {
        "format": FORMAT_ID,
        "format_version": FORMAT_VERSION,
        "app_version": __version__,
        "name": name,
        "author": str(author or ""),
        "hardware": str(hardware or ""),
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "tweaks": tweaks,
        "settings": dict(config or {}),
    }


def parse_profile(data: dict[str, Any]) -> dict[str, Any]:
    """Validate an imported profile and return normalized content.

    Returns {"error": "..."} on failure, otherwise {"name", "tweaks": [ids...],
    "settings": {...}}.
    """
    if not isinstance(data, dict):
        return {"error": "Not a Bleed profile file."}
    if data.get("format") != FORMAT_ID:
        return {"error": "Not a Bleed profile file (.bleed)."}
    tweaks_raw = data.get("tweaks")
    if not isinstance(tweaks_raw, list):
        return {"error": "Profile has no tweak list."}
    ids: list[str] = []
    unknown: list[str] = []
    for item in tweaks_raw:
        if isinstance(item, dict) and item.get("id"):
            tid = str(item["id"])
            if tid in TWEAK_BY_ID:
                if tid not in ids:
                    ids.append(tid)
            else:
                unknown.append(tid)
    if not ids:
        return {"error": "Profile contains no recognised tweaks."}
    settings = data.get("settings")
    return {
        "name": str(data.get("name") or "Imported profile")[:80],
        "tweaks": ids,
        "settings": settings if isinstance(settings, dict) else {},
        "unknown": unknown,
    }


def save_profile(path, payload: dict) -> bool:
    try:
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False


def load_profile(path) -> dict[str, Any] | None:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None
    except Exception:
        return None
