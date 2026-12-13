"""Native Windows window effects (acrylic, rounded shape) + elevation helper."""
from __future__ import annotations

import ctypes
import os
import platform
import sys
from ctypes import wintypes

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QWidget


def is_windows() -> bool:
    return os.name == "nt"


def windows_build() -> int:
    if not is_windows():
        return 0
    try:
        return int(platform.version().split(".")[-1])
    except Exception:
        return 0


def is_admin() -> bool:
    if not is_windows():
        return os.geteuid() == 0  # type: ignore[attr-defined]
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


class _ACCENT_POLICY(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_uint),
        ("AccentFlags", ctypes.c_uint),
        ("GradientColor", ctypes.c_uint),
        ("AnimationId", ctypes.c_uint),
    ]


class _WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


def enable_acrylic(widget: QWidget, tint: str = "#0B0D14", alpha: int = 0xD8) -> bool:
    """Best-effort Windows acrylic blur behind the window.

    Returns True if the effect was applied. Falls back silently (the painted
    gradients in the UI still look good without compositor blur).
    """
    if not is_windows():
        return False
    try:
        hwnd = int(widget.winId())
        # 4 = ACCENT_ENABLE_ACRYLICBLURBEHIND, 2 = draw all borders
        r = int(tint[1:3], 16)
        g = int(tint[3:5], 16)
        b = int(tint[5:7], 16)
        gradient = (alpha << 24) | (b << 16) | (g << 8) | r  # AABBGGRR
        accent = _ACCENT_POLICY(4, 2, gradient, 0)
        data = _WINDOWCOMPOSITIONATTRIBDATA(
            19, ctypes.cast(ctypes.pointer(accent), ctypes.c_void_p), ctypes.sizeof(accent)
        )
        result = ctypes.windll.user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data))
        return bool(result)
    except Exception:
        return False


def apply_rounded_window(widget: QWidget, radius: int = 16) -> None:
    """Clip a frameless window to rounded corners using a native region.

    GetClientRect reports physical pixels, which is what SetWindowRgn expects,
    so the radius is scaled by the widget's device-pixel ratio to stay visually
    identical at 125/150/200% DPI.
    """
    if not is_windows():
        return
    try:
        hwnd = int(widget.winId())
        if radius <= 0 or widget.isMaximized() or widget.isFullScreen():
            ctypes.windll.user32.SetWindowRgn(hwnd, None, True)
            return
        rect = wintypes.RECT()
        if not ctypes.windll.user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return
        w = int(rect.right - rect.left)
        h = int(rect.bottom - rect.top)
        if w <= 0 or h <= 0:
            return
        try:
            dpr = float(widget.devicePixelRatioF()) or 1.0
        except Exception:
            dpr = 1.0
        diameter = int(radius * 2 * max(1.0, dpr))
        rgn = ctypes.windll.gdi32.CreateRoundRectRgn(
            0, 0, w + 1, h + 1, diameter, diameter
        )
        if rgn:
            ctypes.windll.user32.SetWindowRgn(hwnd, rgn, True)
    except Exception:
        pass


def prefer_dark_titlebar(widget: QWidget) -> None:
    """Ask DWM for dark mode / rounded corners (Win11) where available."""
    if not is_windows():
        return
    try:
        hwnd = int(widget.winId())
        value = ctypes.c_int(1)
        # DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 20, ctypes.byref(value), ctypes.sizeof(value)
        )
        if windows_build() >= 22000:
            # DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2
            corner = ctypes.c_int(2)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 33, ctypes.byref(corner), ctypes.sizeof(corner)
            )
    except Exception:
        pass


def relaunch_as_admin() -> bool:
    """Relaunch the current app elevated. Returns False if the user cancels."""
    if not is_windows():
        return False
    try:
        if getattr(sys, "frozen", False):
            executable = sys.executable
            params = " ".join(f'"{a}"' for a in sys.argv[1:])
        else:
            executable = sys.executable
            params = " ".join(f'"{a}"' for a in sys.argv)
        # SW_SHOWNORMAL = 1
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", executable, params, os.getcwd(), 1
        )
        return rc > 32
    except Exception:
        return False


def open_url(url: str) -> bool:
    try:
        os.startfile(url)  # type: ignore[attr-defined]
        return True
    except Exception:
        try:
            import webbrowser

            return webbrowser.open(url)
        except Exception:
            return False


def open_folder(path: str) -> bool:
    try:
        os.startfile(path)  # type: ignore[attr-defined]
        return True
    except Exception:
        return False


WINDOW_HIT_LEFT = 10
WINDOW_HIT_RIGHT = 11
WINDOW_HIT_TOP = 12
WINDOW_HIT_TOPLEFT = 13
WINDOW_HIT_TOPRIGHT = 14
WINDOW_HIT_BOTTOM = 15
WINDOW_HIT_BOTTOMLEFT = 16
WINDOW_HIT_BOTTOMRIGHT = 17
