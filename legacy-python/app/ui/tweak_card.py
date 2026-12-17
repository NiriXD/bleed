"""Glassmorphic optimisation card with animated toggle, badges and status."""
from __future__ import annotations

import html
import re

from PyQt6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    pyqtProperty,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..tweaks_database import CATEGORY_BY_ID
from .icons import icon_for_label
from .widgets import BusySpinner, ToggleSwitch


def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def _highlight(text: str, query: str) -> str:
    safe = html.escape(str(text))
    term = str(query or "").strip()
    if not term:
        return safe
    safe_term = re.escape(html.escape(term))
    return re.sub(
        f"({safe_term})",
        r"<span style='background-color:#5E1730;color:#FB7185;'>\\1</span>",
        safe,
        flags=re.IGNORECASE,
    )


class ImpactBadge(QLabel):
    def __init__(self, impact: str, locked: bool = False, parent=None):
        super().__init__(parent)
        self.impact = impact
        self.locked = locked
        self.setFixedHeight(22)
        self._refresh()

    def _refresh(self) -> None:
        colors = {"high": theme.HIGH, "medium": theme.MEDIUM, "low": theme.LOW}
        labels = {"high": "High impact", "medium": "Medium", "low": "Low impact"}
        color = colors.get(self.impact, theme.TEXT_DIM)
        text = labels.get(self.impact, "Impact")
        if self.locked:
            text = "Key: " + text
        self.setText(text)
        self.setStyleSheet(
            f"QLabel {{ color: {color}; background: {_rgba(color, 0.10)};"
            f" border: 1px solid {_rgba(color, 0.26)}; border-radius: 8px;"
            " padding: 2px 8px; font-size: 10px; font-weight: 600; }"
        )

    def set_locked(self, locked: bool) -> None:
        self.locked = locked
        self._refresh()


