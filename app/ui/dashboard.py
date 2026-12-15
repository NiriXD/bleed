"""Dashboard: presets, live snapshot, quick maintenance and category browser."""
from __future__ import annotations

import os
import platform
from datetime import datetime

import psutil
from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPen
from PyQt6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..benchmark import BenchmarkJob
from ..monitor import gpu_name
from ..tweaks_database import CATEGORIES, PRESETS, TWEAKS, impact_counts
from .common import CategoryTile, HintBox, Panel, PresetTile, ScrollPage, StatTile
from .effects import open_url
from .icons import icon_for_label, paint_icon_centered
from .widgets import IconButton, SearchField


def _short_time(value: str | None) -> str:
    if not value:
        return "No checkpoint yet"
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.strftime("%d %b · %H:%M")
    except Exception:
        return str(value)


def _pc_name() -> str:
    try:
        return os.environ.get("COMPUTERNAME") or platform.node() or "This PC"
    except Exception:
        return "This PC"


def _os_label() -> str:
    try:
        build = platform.version().split(".")[-1]
        return f"Windows {platform.release()} · build {build}"
    except Exception:
        return platform.system() or "Windows"


def _cpu_label() -> str:
    """Friendly marketing name (Intel Core i3-6006U) from the registry.

    ``PROCESSOR_IDENTIFIER`` only exposes the boring family/model/stepping
    string; Windows stores the clean brand name in ProcessorNameString.
    """
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        ) as key:
            name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
        name = str(name).strip()
        if name:
            return name
    except Exception:
        pass
    try:
        return (
            os.environ.get("PROCESSOR_IDENTIFIER")
            or platform.processor()
            or "Unknown processor"
        ).strip()
    except Exception:
        return "Unknown processor"


def _gpu_label() -> str:
    try:
        name = (gpu_name() or "").strip()
        return name if name and name.upper() != "GPU" else "Not detected"
    except Exception:
        return "Not detected"


def _memory_label() -> tuple[str, float]:
    try:
        mem = psutil.virtual_memory()
        used = mem.used / (1024**3)
        total = mem.total / (1024**3)
        return f"{used:.1f} / {total:.1f} GB  ·  {mem.percent:.0f}%", mem.percent
    except Exception:
        return "—", 0.0


def _disk_label() -> str:
    try:
        root = (os.environ.get("SystemDrive") or "C:") + "\\"
        disk = psutil.disk_usage(root)
        return f"{disk.percent:.0f}% used  ·  {disk.free / (1024**3):.1f} GB free"
    except Exception:
        return "—"


