"""Advanced diagnostics panel for the Activity page.

Everything here reads Windows state directly and reports plain results. Long
operations run in a QThread and the result is delivered through a signal, so the
main window never blocks while a probe is running.
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QToolBox,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..paths import data_dir, log_path
from .common import Panel, rgba, section_title

log = logging.getLogger("bleed.diagnostics")


class FeatureJob(QThread):
    finished_feature = pyqtSignal(object)

    def __init__(self, task: Callable[[], Any], parent=None):
        super().__init__(parent)
        self.task = task

    def run(self) -> None:
        try:
            value = self.task()
        except Exception as exc:  # noqa: BLE001
            value = f"Unavailable: {exc}"
        self.finished_feature.emit(value)


def _info_row(label: str, value: str = "-", parent=None) -> tuple[QWidget, QLabel]:
    row = QWidget(parent)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    name = QLabel(label, row)
    name.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
    name.setFixedWidth(118)
    value_label = QLabel(value, row)
    value_label.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 10px;")
    value_label.setWordWrap(True)
    value_label.setMinimumWidth(0)
    value_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    layout.addWidget(name)
    layout.addWidget(value_label, 1)
    return row, value_label


class DiagnosticsPanel(QWidget):
    preset_file_requested = pyqtSignal(str)
    tweak_requested = pyqtSignal(str)
    status_message = pyqtSignal(str)

    def __init__(self, parent=None, registry=None, executor=None):
        super().__init__(parent)
        self._registry = registry
        self._executor = executor
        self._job: FeatureJob | None = None
        self._job_tag = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        root.addWidget(section_title("System diagnostics", "read-only probes and reversible tools"))

        tool = QToolBox(self)
        tool.setStyleSheet(
            "QToolBox { background: transparent; border: none; }"
            "QToolBox::tab { background: transparent; color: " + theme.TEXT_DIM + ";"
            " border-radius: 8px; padding: 7px 10px; font-size: 11px; font-weight: 600; }"
            "QToolBox::tab:selected { background: rgba(225,29,72,0.12); color: "
            + getattr(theme, "CRIMSON_HOVER", "#FB7185")
            + "; }"
        )
        tool.addItem(self._build_timers(), "Timers and power")
        tool.addItem(self._build_inspectors(), "Hardware inspectors")
        tool.addItem(self._build_services(), "Services and startup")
        tool.addItem(self._build_data(), "Safety and data")
        root.addWidget(tool)

        QTimer.singleShot(260, self.refresh_all)

    # ------------------------------------------------------------------
    # construction
    # ------------------------------------------------------------------
    def _build_timers(self) -> QWidget:
        panel = Panel()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(8)

        self.timer_row, self.timer_value = _info_row("Timer resolution", "Checking...", panel)
        self.uptime_row, self.uptime_value = _info_row("Uptime", "-", panel)
        self.plan_row, self.plan_value = _info_row("Power plan", "-", panel)
        for row in (self.timer_row, self.uptime_row, self.plan_row):
            layout.addWidget(row)

        self.plan_combo = QComboBox(panel)
        self.plan_combo.setMinimumHeight(28)
        layout.addWidget(self.plan_combo)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        refresh = QPushButton(theme.no_mnemonic("Refresh"))
        apply = QPushButton(theme.no_mnemonic("Apply power plan"))
        verify = QPushButton(theme.no_mnemonic("Verify timer"))
        for button in (refresh, apply, verify):
            button.setProperty("variant", "ghost")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumHeight(28)
        refresh.clicked.connect(self.refresh_all)
        apply.clicked.connect(self._apply_power_plan)
        verify.clicked.connect(self._verify_timer)
        for button in (refresh, apply, verify):
            actions.addWidget(button)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.fast_startup = QLabel("Fast startup: checking...", panel)
        self.fast_startup.setStyleSheet(f"color: {theme.WARNING}; font-size: 10px;")
        self.fast_startup.setWordWrap(True)
        layout.addWidget(self.fast_startup)
        return panel

    def _build_inspectors(self) -> QWidget:
        panel = Panel()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(8)

        self.msi_row, self.msi_value = _info_row("GPU MSI", "Checking...", panel)
        self.usb_row, self.usb_value = _info_row("USB suspend", "Checking...", panel)
        self.nagle_row, self.nagle_value = _info_row("TCP offload / Nagle", "Checking...", panel)
        self.mouse_row, self.mouse_value = _info_row("Mouse polling", "Not tested", panel)
        for row in (self.msi_row, self.usb_row, self.nagle_row, self.mouse_row):
            layout.addWidget(row)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        refresh = QPushButton(theme.no_mnemonic("Refresh"))
        poll = QPushButton(theme.no_mnemonic("Test mouse polling"))
        for button in (refresh, poll):
            button.setProperty("variant", "ghost")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumHeight(28)
        refresh.clicked.connect(self.refresh_all)
        poll.clicked.connect(self._test_mouse)
        actions.addWidget(refresh)
        actions.addWidget(poll)
        actions.addStretch(1)
        layout.addLayout(actions)
        layout.addWidget(
            QLabel(
                "Move the mouse for one second while the test runs. Results are estimates from cursor samples.",
                panel,
            )
        )
        layout.itemAt(layout.count() - 1).widget().setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 10px;"
        )
        layout.itemAt(layout.count() - 1).widget().setWordWrap(True)
        return panel

    def _build_services(self) -> QWidget:
        panel = Panel()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(8)

        self.service_row, self.service_value = _info_row("Telemetry services", "Checking...", panel)
        self.startup_row, self.startup_value = _info_row("Startup entries", "Checking...", panel)
        layout.addWidget(self.service_row)
        layout.addWidget(self.startup_row)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        refresh = QPushButton(theme.no_mnemonic("Refresh"))
        explorer = QPushButton(theme.no_mnemonic("Restart Explorer"))
        for button in (refresh, explorer):
            button.setProperty("variant", "ghost")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumHeight(28)
        refresh.clicked.connect(self.refresh_all)
        explorer.clicked.connect(self._restart_explorer)
        actions.addWidget(refresh)
        actions.addWidget(explorer)
        actions.addStretch(1)
        layout.addLayout(actions)
        return panel

    def _build_data(self) -> QWidget:
        panel = Panel()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(8)

        self.diff_value = QLabel("No registry changes recorded yet.", panel)
        self.diff_value.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 10px;")
        self.diff_value.setWordWrap(True)
        layout.addWidget(self.diff_value)

        self.preset_combo = QComboBox(panel)
        self.preset_combo.setMinimumHeight(28)
        layout.addWidget(self.preset_combo)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        specs = [
            ("View diff", self._show_diff),
            ("Export audit log", self._export_audit),
            ("RAM purge", self._purge_ram),
            ("Apply preset file", self._apply_preset_file),
        ]
        for text, slot in specs:
            button = QPushButton(theme.no_mnemonic(text))
            button.setProperty("variant", "ghost")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumHeight(28)
            button.clicked.connect(slot)
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        QTimer.singleShot(320, self._refresh_presets)
        return panel

    # ------------------------------------------------------------------
    # jobs
    # ------------------------------------------------------------------
    def _run(self, tag: str, task: Callable[[], Any], handler: Callable[[Any], None]) -> None:
        if self._job and self._job.isRunning():
            self.status_message.emit("A diagnostic is already running.")
            return
        job = FeatureJob(task, self)
        job.setObjectName(tag)
        job.finished_feature.connect(lambda value, h=handler, j=job: self._safe_result(j, h, value))
        job.finished.connect(lambda j=job: self._job_done(j))
        if self._registry is not None:
            self._registry.track(job)
        self._job = job
        self._job_tag = tag
        job.start()

    def _safe_result(self, job: FeatureJob, handler: Callable[[Any], None], value: Any) -> None:
        try:
            from PyQt6 import sip
        except ImportError:  # pragma: no cover
            from PyQt6 import sip  # type: ignore[no-redef]
        if sip.isdeleted(job) or sip.isdeleted(self):
            return
        try:
            handler(value)
        except Exception as exc:  # noqa: BLE001
            log.warning("diagnostic result failed: %s", exc)

    def _job_done(self, job: FeatureJob) -> None:
        if self._job is job:
            self._job = None
            self._job_tag = ""
        if self._registry is not None:
            self._registry.untrack(job)
        job.deleteLater()

    # ------------------------------------------------------------------
    # actions
    # ------------------------------------------------------------------
    def refresh_all(self) -> None:
        self._run("diagnostic_refresh", self._collect_state, self._show_state)

    def _collect_state(self) -> dict[str, Any]:
        from core import features

        state: dict[str, Any] = {}
        try:
            from core.win32 import query_timer_resolution

            state["timer"] = query_timer_resolution()
        except Exception:
            state["timer"] = None
        for key, func in (
            ("uptime", features.uptime_days),
            ("plans", features.list_power_plans),
            ("active_plan", features.active_power_plan),
            ("msi", features.gpu_msi_status),
            ("usb", features.usb_selective_suspend_status),
            ("tcp", features.tcp_offload_status),
            ("services", lambda: features.service_states(["DiagTrack", "dmwappushservice", "WApProSvc"])),
            ("startup", features.startup_entries),
        ):
            try:
                state[key] = func()
            except Exception as exc:  # noqa: BLE001
                state[key] = f"Unavailable: {exc}"
        return state

    def _show_state(self, state: dict[str, Any]) -> None:
        if not isinstance(state, dict):
            self.status_message.emit(str(state))
            return
        timer = state.get("timer")
        if isinstance(timer, dict):
            self.timer_value.setText(
                f"current {timer.get('current_ms')} ms | min {timer.get('min_ms')} ms | max {timer.get('max_ms')} ms"
            )
        else:
            self.timer_value.setText("Unavailable")
        self.uptime_value.setText(f"{state.get('uptime', '-')} days")
        plans = state.get("plans") or []
        active = state.get("active_plan")
        items = []
        for item in plans:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                guid, name = str(item[0]), str(item[1])
            elif isinstance(item, dict):
                guid = str(item.get("guid", ""))
                name = str(item.get("name", guid))
            else:
                continue
            items.append((guid, name))
        self.plan_combo.blockSignals(True)
        self.plan_combo.clear()
        for index, (guid, name) in enumerate(items):
            self.plan_combo.addItem(name, guid)
            if active and (guid == active or name == active):
                self.plan_combo.setCurrentIndex(index)
        self.plan_combo.blockSignals(False)
        if isinstance(active, str) and active:
            self.plan_value.setText(active)
        elif items:
            self.plan_value.setText(items[self.plan_combo.currentIndex()][1] if items else "-")
        self.msi_value.setText(self._short_value(state.get("msi")))
        self.usb_value.setText(self._short_value(state.get("usb")))
        self.nagle_value.setText(self._short_value(state.get("tcp")))
        self.service_value.setText(self._short_value(state.get("services"), limit=180))
        startup = state.get("startup")
        if isinstance(startup, list):
            self.startup_value.setText(f"{len(startup)} entries found")
        else:
            self.startup_value.setText(self._short_value(startup, limit=120))
        self._refresh_fast_startup()

    @staticmethod
    def _short_value(value: Any, limit: int = 140) -> str:
        if isinstance(value, dict):
            parts = [f"{k}: {v}" for k, v in list(value.items())[:4]]
            text = " | ".join(parts)
        elif isinstance(value, list):
            text = ", ".join(str(item) for item in value[:4])
        else:
            text = str(value)
        text = text or "-"
        return text if len(text) <= limit else text[: limit - 3] + "..."

    def _refresh_fast_startup(self) -> None:
        try:
            from core.win32 import registry_get

            value, _ = registry_get(
                "HKLM", r"SYSTEM\CurrentControlSet\Control\Session Manager\Power", "HiberbootEnabled"
            )
            enabled = str(value) not in ("0", "None", "")
            text = (
                "Fast startup is enabled. Disable it for more consistent timer and driver behaviour."
                if enabled
                else "Fast startup is already disabled."
            )
        except Exception:
            text = "Fast startup status is unavailable on this system."
        self.fast_startup.setText(text)

    def _apply_power_plan(self) -> None:
        guid = str(self.plan_combo.currentData() or "")
        if not guid:
            self.status_message.emit("Select a power plan first.")
            return
        self._run(
            "power_plan_set",
            lambda: __import__("core.features", fromlist=["set_power_plan"]).set_power_plan(guid),
            lambda result: self.status_message.emit(str(result)),
        )

    def _verify_timer(self) -> None:
        def task() -> str:
            from core.win32 import query_timer_resolution

            info = query_timer_resolution()
            current = float(info.get("current_ms") or 0.0)
            if current and current <= 0.6:
                return f"Timer verified at {current:.2f} ms."
            return f"Timer is at {current:.2f} ms. Apply a latency tweak or check background load."

        self._run("timer_verify", task, lambda result: self.status_message.emit(str(result)))

    def _test_mouse(self) -> None:
        self.mouse_value.setText("Sampling for one second...")
        self._run(
            "mouse_poll",
            lambda: __import__("core.features", fromlist=["monitor_mouse_poll"]).monitor_mouse_poll(1.0),
            lambda result: self.mouse_value.setText(self._short_value(result, limit=180)),
        )

    def _restart_explorer(self) -> None:
        def task() -> str:
            from app.system_executor import run_powershell

            ok, message = run_powershell(
                'Stop-Process -Name explorer -Force -ErrorAction SilentlyContinue; Start-Process explorer.exe'
            )
            return message if ok else f"Could not restart Explorer: {message}"

        self._run("explorer_restart", task, lambda result: self.status_message.emit(str(result)))

    def _purge_ram(self) -> None:
        self.tweak_requested.emit("standby_purge")

    def _show_diff(self) -> None:
        try:
            from core.tweaks_engine import TransactionJournal

            rows = TransactionJournal().rows()
        except Exception as exc:  # noqa: BLE001
            rows = [f"Unavailable: {exc}"]

        dialog = QDialog(self)
        dialog.setWindowTitle("Registry change inspector")
        dialog.setMinimumSize(620, 360)
        layout = QVBoxLayout(dialog)
        view = QPlainTextEdit(dialog)
        view.setReadOnly(True)
        view.setPlainText("\n".join(self._format_row(row) for row in rows) or "No changes recorded.")
        layout.addWidget(view)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=dialog)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)
        dialog.exec()

    @staticmethod
    def _format_row(row: Any) -> str:
        if isinstance(row, dict):
            return " | ".join(f"{k}: {v}" for k, v in row.items())
        return str(row)

    def _export_audit(self) -> None:
        source = log_path()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export audit log",
            str(Path.home() / "bleed-audit.log"),
            "Log files (*.log *.txt);;All files (*.*)",
        )
        if not path:
            return
        try:
            shutil.copyfile(str(source), path)
            self.status_message.emit(f"Audit log exported to {path}")
        except Exception as exc:  # noqa: BLE001
            self.status_message.emit(f"Could not export the audit log: {exc}")

    def _refresh_presets(self) -> None:
        folder = data_dir() / "presets"
        files: list[Path] = []
        try:
            if folder.exists():
                files = sorted(folder.glob("*.bleed")) + sorted(folder.glob("*.json"))
        except Exception:
            files = []
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        for path in files:
            self.preset_combo.addItem(path.stem, str(path))
        self.preset_combo.blockSignals(False)
        self.diff_value.setText(
            f"{len(files)} local preset(s) available." if files else "No local presets saved yet."
        )

    def _apply_preset_file(self) -> None:
        path = str(self.preset_combo.currentData() or "")
        if not path:
            self.status_message.emit("Save a .bleed preset first.")
            return
        self.preset_file_requested.emit(path)
