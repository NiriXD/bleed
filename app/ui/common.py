"""Shared page components: glass panels, preset tiles, stat tiles, toggles."""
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
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from .icons import icon_for_label, paint_icon, paint_icon_centered
from .widgets import ToggleSwitch


def rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


class Panel(QFrame):
    """Flat card surface painted as one antialiased rounded path.

    Qt's stylesheet borders are rasterised on integer widget edges, so the
    corners of styled QFrames can show a hard/aliased pixel and a light border
    folded over the fill. Painting the fill and the 1px stroke together on a
    half-pixel-inset path keeps every card corner smooth and guarantees a single
    border stroke.
    """

    def __init__(
        self,
        parent=None,
        strong: bool = False,
        fill=None,
        border=None,
        radius: float | None = None,
        accent=None,
        accent_width: float = 2.0,
    ):
        super().__init__(parent)
        self._fill = self._coerce_color(fill, "#16161A" if strong else "#111114")
        self._border = self._coerce_color(
            border, QColor(255, 255, 255, 34 if strong else 18)
        )
        self._radius = float(theme.RADIUS if radius is None else radius)
        self._accent = QColor(accent) if accent is not None else None
        self._accent_width = float(accent_width)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    @staticmethod
    def _coerce_color(value, default) -> QColor:
        if value is None:
            return QColor(default)
        return QColor(value) if not isinstance(value, QColor) else QColor(value)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(
            0.5,
            0.5,
            max(1.0, self.width() - 1.0),
            max(1.0, self.height() - 1.0),
        )
        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        p.setPen(QPen(self._border, 1.0))
        p.setBrush(self._fill)
        p.drawPath(path)

        if self._accent is not None:
            p.save()
            p.setClipPath(path)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._accent)
            p.drawRect(
                QRectF(rect.x(), rect.y(), self._accent_width, rect.height())
            )
            p.restore()
        p.end()


class HoverTile(QWidget):
    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hover = 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._anim = QPropertyAnimation(self, b"hover", self)
        self._anim.setDuration(170)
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

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class PresetTile(HoverTile):
    """One-click profile button (safe / competitive / revert)."""

    def __init__(self, kind: str, title: str, subtitle: str, accent: str, icon: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.title = title
        self.subtitle = subtitle
        self.accent = accent
        self.icon_name = icon
        self.locked = False
        self.setMinimumHeight(76)
        self.setMinimumWidth(250)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(subtitle)

    def set_locked(self, locked: bool) -> None:
        self.locked = locked
        self.update()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        accent = QColor(self.accent)
        p.setBrush(QColor(255, 255, 255, 8 + int(6 * self._hover)))
        border = QColor(accent)
        border.setAlpha(42 + int(60 * self._hover))
        p.setPen(QPen(border, 1))
        p.drawRoundedRect(rect, 11, 11)

        tile = QRectF(14, (self.height() - 38) / 2, 38, 38)
        p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 26))
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 56), 1))
        p.drawRoundedRect(tile, 10, 10)
        paint_icon_centered(p, self.icon_name, self.accent, 18, tile)

        p.setFont(theme.ui_font(13, 600))
        p.setPen(QColor(theme.TEXT))
        p.drawText(
            QRectF(62, 16, self.width() - 110, 20),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self.title,
        )
        p.setFont(theme.ui_font(11, 400))
        p.setPen(QColor(theme.TEXT_FAINT))
        p.drawText(
            QRectF(62, 35, self.width() - 100, 24),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop),
            self.subtitle,
        )

        if self.locked:
            icon = "lock"
            color = theme.WARNING
        else:
            icon = "chevron-right"
            color = theme.TEXT_FAINT if self._hover < 0.4 else theme.TEXT
        paint_icon_centered(
            p, icon, color, 13, QRectF(self.width() - 34, 0, 20, self.height())
        )
        p.end()


class StatTile(HoverTile):
    def __init__(self, label: str, value: str, hint: str, icon: str, accent: str, parent=None):
        super().__init__(parent)
        self.label = label
        self.value = value
        self.hint = hint
        self.icon_name = icon
        self.accent = accent
        self.setMinimumHeight(96)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.clickable = False

    def set_value(self, value: str, hint: str | None = None) -> None:
        self.value = value
        if hint is not None:
            self.hint = hint
        self.update()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setBrush(QColor(255, 255, 255, 8 + int(6 * self._hover)))
        p.setPen(QPen(QColor(255, 255, 255, 20 + int(16 * self._hover)), 1))
        p.drawRoundedRect(rect, 15, 15)
        accent = QColor(self.accent)

        paint_icon(p, self.icon_name, self.accent, 17, rect.width() - 34, 16)

        p.setFont(theme.ui_font(11, 500))
        p.setPen(QColor(theme.TEXT_FAINT))
        p.drawText(
            QRectF(16, 12, rect.width() - 50, 16),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self.label,
        )
        p.setFont(theme.ui_font(22, 600))
        p.setPen(QColor(theme.TEXT))
        p.drawText(
            QRectF(16, 30, rect.width() - 30, 32),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self.value,
        )
        p.setFont(theme.ui_font(10, 400))
        p.setPen(QColor(theme.TEXT_FAINT))
        p.drawText(
            QRectF(16, 62, rect.width() - 30, 20),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self.hint,
        )
        # small accent rail
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawRoundedRect(QRectF(16, rect.height() - 6, 22, 2), 1, 1)
        p.end()


