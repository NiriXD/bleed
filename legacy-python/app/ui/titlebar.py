"""Frameless custom title bar: minimal logo + app name + version + controls."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QLinearGradient, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QWidget

from .. import __version__, theme
from .icons import logo_pixmap
from .widgets import WindowButton

DISPLAY_VERSION = ".".join(str(__version__).split(".")[:2])


class TitleBar(QWidget):
    elevate_requested = pyqtSignal()

    def __init__(self, parent=None, limited_mode: bool = False):
        super().__init__(parent)
        self.setFixedHeight(56)
        self.setMouseTracking(True)
        self._maximized = False
        self._limited_mode = bool(limited_mode)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 0, 8, 0)
        layout.setSpacing(10)

        # The mark sits in a slightly larger box and is centred inside it, so
        # the rounded window region never trims the top/left of the artwork.
        logo = QLabel(self)
        logo.setPixmap(logo_pixmap(30))
        logo.setFixedSize(34, 34)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        logo.setStyleSheet("background: transparent;")
        layout.addWidget(logo, 0, Qt.AlignmentFlag.AlignVCenter)

        name_box = QWidget(self)
        name_layout = QHBoxLayout(name_box)
        name_layout.setContentsMargins(0, 0, 0, 0)
        name_layout.setSpacing(8)
        name = QLabel("Bleed")
        name.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 16px; font-weight: 600;"
        )
        name_layout.addWidget(name)
        name_layout.addStretch(1)
        layout.addWidget(name_box)

        layout.addStretch(1)

        self.limited_badge = QToolButton(self)
        self.limited_badge.setText("Limited Mode \u2014 Click to Run as Admin")
        self.limited_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.limited_badge.setToolTip("Some system changes require administrator rights.")
        self.limited_badge.setStyleSheet(
            "QToolButton {"
            "  background: rgba(224, 163, 63, 0.16);"
            "  color: #F4C56A;"
            "  border: 1px solid rgba(224, 163, 63, 0.35);"
            "  border-radius: 8px;"
            "  padding: 4px 10px;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "}"
            "QToolButton:hover {"
            "  background: rgba(224, 163, 63, 0.24);"
            "  border-color: rgba(224, 163, 63, 0.55);"
            "}"
            "QToolButton:focus, QToolButton:focus-visible {"
            f"  border: 1px solid {theme.ACCENT};"
            "  outline: 0;"
            "}"
        )
        self.limited_badge.clicked.connect(self.elevate_requested.emit)
        self.limited_badge.setVisible(self._limited_mode)
        layout.addWidget(self.limited_badge)

        # Minimal top-right: one version tag and one status pill. The status
        # defaults to Free Tier and can be switched with set_licensed().
        self.version_pill = QLabel(f"v{DISPLAY_VERSION}")
        self.version_pill.setProperty("role", "pill")
        layout.addWidget(self.version_pill)

        self.status_pill = QLabel("Free Tier")
        self.status_pill.setProperty("role", "pill")
        layout.addWidget(self.status_pill)

        self.btn_min = WindowButton("minimize", self)
        self.btn_max = WindowButton("maximize", self)
        self.btn_close = WindowButton("close", self, danger=True)
        self.btn_min.clicked.connect(lambda: self.window().showMinimized())
        self.btn_max.clicked.connect(self._toggle_max)
        self.btn_close.clicked.connect(lambda: self.window().close())
        layout.addWidget(self.btn_min)
        layout.addWidget(self.btn_max)
        layout.addWidget(self.btn_close)

    def set_limited_mode(self, limited: bool) -> None:
        self._limited_mode = bool(limited)
        self.limited_badge.setVisible(self._limited_mode)

    def set_licensed(self, licensed: bool) -> None:
        """Update the single status pill between Free Tier and Pro."""
        self.status_pill.setText("Pro" if licensed else "Free Tier")

    def set_maximized(self, maximized: bool) -> None:
        self._maximized = maximized
        self.btn_max.set_icon("restore" if maximized else "maximize")

    def _toggle_max(self) -> None:
        win = self.window()
        if win.isMaximized():
            win.showNormal()
        else:
            win.showMaximized()

    # -- drag / double click ----------------------------------------------
    def mousePressEvent(self, event: QMouseEvent):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle is not None:
                handle.startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._toggle_max()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(QColor(255, 255, 255, 18), 1))
        p.drawLine(18, self.height() - 1, self.width() - 18, self.height() - 1)
        # subtle gradient sheen at the top
        from PyQt6.QtCore import QRectF

        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, QColor(255, 255, 255, 12))
        grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(QRectF(0, 0, self.width(), self.height() - 1), grad)
        p.end()
