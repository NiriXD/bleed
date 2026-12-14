"""Collapsible navigation sidebar with animated width and category tabs."""
from __future__ import annotations

from PyQt6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    pyqtProperty,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import theme
from ..tweaks_database import CATEGORIES, TWEAKS
from .icons import paint_icon_centered
from .widgets import IconButton


class NavButton(QWidget):
    clicked = pyqtSignal(str)

    def __init__(
        self,
        key: str,
        label: str,
        icon: str,
        color: str = theme.ACCENT,
        count: int | None = None,
        parent=None,
        tooltip: str = "",
    ):
        super().__init__(parent)
        self.key = key
        self.label = label
        self.icon_name = icon
        self.color = color
        self.count = count
        self.collapsed = False
        self.active = False
        self._hover = 0.0
        self.setFixedHeight(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            self.setToolTip(tooltip)
        self._anim = QPropertyAnimation(self, b"hover", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_hover(self) -> float:
        return self._hover

    def _set_hover(self, value: float) -> None:
        self._hover = value
        self.update()

    hover = pyqtProperty(float, fget=_get_hover, fset=_set_hover)

    def enterEvent(self, event):  # noqa: N802
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(event)

    def set_collapsed(self, collapsed: bool) -> None:
        self.collapsed = collapsed
        self.setToolTip(self.label if collapsed else "")
        self.update()

    def set_active(self, active: bool) -> None:
        self.active = active
        self.update()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self.key)
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        color = QColor(self.color)
        if self.active:
            bg = QColor(color)
            bg.setAlpha(30)
            p.setBrush(bg)
            p.setPen(QPen(QColor(color.red(), color.green(), color.blue(), 70), 1))
            p.drawRoundedRect(rect, 10, 10)
            # accent rail
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawRoundedRect(QRectF(0, 11, 3, self.height() - 22), 1.5, 1.5)
        elif self._hover > 0.01:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, int(12 * self._hover)))
            p.drawRoundedRect(rect, 10, 10)

        if self.collapsed:
            icon_rect = QRectF(0, 0, self.width(), self.height())
            text_x = self.width() + 2
        else:
            icon_rect = QRectF(14, 0, 18, self.height())
            text_x = 42

        icon_color = self.color if self.active else (
            theme.TEXT if self._hover > 0.4 else theme.TEXT_DIM
        )
        paint_icon_centered(p, self.icon_name, icon_color, 18, icon_rect)

        if not self.collapsed:
            # Exact pixel sizing keeps the nav labels on the same crisp baseline
            # as native Windows controls (point sizes fall between pixels at 96 DPI).
            # One uniform face, size and weight everywhere — active state is shown
            # by the accent rail and colour, never by mixing bold weights.
            p.setFont(theme.ui_font(13, 500, letter_spacing=0.2))
            p.setPen(QColor(theme.TEXT if self.active else theme.TEXT_DIM))
            p.drawText(
                QRectF(text_x, 0, self.width() - text_x - 34, self.height()),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                self.label,
            )
            if self.count is not None:
                p.setFont(theme.ui_font(11, 400))
                p.setPen(QColor(theme.TEXT_FAINT))
                p.drawText(
                    QRectF(self.width() - 38, 0, 26, self.height()),
                    int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight),
                    str(self.count),
                )
        p.end()


class SectionLabel(QWidget):
    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.text = text
        self.collapsed = False
        self.setFixedHeight(28)

    def set_collapsed(self, collapsed: bool) -> None:
        self.collapsed = collapsed
        self.setVisible(not collapsed)

    def paintEvent(self, event):  # noqa: N802
        if self.collapsed:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(theme.ui_font(10, 500, letter_spacing=0.5))
        p.setPen(QColor(theme.TEXT_FAINT))
        p.drawText(
            QRectF(14, 0, self.width() - 20, self.height()),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            self.text,
        )
        p.end()