class InfoRow(QWidget):
    def __init__(self, label: str, value: str = "—", parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        name = QLabel(label)
        name.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        name.setFixedWidth(94)
        self._raw = value or "—"
        self.value = QLabel(value)
        self.value.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 11px;")
        self.value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.value.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row.addWidget(name)
        row.addWidget(self.value, 1)

    def set_value(self, value: str, tooltip: str = "") -> None:
        self._raw = value or "—"
        metrics = self.value.fontMetrics()
        self.value.setText(metrics.elidedText(self._raw, Qt.TextElideMode.ElideRight, 320))
        self.value.setToolTip(tooltip or self._raw)

    def raw(self) -> str:
        return self._raw


class QuickButton(QAbstractButton):
    """Maintenance row with a hand-painted icon and label on one baseline.

    A QPushButton's icon/text layout is managed by the style engine and drifts
    by a pixel between rows. Painting the shared 16px icon box and the text in
    the same 36px band guarantees they line up everywhere.
    """

    ICON_BOX = 16
    LEFT_PAD = 13
    GAP = 9

    def __init__(self, text: str, icon: str, accent: str, parent=None):
        super().__init__(parent)
        self._label = text
        self._icon = icon
        self._accent = QColor(accent)
        self._hover = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(38)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(text)
        self.setText(text)

    def enterEvent(self, event):  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, max(1.0, self.width() - 1.0), max(1.0, self.height() - 1.0))
        accent = self._accent
        if self._hover:
            fill = QColor(accent)
            fill.setAlphaF(0.10)
            border = QColor(accent)
            border.setAlphaF(0.28)
        else:
            fill = QColor(255, 255, 255, 9)
            border = QColor(255, 255, 255, 18)
        p.setBrush(fill)
        p.setPen(QPen(border, 1.0))
        p.drawRoundedRect(rect, 9, 9)

        icon_rect = QRectF(
            rect.x() + self.LEFT_PAD,
            rect.y(),
            self.ICON_BOX,
            rect.height(),
        )
        paint_icon_centered(p, self._icon, accent.name(), 15, icon_rect)

        text_x = self.LEFT_PAD + self.ICON_BOX + self.GAP
        p.setFont(theme.ui_font(12, 500))
        p.setPen(QColor(theme.TEXT if self._hover else theme.TEXT_DIM))
        p.drawText(
            QRectF(text_x, rect.y(), max(1.0, rect.width() - text_x - 10), rect.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._label,
        )
        p.end()


class LabMetric(QWidget):
    """Compact value + hint used in the Latency & FPS lab."""

    def __init__(self, label: str, hint: str, value: str = "—", parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        cap = QLabel(label)
        cap.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600;")
        layout.addWidget(cap)
        self.value = QLabel(value)
        self.value.setStyleSheet(f"color: {theme.TEXT}; font-size: 19px; font-weight: 600;")
        layout.addWidget(self.value)
        sub = QLabel(hint)
        sub.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        layout.addWidget(sub)

    def set_value(self, value: str) -> None:
        self.value.setText(value)


class DashboardPage(ScrollPage):
    preset_requested = pyqtSignal(str)
    category_selected = pyqtSignal(str)
    nav_requested = pyqtSignal(str)
    quick_action = pyqtSignal(str)
    search_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent, margins=(30, 26, 30, 36))
        self._applied = 0
        self._detected = 0
        self._licensed = False
        self._specs_collapsed = False
        self._copy_timer = QTimer(self)
        self._copy_timer.setSingleShot(True)
        self._copy_timer.timeout.connect(self._reset_copy_btn)
        self._bench_copy_timer = QTimer(self)
        self._bench_copy_timer.setSingleShot(True)
        self._bench_copy_timer.timeout.connect(self._reset_bench_copy_btn)
        self._last_bench: dict | None = None
        self._prev_bench: dict | None = None
        self._last_boost_summary: str = ""
        counts = impact_counts()

        # ---- header ------------------------------------------------------
        header = QHBoxLayout()
        header.setSpacing(12)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.title = QLabel("Performance dashboard")
        self.title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 24px; font-weight: 600; letter-spacing: -0.3px;"
        )
        subtitle = QLabel(
            f"{_pc_name()} · {len(TWEAKS)} reversible optimisations across "
            f"{len(CATEGORIES)} performance domains"
        )
        subtitle.setWordWrap(True)
        subtitle.setMinimumWidth(0)
        subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        subtitle.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px;")
        title_col.addWidget(self.title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        self.search = SearchField("Search optimizations…")
        self.search.textChanged.connect(self._on_search)
        header.addWidget(self.search, 0, Qt.AlignmentFlag.AlignVCenter)

        browse = QPushButton("Browse all tweaks")
        browse.setProperty("variant", "ghost")
        browse.setCursor(Qt.CursorShape.PointingHandCursor)
        browse.setFixedHeight(36)
        browse.clicked.connect(lambda: self.nav_requested.emit("all"))
        header.addWidget(browse, 0, Qt.AlignmentFlag.AlignVCenter)
        self.layout.addLayout(header)

        # ---- update banner (hidden until the release check finds a newer build)
        banner_fill = QColor(229, 72, 77, 20)
        banner_border = QColor(229, 72, 77, 56)
        self.update_banner = Panel(fill=banner_fill, border=banner_border, radius=10)
        banner_row = QHBoxLayout(self.update_banner)
        banner_row.setContentsMargins(12, 8, 8, 8)
        banner_row.setSpacing(10)
        banner_icon = QLabel()
        banner_icon.setPixmap(icon_for_label("rocket", theme.ACCENT, 15))
        banner_icon.setFixedSize(17, 17)
        banner_row.addWidget(banner_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self.banner_text = QLabel("")
        self.banner_text.setWordWrap(True)
        self.banner_text.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 11px; background: transparent; border: none;"
        )
        banner_row.addWidget(self.banner_text, 1)
        self.banner_open = QPushButton("See release")
        self.banner_open.setProperty("variant", "link")
        self.banner_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.banner_open.clicked.connect(self._open_update)
        banner_row.addWidget(self.banner_open, 0, Qt.AlignmentFlag.AlignVCenter)
        self.banner_close = IconButton("x", 24, 12, theme.TEXT_FAINT, self.update_banner, "Dismiss")
        self.banner_close.clicked.connect(self.hide_update_banner)
        banner_row.addWidget(self.banner_close, 0, Qt.AlignmentFlag.AlignVCenter)
        self.update_banner.hide()
        self._update_info: dict | None = None
        self.layout.addWidget(self.update_banner)

        # ---- safe quick boost (beginner banner) --------------------------
        boost_fill = QColor(79, 168, 112, 16)
        boost_border = QColor(79, 168, 112, 42)
        boost_accent = QColor(79, 168, 112, 150)
        boost_banner = Panel(
            fill=boost_fill, border=boost_border, radius=12,
            accent=boost_accent, accent_width=2.0,
        )
        boost_row = QHBoxLayout(boost_banner)
        boost_row.setContentsMargins(20, 16, 16, 16)
        boost_row.setSpacing(16)
        boost_icon = QLabel()
        boost_icon.setPixmap(icon_for_label("shield", theme.SUCCESS, 18))
        boost_icon.setFixedSize(20, 20)
        boost_row.addWidget(boost_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        boost_col = QVBoxLayout()
        boost_col.setSpacing(3)
        boost_title = QLabel("New here? Start with Safe Quick Boost")
        boost_title.setStyleSheet(f"color: {theme.TEXT}; font-size: 14px; font-weight: 600;")
        boost_col.addWidget(boost_title)
        boost_desc = QLabel(
            "A hand-picked set of low-risk, reversible tweaks that make Windows feel faster — "
            "no technical knowledge needed. Every change is snapshotted first."
        )
        boost_desc.setWordWrap(True)
        boost_desc.setMinimumWidth(0)
        boost_desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        boost_desc.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 11px;")
        boost_col.addWidget(boost_desc)
        boost_row.addLayout(boost_col, 1)
        boost_btn = QPushButton("Apply Safe Quick Boost")
        boost_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        boost_btn.setFixedHeight(34)
        boost_btn.setStyleSheet(
            "QPushButton { background: rgba(79,168,112,0.16); border: 1px solid rgba(79,168,112,0.38);"
            " border-radius: 9px; color: #B7E8CC; font-size: 12px; font-weight: 600; padding: 0 14px; }"
            "QPushButton:hover { background: rgba(79,168,112,0.26); }"
        )
        boost_btn.clicked.connect(lambda: self.preset_requested.emit("beginner"))
        boost_row.addWidget(boost_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        boost_note = QLabel("free · reversible")
        boost_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        boost_note.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        boost_row.addWidget(boost_note, 0, Qt.AlignmentFlag.AlignVCenter)
        self.layout.addWidget(boost_banner)

        # ---- hero --------------------------------------------------------
        accent = QColor(theme.ACCENT)
        accent.setAlphaF(0.55)
        hero = Panel(
            fill=QColor("#121216"),
            border=QColor(255, 255, 255, 20),
            radius=12,
            accent=accent,
            accent_width=2.0,
        )
        hero_row = QHBoxLayout(hero)
        hero_row.setContentsMargins(24, 20, 22, 20)
        hero_row.setSpacing(20)

        hcol = QVBoxLayout()
        hcol.setSpacing(4)
        eyebrow = QLabel("Recommended")
        eyebrow.setStyleSheet(
            f"color: {theme.ACCENT}; font-size: 11px; font-weight: 600;"
        )
        hcol.addWidget(eyebrow)
        htitle = QLabel("Tune once. Play faster.")
        htitle.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 22px; font-weight: 600; letter-spacing: -0.3px;"
        )
        hcol.addWidget(htitle)
        hdesc = QLabel(
            "Safe Balanced applies only well-tested tweaks. Every change is snapshotted "
            "and can be undone with one click."
        )
        hdesc.setWordWrap(True)
        hdesc.setMinimumWidth(0)
        hdesc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        hdesc.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 11px;")
        hdesc.setMaximumWidth(560)
        hcol.addWidget(hdesc)
        hero_row.addLayout(hcol, 1)

        hbtns = QVBoxLayout()
        hbtns.setSpacing(7)
        apply_safe = QPushButton("Apply Safe Balanced")
        apply_safe.setProperty("variant", "primary")
        apply_safe.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_safe.setMinimumHeight(36)
        apply_safe.setMinimumWidth(178)
        apply_safe.clicked.connect(lambda: self.preset_requested.emit("safe"))
        hbtns.addWidget(apply_safe)
        safety = QLabel("Restore point created automatically")
        safety.setAlignment(Qt.AlignmentFlag.AlignCenter)
        safety.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        hbtns.addWidget(safety)
        hero_row.addLayout(hbtns)
        self.layout.addWidget(hero)

        # ---- stats -------------------------------------------------------
        stats = QHBoxLayout()
        stats.setSpacing(14)
        self.stat_applied = StatTile("Active fixes", "0", f"of {len(TWEAKS)} available", "bolt", theme.ACCENT)
        self.stat_high = StatTile("High impact", str(counts["high"]), "latency & FPS", "gauge", theme.HIGH)
        self.stat_license = StatTile("Licence", "Free", "free mode · key unlocks all", "key", theme.SUCCESS)
        self.stat_safety = StatTile("Safety", "On", "restore points + revert all", "shield", theme.INFO)
        for tile in (self.stat_applied, self.stat_high, self.stat_license, self.stat_safety):
            stats.addWidget(tile, 1)
        self.layout.addLayout(stats)

        # ---- latency & fps lab -------------------------------------------
        lab = Panel()
        lab_row = QHBoxLayout(lab)
        lab_row.setContentsMargins(18, 14, 16, 14)
        lab_row.setSpacing(22)
        lab_col = QVBoxLayout()
        lab_col.setSpacing(2)
        lab_title = QLabel("Latency & FPS lab")
        lab_title.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px; font-weight: 600;")
        lab_col.addWidget(lab_title)
        lab_desc = QLabel(
            "In-process benchmark: timer resolution, frame pacing and CPU throughput. "
            "Run it before applying tweaks, then again after, to compare your numbers."
        )
        lab_desc.setWordWrap(True)
        lab_desc.setMinimumWidth(0)
        lab_desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lab_desc.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        lab_col.addWidget(lab_desc)
        lab_row.addLayout(lab_col, 1)

        self.lab_timer = LabMetric("Timer resolution", "0.5 ms = boosted")
        self.lab_frame = LabMetric("Frame pacing", "avg ms at 60 Hz")
        self.lab_jitter = LabMetric("Frame jitter", "max spread ms")
        self.lab_cpu = LabMetric("CPU score", "higher = faster")
        for metric in (self.lab_timer, self.lab_frame, self.lab_jitter, self.lab_cpu):
            lab_row.addWidget(metric, 0, Qt.AlignmentFlag.AlignVCenter)

        self.bench_btn = QPushButton("Run benchmark")
        self.bench_btn.setProperty("variant", "ghost")
        self.bench_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bench_btn.setFixedHeight(34)
        self.bench_btn.setMinimumWidth(130)
        self.bench_btn.clicked.connect(self._run_benchmark)
        lab_row.addWidget(self.bench_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.copy_bench_btn = QPushButton("Copy Discord Result")
        self.copy_bench_btn.setProperty("variant", "ghost")
        self.copy_bench_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_bench_btn.setFixedHeight(34)
        self.copy_bench_btn.setMinimumWidth(150)
        self.copy_bench_btn.setToolTip("Copy a plain-text before/after summary for Discord")
        self.copy_bench_btn.clicked.connect(self._copy_benchmark_result)
        lab_row.addWidget(self.copy_bench_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.layout.addWidget(lab)

        # post-boost summary + star milestone nudge
        self.boost_summary_card = Panel()
        bs = QHBoxLayout(self.boost_summary_card)
        bs.setContentsMargins(16, 10, 16, 10)
        bs.setSpacing(12)
        self.boost_summary_label = QLabel("")
        self.boost_summary_label.setWordWrap(True)
        self.boost_summary_label.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 11px;")
        bs.addWidget(self.boost_summary_label, 1)
        self.copy_boost_btn = QPushButton("Copy Discord Result")
        self.copy_boost_btn.setProperty("variant", "ghost")
        self.copy_boost_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_boost_btn.setFixedHeight(30)
        self.copy_boost_btn.clicked.connect(self._copy_benchmark_result)
        bs.addWidget(self.copy_boost_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.boost_summary_card.setVisible(False)
        self.layout.addWidget(self.boost_summary_card)

        star_row = QHBoxLayout()
        star_row.setContentsMargins(4, 2, 4, 0)
        star_row.addStretch(1)
        self.star_milestone_link = QPushButton(
            "Like the boost? Star NiriXD/bleed on GitHub to help unlock the 50-Star Crosshair Overlay."
        )
        self.star_milestone_link.setProperty("variant", "link")
        self.star_milestone_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.star_milestone_link.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 10px; text-align: left; padding: 0; background: transparent; border: none;"
        )
        self.star_milestone_link.clicked.connect(
            lambda: open_url("https://github.com/NiriXD/bleed")
        )
        star_row.addWidget(self.star_milestone_link)
        self.layout.addLayout(star_row)

        # ---- presets -----------------------------------------------------
        preset_head = QHBoxLayout()
        plabel = QLabel("One-click profiles")
        plabel.setStyleSheet(f"color: {theme.TEXT}; font-size: 14px; font-weight: 600;")
        preset_head.addWidget(plabel)
        preset_head.addStretch(1)
        phint = QLabel("presets are key-gated in free mode")
        phint.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        preset_head.addWidget(phint)
        self.layout.addLayout(preset_head)

        presets = QHBoxLayout()
        presets.setSpacing(14)
        safe = PRESETS["safe"]
        comp = PRESETS["competitive"]
        self.preset_safe = PresetTile("safe", safe["name"], "Stability first · conservative", theme.ACCENT, "shield")
        self.preset_safe.clicked.connect(lambda: self.preset_requested.emit("safe"))
        self.preset_comp = PresetTile(
            "competitive", comp["name"], "Lowest latency · all tweaks", theme.ACCENT_2, "rocket"
        )
        self.preset_comp.clicked.connect(lambda: self.preset_requested.emit("competitive"))
        self.preset_revert = PresetTile(
            "revert", "Revert to Default", "Undo every Bleed change", theme.WARNING, "refresh"
        )
        self.preset_revert.clicked.connect(lambda: self.preset_requested.emit("revert"))
        for tile in (self.preset_safe, self.preset_comp, self.preset_revert):
            presets.addWidget(tile, 1)
        self.layout.addLayout(presets)

        # ---- two-column details ------------------------------------------
        columns = QHBoxLayout()
        columns.setSpacing(16)

        snapshot = Panel()
        snap_layout = QVBoxLayout(snapshot)
        snap_layout.setContentsMargins(18, 15, 18, 15)
        snap_layout.setSpacing(9)
        snap_head = QHBoxLayout()
        snap_head.setSpacing(7)
        snap_title = QLabel("This PC")
        snap_title.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px; font-weight: 600;")
        snap_head.addWidget(snap_title)
        snap_head.addStretch(1)
        self.ram_badge = QLabel("—")
        self.ram_badge.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        snap_head.addWidget(self.ram_badge)

        self.copy_btn = QPushButton("Copy specs")
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.setFixedSize(102, 24)
        self.copy_btn.setIcon(QIcon(icon_for_label("copy", theme.TEXT_FAINT, 12)))
        self.copy_btn.setIconSize(QSize(12, 12))
        self.copy_btn.setStyleSheet(
            f"QPushButton {{ color: {theme.TEXT_DIM}; background: transparent;"
            " border: 1px solid rgba(255,255,255,0.09); border-radius: 7px;"
            " padding: 0 8px; font-size: 10px; font-weight: 500; }"
            "QPushButton:hover { color: #ECECEF; background: rgba(255,255,255,0.06);"
            " border-color: rgba(255,255,255,0.16); }"
        )
        self.copy_btn.clicked.connect(self._copy_specs)
        snap_head.addWidget(self.copy_btn)

        self.card_toggle = IconButton(
            "chevron-up", 24, 12, theme.TEXT_FAINT, self, "Collapse system details"
        )
        self.card_toggle.clicked.connect(self._toggle_specs)
        snap_head.addWidget(self.card_toggle)
        snap_layout.addLayout(snap_head)

        self.spec_rows = QWidget()
        rows_layout = QVBoxLayout(self.spec_rows)
        rows_layout.setContentsMargins(0, 2, 0, 0)
        rows_layout.setSpacing(9)
        self.row_os = InfoRow("System")
        self.row_cpu = InfoRow("Processor")
        self.row_gpu = InfoRow("Graphics")
        self.row_ram = InfoRow("Memory")
        self.row_disk = InfoRow("System drive")
        self.row_uptime = InfoRow("Uptime")
        for row in (self.row_os, self.row_cpu, self.row_gpu, self.row_ram, self.row_disk, self.row_uptime):
            rows_layout.addWidget(row)
        snap_layout.addWidget(self.spec_rows)

        mem_text, mem_pct = _memory_label()
        self.row_os.set_value(_os_label())
        self.row_cpu.set_value(_cpu_label())
        self.row_gpu.set_value(_gpu_label())
        self.row_ram.set_value(mem_text)
        self.row_disk.set_value(_disk_label())
        self.row_uptime.set_value(self._uptime())
        self.ram_badge.setText(f"{mem_pct:.0f}% used" if mem_text != "—" else "—")
        columns.addWidget(snapshot, 3)

        quick = Panel()
        quick_layout = QVBoxLayout(quick)
        quick_layout.setContentsMargins(18, 15, 18, 15)
        quick_layout.setSpacing(8)
        quick_head = QHBoxLayout()
        qtitle = QLabel("Quick maintenance")
        qtitle.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px; font-weight: 600;")
        quick_head.addWidget(qtitle)
        quick_head.addStretch(1)
        self.last_clean_label = QLabel("Never run")
        self.last_clean_label.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        quick_head.addWidget(self.last_clean_label)
        quick_layout.addLayout(quick_head)

        qdesc = QLabel("Housekeeping actions that do not change system settings.")
        qdesc.setWordWrap(True)
        qdesc.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        quick_layout.addWidget(qdesc)

        self.quick_temp = QuickButton("Clean temporary files", "trash", theme.SUCCESS)
        self.quick_temp.clicked.connect(lambda: self.quick_action.emit("temp_clean"))
        self.quick_shader = QuickButton("Clear GPU shader cache", "gpu", theme.INFO)
        self.quick_shader.clicked.connect(lambda: self.quick_action.emit("shader_cache_clean"))
        self.quick_standby = QuickButton("Purge standby memory", "memory", theme.ACCENT)
        self.quick_standby.clicked.connect(lambda: self.quick_action.emit("standby_purge"))
        self.quick_restore = QuickButton("Create a restore point", "shield", theme.WARNING)
        self.quick_restore.clicked.connect(lambda: self.quick_action.emit("restore_point"))
        for button in (self.quick_temp, self.quick_shader, self.quick_standby, self.quick_restore):
            quick_layout.addWidget(button)
        quick_layout.addStretch(1)
        columns.addWidget(quick, 2)
        self.layout.addLayout(columns)

        # ---- categories --------------------------------------------------
        cat_head = QHBoxLayout()
        cat_label = QLabel("Browse by domain")
        cat_label.setStyleSheet(f"color: {theme.TEXT}; font-size: 14px; font-weight: 600;")
        cat_head.addWidget(cat_label)
        cat_head.addStretch(1)
        all_link = QPushButton("View all 50 tweaks")
        all_link.setProperty("variant", "link")
        all_link.setCursor(Qt.CursorShape.PointingHandCursor)
        all_link.clicked.connect(lambda: self.nav_requested.emit("all"))
        cat_head.addWidget(all_link)
        self.layout.addLayout(cat_head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(16)
        for index, cat in enumerate(CATEGORIES):
            count = sum(1 for t in TWEAKS if t["category"] == cat["id"])
            tile = CategoryTile(cat, count)
            tile.clicked.connect(lambda _=False, cid=cat["id"]: self.category_selected.emit(cid))
            grid.addWidget(tile, index // 3, index % 3)
        for col in range(3):
            grid.setColumnStretch(col, 1)
        self.layout.addLayout(grid)

        self.layout.addWidget(
            HintBox(
                "Bleed never deletes personal files. Maintenance actions only touch temp folders, "
                "shader caches and the standby memory list.",
                theme.SUCCESS,
                icon="shield",
            )
        )
        self.layout.addStretch(1)

    # -- helpers ----------------------------------------------------------
    @staticmethod
    def _uptime() -> str:
        try:
            seconds = int(datetime.now().timestamp() - psutil.boot_time())
            days, rem = divmod(max(0, seconds), 86400)
            hours, rem = divmod(rem, 3600)
            minutes = rem // 60
            if days:
                return f"{days}d {hours}h"
            return f"{hours}h {minutes}m"
        except Exception:
            return "—"

    def _specs_text(self) -> str:
        return "\n".join(
            (
                "Bleed — This PC",
                f"System: {self.row_os.raw()}",
                f"Processor: {self.row_cpu.raw()}",
                f"Graphics: {self.row_gpu.raw()}",
                f"Memory: {self.row_ram.raw()}",
                f"System drive: {self.row_disk.raw()}",
                f"Uptime: {self.row_uptime.raw()}",
            )
        )

    def _set_copy_visual(self, copied: bool) -> None:
        self.copy_btn.setText("Copied!" if copied else "Copy specs")
        color = theme.SUCCESS if copied else theme.TEXT_FAINT
        icon = "check" if copied else "copy"
        self.copy_btn.setIcon(QIcon(icon_for_label(icon, color, 12)))
        if copied:
            self.copy_btn.setStyleSheet(
                "QPushButton { color: #9FD9B6; background: rgba(79,168,112,0.10);"
                " border: 1px solid rgba(79,168,112,0.26); border-radius: 7px;"
                " padding: 0 8px; font-size: 10px; font-weight: 600; }"
            )
        else:
            self.copy_btn.setStyleSheet(
                f"QPushButton {{ color: {theme.TEXT_DIM}; background: transparent;"
                " border: 1px solid rgba(255,255,255,0.09); border-radius: 7px;"
                " padding: 0 8px; font-size: 10px; font-weight: 500; }"
                "QPushButton:hover { color: #ECECEF; background: rgba(255,255,255,0.06);"
                " border-color: rgba(255,255,255,0.16); }"
            )

    def _copy_specs(self) -> None:
        try:
            QGuiApplication.clipboard().setText(self._specs_text())
        except Exception:
            return
        self._set_copy_visual(True)
        self._copy_timer.start(1400)

    def _reset_copy_btn(self) -> None:
        self._set_copy_visual(False)

    def _toggle_specs(self) -> None:
        self._specs_collapsed = not self._specs_collapsed
        expanded = not self._specs_collapsed
        self.spec_rows.setVisible(expanded)
        self.copy_btn.setVisible(expanded)
        self.card_toggle.set_icon("chevron-up" if expanded else "chevron-down")
        self.card_toggle.setToolTip(
            "Collapse system details" if expanded else "Expand system details"
        )

    def _on_search(self, text: str) -> None:
        if text.strip():
            self.search_requested.emit(text)
            self.search.edit.clear()

    # -- public API -------------------------------------------------------
    def set_counts(
        self,
        applied: int,
        detected: int,
        licensed: bool,
        license_hint: str,
        auto_restore: bool,
    ) -> None:
        self._applied = applied
        self._detected = detected
        self._licensed = licensed
        self.stat_applied.set_value(str(applied), f"of {len(TWEAKS)} available")
        self.stat_license.set_value("Pro" if licensed else "Free", license_hint)
        self.stat_safety.set_value("On" if auto_restore else "Manual", "restore points + revert all")
        self.stat_high.set_value(
            str(impact_counts()["high"]),
            "all unlocked" if licensed else "key unlocks high impact",
        )
        self.preset_safe.set_locked(not licensed)
        self.preset_comp.set_locked(not licensed)
        self.title.setText("Performance dashboard")

    def set_license(self, licensed: bool, hint: str) -> None:
        self._licensed = licensed
        self.stat_license.set_value("Pro" if licensed else "Free", hint)
        self.preset_safe.set_locked(not licensed)
        self.preset_comp.set_locked(not licensed)

    def set_gpu_name(self, name: str) -> None:
        name = (name or "").strip()
        if name and name.upper() != "GPU":
            self.row_gpu.set_value(name)

    def set_metrics(self, stats: dict) -> None:
        try:
            used = float(stats.get("ram_used", 0.0) or 0.0)
            total = float(stats.get("ram_total", 0.0) or 0.0)
            pct = float(stats.get("ram", 0.0) or 0.0)
            if total > 0:
                self.row_ram.set_value(f"{used:.1f} / {total:.1f} GB  ·  {pct:.0f}%")
                self.ram_badge.setText(f"{pct:.0f}% used")
            disk_pct = float(stats.get("disk", 0.0) or 0.0)
            disk_free = float(stats.get("disk_free", 0.0) or 0.0)
            if disk_pct > 0 or disk_free > 0:
                self.row_disk.set_value(
                    f"{disk_pct:.0f}% used  ·  {disk_free:.1f} GB free"
                )
            self.row_uptime.set_value(self._uptime())
        except Exception:
            pass

    def set_maintenance_last(self, value: str | None) -> None:
        """Show the real last-cleaned timestamp (or 'Never run' on fresh installs)."""
        if value:
            self.last_clean_label.setText(f"Last run · {_short_time(value)}")
            self.last_clean_label.setToolTip(str(value))
        else:
            self.last_clean_label.setText("Never run")
            self.last_clean_label.setToolTip("Run a maintenance action to record a timestamp.")

    # -- benchmark ----------------------------------------------------------
    def _run_benchmark(self) -> None:
        if getattr(self, "_bench_job", None) and self._bench_job.isRunning():
            return
        self.bench_btn.setEnabled(False)
        self.bench_btn.setText("Measuring…")
        job = BenchmarkJob(self)
        job.finished_bench.connect(self._on_benchmark)
        job.finished.connect(self._bench_finished)
        self._bench_job = job
        job.start()

    def _bench_finished(self) -> None:
        job = self._bench_job
        self._bench_job = None
        if job is not None:
            job.deleteLater()

    def _on_benchmark(self, result: dict) -> None:
        self.bench_btn.setEnabled(True)
        self.bench_btn.setText("Run benchmark")
        if not result.get("ok"):
            self.lab_timer.set_value("N/A")
            self.lab_frame.set_value("N/A")
            self.lab_jitter.set_value("N/A")
            self.lab_cpu.set_value("N/A")
            return
        if self._last_bench and self._last_bench.get("ok"):
            self._prev_bench = dict(self._last_bench)
        self._last_bench = dict(result)
        self.lab_timer.set_value(f"{result['timer_ms']:.1f} ms")
        self.lab_frame.set_value(f"{result['frame_ms']:.1f} ms")
        self.lab_jitter.set_value(f"{result['jitter_ms']:.2f} ms")
        self.lab_cpu.set_value(str(result["cpu_score"]))
    def _copy_benchmark_result(self) -> None:
        text = self._build_benchmark_summary()
        QGuiApplication.clipboard().setText(text)
        # feedback on whichever button exists
        sender = self.sender()
        btn = sender if isinstance(sender, QPushButton) else self.copy_bench_btn
        try:
            btn.setText("Copied!")
        except Exception:
            pass
        self._bench_copy_timer.start(1400)

    def _reset_bench_copy_btn(self) -> None:
        try:
            self.copy_bench_btn.setText("Copy Discord Result")
        except Exception:
            pass
        try:
            self.copy_boost_btn.setText("Copy Discord Result")
        except Exception:
            pass

    def _build_benchmark_summary(self) -> str:
        lines = ["Bleed - Latency & Frame Pacing Lab result"]
        cur = self._last_bench if self._last_bench and self._last_bench.get("ok") else None
        prev = self._prev_bench if self._prev_bench and self._prev_bench.get("ok") else None
        if cur and prev:
            lines.append(f"Timer resolution: {prev['timer_ms']:.2f} ms -> {cur['timer_ms']:.2f} ms")
            jitter_delta = prev["jitter_ms"] - cur["jitter_ms"]
            lines.append(
                f"Frame jitter: {prev['jitter_ms']:.2f} ms -> {cur['jitter_ms']:.2f} ms (improvement {jitter_delta:+.2f} ms)"
            )
            lines.append(f"Frame pacing (avg): {prev['frame_ms']:.2f} ms -> {cur['frame_ms']:.2f} ms")
            lines.append(f"CPU score: {prev['cpu_score']} -> {cur['cpu_score']}")
        elif cur:
            lines.append(f"Timer resolution: {cur['timer_ms']:.2f} ms")
            lines.append(f"Frame jitter: {cur['jitter_ms']:.2f} ms")
            lines.append(f"Frame pacing (avg): {cur['frame_ms']:.2f} ms (60 Hz target)")
            lines.append(f"CPU score: {cur['cpu_score']}")
            lines.append("Tip: run before and after applying tweaks to compare before/after.")
        else:
            lines.append("No benchmark run yet. Click Run benchmark in Bleed to capture results.")
        if self._last_boost_summary:
            lines.append("")
            lines.append(f"Boost: {self._last_boost_summary}")
        lines.append("")
        lines.append("https://getbleed.surge.sh")
        return "\n".join(lines)

    def show_boost_summary(self, preset_name: str, applied: int, failed: int, total: int) -> None:
        status = f"Applied {applied}/{total} tweaks"
        if failed:
            status += f" ({failed} failed)"
        self._last_boost_summary = f"{preset_name}: {status}."
        try:
            self.boost_summary_label.setText(f"Boost complete - {self._last_boost_summary}")
            self.boost_summary_card.setVisible(True)
        except Exception:
            pass

    # -- update banner ------------------------------------------------------
    def show_update_banner(self, info: dict) -> None:
        self._update_info = info
        version = info.get("version", "").lstrip("v")
        self.banner_text.setText(f"Update available: v{version} — Click to download")
        self.banner_open.setText("Download")
        self.update_banner.show()

    def hide_update_banner(self) -> None:
        self.update_banner.hide()

    def _open_update(self) -> None:
        if self._update_info:
            open_url(self._update_info.get("url", ""))
