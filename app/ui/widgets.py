"""Small reusable widgets: icon buttons, animated switches, toasts, spinners."""
from __future__ import annotations

from PyQt6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtProperty,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QPainter,
    QPen,
)
from PyQt6.QtWidgets import (
    QAbstractButton,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from .icons import icon_for_label, paint_icon, paint_icon_centered


class IconButton(QAbstractButton):
    """Flat icon button with an animated hover halo."""

    def __init__(
        self,
        icon: str,
        size: int = 34,
        icon_size: int = 17,
        color: str = theme.TEXT_DIM,
        parent=None,
        tooltip: str = "",
    ):
        super().__init__(parent)
        self._icon = icon
        self._icon_size = icon_size
        self._color = color
        self._hover = 0.0
        self._radius = 9
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            self.setToolTip(tooltip)
        self._anim = QPropertyAnimation(self, b"hover", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def set_icon(self, name: str, color: str | None = None) -> None:
        self._icon = name
        if color:
            self._color = color
        self.update()

    def set_color(self, color: str) -> None:
        self._color = color
        self.update()

    def _get_hover(self) -> float:
        return self._hover

    def _set_hover(self, value: float) -> None:
        self._hover = value
        self.update()

    hover = pyqtProperty(float, fget=_get_hover, fset=_set_hover)

    def enterEvent(self, event):  # noqa: N802
        self._animate(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._animate(0.0)
        super().leaveEvent(event)

    def _animate(self, target: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(target)
        self._anim.start()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._hover > 0.01:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, int(16 * self._hover)))
            p.drawRoundedRect(self.rect(), self._radius, self._radius)
        color = self._color
        if not self.isEnabled():
            color = theme.TEXT_FAINT
        if self.underMouse() and self.isEnabled():
            # colorizes subtly on hover
            color = theme.TEXT
        paint_icon_centered(
            p,
            self._icon,
            color,
            self._icon_size,
            QRectF(0, 0, self.width(), self.height()),
        )
        p.end()


class WindowButton(IconButton):
    def __init__(self, icon: str, parent=None, danger: bool = False):
        super().__init__(icon, size=42, icon_size=14, color=theme.TEXT_DIM, parent=parent)
        self._danger = danger
        self._radius = 0

    def enterEvent(self, event):  # noqa: N802
        super().enterEvent(event)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._hover > 0.01:
            col = QColor(255, 84, 108, int(190 * self._hover)) if self._danger else QColor(255, 255, 255, int(16 * self._hover))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRect(self.rect())
        color = "#FFD6DC" if self._danger and self.underMouse() else theme.TEXT_DIM
        paint_icon_centered(
            p,
            self._icon,
            color,
            self._icon_size,
            QRectF(0, 0, self.width(), self.height()),
        )
        p.end()


class ToggleSwitch(QAbstractButton):
    """Animated iOS-style switch. Emits toggled() like a checkbox."""

    def __init__(self, parent=None, accent: str = theme.ACCENT):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(46, 26)
        self._pos = 0.0
        self._accent = QColor(accent)
        self._locked = False
        self._busy = False
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(210)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._on_toggled)
        self._spin = 0.0
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(28)
        self._spin_timer.timeout.connect(self._tick)

    def _on_toggled(self, checked: bool) -> None:
        self._animate(1.0 if checked else 0.0)

    def set_silent(self, checked: bool) -> None:
        self.blockSignals(True)
        self.setChecked(checked)
        self.blockSignals(False)
        self._pos = 1.0 if checked else 0.0
        self.update()

    def _animate(self, target: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(target)
        self._anim.start()

    def _get_knob(self) -> float:
        return self._pos

    def _set_knob(self, value: float) -> None:
        self._pos = value
        self.update()

    knob = pyqtProperty(float, fget=_get_knob, fset=_set_knob)

    def set_accent(self, color: str) -> None:
        self._accent = QColor(color)
        self.update()

    def set_locked(self, locked: bool) -> None:
        self._locked = locked
        self.setCursor(
            Qt.CursorShape.ForbiddenCursor
            if locked
            else Qt.CursorShape.PointingHandCursor
        )
        self.update()

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.setEnabled(not busy)
        if busy:
            self._spin_timer.start()
        else:
            self._spin_timer.stop()
        self.update()

    def _tick(self) -> None:
        self._spin = (self._spin + 9) % 360
        self.update()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(1, 2.5, self.width() - 2, self.height() - 5)
        radius = r.height() / 2

        if self._pos > 0.01:
            p.setBrush(QColor(self._accent))
        else:
            p.setBrush(QColor(255, 255, 255, 22))
        p.setPen(QPen(QColor(255, 255, 255, 26), 1))
        p.drawRoundedRect(r, radius, radius)

        # knob travel
        margin = 3.0
        knob_d = r.height() - 4
        travel = r.width() - knob_d - 4
        x = r.x() + 2 + travel * self._pos
        y = r.y() + 2

        if self._busy:
            p.setPen(QPen(QColor("#0B0C12"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(QColor("#FFFFFF"))
            p.drawEllipse(QRectF(x, y, knob_d, knob_d))
            p.setPen(QPen(self._accent, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            inset = knob_d * 0.28
            p.drawArc(
                QRectF(x + inset, y + inset, knob_d - inset * 2, knob_d - inset * 2),
                int(self._spin * 16),
                int(240 * 16),
            )
        elif self._locked:
            p.setBrush(QColor(255, 255, 255, 26))
            p.setPen(QPen(QColor(255, 255, 255, 60), 1))
            p.drawEllipse(QRectF(x, y, knob_d, knob_d))
            paint_icon_centered(
                p, "lock", theme.TEXT_FAINT, 12, QRectF(x, y, knob_d, knob_d)
            )
        else:
            try:
                from PyQt6.QtWidgets import QGraphicsDropShadowEffect
            except Exception:
                pass
            p.setPen(QPen(QColor(0, 0, 0, 40), 1))
            p.setBrush(QColor("#FFFFFF"))
            p.drawEllipse(QRectF(x, y, knob_d, knob_d))
        p.end()


class BusySpinner(QWidget):
    def __init__(self, size: int = 16, color: str = theme.ACCENT, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._size = size
        self._color = QColor(color)
        self._angle = 0
        self._busy = False
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.setVisible(busy)
        if busy:
            self._timer.start()
        else:
            self._timer.stop()

    def _tick(self) -> None:
        self._angle = (self._angle + 7) % 360
        self.update()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pad = 2.0
        rect = QRectF(pad, pad, self._size - pad * 2, self._size - pad * 2)
        p.setPen(QPen(QColor(255, 255, 255, 26), 2.0))
        p.drawEllipse(rect)
        pen = QPen(self._color, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, int(self._angle * 16), int(110 * 16))
        p.end()


class SearchField(QWidget):
    """Line edit with a leading search glyph."""

    textChanged = pyqtSignal(str)

    def __init__(self, placeholder: str = "Search optimizations…", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setProperty("role", "search")
        self.edit.setClearButtonEnabled(False)
        layout.addWidget(self.edit)

        self._icon = QLabel(self)
        self._icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon.setPixmap(icon_for_label("search", theme.TEXT_FAINT, 15))
        self._icon.setStyleSheet("background: transparent;")
        self._icon.setFixedSize(18, 18)
        self._icon.move(13, 0)

        self.edit.textChanged.connect(self.textChanged.emit)
        self.setMinimumWidth(220)
        self.setMaximumWidth(440)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._icon.move(13, (self.height() - 18) // 2)

    def text(self) -> str:
        return self.edit.text()

    def focus(self) -> None:
        self.edit.setFocus()

    def setFocus(self) -> None:  # noqa: N802
        self.edit.setFocus()


class MiniTag(QLabel):
    def __init__(self, text: str, color: str = theme.TEXT_DIM, bg: str | None = None, parent=None):
        super().__init__(text, parent)
        if bg is None:
            bg = "rgba(255,255,255,0.055)"
        self.setStyleSheet(
            f"QLabel {{ color: {color}; background: {bg}; border: 1px solid rgba(255,255,255,0.06);"
            "border-radius: 7px; padding: 2px 7px; font-size: 11px; font-weight: 500; }"
        )
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)


class Toast(QWidget):
    """Lightweight transient notification anchored to the parent window.

    Fading is painted (not a QGraphicsOpacityEffect) so Windows keeps using
    subpixel text rendering and the message stays sharp while it animates.
    """

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self._opacity = 0.0
        self._anim = QPropertyAnimation(self, b"fade", self)
        self._anim.setDuration(200)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._kind = "info"
        self._text = ""
        self.hide()

    def _get_fade(self) -> float:
        return self._opacity

    def _set_fade(self, value: float) -> None:
        self._opacity = max(0.0, min(1.0, value))
        self.update()

    fade = pyqtProperty(float, fget=_get_fade, fset=_set_fade)

    def show_message(self, text: str, kind: str = "info", duration: int = 3600) -> None:
        self._text = text
        self._kind = kind
        self._recalc()
        self.show()
        self.raise_()
        self._anim.stop()
        self._anim.setStartValue(self._opacity)
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._timer.start(duration)

    def _fade_out(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._opacity)
        self._anim.setEndValue(0.0)
        self._anim.finished.connect(self._maybe_hide)
        self._anim.start()

    def _maybe_hide(self) -> None:
        try:
            self._anim.finished.disconnect(self._maybe_hide)
        except Exception:
            pass
        if self._opacity < 0.05:
            self.hide()

    def _recalc(self) -> None:
        fm = self.fontMetrics()
        max_w = min(520, max(240, self.parent().width() - 120))
        rect = fm.boundingRect(0, 0, max_w - 66, 200, int(Qt.TextFlag.TextWordWrap), self._text)
        width = min(max_w, rect.width() + 66)
        height = max(46, rect.height() + 24)
        self.setFixedSize(width, height)
        if self.parent():
            self.move(self.parent().width() - width - 26, self.parent().height() - height - 26)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        a = self._opacity
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setBrush(QColor(19, 20, 24, int(250 * a)))
        p.setPen(QPen(QColor(255, 255, 255, int(34 * a)), 1))
        p.drawRoundedRect(rect, 12, 12)
        colors = {"success": theme.SUCCESS, "error": theme.DANGER, "info": theme.ACCENT, "warning": theme.WARNING}
        icon = {"success": "check", "error": "warning", "info": "info", "warning": "warning"}.get(self._kind, "info")
        color = colors.get(self._kind, theme.ACCENT)
        rail = QColor(color)
        rail.setAlphaF(a)
        p.setBrush(rail)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(10, 12, 3, self.height() - 24), 1.5, 1.5)
        paint_icon(p, icon, color, 16, 24, (self.height() - 16) / 2.0)
        text_color = QColor(theme.TEXT)
        text_color.setAlphaF(a)
        p.setPen(text_color)
        p.setFont(theme.ui_font(12, 400))
        p.drawText(
            QRectF(48, 8, self.width() - 60, self.height() - 16),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap),
            self._text,
        )
        p.end()
