"""Local ISO-timestamped history for user-visible activity labels.

The file is intentionally tiny and human readable: it lives next to the
existing config/state files and is never used to make security decisions.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .paths import data_dir

MAX_ENTRIES = 400


def history_path() -> Path:
    return data_dir() / "history.json"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def load() -> list[dict[str, Any]]:
    path = history_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return [row for row in raw if isinstance(row, dict)][-MAX_ENTRIES:]
    except Exception:
        pass
    return []


def save(rows: list[dict[str, Any]]) -> None:
    path = history_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows[-MAX_ENTRIES:], indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def record(kind: str, name: str, detail: str = "") -> dict[str, Any]:
    entry = {"at": _utc_now(), "kind": str(kind), "name": str(name), "detail": str(detail)}
    rows = load()
    rows.append(entry)
    save(rows)
    return entry


def relative_time(value: str | None, empty: str = "Never run") -> str:
    """Return a compact relative label while keeping ISO data on disk."""
    if not value:
        return empty
    try:
        text = str(value).replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt = dt.astimezone()
    except Exception:
        return str(value)

    now = datetime.now(dt.tzinfo)
    delta = now - dt
    seconds = int(max(0, delta.total_seconds()))
    if seconds < 45:
        return "Just now"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if dt.date() == now.date():
        return f"Today at {dt:%H:%M}"
    if dt.date() == (now - timedelta(days=1)).date():
        return f"Yesterday at {dt:%H:%M}"
    if seconds < 7 * 86400:
        return f"{seconds // 86400}d ago"
    return dt.strftime("%d %b %Y at %H:%M")


def rows(limit: int = 40) -> list[dict[str, Any]]:
    return list(reversed(load()))[: max(1, limit)]