class Sidebar(QWidget):
    nav_selected = pyqtSignal(str)
    collapsed_changed = pyqtSignal(bool)

    EXPANDED = 238
    COLLAPSED = 76

    def __init__(self, parent=None):
        super().__init__(parent)
        self._collapsed = False
        self.setFixedWidth(self.EXPANDED)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(3)

        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 0, 4)
        self.header_label = QLabel("Workspace")
        self.header_label.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 500;"
            " letter-spacing: 0.5px;"
        )
        self.collapse_btn = IconButton("chevron-left", 30, 14, theme.TEXT_FAINT, self, "Collapse sidebar")
        self.collapse_btn.clicked.connect(self.toggle)
        header.addWidget(self.header_label)
        header.addStretch(1)          # pushes the button right when expanded
        header.addWidget(self.collapse_btn)
        header.addStretch(0)          # balanced stretch: centers the button when collapsed
        self._header = header
        root.addLayout(header)

        self.nav_dashboard = NavButton("dashboard", "Dashboard", "dashboard", parent=self)
        self.nav_all = NavButton("all", "All tweaks", "bolt", parent=self, count=len(TWEAKS))
        root.addWidget(self.nav_dashboard)
        root.addWidget(self.nav_all)
        root.addSpacing(5)

        self.section_cat = SectionLabel("Categories")
        root.addWidget(self.section_cat)

        self.category_buttons: dict[str, NavButton] = {}
        for cat in CATEGORIES:
            count = sum(1 for t in TWEAKS if t["category"] == cat["id"])
            btn = NavButton(
                f"cat:{cat['id']}",
                cat["name"],
                cat["icon"],
                cat["color"],
                count=count,
                parent=self,
                tooltip=cat["blurb"],
            )
            self.category_buttons[cat["id"]] = btn
            root.addWidget(btn)

        root.addSpacing(6)
        self.section_system = SectionLabel("System")
        root.addWidget(self.section_system)
        self.nav_network = NavButton("network", "Network Lab", "globe", theme.INFO, parent=self)
        self.nav_toolkit = NavButton("toolkit", "Game Tools", "rocket", theme.ACCENT_2, parent=self)
        self.nav_activity = NavButton("activity", "Activity & safety", "shield", theme.SUCCESS, parent=self)
        self.nav_settings = NavButton("settings", "Settings", "settings", theme.TEXT_DIM, parent=self)
        for btn in (self.nav_network, self.nav_toolkit, self.nav_activity, self.nav_settings):
            root.addWidget(btn)
        root.addStretch(1)

        for btn in self._all_buttons():
            btn.clicked.connect(self._on_nav)

        self._anim = QPropertyAnimation(self, b"sidebar_width", self)
        self._anim.setDuration(230)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._on_anim_done)
        self._pending_state: bool | None = None
        self._active = "dashboard"

    def _all_buttons(self):
        return [
            self.nav_dashboard,
            self.nav_all,
            *self.category_buttons.values(),
            self.nav_network,
            self.nav_toolkit,
            self.nav_activity,
            self.nav_settings,
        ]

    def _on_nav(self, key: str) -> None:
        self.set_active(key)
        self.nav_selected.emit(key)

    def set_active(self, key: str) -> None:
        self._active = key
        for btn in self._all_buttons():
            btn.set_active(btn.key == key)

    def _on_anim_done(self) -> None:
        if self._pending_state is not None:
            collapsed = self._pending_state
            self._pending_state = None
            self.header_label.setVisible(not collapsed)
            # Centre the expand button in the narrow rail when collapsed.
            self._header.setStretch(3, 1 if collapsed else 0)
            self._header.setContentsMargins(0, 0, 0, 0 if collapsed else 4)
            self.section_cat.set_collapsed(collapsed)
            self.section_system.set_collapsed(collapsed)

    def toggle(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, collapsed: bool) -> None:
        if collapsed == self._collapsed and self._anim.state() == QPropertyAnimation.State.Stopped:
            return
        self._collapsed = collapsed
        self._pending_state = collapsed
        self.collapse_btn.set_icon("chevron-right" if collapsed else "chevron-left")
        self.collapse_btn.setToolTip("Expand sidebar" if collapsed else "Collapse sidebar")
        for btn in self._all_buttons():
            btn.set_collapsed(collapsed)
        if collapsed:
            self.header_label.hide()
            self._header.setStretch(3, 1)
            self._header.setContentsMargins(0, 0, 0, 0)
        self._anim.stop()
        self._anim.setStartValue(self.width())
        self._anim.setEndValue(self.COLLAPSED if collapsed else self.EXPANDED)
        self._anim.start()
        self.collapsed_changed.emit(collapsed)

    def is_collapsed(self) -> bool:
        return self._collapsed

    def _get_width(self) -> int:
        return self.width()

    def _set_width(self, value: int) -> None:
        self.setFixedWidth(max(1, int(value)))

    sidebar_width = pyqtProperty(int, fget=_get_width, fset=_set_width)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor(255, 255, 255, 7))
        p.setPen(QPen(QColor(255, 255, 255, 14), 1))
        p.drawLine(self.width() - 1, 12, self.width() - 1, self.height() - 12)
        p.end()
