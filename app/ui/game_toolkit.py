"""Game Toolkit: launch options generator, startup killer, shader cache cleaner."""
from __future__ import annotations

import time

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..launchopts import GAMES, detect_specs, launch_options
from ..shaders import purge_shader_cache, scan_shader_caches
from ..startup import freeze_entry, scan_startup, unfreeze_entry
from .common import HintBox, Panel, ScrollPage, section_title
from .icons import icon_for_label


def _fmt_bytes(value: int) -> str:
    mb = value / (1024**2)
    if mb >= 1024:
        return f"{mb / 1024:.2f} GB"
    return f"{mb:.0f} MB"


def _badge(text: str, color: str) -> QLabel:
    label = QLabel(text)
    h = color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    label.setStyleSheet(
        f"color: {color}; background: rgba({r},{g},{b},0.12);"
        f" border: 1px solid rgba({r},{g},{b},0.28); border-radius: 7px;"
        " padding: 1px 8px; font-size: 9px; font-weight: 600;"
    )
    return label


class GameToolkitPage(ScrollPage):
    toast_requested = pyqtSignal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent, margins=(30, 26, 30, 36))
        self._startup_items: list[dict] = []
        self._startup_widgets: dict[str, tuple[QLabel, QLabel, QLabel, QPushButton]] = {}
        self._shader_items: list[dict] = []
        self._shader_rows: list[dict] = []

        title = QLabel("Game Toolkit")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 24px; font-weight: 600; letter-spacing: -0.3px;"
        )
        subtitle = QLabel(
            "Hardware-tailored launch flags, startup bloat control and shader cache housekeeping."
        )
        subtitle.setWordWrap(True)
        subtitle.setMinimumWidth(0)
        subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        subtitle.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px;")
        self.layout.addWidget(title)
        self.layout.addWidget(subtitle)

        self._build_launch_section()
        self._build_startup_section()
        self._build_shader_section()
        self.layout.addStretch(1)

    # ---- launch configurator ---------------------------------------------
    def _build_launch_section(self) -> None:
        self.layout.addWidget(section_title("Game launch configurator", "auto-detected from your specs"))
        panel = Panel()
        root = QVBoxLayout(panel)
        root.setContentsMargins(18, 14, 18, 16)
        root.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(10)
        game_label = QLabel("Game")
        game_label.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600;")
        top.addWidget(game_label)
        self.game_group = QButtonGroup(self)
        self.game_group.setExclusive(True)
        self.game_buttons: dict[str, QPushButton] = {}
        for gid, name in GAMES:
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(self._pill_style(False))
            btn.toggled.connect(lambda _=False, key=gid: self._on_game(key))
            self.game_group.addButton(btn)
            self.game_buttons[gid] = btn
            top.addWidget(btn)
        top.addStretch(1)
        top_spec = QLabel("")
        self.spec_label = top_spec
        self.spec_label.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 9px;")
        top.addWidget(self.spec_label)
        root.addLayout(top)

        opts = QHBoxLayout()
        opts.setSpacing(10)
        threads_label = QLabel("Threads")
        threads_label.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600;")
        opts.addWidget(threads_label)
        self.threads_group = QButtonGroup(self)
        self.threads_group.setExclusive(True)
        self.thread_buttons: dict[int, QPushButton] = {}
        for t in (4, 6, 8, 12, 16):
            b = QPushButton(str(t))
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(self._pill_style(False))
            b.toggled.connect(lambda _=False, tt=t: self._refresh_output())
            self.threads_group.addButton(b)
            self.thread_buttons[t] = b
            opts.addWidget(b)
        ram_label = QLabel("RAM")
        ram_label.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600;")
        ram_label.setContentsMargins(10, 0, 0, 0)
        opts.addWidget(ram_label)
        self.ram_group = QButtonGroup(self)
        self.ram_group.setExclusive(True)
        self.ram_buttons: dict[int, QPushButton] = {}
        for gb in (8, 16, 32):
            b = QPushButton(f"{gb}GB")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(self._pill_style(False))
            b.toggled.connect(lambda _=False, gg=gb: self._refresh_output())
            self.ram_group.addButton(b)
            self.ram_buttons[gb] = b
            opts.addWidget(b)
        opts.addStretch(1)
        root.addLayout(opts)

        self.code = QPlainTextEdit()
        self.code.setReadOnly(True)
        self.code.setMaximumHeight(96)
        self.code.setStyleSheet(
            "QPlainTextEdit { background: #0D0D10; border: 1px solid rgba(255,255,255,0.10);"
            " border-radius: 9px; font-family: 'Cascadia Mono', 'Consolas', monospace;"
            " font-size: 12px; color: #C6C6CE; padding: 8px; }"
        )
        root.addWidget(self.code)

        self.explain_col = QVBoxLayout()
        self.explain_col.setSpacing(3)
        root.addLayout(self.explain_col)

        copy_row = QHBoxLayout()
        copy_row.setSpacing(8)
        self.copy_btn = QPushButton("Copy Launch Options")
        self.copy_btn.setProperty("variant", "primary")
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.setFixedHeight(34)
        self.copy_btn.clicked.connect(self._copy_flags)
        copy_row.addWidget(self.copy_btn)
        self.copy_note = QLabel("")
        self.copy_note.setStyleSheet(f"color: {theme.SUCCESS}; font-size: 10px;")
        copy_row.addWidget(self.copy_note)
        copy_row.addStretch(1)
        root.addLayout(copy_row)
        self.layout.addWidget(panel)

        # defaults from live hardware
        threads, ram = detect_specs()
        self._threads_default = max(2, min(16, threads))
        self._ram_default = 8 if ram < 16 else (16 if ram < 32 else 32)
        self.spec_label.setText(f"detected: {threads} threads · {ram} GB")
        self.game_buttons["cs2"].setChecked(True)
        self.thread_buttons[self._threads_default].setChecked(True)
        self.ram_buttons[self._ram_default].setChecked(True)
        self._refresh_output()

    @staticmethod
    def _pill_style(checked: bool) -> str:
        if checked:
            return (
                f"QPushButton {{ background: {theme.ACCENT_SOFT}; border: 1px solid {theme.ACCENT_LINE};"
                f" border-radius: 14px; color: #F2B7B9; padding: 4px 12px; font-size: 11px; font-weight: 600; }}"
            )
        return (
            "QPushButton { background: rgba(255,255,255,0.035); border: 1px solid rgba(255,255,255,0.08);"
            " border-radius: 14px; color: #A2A2AC; padding: 4px 12px; font-size: 11px; font-weight: 500; }"
            "QPushButton:hover { background: rgba(255,255,255,0.08); color: #ECECEF; }"
        )

    def _selected(self) -> tuple[str, int, int]:
        game = next((g for g, b in self.game_buttons.items() if b.isChecked()), "cs2")
        threads = next((t for t, b in self.thread_buttons.items() if b.isChecked()), self._threads_default)
        ram = next((g for g, b in self.ram_buttons.items() if b.isChecked()), self._ram_default)
        return game, threads, ram

    def _on_game(self, key: str) -> None:
        for gid, btn in self.game_buttons.items():
            btn.setStyleSheet(self._pill_style(gid == key))
        self._refresh_output()

    def _refresh_output(self) -> None:
        game, threads, ram = self._selected()
        for t, b in self.thread_buttons.items():
            b.setStyleSheet(self._pill_style(t == threads))
        for g, b in self.ram_buttons.items():
            b.setStyleSheet(self._pill_style(g == ram))
        result = launch_options(game, threads, ram)
        self.code.setPlainText(result["flags"])
        while self.explain_col.count():
            item = self.explain_col.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for line in result["explanations"]:
            row = QLabel("•  " + line["flag"] + "  —  " + line["text"])
            row.setWordWrap(True)
            row.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
            self.explain_col.addWidget(row)

    def _copy_flags(self) -> None:
        from PyQt6.QtGui import QGuiApplication

        game, threads, ram = self._selected()
        result = launch_options(game, threads, ram)
        QGuiApplication.clipboard().setText(result["flags"])
        self.copy_btn.setText("Copied!")
        self.copy_note.setText("Launch options copied")
        QTimer.singleShot(1400, lambda: self.copy_btn.setText("Copy Launch Options") if self.copy_btn.text() == "Copied!" else None)

    # ---- startup killer ---------------------------------------------------
    def _build_startup_section(self) -> None:
        self.layout.addWidget(section_title("Startup & background killer", "freeze heavy boot offenders"))
        panel = Panel()
        root = QVBoxLayout(panel)
        root.setContentsMargins(18, 12, 18, 12)
        root.setSpacing(4)
        head = QHBoxLayout()
        self.startup_btn = QPushButton("Scan startup items")
        self.startup_btn.setProperty("variant", "ghost")
        self.startup_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.startup_btn.setFixedHeight(32)
        self.startup_btn.clicked.connect(self._scan_startup)
        head.addWidget(self.startup_btn)
        self.startup_count = QLabel("")
        self.startup_count.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        head.addWidget(self.startup_count)
        head.addStretch(1)
        root.addLayout(head)
        self.startup_list = QVBoxLayout()
        self.startup_list.setSpacing(3)
        root.addLayout(self.startup_list)
        root.addWidget(
            HintBox(
                "Freezing an item just moves it to a Bleed-managed disabled store — re-enable anytime, no msconfig needed.",
                theme.INFO,
                icon="info",
            )
        )
        self.layout.addWidget(panel)

    def _scan_startup(self) -> None:
        self._startup_items = scan_startup()
        self.startup_count.setText(f"{len(self._startup_items)} found")
        while self.startup_list.count():
            item = self.startup_list.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._startup_widgets.clear()
        for entry in self._startup_items:
            row = QHBoxLayout()
            row.setSpacing(8)
            name = QLabel(entry["name"])
            name.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 11px; font-weight: 600;")
            name.setMinimumWidth(180)
            row.addWidget(name)
            detail = QLabel((entry.get("command") or entry.get("path") or "")[:120])
            detail.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 9px;")
            detail.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            row.addWidget(detail, 1)
            impact = entry.get("impact", "low")
            badge_text = {"high": "High RAM Impact", "medium": "Medium", "low": "Low"}.get(impact, "Low")
            badge_color = theme.DANGER if impact == "high" else (theme.WARNING if impact == "medium" else theme.TEXT_FAINT)
            row.addWidget(_badge(badge_text, badge_color))
            action = QPushButton("Enable" if not entry["enabled"] else "Freeze")
            action.setCursor(Qt.CursorShape.PointingHandCursor)
            action.setFixedSize(76, 28)
            action.setStyleSheet(
                "QPushButton { background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.12);"
                " border-radius: 8px; color: #D4D4DC; font-size: 11px; font-weight: 600;"
                " padding: 0 10px; }"
                "QPushButton:hover { color: #FFFFFF; background: rgba(255,255,255,0.10);"
                " border-color: rgba(255,255,255,0.20); }"
            )
            action.clicked.connect(lambda _=False, e=entry, b=action: self._toggle_startup(e, b))
            row.addWidget(action)
            self._startup_widgets[entry["name"] + entry.get("path", "")] = (name, detail, badge_color, action)
            wrap = QWidget()
            wrap.setLayout(row)
            self.startup_list.addWidget(wrap)

    def _toggle_startup(self, entry: dict, button: QPushButton) -> None:
        ok = unfreeze_entry(entry) if not entry["enabled"] else freeze_entry(entry)
        if ok:
            entry["enabled"] = not entry["enabled"]
            button.setText("Enable" if not entry["enabled"] else "Freeze")
            self.toast_requested.emit(
                ("Re-enabled" if not entry["enabled"] else "Frozen") + f" {entry['name']}", "success"
            )
            self._scan_startup()
        else:
            self.toast_requested.emit(f"Could not change {entry['name']} (administrator required?)", "error")

    # ---- shader cache cleaner ---------------------------------------------
    def _build_shader_section(self) -> None:
        self.layout.addWidget(section_title("GPU shader cache & DirectX cleaner", "fix post-update stutter"))
        panel = Panel()
        root = QVBoxLayout(panel)
        root.setContentsMargins(18, 12, 18, 12)
        root.setSpacing(4)
        head = QHBoxLayout()
        self.shader_btn = QPushButton("Scan shader caches")
        self.shader_btn.setProperty("variant", "ghost")
        self.shader_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.shader_btn.setFixedHeight(32)
        self.shader_btn.clicked.connect(self._scan_shaders)
        head.addWidget(self.shader_btn)
        self.shader_total = QLabel("")
        self.shader_total.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        head.addWidget(self.shader_total)
        head.addStretch(1)
        self.purge_btn = QPushButton("Purge all caches")
        self.purge_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.purge_btn.setFixedHeight(34)
        self.purge_btn.setMinimumWidth(160)
        self.purge_btn.setStyleSheet(
            "QPushButton { background: rgba(229,72,77,0.16); border: 1px solid rgba(229,72,77,0.42);"
            " border-radius: 9px; color: #F5A3A6; font-size: 12px; font-weight: 600; padding: 0 18px; }"
            "QPushButton:hover { background: rgba(229,72,77,0.26); color: #FFC9CC;"
            " border-color: rgba(229,72,77,0.55); }"
            "QPushButton:disabled { color: #6C6C78; background: rgba(255,255,255,0.04);"
            " border-color: rgba(255,255,255,0.07); }"
        )
        self.purge_btn.setEnabled(False)
        self.purge_btn.clicked.connect(self._purge_shaders)
        head.addWidget(self.purge_btn)
        root.addLayout(head)
        self.shader_list = QVBoxLayout()
        self.shader_list.setSpacing(3)
        root.addLayout(self.shader_list)
        root.addWidget(
            HintBox(
                "Clearing shader caches is safe: games rebuild them on next launch. Use it after driver or game updates.",
                theme.WARNING,
                icon="warning",
            )
        )
        self.layout.addWidget(panel)

    def _scan_shaders(self) -> None:
        self._shader_items = scan_shader_caches()
        total = sum(e["bytes"] for e in self._shader_items)
        self.shader_total.setText(
            f"{len(self._shader_items)} folders · {_fmt_bytes(total)}"
        )
        self.purge_btn.setEnabled(bool(self._shader_items))
        while self.shader_list.count():
            item = self.shader_list.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._shader_rows.clear()
        for entry in self._shader_items:
            row = QHBoxLayout()
            row.setSpacing(8)
            vendor = QLabel(entry["vendor"])
            vendor.setStyleSheet(f"color: {theme.TEXT}; font-size: 11px; font-weight: 600;")
            vendor.setFixedWidth(70)
            row.addWidget(vendor)
            path = QLabel(entry["path"])
            path.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 9px;")
            path.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            row.addWidget(path, 1)
            size = QLabel(_fmt_bytes(entry["bytes"]))
            size.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 11px; font-weight: 600;")
            size.setFixedWidth(80)
            size.setAlignment(Qt.AlignmentFlag.AlignRight)
            row.addWidget(size)
            wrap = QWidget()
            wrap.setLayout(row)
            self.shader_list.addWidget(wrap)

    def _purge_shaders(self) -> None:
        freed = 0
        removed = 0
        for entry in self._shader_items:
            f, r = purge_shader_cache(entry)
            freed += f
            removed += r
        self.toast_requested.emit(
            f"Purged {_fmt_bytes(freed)} of shader cache ({removed} files)", "success"
        )
        self._scan_shaders()
