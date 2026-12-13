"""Frameless custom title bar with logo, licence chip and window controls."""
from __future__ import annotations

from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QMouseEvent
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from .. import theme
from .icons import icon_for_label, logo_pixmap
from .widgets import IconButton, WindowButton


class TitleBar(QWidget):
    license_clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(56)
        self.setMouseTracking(True)
        self._maximized = False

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

        version = QLabel("v1.0")
        version.setProperty("role", "faint")
        layout.addWidget(version)

        self.license_chip = QPushButton("Free mode")
        self.license_chip.setProperty("variant", "pill")
        self.license_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.license_chip.setFixedHeight(28)
        self.license_chip.setIcon(QIcon(icon_for_label("key", theme.TEXT_DIM, 14)))
        self.license_chip.setIconSize(QSize(14, 14))
        self.license_chip.clicked.connect(self.license_clicked.emit)
        layout.addWidget(self.license_chip)

        sep = QWidget()
        sep.setFixedSize(1, 22)
        sep.setStyleSheet("background: rgba(255,255,255,0.10);")
        layout.addWidget(sep)

        self.btn_min = WindowButton("minimize", self)
        self.btn_max = WindowButton("maximize", self)
        self.btn_close = WindowButton("close", self, danger=True)
        self.btn_min.clicked.connect(lambda: self.window().showMinimized())
        self.btn_max.clicked.connect(self._toggle_max)
        self.btn_close.clicked.connect(lambda: self.window().close())
        layout.addWidget(self.btn_min)
        layout.addWidget(self.btn_max)
        layout.addWidget(self.btn_close)

    def set_maximized(self, maximized: bool) -> None:
        self._maximized = maximized
        self.btn_max.set_icon("restore" if maximized else "maximize")

    def set_license(self, text: str, active: bool) -> None:
        self.license_chip.setText(text)
        color = theme.SUCCESS if active else theme.TEXT_DIM
        self.license_chip.setIcon(QIcon(icon_for_label("key", color, 14)))
        self.license_chip.setStyleSheet(
            f"QPushButton {{ color: {'#B7E8CC' if active else theme.TEXT_DIM};"
            f" background: {'rgba(79,168,112,0.10)' if active else 'rgba(255,255,255,0.045)'};"
            f" border: 1px solid {'rgba(79,168,112,0.26)' if active else theme.BORDER};"
            " border-radius: 8px; padding: 5px 11px; font-size: 11px; font-weight: 500; }"
            "QPushButton:hover { background: rgba(255,255,255,0.09); }"
        )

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
        from PyQt6.QtGui import QColor, QPainter, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(QColor(255, 255, 255, 18), 1))
        p.drawLine(18, self.height() - 1, self.width() - 18, self.height() - 1)
        # subtle gradient sheen at the top
        from PyQt6.QtCore import QRectF
        from PyQt6.QtGui import QLinearGradient

        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, QColor(255, 255, 255, 12))
        grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(QRectF(0, 0, self.width(), self.height() - 1), grad)
        p.end()
