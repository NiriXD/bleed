"""Glass dialogs: tweak details, preset confirmation and revert-all safety."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..tweaks_database import CATEGORY_BY_ID, get_tweak
from .icons import icon_for_label
from .tweak_card import ImpactBadge
from .widgets import IconButton, MiniTag


class _GlassPanel(QWidget):
    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setBrush(QColor(20, 20, 24, 253))
        p.setPen(QPen(QColor(255, 255, 255, 28), 1))
        p.drawRoundedRect(rect, 12, 12)
        p.end()


class GlassDialog(QDialog):
    def __init__(self, parent, title: str, subtitle: str = "", width: int = 560, icon: str = "info", accent: str = theme.ACCENT):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.action = "close"
        self.setFixedWidth(width)

        root = QVBoxLayout(self)
        outer.setContentsMargins(26, 26, 26, 26)
        panel = _GlassPanel(self)
        # No QGraphicsDropShadowEffect: a graphics effect forces the whole
        # dialog through an offscreen render pass, which kills ClearType and
        # makes labels look soft. The painted border carries the edge instead.
        outer.addWidget(panel)

        root = QVBoxLayout(panel)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(0)

        header = QHBoxLayout()
        header.setSpacing(13)
        tile = QLabel()
        tile.setFixedSize(42, 42)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setPixmap(icon_for_label(icon, accent, 21))
        h = accent.lstrip("#")
        if len(h) == 6:
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        else:
            r, g, b = 229, 72, 77
        tile.setStyleSheet(
            f"background: rgba({r},{g},{b},0.12); border: 1px solid rgba({r},{g},{b},0.26);"
            " border-radius: 11px;"
        )
        header.addWidget(tile, 0, Qt.AlignmentFlag.AlignTop)
        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        title_label = QLabel(title)
        title_label.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 19px; font-weight: 600; letter-spacing: -0.3px;"
        )
        title_col.addWidget(title_label)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px;")
            sub.setWordWrap(True)
            title_col.addWidget(sub)
        header.addLayout(title_col, 1)
        close = IconButton("close", 32, 14, theme.TEXT_FAINT, self, "Close")
        close.clicked.connect(self.reject)
        header.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)
        root.addSpacing(18)

        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background: rgba(255,255,255,0.08);")
        root.addWidget(divider)
        root.addSpacing(16)

        self.content = QVBoxLayout()
        self.content.setSpacing(11)
        root.addLayout(self.content)
        root.addSpacing(18)

        self.footer = QHBoxLayout()
        self.footer.setSpacing(9)
        root.addLayout(self.footer)

    def add_button(self, text: str, variant: str = "ghost", danger: bool = False) -> QPushButton:
        btn = QPushButton(text)
        btn.setProperty("variant", variant)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setMinimumHeight(36)
        if danger:
            btn.setProperty("variant", "danger")
        self.footer.addWidget(btn)
        return btn

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)


def _section_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(
        f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600;"
    )
    return label


def _box(text: str, accent: str = theme.ACCENT, bg_alpha: str = "0.06") -> QFrame:
    frame = QFrame()
    frame.setStyleSheet(
        f"QFrame {{ background: {_rgba(accent, float(bg_alpha))};"
        f" border: 1px solid {_rgba(accent, 0.14)}; border-radius: 11px; }}"
    )
    layout = QHBoxLayout(frame)
    layout.setContentsMargins(12, 10, 12, 10)
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 11px; border: none; background: transparent;")
    layout.addWidget(label)
    return frame


def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def _action_summary(tweak: dict) -> list[str]:
    lines: list[str] = []
    reg_count = 0
    services: list[str] = []
    power = 0
    for action in tweak.get("apply", []):
        kind = action.get("type")
        if kind == "reg":
            reg_count += 1
        elif kind == "svc":
            services.append(action.get("name", "service"))
        elif kind == "power":
            power += 1
        elif kind == "power_plan":
            lines.append("Activates the hidden Ultimate Performance power plan")
        elif kind == "dns":
            lines.append("Sets DNS to " + " / ".join(action.get("servers", [])))
        elif kind == "timer":
            lines.append("Holds a 0.5 ms system timer resolution while Bleed runs")
        elif kind == "ps":
            lines.append("Runs a scripted Windows change (PowerShell)")
        elif kind == "cmd":
            lines.append("Runs a native Windows command")
        elif kind == "py":
            op = action.get("op", "")
            readable = {
                "purge_standby": "Purges the Windows standby memory list",
                "clean_temp": "Deletes temp, thumbnail and cache files",
                "clean_shader_cache": "Clears DirectX / GPU shader caches",
            }.get(op, op)
            lines.append(readable)
    if reg_count:
        lines.insert(0, f"Updates {reg_count} registry value{'s' if reg_count != 1 else ''} (snapshotted first)")
    if services:
        lines.append("Changes service" + ("s: " if len(services) > 1 else ": ") + ", ".join(services))
    if power:
        lines.append(f"Adjusts {power} power-plan setting{'s' if power != 1 else ''}")
    return lines or ["No system changes — informational only"]


class TweakDetailDialog(GlassDialog):
    def __init__(self, parent, tweak: dict, applied: bool, licensed: bool):
        cat = CATEGORY_BY_ID.get(tweak["category"], {})
        super().__init__(
            parent,
            tweak["name"],
            cat.get("name", "Optimization"),
            width=590,
            icon=cat.get("icon", "bolt"),
            accent=cat.get("color", theme.ACCENT),
        )
        self.tweak = tweak
        self.applied = applied
        self.licensed = licensed

        badge_row = QHBoxLayout()
        badge_row.setSpacing(7)
        badge_row.addWidget(ImpactBadge(tweak["impact"]))
        for tag in tweak.get("tags", [])[:4]:
            badge_row.addWidget(MiniTag(tag))
        badge_row.addStretch(1)
        if tweak.get("reboot"):
            rb = QLabel("Restart required")
            rb.setStyleSheet(
                "color: #E0C08A; background: rgba(224,163,63,0.10);"
                " border: 1px solid rgba(224,163,63,0.24); border-radius: 7px;"
                " padding: 2px 8px; font-size: 10px; font-weight: 500;"
            )
            badge_row.addWidget(rb)
        self.content.addLayout(badge_row)

        summary = QLabel(tweak["summary"])
        summary.setWordWrap(True)
        summary.setStyleSheet(f"color: {theme.TEXT}; font-size: 12px; line-height: 1.55;")
        self.content.addWidget(summary)
        self.content.addSpacing(3)

        self.content.addWidget(_section_label("Why it helps"))
        self.content.addWidget(_box("  " + tweak["benefit"], cat.get("color", theme.ACCENT), "0.07"))

        if tweak.get("note"):
            self.content.addWidget(_box("Note: " + tweak["note"], theme.WARNING, "0.06"))

        self.content.addWidget(_section_label("What Bleed changes"))
        for line in _action_summary(tweak):
            row = QLabel("•  " + line)
            row.setWordWrap(True)
            row.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 11px;")
            self.content.addWidget(row)

        risk = tweak.get("risk", "low")
        risk_color = {"low": theme.SUCCESS, "medium": theme.WARNING, "high": theme.DANGER}.get(risk, theme.TEXT_DIM)
        safety = QLabel(
            f"Risk level: {risk.title()}   ·   "
            + ("The exact prior state is snapshotted for one-click restore."
               if not tweak.get("one_shot") else "This is a one-shot maintenance action.")
        )
        safety.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        safety.setWordWrap(True)
        self.content.addWidget(safety)

        self.footer.addStretch(1)
        close = self.add_button("Close")
        close.clicked.connect(self.reject)

        locked = tweak["impact"] == "high" and not licensed
        if self.applied and not tweak.get("one_shot"):
            btn = self.add_button("Restore default", "ghost")
            btn.clicked.connect(self._revert)
        elif locked:
            btn = self.add_button("Activate key", "primary")
            btn.clicked.connect(self._license)
        else:
            btn = self.add_button("Run now" if tweak.get("one_shot") else "Apply optimization", "primary")
            btn.clicked.connect(self._apply)

    def _apply(self) -> None:
        self.action = "apply"
        self.accept()

    def _revert(self) -> None:
        self.action = "revert"
        self.accept()

    def _license(self) -> None:
        self.action = "license"
        self.accept()


class PresetDialog(GlassDialog):
    def __init__(self, parent, preset: dict, licensed: bool):
        accent = theme.ACCENT if preset["id"] == "safe" else theme.ACCENT_2
        super().__init__(
            parent,
            preset["name"],
            preset["subtitle"],
            width=600,
            icon="rocket" if preset["id"] == "competitive" else "shield",
            accent=accent,
        )
        self.preset = preset
        ids = preset.get("ids", [])
        high = sum(1 for i in ids if (get_tweak(i) or {}).get("impact") == "high")
        reboot = sum(1 for i in ids if (get_tweak(i) or {}).get("reboot"))
        one_shots = sum(1 for i in ids if (get_tweak(i) or {}).get("one_shot"))

        stats = QHBoxLayout()
        stats.setSpacing(8)
        for value, label in [(str(len(ids)), "optimizations"), (str(high), "high impact"), (str(reboot), "need reboot"), (str(one_shots), "one-shot")]:
            tile = QFrame()
            tile.setStyleSheet(
                "QFrame { background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08);"
                " border-radius: 10px; }"
            )
            tl = QVBoxLayout(tile)
            tl.setContentsMargins(12, 8, 12, 8)
            tl.setSpacing(0)
            v = QLabel(value)
            v.setStyleSheet(f"color: {theme.TEXT}; font-size: 17px; font-weight: 600; border: none;")
            l = QLabel(label)
            l.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px; border: none;")
            tl.addWidget(v)
            tl.addWidget(l)
            stats.addWidget(tile, 1)
        self.content.addLayout(stats)

        desc = QLabel(preset["description"])
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px;")
        self.content.addWidget(desc)
        self.content.addWidget(
            _box(
                "A Windows System Restore point will be created before the first change. "
                "You can undo everything later with Revert All.",
                theme.SUCCESS,
                "0.06",
            )
        )

        self.content.addWidget(_section_label(f"Included tweaks ({len(ids)})"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedHeight(172)
        scroll.setStyleSheet("QScrollArea { background: rgba(0,0,0,0.18); border: 1px solid rgba(255,255,255,0.07); border-radius: 10px; }")
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(12, 9, 12, 9)
        il.setSpacing(4)
        for tid in ids:
            t = get_tweak(tid)
            if not t:
                continue
            row = QHBoxLayout()
            dot = QLabel()
            colors = {"high": theme.HIGH, "medium": theme.MEDIUM, "low": theme.LOW}
            dot.setStyleSheet(
                f"background: {colors.get(t['impact'], theme.TEXT_DIM)};"
                " border-radius: 2px;"
            )
            dot.setFixedSize(6, 6)
            row.addWidget(dot)
            label = QLabel(t["name"])
            label.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 11px; border: none;")
            row.addWidget(label)
            row.addStretch(1)
            il.addLayout(row)
        il.addStretch(1)
        scroll.setWidget(inner)
        self.content.addWidget(scroll)

        self.footer.addStretch(1)
        cancel = self.add_button("Cancel")
        cancel.clicked.connect(self.reject)
        if not licensed:
            btn = self.add_button("Activate key to unlock", "primary")
            btn.clicked.connect(self._license)
        else:
            btn = self.add_button("Apply preset", "primary")
            btn.clicked.connect(self._apply)

    def _apply(self) -> None:
        self.action = "apply"
        self.accept()

    def _license(self) -> None:
        self.action = "license"
        self.accept()


class RevertAllDialog(GlassDialog):
    def __init__(self, parent, entries: list[dict]):
        super().__init__(
            parent,
            "Revert all optimizations?",
            "Restore every snapshotted setting to its previous state",
            width=560,
            icon="refresh",
            accent=theme.WARNING,
        )
        count = len(entries)
        self.content.addWidget(
            _box(
                f"{count} optimisation{'s' if count != 1 else ''} will be reverted in reverse order. "
                "Registry values, service start types, DNS servers and power plans are restored from the snapshots "
                "captured when they were applied.",
                theme.WARNING,
                "0.07",
            )
        )
        list_box = QFrame()
        list_box.setStyleSheet(
            "QFrame { background: rgba(0,0,0,0.18); border: 1px solid rgba(255,255,255,0.07); border-radius: 10px; }"
        )
        lb = QVBoxLayout(list_box)
        lb.setContentsMargins(14, 10, 14, 10)
        for tid, entry in entries[:10]:
            t = get_tweak(tid)
            if not t:
                continue
            label = QLabel("•  " + t["name"])
            label.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 11px; border: none;")
            lb.addWidget(label)
        if count > 10:
            more = QLabel(f"and {count - 10} more")
            more.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px; border: none;")
            lb.addWidget(more)
        self.content.addWidget(list_box)
        note = QLabel(
            "Your existing System Restore points are not deleted. Open System Restore from the Activity page for a full rollback."
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        self.content.addWidget(note)

        self.footer.addStretch(1)
        cancel = self.add_button("Keep my settings")
        cancel.clicked.connect(self.reject)
        revert = self.add_button("Revert everything", "danger")
        revert.clicked.connect(self._revert)

    def _revert(self) -> None:
        self.action = "revert"
        self.accept()


class ConfirmDialog(GlassDialog):
    def __init__(self, parent, title: str, subtitle: str, body: str, confirm_text: str, accent: str = theme.ACCENT, icon: str = "info"):
        super().__init__(parent, title, subtitle, width=500, icon=icon, accent=accent)
        text = QLabel(body)
        text.setWordWrap(True)
        text.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px;")
        self.content.addWidget(text)
        self.footer.addStretch(1)
        cancel = self.add_button("Cancel")
        cancel.clicked.connect(self.reject)
        ok = self.add_button(confirm_text, "primary")
        ok.clicked.connect(self._ok)

    def _ok(self) -> None:
        self.action = "apply"
        self.accept()


class ProgressDialog(GlassDialog):
    """Non-blocking progress surface used while presets / revert-all run."""

    def __init__(
        self,
        parent,
        title: str,
        subtitle: str,
        icon: str = "rocket",
        accent: str = theme.ACCENT,
    ):
        super().__init__(parent, title, subtitle, width=560, icon=icon, accent=accent)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(9)
        self.content.addWidget(self.progress)

        self.detail = QLabel("Starting…")
        self.detail.setWordWrap(True)
        self.detail.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 11px;")
        self.content.addWidget(self.detail)

        note = QLabel(
            "You can hide this panel — the optimisation keeps running and the result "
            "will appear in the activity log."
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        self.content.addWidget(note)

        self.footer.addStretch(1)
        hide = self.add_button("Hide panel", "ghost")
        hide.clicked.connect(self.reject)

    def set_progress(self, index: int, total: int, label: str) -> None:
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(max(0, min(index, total)))
        self.detail.setText(label)

    def set_indeterminate(self, label: str) -> None:
        self.progress.setRange(0, 0)
        self.detail.setText(label)

    def set_detail(self, label: str) -> None:
        self.detail.setText(label)
