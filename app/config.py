"""User configuration (persisted JSON, merged with sane defaults)."""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .paths import config_path

DEFAULT_CONFIG: dict[str, Any] = {
    "api": {
        # Your verification endpoint. Receives JSON:
        # {key, hwid, product_id, nonce, timestamp, signature?}
        "url": "https://bleed-auth.koki-kn17.workers.dev/v1/verify",
        "method": "POST",
        "product_id": "bleed",
        "api_key": "",
        "hmac_secret": "",
        "timeout": 12,
        # Accepts local BLEED- keys without a server. Set false in production.
        "demo_mode": False,
    },
    "checkpoint_url": "https://kys.linkvertise.lol/DTOM/4e5d6fc7-fcf5-419e-aa6a-3537aa074a75",
    "free_tier": True,
    "auto_restore_point": True,
    "restore_point_cooldown_minutes": 30,
    "acrylic": False,
    "telemetry": False,
    "accent": "#E5484D",
    # Auto-boost configured games while they run (priority + 0.5 ms timer
    # + Ultimate power plan, restored on exit). Asks before boosting once.
    "game_profiles": {
        "enabled": False,
        "ask": True,
        "exes": ["cs2.exe", "valorant.exe", "FortniteClient-Win64-Shipping.exe", "gta5.exe"],
    },
    # Pause Windows updates + driver auto-install (settings toggle).
    "update_blocker": False,
    # Hardware-light FPS / frame-time / crosshair overlay.
    "overlay": False,
    # Discord Rich Presence (connects in a background thread; fails silently).
    "discord_rpc": True,
    # Silent GitHub release check. Empty string disables it.
    "updater": {"repo": "NiriXD/bleed"},
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


class Config:
    """Thin dict wrapper that always has defaults applied."""

    def __init__(self, path: Path | None = None):
        self.path = path or config_path()
        self.data: dict[str, Any] = copy.deepcopy(DEFAULT_CONFIG)
        self.load()

    def load(self) -> None:
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self.data = _deep_merge(DEFAULT_CONFIG, raw)
        except Exception:
            # A corrupt config should never stop the app from launching.
            self.data = copy.deepcopy(DEFAULT_CONFIG)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    # -- convenience accessors -------------------------------------------------
    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, dotted: str, value: Any) -> None:
        node = self.data
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value

    @property
    def api_url(self) -> str:
        return str(self.get("api.url", "")).strip()

    @property
    def demo_mode(self) -> bool:
        # Hard-locked to live verification. Older config files may still carry
        # an "api.demo_mode" value; it is ignored.
        return False

    @property
    def free_tier(self) -> bool:
        return bool(self.get("free_tier", True))

    @property
    def auto_restore_point(self) -> bool:
        return bool(self.get("auto_restore_point", True))

    def as_dict(self) -> dict:
        return copy.deepcopy(self.data)
