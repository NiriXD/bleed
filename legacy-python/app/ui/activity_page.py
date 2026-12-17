"""Activity & safety: restore points, applied tweaks and the live operation log."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication, QIcon
from PyQt6.QtWidgets import (
    QFileDialog,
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
from ..history import relative_time
from ..tweaks_database import CATEGORY_BY_ID, get_tweak
from .common import HintBox, Panel, ScrollPage, rgba
from .icons import icon_for_label


def _pretty_time(value: str | None) -> str:
    return relative_time(value, empty="Never run")


def _impact_color(impact: str) -> str:
    return {"high": theme.HIGH, "medium": theme.MEDIUM, "low": theme.LOW}.get(impact, theme.TEXT_DIM)


class AppliedRow(QFrame):
    revert_clicked = pyqtSignal(str)

    def __init__(self, tid: str, entry: dict, parent=None):
        super().__init__(parent)
        tweak = get_tweak(tid) or {"name": tid, "impact": "low", "category": "cpu"}
        cat = CATEGORY_BY_ID.get(tweak.get("category", "cpu"), {})
        accent = _impact_color(tweak.get("impact", "low"))
        self.setStyleSheet(
            "QFrame { background: rgba(255,255,255,0.025);"
            " border: 1px solid rgba(255,255,255,0.06); border-radius: 10px; }"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 9, 8)
        row.setSpacing(9)

        dot = QLabel()
        dot.setStyleSheet(
            f"background: {accent}; border: none; border-radius: 2px;"
        )
        dot.setFixedSize(6, 6)
        row.addWidget(dot)

        name = QLabel(tweak.get("name", tid))
        name.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 11px; border: none; background: transparent;")
        name.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row.addWidget(name, 1)

        domain = QLabel(cat.get("name", "Tweak"))
        domain.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 10px; border: none; background: transparent;"
        )
        row.addWidget(domain)

        when = QLabel(_pretty_time(entry.get("at")))
        when.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 10px; border: none; background: transparent;"
        )
        when.setFixedWidth(116)
        when.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(when)

        button = QPushButton("Revert")
        button.setProperty("variant", "link")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(24)
        button.setStyleSheet(
            f"QPushButton {{ color: {theme.TEXT_FAINT}; background: transparent; border: none;"
            f" padding: 2px 7px; font-size: 10px; }}"
            f"QPushButton:hover {{ color: {theme.WARNING}; }}"
        )
        button.clicked.connect(lambda: self.revert_clicked.emit(tid))
        row.addWidget(button)


class ActivityPage(ScrollPage):
    create_restore_requested = pyqtSignal()
    revert_all_requested = pyqtSignal()
    revert_tweak_requested = pyqtSignal(dict)
    open_system_restore_requested = pyqtSignal()
    open_logs_requested = pyqtSignal()
    open_data_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent, margins=(30, 26, 30, 36))
        self._applied: list[tuple[str, dict]] = []

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Activity & safety")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 24px; font-weight: 600; letter-spacing: -0.3px;"
        )
        subtitle = QLabel(
            "Every optimisation is snapshotted. Restore points, individual reverts and Revert All live here."
        )
        subtitle.setWordWrap(True)
        subtitle.setMinimumWidth(0)
        subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        subtitle.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px;")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        self.system_restore_btn = QPushButton("Open System Restore")
        self.system_restore_btn.setProperty("variant", "ghost")
        self.system_restore_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.system_restore_btn.setFixedHeight(36)
        self.system_restore_btn.setIcon(QIcon(icon_for_label("refresh", theme.TEXT_DIM, 14)))
        self.system_restore_btn.setIconSize(QSize(14, 14))
        self.system_restore_btn.clicked.connect(self.open_system_restore_requested.emit)
        header.addWidget(self.system_restore_btn)

        self.create_btn = QPushButton("Create restore point")
        self.create_btn.setProperty("variant", "primary")
        self.create_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.create_btn.setFixedHeight(36)
        self.create_btn.setIcon(QIcon(icon_for_label("shield", "#0A0B10", 14)))
        self.create_btn.setIconSize(QSize(14, 14))
        self.create_btn.clicked.connect(self.create_restore_requested.emit)
        header.addWidget(self.create_btn)
        self.layout.addLayout(header)

        # ---- safety cards -------------------------------------------------
        cards = QHBoxLayout()
        cards.setSpacing(14)

        restore_panel = Panel()
        rp = QVBoxLayout(restore_panel)
        rp.setContentsMargins(18, 16, 18, 16)
        rp.setSpacing(5)
        rp_head = QHBoxLayout()
        lamp = QLabel()
        lamp.setPixmap(icon_for_label("shield", theme.SUCCESS, 17))
        lamp.setFixedSize(18, 18)
        rp_head.addWidget(lamp)
        rlabel = QLabel("Windows System Restore")
        rlabel.setStyleSheet(f"color: {theme.TEXT}; font-size: 12px; font-weight: 600;")
        rp_head.addWidget(rlabel)
        rp_head.addStretch(1)
        self.restore_state = QLabel("Auto")
        self.restore_state.setStyleSheet(
            f"color: #9FD9B6; background: rgba(79,168,112,0.10);"
            " border: 1px solid rgba(79,168,112,0.24); border-radius: 7px;"
            " padding: 2px 7px; font-size: 10px; font-weight: 500;"
        )
        rp_head.addWidget(self.restore_state)
        rp.addLayout(rp_head)
        self.restore_last = QLabel("Last checkpoint: never")
        self.restore_last.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 10px;")
        rp.addWidget(self.restore_last)
        restore_note = QLabel(
            "Bleed asks Windows to create a checkpoint before its first change. "
            "System Restore can roll back drivers, apps and registry as a full fallback."
        )
        restore_note.setWordWrap(True)
        restore_note.setMinimumWidth(0)
        restore_note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        restore_note.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        rp.addWidget(restore_note)
        rp.addStretch(1)
        cards.addWidget(restore_panel, 1)

        revert_panel = Panel()
        vp = QVBoxLayout(revert_panel)
        vp.setContentsMargins(18, 16, 18, 16)
        vp.setSpacing(5)
        vp_head = QHBoxLayout()
        warn = QLabel()
        warn.setPixmap(icon_for_label("warning", theme.WARNING, 17))
        warn.setFixedSize(18, 18)
        vp_head.addWidget(warn)
        vlabel = QLabel("Revert all optimisations")
        vlabel.setStyleSheet(f"color: {theme.TEXT}; font-size: 12px; font-weight: 600;")
        vp_head.addWidget(vlabel)
        vp_head.addStretch(1)
        self.applied_count = QLabel("0 active")
        self.applied_count.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        vp_head.addWidget(self.applied_count)
        vp.addLayout(vp_head)
        self.revert_note = QLabel(
            "Restores every snapshotted registry value, service state, DNS server and power plan."
        )
        self.revert_note.setWordWrap(True)
        self.revert_note.setMinimumWidth(0)
        self.revert_note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.revert_note.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        vp.addWidget(self.revert_note)
        vp.addStretch(1)
        self.revert_btn = QPushButton("Revert everything")
        self.revert_btn.setProperty("variant", "danger")
        self.revert_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.revert_btn.setFixedHeight(32)
        self.revert_btn.clicked.connect(self.revert_all_requested.emit)
        vp.addWidget(self.revert_btn, 0, Qt.AlignmentFlag.AlignLeft)
        cards.addWidget(revert_panel, 1)
        self.layout.addLayout(cards)

        # ---- applied list -------------------------------------------------
        applied_head = QHBoxLayout()
        applied_title = QLabel("Applied optimisations")
        applied_title.setStyleSheet(f"color: {theme.TEXT}; font-size: 14px; font-weight: 600;")
        applied_head.addWidget(applied_title)
        self.applied_hint = QLabel("")
        self.applied_hint.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        applied_head.addWidget(self.applied_hint)
        applied_head.addStretch(1)
        self.layout.addLayout(applied_head)

        self.list_panel = Panel()
        self.list_layout = QVBoxLayout(self.list_panel)
        self.list_layout.setContentsMargins(10, 10, 10, 10)
        self.list_layout.setSpacing(5)
        self.empty_label = QLabel(
            "No optimisations are currently applied through Bleed.\n"
            "Apply a tweak or preset to see it listed here with a one-click revert."
        )
        self.empty_label.setWordWrap(True)
        self.empty_label.setMinimumWidth(0)
        self.empty_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 11px; padding: 26px 10px;"
        )
        self.list_layout.addWidget(self.empty_label)
        self.layout.addWidget(self.list_panel)

        # ---- log ----------------------------------------------------------
        log_head = QHBoxLayout()
        log_title = QLabel("Operation log")
        log_title.setStyleSheet(f"color: {theme.TEXT}; font-size: 14px; font-weight: 600;")
        log_head.addWidget(log_title)
        log_hint = QLabel("live output from every action")
        log_hint.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        log_head.addWidget(log_hint)
        log_head.addStretch(1)
        for text, slot in (
            ("Copy", self._copy_log),
            ("Export log", self._export_log),
            ("Clear view", self._clear_log),
            ("Open logs folder", self.open_logs_requested.emit),
            ("Open data folder", self.open_data_requested.emit),
        ):
            button = QPushButton(text)
            button.setProperty("variant", "link")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(slot)
            log_head.addWidget(button)
        self.layout.addLayout(log_head)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(220)
        self.log.setMaximumHeight(300)
        self.log.setMaximumBlockCount(1600)
        self.log.setPlaceholderText("Activity from this session appears here…")
        self.layout.addWidget(self.log)

        self.layout.addWidget(
            HintBox(
                "Snapshots are stored under %APPDATA%\\bleed\\state.json. "
                "Bleed does not remove your existing System Restore points.",
                theme.INFO,
                icon="info",
            )
        )
        self.layout.addStretch(1)

    # -- public API -------------------------------------------------------
    def append_log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        for line in str(message).splitlines() or [""]:
            self.log.appendPlainText(f"[{stamp}]  {line}")
        bar = self.log.verticalScrollBar()
        bar.setValue(bar.maximum())

    def set_restore_info(self, last: str | None, auto: bool) -> None:
        self.restore_last.setText("Last checkpoint: " + _pretty_time(last))
        if auto:
            self.restore_state.setText("Auto")
            self.restore_state.setStyleSheet(
                "color: #9FD9B6; background: rgba(79,168,112,0.10);"
                " border: 1px solid rgba(79,168,112,0.24); border-radius: 7px;"
                " padding: 2px 7px; font-size: 10px; font-weight: 500;"
            )
        else:
            self.restore_state.setText("Manual")
            self.restore_state.setStyleSheet(
                "color: #E0C08A; background: rgba(224,163,63,0.09);"
                " border: 1px solid rgba(224,163,63,0.24); border-radius: 7px;"
                " padding: 2px 7px; font-size: 10px; font-weight: 500;"
            )

    def set_applied(self, entries: list[tuple[str, dict]]) -> None:
        self._applied = entries
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget and widget is not self.empty_label:
                widget.deleteLater()
        self.empty_label.setParent(self.list_panel)
        for tid, entry in entries:
            row = AppliedRow(tid, entry)
            row.revert_clicked.connect(
                lambda t: self.revert_tweak_requested.emit(get_tweak(t) or {"id": t, "name": t})
            )
            self.list_layout.addWidget(row)
        if not entries:
            self.list_layout.addWidget(self.empty_label)
            self.empty_label.show()
        else:
            self.empty_label.hide()
        count = len(entries)
        self.applied_count.setText(f"{count} active")
        self.applied_hint.setText(
            "revert individually or use Revert everything" if count else "nothing applied yet"
        )
        self.revert_btn.setEnabled(count > 0)

    def set_restore_busy(self, busy: bool) -> None:
        self.create_btn.setDisabled(busy)
        self.create_btn.setText("Creating checkpoint…" if busy else "Create restore point")

    def set_revert_busy(self, busy: bool) -> None:
        self.revert_btn.setDisabled(busy or not self._applied)
        self.revert_btn.setText("Reverting…" if busy else "Revert everything")

    # -- log helpers ------------------------------------------------------
    def _copy_log(self) -> None:
        QGuiApplication.clipboard().setText(self.log.toPlainText())

    def _export_log(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export operation log",
            str(Path.home() / "bleed-activity.log"),
            "Log files (*.log *.txt);;All files (*.*)",
        )
        if path:
            try:
                Path(path).write_text(self.log.toPlainText(), encoding="utf-8")
            except Exception:
                pass

    def _clear_log(self) -> None:
        self.log.clear()
