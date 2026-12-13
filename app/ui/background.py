"""Static, cached window background: a flat charcoal wash.

Rendered once per resize into a pixmap so the shell never repaints gradients on
a timer. Deliberately restrained: a single vertical tone shift and a soft
bottom vignette, no coloured glows or aurora blobs.
"""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
from PyQt6.QtWidgets import QWidget


class AuroraBackground(QWidget):
    def __init__(self, parent=None, opaque: bool = True):
        super().__init__(parent)
        self._opaque = opaque
        self._cache: QPixmap | None = None
        self._cache_key: tuple[int, int, float] | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, opaque)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

    def resizeEvent(self, event):  # noqa: N802
        self._cache = None
        self._cache_key = None
        super().resizeEvent(event)

    def _render(self) -> QPixmap:
        w = max(1, self.width())
        h = max(1, self.height())
        dpr = self.devicePixelRatioF() or 1.0
        pm = QPixmap(int(w * dpr), int(h * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.black)

        p = QPainter(pm)
        alpha = 255 if self._opaque else 246
        base = QLinearGradient(0, 0, 0, h)
        base.setColorAt(0.0, QColor(14, 14, 17, alpha))
        base.setColorAt(0.55, QColor(10, 10, 12, alpha))
        base.setColorAt(1.0, QColor(7, 7, 9, alpha))
        p.fillRect(QRectF(0, 0, w, h), base)

        # Very light bottom vignette for depth, no colour cast.
        vign = QLinearGradient(0, h * 0.6, 0, h)
        vign.setColorAt(0.0, QColor(0, 0, 0, 0))
        vign.setColorAt(1.0, QColor(0, 0, 0, 56))
        p.setBrush(vign)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRect(QRectF(0, h * 0.6, w, h * 0.4))
        p.end()
        return pm

    def paintEvent(self, event):  # noqa: N802
        key = (self.width(), self.height(), self.devicePixelRatioF() or 1.0)
        if self._cache is None or self._cache_key != key:
            self._cache = self._render()
            self._cache_key = key
        p = QPainter(self)
        p.drawPixmap(0, 0, self._cache)
        p.end()
