"""Bundled Inter faces loaded from the app's own files (no system install).

The OTFs ship inside the executable (assets/fonts set to ``_MEIPASS/fonts``) and are
registered with Qt's font database at startup. Only the faces the UI actually
uses are shipped: regular, semibold and bold.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtGui import QFontDatabase

FONT_FILES = (
    "Inter Regular Nerd Font Complete.otf",
    "Inter Semi Bold Nerd Font Complete.otf",
    "Inter Bold Nerd Font Complete.otf",
)


def fonts_dir() -> Path:
    """Where the bundled fonts live (PyInstaller _MEIPASS, or the source tree)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        candidate = Path(base) / "fonts"
        if candidate.is_dir():
            return candidate
    return Path(__file__).resolve().parents[1] / "assets" / "fonts"


def load_fonts() -> str | None:
    """Register every bundled face and return the resolved family name.

    Returns ``None`` if none of the files could be loaded (e.g. the bundle is
    missing), so callers can fall back to the system font.
    """
    family: str | None = None
    folder = fonts_dir()
    for name in FONT_FILES:
        path = folder / name
        if not path.is_file():
            continue
        try:
            index = QFontDatabase.addApplicationFont(str(path))
        except Exception:
            continue
        if index < 0:
            continue
        families = QFontDatabase.applicationFontFamilies(index)
        if families:
            family = families[0]
    return family
