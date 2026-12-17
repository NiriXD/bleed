"""Hardware-light FPS / frame-time / crosshair overlay.

A tiny, always-on-top, click-through window (WS_EX_TRANSPARENT) that only
renders a HUD — it never hooks a game process, so it is safe under Vanguard,
VAC and Easy Anti-Cheat.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes
import time

from PyQt6.QtCore import QPoint, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QWidget

_HISTORY = 40


class FpsOverlay(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._fps = 0
        self._frames = 0
        self._history: list[float] = []
        self._last = time.perf_counter()
        self._crosshair = QColor("#E5484D")
        self._crosshair_size = 6

        self._fps_timer = QTimer(self)
        self._fps_timer.setInterval(1000)
        self._fps_timer.timeout.connect(self._tick_fps)
        self._frame_timer = QTimer(self)
        self._frame_timer.setInterval(50)
        self._frame_timer.timeout.connect(self._tick_frame)

    # -- lifecycle ---------------------------------------------------------
    def start_overlay(self) -> None:
        self.setGeometry(60, 60, 220, 120)
        self.show()
        self._frames = 0
        self._history.clear()
        self._last = time.perf_counter()
        self._fps_timer.start()
        self._frame_timer.start()
        self._apply_click_through()

    def stop_overlay(self) -> None:
        self._fps_timer.stop()
        self._frame_timer.stop()
        self.hide()

    def set_crosshair(self, color: str = "#E5484D", size: int = 6) -> None:
        self._crosshair = QColor(color)
        self._crosshair_size = max(2, int(size))
        self.update()

    def _apply_click_through(self) -> None:
        try:
            hwnd = int(self.winId())
            style = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
            style |= 0x00000020  # WS_EX_TRANSPARENT
            style |= 0x00000080  # WS_EX_LAYERED
            style |= 0x00000008  # WS_EX_TOPMOST
            style |= 0x00000040  # WS_EX_TOOLWINDOW
            ctypes.windll.user32.SetWindowLongW(hwnd, -20, style)
            ctypes.windll.user32.SetLayeredWindowAttributes(hwnd, 0, 255, 0x00000002)
        except Exception:
            pass

    def move_to(self, x: int, y: int) -> None:
        self.move(x, y)

    # -- sampling ----------------------------------------------------------
    def _tick_fps(self) -> None:
        self._fps = self._frames
        self._frames = 0
        self.update()

    def _tick_frame(self) -> None:
        now = time.perf_counter()
        dt = now - self._last
        self._last = now
        if dt > 0:
            self._history.append(dt * 1000.0)
            if len(self._history) > _HISTORY:
                self._history.pop(0)
        self.update()

    # -- painting ----------------------------------------------------------
    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()

        # FPS + frame time readout
        p.setFont(theme_ui_font(13, 700))
        p.setPen(QColor("#ECECEF"))
        p.drawText(QRectF(4, 4, w - 8, 18), int(Qt.AlignmentFlag.AlignLeft), f"{self._fps} FPS")
        p.setFont(theme_ui_font(9, 400))
        avg = (sum(self._history) / len(self._history)) if self._history else 0.0
        p.setPen(QColor("#A2A2AC"))
        p.drawText(QRectF(4, 24, w - 8, 14), int(Qt.AlignmentFlag.AlignLeft), f"{avg:.1f} ms")

        # frame-time graph
        if self._history:
            top = 42.0
            height = max(14.0, h - top - 8)
            step = (w - 8) / _HISTORY
            pen = QPen(QColor("#4FA870"), 1.4)
            p.setPen(pen)
            prev_x = prev_y = None
            for i, ms in enumerate(self._history):
                x = 4 + i * step
                y = top + height - min(1.0, ms / 33.0) * height
                if prev_x is not None:
                    p.drawLine(QPoint(int(prev_x), int(prev_y)), QPoint(int(x), int(y)))
                prev_x, prev_y = x, y

        # crosshair dot, dead centre
        cx, cy = w / 2, h / 2
        s = self._crosshair_size
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._crosshair)
        p.drawEllipse(QRectF(cx - s, cy - s, s * 2, s * 2))
        p.setPen(QPen(QColor(0, 0, 0, 120), 1))
        p.drawEllipse(QRectF(cx - s, cy - s, s * 2, s * 2))
        p.end()


def theme_ui_font(pixel: int, weight: int):
    from . import theme

    return theme.ui_font(pixel, weight)