class CategoryTile(HoverTile):
    def __init__(self, cat: dict, count: int, parent=None):
        super().__init__(parent)
        self.cat = cat
        self.count = count
        self.setMinimumHeight(92)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(cat.get("blurb", ""))

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        accent = QColor(self.cat.get("color", theme.ACCENT))
        p.setBrush(QColor(255, 255, 255, 7 + int(7 * self._hover)))
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 34 + int(50 * self._hover)), 1))
        p.drawRoundedRect(rect, 14, 14)
        tile = QRectF(15, 16, 36, 36)
        p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 28))
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 52), 1))
        p.drawRoundedRect(tile, 10, 10)
        paint_icon_centered(
            p, self.cat.get("icon", "bolt"), self.cat.get("color", theme.ACCENT), 18, tile
        )

        p.setFont(theme.ui_font(13, 600))
        p.setPen(QColor(theme.TEXT))
        p.drawText(
            QRectF(60, 15, self.width() - 100, 20),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self.cat.get("name", "Category"),
        )
        p.setFont(theme.ui_font(11, 400))
        p.setPen(QColor(theme.TEXT_FAINT))
        p.drawText(
            QRectF(60, 34, self.width() - 84, 18),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            f"{self.count} optimizations",
        )
        p.setPen(QColor(theme.TEXT_FAINT))
        p.setFont(theme.ui_font(10, 400))
        p.drawText(
            QRectF(15, 60, self.width() - 46, 22),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self.cat.get("domain", ""),
        )
        paint_icon_centered(
            p, "chevron-right", theme.TEXT_FAINT, 13, QRectF(self.width() - 32, 0, 22, self.height())
        )
        p.end()


class ToggleRow(QWidget):
    toggled = pyqtSignal(bool)

    def __init__(self, title: str, description: str, checked: bool = False, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(16)
        col = QVBoxLayout()
        col.setSpacing(2)
        t = QLabel(title)
        t.setStyleSheet(f"color: {theme.TEXT}; font-size: 12px; font-weight: 600;")
        d = QLabel(description)
        d.setWordWrap(True)
        d.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        col.addWidget(t)
        col.addWidget(d)
        layout.addLayout(col, 1)
        self.switch = ToggleSwitch()
        self.switch.set_silent(checked)
        self.switch.toggled.connect(self.toggled.emit)
        layout.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)

    def is_checked(self) -> bool:
        return self.switch.isChecked()


class FieldRow(QWidget):
    def __init__(self, label: str, placeholder: str = "", value: str = "", password: bool = False, hint: str = "", parent=None):
        super().__init__(parent)
        from PyQt6.QtWidgets import QLineEdit

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 7, 0, 7)
        layout.setSpacing(5)
        lab = QLabel(label)
        lab.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 10px; font-weight: 600;")
        layout.addWidget(lab)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setText(value)
        self.edit.setMinimumHeight(38)
        if password:
            self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(self.edit)
        if hint:
            h = QLabel(hint)
            h.setWordWrap(True)
            h.setMinimumWidth(0)
            h.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            h.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
            layout.addWidget(h)

    def text(self) -> str:
        return self.edit.text().strip()


class ScrollPage(QWidget):
    """A page whose content scrolls vertically with consistent margins."""

    def __init__(self, parent=None, margins: tuple[int, int, int, int] = (26, 22, 26, 30)):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        from PyQt6.QtWidgets import QScrollArea

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        self.body = QWidget()
        self.body.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.body.setMinimumWidth(0)
        self.body.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.layout = QVBoxLayout(self.body)
        self.layout.setContentsMargins(*margins)
        self.layout.setSpacing(18)
        self.scroll.setWidget(self.body)
        outer.addWidget(self.scroll)


class HintBox(Panel):
    """Small tinted information / warning panel."""

    def __init__(
        self,
        text: str,
        accent: str = theme.ACCENT,
        parent=None,
        icon: str | None = None,
    ):
        fill = QColor(accent)
        fill.setAlphaF(0.07)
        border = QColor(accent)
        border.setAlphaF(0.17)
        super().__init__(parent, fill=fill, border=border, radius=11)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 9, 12, 9)
        row.setSpacing(9)
        if icon:
            glyph = QLabel(self)
            glyph.setPixmap(icon_for_label(icon, accent, 15))
            glyph.setFixedSize(16, 16)
            glyph.setStyleSheet("background: transparent; border: none;")
            row.addWidget(glyph, 0, Qt.AlignmentFlag.AlignTop)
        label = QLabel(text)
        label.setWordWrap(True)
        label.setMinimumWidth(0)
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        label.setStyleSheet(
            f"color: {theme.TEXT_DIM}; font-size: 11px; background: transparent; border: none;"
        )
        row.addWidget(label, 1)
        self.label = label


def section_title(text: str, hint: str = "") -> QWidget:
    """Compact section heading with an optional right-aligned hint."""
    wrapper = QWidget()
    row = QHBoxLayout(wrapper)
    row.setContentsMargins(0, 2, 0, 0)
    row.setSpacing(8)
    label = QLabel(theme.no_mnemonic(text))
    label.setStyleSheet(
        f"color: {theme.TEXT}; font-size: 14px; font-weight: 600; letter-spacing: -0.1px;"
    )
    row.addWidget(label)
    if hint:
        hint_label = QLabel(hint)
        hint_label.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        row.addWidget(hint_label)
    row.addStretch(1)
    return wrapper
