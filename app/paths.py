"""Centralised filesystem locations.

Everything the app writes lives under %LOCALAPPDATA%\\Bleed so the install
directory can stay read-only (important for Program Files / PyInstaller
one-file builds). A previous "NovaOptimizer" folder is migrated on first run.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_DIR_NAME = "Bleed"
_LEGACY_DIR_NAME = "NovaOptimizer"


def _base() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"))


def _migrate_legacy() -> None:
    """Move an existing NovaOptimizer data folder over once, non-destructively."""
    legacy = _base() / _LEGACY_DIR_NAME
    target = _base() / APP_DIR_NAME
    if not legacy.is_dir() or target.exists():
        return
    try:
        shutil.copytree(legacy, target, dirs_exist_ok=True)
    except Exception:
        try:
            target.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass


def data_dir() -> Path:
    path = _base() / APP_DIR_NAME
    if not path.exists():
        _migrate_legacy()
    path.mkdir(parents=True, exist_ok=True)
    return path


def logs_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_path() -> Path:
    return data_dir() / "config.json"


def state_path() -> Path:
    return data_dir() / "state.json"


def key_path() -> Path:
    return data_dir() / "key.dat"


def hwid_cache_path() -> Path:
    return data_dir() / "hwid.cache"


def log_path() -> Path:
    return logs_dir() / "bleed.log"


def resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[1]


def ensure_dirs() -> None:
    data_dir()
    logs_dir()