class TweakCard(QWidget):
    apply_requested = pyqtSignal(dict)
    revert_requested = pyqtSignal(dict)
    details_requested = pyqtSignal(dict)
    lock_requested = pyqtSignal(dict)

    def __init__(self, tweak: dict, licensed: bool = True, parent=None):
        super().__init__(parent)
        self.tweak = tweak
        self._applied = False
        self._busy = False
        self._locked = False
        self._hover = 0.0
        self._shimmer = 0.0
        self._one_shot = bool(tweak.get("one_shot"))
        self._category = CATEGORY_BY_ID.get(tweak["category"], {})
        self._color = self._category.get("color", theme.ACCENT)
        self.setMinimumHeight(242)
        # Cards grow with their content (multi-line titles) and stretch to fill
        # the whole grid row, so adjacent cards keep matching heights.
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

        self._hover_anim = QPropertyAnimation(self, b"hover", self)
        self._hover_anim.setDuration(180)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._shimmer_timer = QTimer(self)
        self._shimmer_timer.setInterval(30)
        self._shimmer_timer.timeout.connect(self._tick_shimmer)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(0)

        # ---- top row ------------------------------------------------------
        top = QHBoxLayout()
        top.setSpacing(12)
        icon_tile = QLabel()
        icon_tile.setFixedSize(40, 40)
        icon_tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_tile.setPixmap(icon_for_label(self._category.get("icon", "bolt"), self._color, 20))
        icon_tile.setStyleSheet(
            f"background: {_rgba(self._color, 0.12)};"
            f"border: 1px solid {_rgba(self._color, 0.20)}; border-radius: 11px;"
        )
        top.addWidget(icon_tile, 0, Qt.AlignmentFlag.AlignTop)

        name_col = QVBoxLayout()
        name_col.setSpacing(3)
        name_col.setContentsMargins(0, 0, 0, 0)
        name = QLabel(tweak["name"])
        self.name_label = name
        name.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 13px; font-weight: 600;"
            " letter-spacing: -0.1px; line-height: 1.35;"
        )
        name.setWordWrap(True)
        # Allow the title to grow to three lines; cards in the same grid row
        # stretch together, so nothing gets clipped vertically.
        name.setMinimumHeight(18)
        name.setMaximumHeight(56)
        name.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        name_col.addWidget(name)

        meta = QHBoxLayout()
        meta.setSpacing(7)
        cat = QLabel(self._category.get("name", "Tweak"))
        cat.setStyleSheet(f"color: {self._color}; font-size: 10px; font-weight: 600;")
        meta.addWidget(cat)
        reversible = QLabel("  ·  Reversible" if not self._one_shot else "  ·  One-time")
        reversible.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 9px; font-weight: 500;"
        )
        meta.addWidget(reversible)
        if tweak.get("reboot"):
            dot = QLabel("·")
            dot.setStyleSheet(f"color: {theme.TEXT_FAINT};")
            meta.addWidget(dot)
            reboot = QLabel("Reboot required")
            reboot.setStyleSheet(f"color: {theme.WARNING}; font-size: 10px; font-weight: 500;")
            meta.addWidget(reboot)
        meta.addStretch(1)
        name_col.addLayout(meta)
        top.addLayout(name_col, 1)

        right_col = QVBoxLayout()
        right_col.setSpacing(9)
        right_col.setContentsMargins(0, 0, 0, 0)
        self.badge = ImpactBadge(tweak["impact"], parent=self)
        right_col.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignRight)

        self.status = QLabel("Off")
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.status.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600;"
        )
        if self._one_shot:
            self.run_btn = QPushButton("Run")
            self.run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.run_btn.setFixedSize(62, 27)
            self.run_btn.setProperty("variant", "primary")
            self.run_btn.setStyleSheet(
                "QPushButton { background: rgba(229,72,77,0.14); border: 1px solid rgba(229,72,77,0.34);"
                " border-radius: 8px; color: #F2B7B9; font-size: 11px; font-weight: 600; }"
                "QPushButton:hover { background: rgba(229,72,77,0.24); }"
                "QPushButton:disabled { color: #6C6C78; background: rgba(255,255,255,0.04);"
                " border-color: rgba(255,255,255,0.07); }"
            )
            self.run_btn.clicked.connect(self._run_clicked)
            right_col.addWidget(self.run_btn, 0, Qt.AlignmentFlag.AlignRight)
            self.switch = None
        else:
            self.switch = ToggleSwitch(accent=theme.ACCENT, parent=self)
            self.switch.toggled.connect(self._on_switch)
            right_col.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignRight)
        right_col.addWidget(self.status, 0, Qt.AlignmentFlag.AlignRight)
        top.addLayout(right_col)

        root.addLayout(top)
        root.addSpacing(10)

        # Plain-English "what you'll feel in-game" summary on the card face.
        # The technical registry/hex details live in the Details dialog.
        desc = QLabel(tweak["benefit"])
        self.desc_label = desc
        desc.setStyleSheet(
            f"color: {theme.TEXT_DIM}; font-size: 11px; line-height: 1.45;"
        )
        desc.setWordWrap(True)
        desc.setMaximumHeight(52)
        desc.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        root.addWidget(desc)

        root.addSpacing(10)
        root.addStretch(1)

        # Minimal footer: just Details + Restore default. No tag pills.
        footer = QHBoxLayout()
        footer.setSpacing(6)
        footer.setContentsMargins(0, 0, 0, 0)
        footer.addStretch(1)

        self.details_btn = QPushButton("Details")
        self.details_btn.setProperty("variant", "link")
        self.details_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.details_btn.clicked.connect(lambda: self.details_requested.emit(self.tweak))
        footer.addWidget(self.details_btn)

        self.revert_btn = QPushButton("Restore default")
        self.revert_btn.setProperty("variant", "link")
        self.revert_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.revert_btn.setStyleSheet(
            f"QPushButton {{ color: {theme.TEXT_DIM}; background: transparent; border: none;"
            " padding: 2px 4px; font-size: 11px; }"
            f"QPushButton:hover {{ color: {theme.WARNING}; }}"
        )
        self.revert_btn.clicked.connect(lambda: self._revert_clicked())
        self.revert_btn.hide()
        footer.addWidget(self.revert_btn)
        root.addLayout(footer)

        self.spinner = BusySpinner(12, self._color, self)
        self.spinner.move(16, 16)

        self.setToolTip(tweak["summary"] + ("\n\n" + tweak.get("note", "") if tweak.get("note") else ""))
        self.set_locked(not licensed and tweak["impact"] == "high")

    # -- animated properties ------------------------------------------------
    def _get_hover(self) -> float:
        return self._hover

    def _set_hover(self, value: float) -> None:
        self._hover = value
        self.update()

    hover = pyqtProperty(float, fget=_get_hover, fset=_set_hover)

    def enterEvent(self, event):  # noqa: N802
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def _tick_shimmer(self) -> None:
        self._shimmer = (self._shimmer + 0.045) % 1.0
        self.update()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)

        # Flat surface: one solid tone, lifted slightly on hover. No diagonal
        # gradient or top sheen, which is what made cards read as glossy AI UI.
        if self._applied:
            applied_bg = QColor(self._color)
            applied_bg.setAlpha(22 + int(8 * self._hover))
            p.setBrush(applied_bg)
        else:
            p.setBrush(QColor(255, 255, 255, 9 + int(5 * self._hover)))
        border = QColor(255, 255, 255, 22 + int(24 * self._hover))
        if self._applied:
            border = QColor(self._color)
            border.setAlpha(70 + int(30 * self._hover))
        p.setPen(QPen(border, 1))
        p.drawRoundedRect(rect, 12, 12)

        if self._applied:
            p.setBrush(QColor(self._color))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(0, 30, 2.5, self.height() - 60), 1.2, 1.2)

        if self._busy:
            # bottom shimmer bar
            bar_rect = QRectF(16, self.height() - 4, self.width() - 32, 2)
            p.setBrush(QColor(255, 255, 255, 16))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(bar_rect, 1, 1)
            span = bar_rect.width() * 0.35
            x = 16 + (bar_rect.width() + span) * self._shimmer - span
            grad = QLinearGradient(x, 0, x + span, 0)
            grad.setColorAt(0.0, QColor(self._color).darker(160))
            grad.setColorAt(0.5, QColor(self._color))
            grad.setColorAt(1.0, QColor(self._color).darker(160))
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(max(16.0, x), self.height() - 4, min(span, self.width() - 32), 2), 1, 1)
        p.end()

    # -- state --------------------------------------------------------------
    def set_highlight(self, query: str) -> None:
        """Mark the current search term without changing card geometry."""
        self.name_label.setText(_highlight(self.tweak.get("name", ""), query))
        self.desc_label.setText(_highlight(self.tweak.get("benefit", ""), query))

    def set_applied(self, applied: bool) -> None:
        self._applied = applied
        if self.switch is not None:
            self.switch.set_silent(applied)
        if self._one_shot:
            self.status.setText("Done" if applied else "Ready")
            if applied:
                self.status.setStyleSheet(
                    f"color: {theme.SUCCESS}; font-size: 10px; font-weight: 600;"
                )
            else:
                self.status.setStyleSheet(
                    f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600;"
                )
        else:
            if self._locked and not applied:
                self.status.setText("Key required")
                self.status.setStyleSheet(
                    f"color: {theme.WARNING}; font-size: 10px; font-weight: 600;"
                )
            elif applied:
                self.status.setText("Active")
                self.status.setStyleSheet(
                    f"color: {theme.SUCCESS}; font-size: 10px; font-weight: 600;"
                )
            else:
                self.status.setText("Off")
                self.status.setStyleSheet(
                    f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600;"
                )
        self.revert_btn.setVisible(applied and not self._one_shot)
        self.update()

    def set_detected(self, detected: bool | None, applied: bool = False) -> None:
        if self._busy:
            return
        self.set_applied(bool(detected) or applied)

    def set_locked(self, locked: bool) -> None:
        self._locked = locked
        self.badge.set_locked(locked)
        if self.switch is not None:
            self.switch.set_locked(locked)
        if locked:
            self.status.setText("Key required")
            self.status.setStyleSheet(
                f"color: {theme.WARNING}; font-size: 10px; font-weight: 600;"
            )
        elif not self._applied:
            self.status.setText("Off")
            self.status.setStyleSheet(
                f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600;"
            )

    def set_busy(self, busy: bool, label: str = "") -> None:
        self._busy = busy
        if self.switch is not None:
            self.switch.set_busy(busy)
        if self._one_shot:
            self.run_btn.setDisabled(busy)
        self.details_btn.setDisabled(busy)
        self.revert_btn.setDisabled(busy)
        if busy:
            self.status.setText(label or "Working…")
            self.status.setStyleSheet(
                f"color: {self._color}; font-size: 10px; font-weight: 600;"
            )
            self._shimmer_timer.start()
        else:
            self._shimmer_timer.stop()
            self._shimmer = 0.0
            self.set_applied(self._applied)
        self.update()

    def show_result(self, ok: bool, message: str = "") -> None:
        self.set_busy(False)
        if not ok:
            self.set_applied(self._applied)
            self.status.setText("Failed")
            self.status.setStyleSheet(
                f"color: {theme.DANGER}; font-size: 10px; font-weight: 600;"
            )
        elif self._one_shot:
            self.set_applied(True)

    def set_license(self, licensed: bool) -> None:
        self.set_locked(not licensed and self.tweak["impact"] == "high")

    # -- interaction ---------------------------------------------------------
    def _on_switch(self, checked: bool) -> None:
        if self._locked:
            if self.switch is not None:
                self.switch.set_silent(not checked)
            self.lock_requested.emit(self.tweak)
            return
        if self._busy:
            return
        if checked:
            self.apply_requested.emit(self.tweak)
        else:
            self.revert_requested.emit(self.tweak)

    def _revert_clicked(self) -> None:
        if self._busy:
            return
        self.revert_requested.emit(self.tweak)

    def _run_clicked(self) -> None:
        if self._busy or self._locked:
            if self._locked:
                self.lock_requested.emit(self.tweak)
            return
        self.apply_requested.emit(self.tweak)
