"""Centralised filesystem locations.

Runtime data lives under %APPDATA%\\bleed so a read-only install directory
(Program Files / PyInstaller one-file builds) is never written to. Data from
older builds stored under %LOCALAPPDATA%\\Bleed or %LOCALAPPDATA%\\NovaOptimizer
is migrated once, non-destructively, on first run.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_DIR_NAME = "bleed"
_LEGACY_LOCAL_NAMES = ("Bleed", "NovaOptimizer")
_LEGACY_ROAMING_NAMES = ("Bleed", "NovaOptimizer")


def _roaming_base() -> Path:
    return Path(os.environ.get("APPDATA") or os.path.expanduser("~"))


def _local_base() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"))


def _migrate_legacy(target: Path) -> None:
    """Copy a previous data folder into the new location once."""
    candidates: list[Path] = []
    local = _local_base()
    for name in _LEGACY_LOCAL_NAMES:
        candidates.append(local / name)
    roaming = _roaming_base()
    for name in _LEGACY_ROAMING_NAMES:
        candidates.append(roaming / name)
    for legacy in candidates:
        if legacy.resolve() == target.resolve():
            continue
        if not legacy.is_dir():
            continue
        try:
            for entry in legacy.iterdir():
                dest = target / entry.name
                if entry.is_dir():
                    shutil.copytree(entry, dest, dirs_exist_ok=True)
                elif not dest.exists():
                    target.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(entry, dest)
            return
        except Exception:
            continue


def data_dir() -> Path:
    path = _roaming_base() / APP_DIR_NAME
    if not path.exists():
        path.mkdir(parents=True, exist_ok=True)
        _migrate_legacy(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def logs_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def presets_dir() -> Path:
    path = data_dir() / "presets"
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
