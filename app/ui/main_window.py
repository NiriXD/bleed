"""Frameless main window: navigation, activation gate and background jobs."""
from __future__ import annotations

import copy
import logging
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from PyQt6.QtCore import QEvent, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__, theme
from ..config import DEFAULT_CONFIG, Config
from ..detector import detect_tweak
from ..discord_rpc import DETAILS_LINE, DiscordRPC
from ..gameboost import GameBoostManager
from ..key_auth import (
    KeyCache,
    format_remaining,
    get_hwid,
    time_remaining,
)
from ..overlay import FpsOverlay
from ..paths import data_dir, logs_dir
from ..profiles import build_profile, load_profile, parse_profile, save_profile
from ..update_blocker import apply_block, is_blocked, remove_block
from ..updater import UpdateCheckJob
from ..system_executor import (
    Executor,
    OpResult,
    PresetJob,
    RestorePointJob,
    RevertAllJob,
    TweakJob,
    is_admin,
    setup_logging,
)
from ..tweaks_database import CATEGORY_BY_ID, PRESETS, TWEAK_BY_ID, TWEAKS, get_tweak
from .activity_page import ActivityPage
from .background import AuroraBackground
from .common import HintBox
from .dashboard import DashboardPage
from .dialogs import (
    ConfirmDialog,
    GlassDialog,
    PresetDialog,
    ProgressDialog,
    RevertAllDialog,
    TweakDetailDialog,
)
from .effects import (
    apply_rounded_window,
    enable_acrylic,
    open_folder,
    prefer_dark_titlebar,
    relaunch_as_admin,
)
from .icons import logo_pixmap
from ..launchopts import detect_specs
from .game_toolkit import GameToolkitPage
from .key_dialog import ActivationOverlay
from .network_lab import NetworkLabPage
from .settings_page import SettingsPage
from .sidebar import Sidebar
from .statusbar import SystemBar
from .titlebar import TitleBar
from .tweaks_page import TweaksPage
from .widgets import Toast

log = logging.getLogger("bleed.window")

# Maintenance actions shown on the dashboard "Quick maintenance" card; the
# latest of their last-run timestamps drives the "Last run · …" label.
MAINTENANCE_IDS = ("temp_clean", "shader_cache_clean", "standby_purge")


def _pc_name() -> str:
    try:
        return os.environ.get("COMPUTERNAME") or "This PC"
    except Exception:
        return "This PC"


class DetectionJob(QThread):
    finished_detection = pyqtSignal(dict)

    def __init__(self, tweaks: list[dict], timer_active: bool, parent=None):
        super().__init__(parent)
        self.tweaks = tweaks
        self.timer_active = timer_active

    def run(self) -> None:
        results: dict[str, bool | None] = {}
        for tweak in self.tweaks:
            if self.isInterruptionRequested():
                return
            try:
                results[tweak["id"]] = detect_tweak(tweak, timer_active=self.timer_active)
            except Exception:
                results[tweak["id"]] = None
        self.finished_detection.emit(results)


class MainWindow(QWidget):
    def __init__(
        self,
        cfg: Config,
        detect: bool = True,
        start_monitor: bool = True,
        show_gate: bool = True,
    ):
        super().__init__()
        self.cfg = cfg
        self._detect_enabled = detect
        self._start_monitor = start_monitor
        self._show_gate = show_gate
        self._monitor_started = False
        self._gate_scheduled = False
        self._detection_started = False
        self._gate_blocking = False
        self.detection_job: DetectionJob | None = None
        self._job: QThread | None = None
        self._job_kind = ""
        self._progress: ProgressDialog | None = None
        self._preset_ids: list[str] = []
        self._detected: dict[str, bool | None] = {}
        self._restore_timer: QTimer | None = None
        self._license_ticks = 0
        self._update_job: UpdateCheckJob | None = None
        self._rpc_page = "dashboard"
        self._rpc_boosting: str | None = None
        self.discord_rpc = DiscordRPC()
        self.game_boost = GameBoostManager(
            self.cfg, self, global_timer_active=lambda: bool(self.executor.timer_active)
        )
        self.game_boost.status_changed.connect(self._on_boost_status)

        setup_logging()
        self.hwid = get_hwid()
        self.key_cache = KeyCache(self.hwid)
        self.license_payload = self.key_cache.load()
        self.executor = Executor(cfg)

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(logo_pixmap(64)))
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setMinimumSize(1080, 720)
        screen = QGuiApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else None
        if available is not None:
            width = min(1380, max(1080, int(available.width() * 0.94)))
            height = min(880, max(720, int(available.height() * 0.92)))
            self.resize(width, height)
            self.move(available.center() - self.rect().center())
        else:
            self.resize(1380, 880)

        self._build_ui()
        self._wire()
        self._install_shortcuts()

        self._refresh_license_ui()
        self._refresh_applied_views()
        self._sync_discord_rpc(force=True)
        if bool(self.cfg.get("discord_rpc", True)):
            self.discord_rpc.set_enabled(True)
        self.activity.set_restore_info(
            self.executor.state.data.get("restore", {}).get("last_success"),
            bool(self.cfg.auto_restore_point),
        )
        self.activity.append_log(
            f"{APP_NAME} v{__version__} ready · {'administrator' if is_admin() else 'standard user'} · "
            f"HWID {self.hwid}"
        )
        self.activity.append_log(
            f"{len(TWEAKS)} optimisations loaded · snapshot engine online"
        )

        self._license_timer = QTimer(self)
        self._license_timer.setInterval(30_000)
        self._license_timer.timeout.connect(self._tick_license)
        self._license_timer.start()

        if self._detect_enabled:
            QTimer.singleShot(450, self._start_detection)
        if self._show_gate:
            QTimer.singleShot(950, self._maybe_show_gate)
        QTimer.singleShot(1800, self._check_for_update)

    # ------------------------------------------------------------------
    # construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.bg = AuroraBackground(self, opaque=True)
        self.bg.setGeometry(self.rect())
        self.bg.lower()

        self.root = QWidget(self)
        self.root.setGeometry(self.rect())

        # No 1px inset around the root: the canvas now runs cleanly to the
        # window edge (the old sidebar footer/status strip left a stray line
        # here), and the rounded window region clips the corners instead.
        outer = QVBoxLayout(self.root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.titlebar = TitleBar(self.root)
        outer.addWidget(self.titlebar)

        body = QWidget(self.root)
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        self.sidebar = Sidebar(body)
        body_layout.addWidget(self.sidebar)

        content = QWidget(body)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        self.statusbar = SystemBar(is_admin(), content)
        content_layout.addWidget(self.statusbar)

        self.stack = QStackedWidget(content)
        self.stack.setStyleSheet("QStackedWidget { background: transparent; }")
        content_layout.addWidget(self.stack, 1)
        body_layout.addWidget(content, 1)
        outer.addWidget(body, 1)

        self.dashboard = DashboardPage(self.stack)
        self.tweaks = TweaksPage(self.stack)
        self.network = NetworkLabPage(self.stack)
        self.toolkit = GameToolkitPage(self.stack)
        self.activity = ActivityPage(self.stack)
        self.settings = SettingsPage(self.stack)
        for page in (
            self.dashboard,
            self.tweaks,
            self.network,
            self.toolkit,
            self.activity,
            self.settings,
        ):
            self.stack.addWidget(page)
        self.settings.load_from_config(self.cfg)

        self.overlay = FpsOverlay()

        self.activation = ActivationOverlay(self.root, self.cfg, self.hwid)
        self.activation.setGeometry(self.root.rect())
        self.toast = Toast(self.root)

        self._round_timer = QTimer(self)
        self._round_timer.setSingleShot(True)
        self._round_timer.setInterval(90)
        self._round_timer.timeout.connect(self._apply_window_shape)

    def _wire(self) -> None:
        self.sidebar.nav_selected.connect(self._navigate)
        self.statusbar.license_clicked.connect(self._open_activation)
        self.statusbar.elevate_clicked.connect(self._ask_elevation)
        self.statusbar.monitor.updated.connect(self.dashboard.set_metrics)
        self.statusbar.monitor.gpu_updated.connect(
            lambda stats: self.dashboard.set_gpu_name(stats.get("name", "GPU"))
        )

        self.dashboard.preset_requested.connect(self._on_preset)
        self.dashboard.category_selected.connect(lambda cid: self._navigate("cat:" + cid))
        self.dashboard.nav_requested.connect(self._navigate)
        self.dashboard.quick_action.connect(self._on_quick_action)
        self.dashboard.search_requested.connect(self._search_from_dashboard)

        self.network.dns_applied.connect(self._toast)
        self.toolkit.toast_requested.connect(self._toast)
        self.game_boost.game_detected.connect(self._on_game_detected)

        self.tweaks.apply_requested.connect(self._apply_tweak)
        self.tweaks.revert_requested.connect(self._revert_tweak)
        self.tweaks.details_requested.connect(self._show_details)
        self.tweaks.lock_requested.connect(self._on_lock_requested)
        self.tweaks.preset_requested.connect(self._on_preset)
        self.tweaks.category_cleared.connect(lambda: self.sidebar.set_active("all"))

        self.activity.create_restore_requested.connect(self._create_restore_point)
        self.activity.revert_all_requested.connect(self._revert_all)
        self.activity.revert_tweak_requested.connect(self._revert_tweak)
        self.activity.open_system_restore_requested.connect(self._open_system_restore)
        self.activity.open_logs_requested.connect(lambda: self._open_folder(logs_dir()))
        self.activity.open_data_requested.connect(lambda: self._open_folder(data_dir()))

        self.settings.activate_requested.connect(self._open_activation)
        self.settings.deactivate_requested.connect(self._deactivate_license)
        self.settings.settings_saved.connect(self._on_settings_saved)
        self.settings.export_profile_requested.connect(self._export_profile)
        self.settings.import_profile_requested.connect(self._import_profile)
        self.settings.reload_requested.connect(self._reload_config)
        self.settings.reset_config_requested.connect(self._reset_config)
        self.settings.open_data_requested.connect(lambda: self._open_folder(data_dir()))
        self.settings.open_logs_requested.connect(lambda: self._open_folder(logs_dir()))

        self.activation.activated.connect(self._on_activated)
        self.activation.toast_requested.connect(self._toast)
        self.activation.free_mode_requested.connect(self._on_free_mode)
        self.activation.quit_requested.connect(self.close)

    def _install_shortcuts(self) -> None:
        focus = QShortcut(QKeySequence("Ctrl+F"), self)
        focus.activated.connect(self._focus_search)
        rescan = QShortcut(QKeySequence("F5"), self)
        rescan.activated.connect(self._start_detection)
        dash = QShortcut(QKeySequence("Ctrl+1"), self)
        dash.activated.connect(lambda: self._navigate("dashboard"))
        library = QShortcut(QKeySequence("Ctrl+2"), self)
        library.activated.connect(lambda: self._navigate("all"))
        activity = QShortcut(QKeySequence("Ctrl+3"), self)
        activity.activated.connect(lambda: self._navigate("activity"))
        settings = QShortcut(QKeySequence("Ctrl+4"), self)
        settings.activated.connect(lambda: self._navigate("settings"))

    # ------------------------------------------------------------------
    # licence
    # ------------------------------------------------------------------
    def _is_licensed(self) -> bool:
        if not self.license_payload:
            return False
        return time_remaining(self.license_payload.get("expires_at")).total_seconds() > 0

    @staticmethod
    def _compact_remaining(payload: dict) -> str:
        seconds = int(time_remaining(payload.get("expires_at")).total_seconds())
        days, rem = divmod(max(0, seconds), 86400)
        hours, rem = divmod(rem, 3600)
        minutes = rem // 60
        if days:
            return f"Pro · {days}d"
        if hours:
            return f"Pro · {hours}h"
        return f"Pro · {minutes}m"

    def _refresh_license_ui(self) -> None:
        active = self._is_licensed()
        payload = self.license_payload if active else None
        if active and payload:
            chip = self._compact_remaining(payload)
            hint = f"{format_remaining(payload.get('expires_at'))}"
        else:
            chip = "Free mode"
            hint = "free mode · key unlocks all"
        self.statusbar.set_license(active, chip)
        self.dashboard.set_license(active, hint)
        self.tweaks.set_license(active)
        self.settings.set_license_info(payload, self.hwid, active)

    def _refresh_applied_views(self) -> None:
        applied = self.executor.state.data.get("applied", {})
        entries = sorted(
            applied.items(),
            key=lambda kv: str(kv[1].get("at", "")),
            reverse=True,
        )
        self.activity.set_applied(entries)
        restore = self.executor.state.data.get("restore", {})
        self.dashboard.set_maintenance_last(self._last_maintenance())
        self.activity.set_restore_info(restore.get("last_success"), bool(self.cfg.auto_restore_point))
        detected = sum(1 for value in self._detected.values() if value)
        licensed = self._is_licensed()
        hint = (
            format_remaining(self.license_payload.get("expires_at"))
            if licensed and self.license_payload
            else "free mode · key unlocks all"
        )
        self.dashboard.set_counts(len(entries), detected, licensed, hint, bool(self.cfg.auto_restore_point))
        self._sync_discord_rpc()

    def _tick_license(self) -> None:
        self._license_ticks += 1
        active_before = self._is_licensed()
        payload = self.key_cache.load()
        self.license_payload = payload
        active_after = self._is_licensed()
        if active_before and not active_after:
            self._toast("Your licence has expired. High-impact tweaks are locked again.", "warning")
            self.activity.append_log("Licence expired — Bleed switched back to free mode.")
            self._refresh_license_ui()
            if not self.cfg.free_tier:
                self.activation.present(True, "Your licence expired. Enter a new key to continue.")
        else:
            self._refresh_license_ui()
        if active_after and self._license_ticks % 10 == 0:
            self.key_cache.touch()

    def _last_maintenance(self) -> str | None:
        runs = []
        for tid in MAINTENANCE_IDS:
            value = self.executor.state.last_run(tid)
            if value:
                runs.append(str(value))
        return max(runs) if runs else None

    def _check_for_update(self) -> None:
        repo = str(self.cfg.get("updater.repo", "") or "").strip()
        if not repo:
            return
        if self._update_job and self._update_job.isRunning():
            return
        job = UpdateCheckJob(repo, self)
        job.result.connect(self._on_update_result)
        job.finished.connect(self._update_job_done)
        self._update_job = job
        job.start()

    def _update_job_done(self) -> None:
        job = self._update_job
        self._update_job = None
        if job is not None:
            job.deleteLater()

    def _on_update_result(self, info: object) -> None:
        if info:
            self.dashboard.show_update_banner(dict(info))

    def _on_boost_status(self, message: str) -> None:
        self.activity.append_log(message)
        msg = str(message or "")
        # Track boosted game name for Rich Presence.
        if msg.lower().startswith("boosting "):
            # "Boosting X – 0.5 ms timer – Ultimate power"
            name = msg[len("Boosting "):]
            for sep in (" – ", " - ", " \u2013 ", " \u2014 "):
                if sep in name:
                    name = name.split(sep, 1)[0]
                    break
            self._rpc_boosting = name.strip() or None
        elif msg.lower().startswith("idle"):
            self._rpc_boosting = None
        self._sync_discord_rpc()

    def _sync_discord_rpc(self, force: bool = False) -> None:
        """Push the current UI state to Discord Rich Presence (non-blocking)."""
        rpc = getattr(self, "discord_rpc", None)
        if rpc is None:
            return
        try:
            applied = len(self.executor.state.data.get("applied", {}))
        except Exception:
            applied = 0
        total = len(TWEAKS)
        boosting = getattr(self, "_rpc_boosting", None)
        page = getattr(self, "_rpc_page", "dashboard")
        if boosting:
            state = f"Boosting {boosting}"
        elif page in ("network", "toolkit"):
            state = "Testing Latency & Frame Pacing"
        else:
            state = f"Idle · {applied}/{total} tweaks active"
        try:
            rpc.update(state=state, details=DETAILS_LINE)
        except Exception:
            pass

    def _on_game_detected(self, name: str, _exe: str = "") -> None:
        dlg = ConfirmDialog(
            self,
            f"{name} detected",
            "Boost it while it runs?",
            "Bleed will raise its priority, hold a 0.5 ms timer resolution and switch to the "
            "Ultimate Performance power plan. Everything is restored when the game closes.",
            "Boost",
            accent=theme.ACCENT,
            icon="bolt",
        )
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.action == "apply":
            self.game_boost.approve(name)
        else:
            self.game_boost.decline(name)

    def _maybe_show_gate(self) -> None:
        if self._is_licensed():
            return
        self._gate_scheduled = True
        blocking = not self.cfg.free_tier
        self._gate_blocking = blocking
        self.activation.present(blocking)

    def _open_activation(self) -> None:
        self.activation.present(False)

    def _on_activated(self, payload: dict) -> None:
        self.license_payload = payload
        self._gate_blocking = False
        self._refresh_license_ui()
        self._refresh_applied_views()
        self._toast("Licence activated — every optimisation is unlocked.", "success")
        self.activity.append_log(f"Licence activated · {payload.get('plan', '24h')} plan")

    def _on_free_mode(self) -> None:
        self._toast("Free mode: cleaning tools are available; high-impact tweaks and presets are locked.", "info")
        self.activity.append_log("Continuing in free mode.")

    def _deactivate_license(self) -> None:
        dlg = ConfirmDialog(
            self,
            "Deactivate this licence?",
            "The cached key on this PC will be removed",
            "Bleed will immediately return to free mode. Your key is not invalidated on the server and can be activated again later.",
            "Deactivate",
            accent=theme.WARNING,
            icon="key",
        )
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.action != "apply":
            return
        self.key_cache.clear()
        self.license_payload = None
        self._refresh_license_ui()
        self._refresh_applied_views()
        self._toast("Licence removed from this PC.", "info")
        self.activity.append_log("Cached licence removed from this PC.")
        if not self.cfg.free_tier:
            self.activation.present(True, "No licence is cached. Enter a key to continue.")

    # ------------------------------------------------------------------
    # navigation
    # ------------------------------------------------------------------
    def _navigate(self, key: str) -> None:
        if key == "dashboard":
            self.stack.setCurrentWidget(self.dashboard)
        elif key == "all":
            self.tweaks.set_category(None)
            self.stack.setCurrentWidget(self.tweaks)
        elif key.startswith("cat:"):
            self.tweaks.set_category(key.split(":", 1)[1])
            self.stack.setCurrentWidget(self.tweaks)
        elif key == "network":
            self.stack.setCurrentWidget(self.network)
        elif key == "toolkit":
            self.stack.setCurrentWidget(self.toolkit)
        elif key == "activity":
            self._refresh_applied_views()
            self.stack.setCurrentWidget(self.activity)
        elif key == "settings":
            self.settings.load_from_config(self.cfg)
            self.stack.setCurrentWidget(self.settings)
        self.sidebar.set_active(key)
        self._rpc_page = key
        self._sync_discord_rpc()

    def _focus_search(self) -> None:
        self._navigate("all")
        self.tweaks.search.focus()

    def _search_from_dashboard(self, text: str) -> None:
        self._navigate("all")
        self.tweaks.focus_search(text)

    def _open_folder(self, path) -> None:
        if not open_folder(str(path)):
            self._toast("Could not open the folder.", "error")

    # ------------------------------------------------------------------
    # activation gating helpers
    # ------------------------------------------------------------------
    def _require_license(self, message: str) -> bool:
        if self._is_licensed():
            return True
        self.activation.present(False, message)
        return False

    def _on_lock_requested(self, tweak: dict) -> None:
        self._require_license(
            f"“{tweak['name']}” is a high-impact optimisation. Activate a key to unlock it."
        )

    def _detail_license(self, tweak: dict) -> None:
        self.activation.present(
            False,
            f"“{tweak['name']}” is part of Bleed Pro. Activate a key to apply it.",
        )

    # ------------------------------------------------------------------
    # tweak actions
    # ------------------------------------------------------------------
    def _apply_tweak(self, tweak: dict) -> None:
        tid = tweak["id"]
        if tweak.get("impact") == "high" and not self._is_licensed():
            self._require_license(
                f"“{tweak['name']}” is locked in free mode. Activate a key to unlock all high-impact tweaks."
            )
            self.tweaks.set_applied(tid, self.executor.state.is_applied(tid))
            return
        if tweak.get("admin", True) and not is_admin():
            self.tweaks.set_applied(tid, self.executor.state.is_applied(tid))
            self._ask_elevation(
                f"“{tweak['name']}” changes protected system settings. Bleed must restart with administrator rights."
            )
            return
        if self._job and self._job.isRunning():
            self._toast("Another operation is still running. Wait for it to finish.", "warning")
            self.tweaks.set_applied(tid, self.executor.state.is_applied(tid))
            return

        self.activity.append_log(f"▶ Applying {tweak['name']}…")
        self.tweaks.set_busy(tid, True, "Applying…")
        job = TweakJob(self.executor, tweak, "apply", self)
        job.log_line.connect(self.activity.append_log)
        job.finished_result.connect(lambda result: self._on_tweak_result(result, tweak, "apply"))
        job.finished.connect(lambda: self._cleanup_job(job))
        self._job = job
        self._job_kind = "tweak"
        job.start()

    def _revert_tweak(self, tweak: dict) -> None:
        tid = tweak.get("id")
        if not tid:
            return
        if tweak.get("admin", True) and not is_admin():
            self.tweaks.set_applied(tid, self.executor.state.is_applied(tid))
            self._ask_elevation(
                f"Reverting “{tweak['name']}” needs administrator rights to restore protected settings."
            )
            return
        if self._job and self._job.isRunning():
            self._toast("Another operation is still running. Wait for it to finish.", "warning")
            self.tweaks.set_applied(tid, self.executor.state.is_applied(tid))
            return

        self.activity.append_log(f"↩ Reverting {tweak['name']}…")
        self.tweaks.set_busy(tid, True, "Restoring…")
        job = TweakJob(self.executor, tweak, "revert", self)
        job.log_line.connect(self.activity.append_log)
        job.finished_result.connect(lambda result: self._on_tweak_result(result, tweak, "revert"))
        job.finished.connect(lambda: self._cleanup_job(job))
        self._job = job
        self._job_kind = "tweak"
        job.start()

    def _on_tweak_result(self, result: OpResult, tweak: dict, mode: str) -> None:
        tid = result.tweak_id or tweak["id"]
        self.tweaks.set_busy(tid, False)
        if result.ok:
            if mode == "apply":
                self.tweaks.set_applied(tid, True)
                self._detected[tid] = True
                self._toast(result.message, "success")
            else:
                self.tweaks.set_applied(tid, False)
                self._detected[tid] = False
                self._toast(result.message, "success")
            self.activity.append_log(result.message)
            if result.needs_reboot:
                self._toast("Reboot recommended to finish applying the change.", "warning")
            if result.warning:
                self._toast("System Restore point unavailable: " + result.warning[:160], "warning")
            self._refresh_applied_views()
        else:
            self.tweaks.show_result(tid, False, result.message)
            self.activity.append_log("✗ " + result.message)
            self._toast(result.message, "error")
            if result.code == "admin":
                self._ask_elevation("Administrator rights are required for this change.")
            self._refresh_applied_views()

    def _show_details(self, tweak: dict) -> None:
        tid = tweak["id"]
        dlg = TweakDetailDialog(self, tweak, self.executor.state.is_applied(tid), self._is_licensed())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        if dlg.action == "apply":
            self._apply_tweak(tweak)
        elif dlg.action == "revert":
            self._revert_tweak(tweak)
        elif dlg.action == "license":
            self._detail_license(tweak)

    def _on_preset(self, key: str) -> None:
        if key == "revert":
            self._revert_all()
            return
        preset = PRESETS.get(key)
        if not preset:
            return
        # Safe Quick Boost is beginner-safe and free (all low/medium impact).
        if key != "beginner" and not self._is_licensed():
            self.activation.present(
                False,
                "Presets combine high-impact optimisations. Activate a key to run Safe Balanced or Competitive Max FPS.",
            )
            return
        if not is_admin():
            self._ask_elevation(
                f"The {preset['name']} preset changes protected system settings."
            )
            return
        if self._job and self._job.isRunning():
            self._toast("Another operation is still running. Wait for it to finish.", "warning")
            return

        dialog = PresetDialog(self, preset, True)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if dialog.action == "license":
            self._open_activation()
            return
        if dialog.action != "apply":
            return

        ids = list(preset["ids"])
        self._preset_ids = ids
        self.tweaks.set_cards_busy(ids, True, "Queued…")
        self.activity.append_log(f"▶ Running preset: {preset['name']} ({len(ids)} tweaks)")
        progress = ProgressDialog(
            self,
            f"Applying {preset['name']}",
            "Bleed is creating a restore point, then applying each optimisation safely.",
            icon="rocket" if key == "competitive" else "shield",
            accent=theme.ACCENT if key == "safe" else theme.ACCENT_2,
        )
        progress.set_progress(0, len(ids), "Preparing…")
        progress.show()
        self._progress = progress

        job = PresetJob(self.executor, preset, self)
        job.log_line.connect(self.activity.append_log)
        job.progress.connect(progress.set_progress)
        job.finished_result.connect(lambda result: self._on_preset_result(result, preset, progress))
        job.finished.connect(lambda: self._cleanup_job(job))
        self._job = job
        self._job_kind = "preset"
        job.start()

    def _on_preset_result(self, result: OpResult, preset: dict, progress: ProgressDialog) -> None:
        ids = list(preset["ids"])
        self.tweaks.set_cards_busy(ids, False)
        if progress.isVisible():
            progress.close()
        if self._progress is progress:
            self._progress = None
        if result.ok:
            for tid in result.applied:
                self.tweaks.set_applied(tid, True)
                self._detected[tid] = True
            for tid in result.failed:
                self.tweaks.set_applied(tid, self.executor.state.is_applied(tid))
            self._toast(result.message, "warning" if result.failed else "success")
            self.activity.append_log(result.message)
            if preset.get("name"):
                try:
                    self.dashboard.show_boost_summary(
                        str(preset["name"]),
                        len(result.applied),
                        len(result.failed),
                        len(preset.get("ids") or []),
                    )
                except Exception:
                    pass
        else:
            self._toast(result.message, "error")
            self.activity.append_log("✗ " + result.message)
        if result.warning:
            self._toast("System Restore point unavailable: " + str(result.warning)[:160], "warning")
        self._refresh_applied_views()

    def _revert_all(self) -> None:
        applied = self.executor.state.data.get("applied", {})
        if not applied:
            self._toast("There are no Bleed-applied optimisations to revert.", "info")
            return
        if not is_admin():
            self._ask_elevation("Reverting system changes requires administrator rights.")
            return
        if self._job and self._job.isRunning():
            self._toast("Another operation is still running. Wait for it to finish.", "warning")
            return
        entries = sorted(applied.items(), key=lambda kv: str(kv[1].get("at", "")), reverse=True)
        dialog = RevertAllDialog(self, entries)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.action != "revert":
            return

        self.activity.set_revert_busy(True)
        self.activity.append_log(f"↩ Reverting {len(entries)} optimisations…")
        progress = ProgressDialog(
            self,
            "Reverting all optimisations",
            "Snapshotted registry values, services, DNS and power settings are being restored.",
            icon="refresh",
            accent=theme.WARNING,
        )
        progress.set_indeterminate("Restoring snapshots…")
        progress.show()
        self._progress = progress

        job = RevertAllJob(self.executor, self)
        job.log_line.connect(self.activity.append_log)
        job.log_line.connect(progress.set_detail)
        job.finished_result.connect(lambda result: self._on_revert_all_result(result, progress))
        job.finished.connect(lambda: self._cleanup_job(job))
        self._job = job
        self._job_kind = "revert-all"
        job.start()

    def _on_revert_all_result(self, result: OpResult, progress: ProgressDialog) -> None:
        self.activity.set_revert_busy(False)
        if progress.isVisible():
            progress.close()
        if self._progress is progress:
            self._progress = None
        if result.ok:
            for tid in result.applied:
                self.tweaks.set_applied(tid, False)
                self._detected[tid] = False
            self._toast(result.message, "warning" if result.failed else "success")
        else:
            self._toast(result.message, "error")
        self.activity.append_log(result.message)
        self._refresh_applied_views()

    def _create_restore_point(self) -> None:
        if not is_admin():
            self._ask_elevation("Creating a System Restore point requires administrator rights.")
            return
        if self._job and self._job.isRunning():
            self._toast("Another operation is still running. Wait for it to finish.", "warning")
            return
        self.activity.set_restore_busy(True)
        self.activity.append_log("Creating a Windows System Restore point…")
        job = RestorePointJob(self.executor, self)
        job.log_line.connect(self.activity.append_log)
        job.finished_result.connect(self._on_restore_result)
        job.finished.connect(lambda: self._cleanup_job(job))
        self._job = job
        self._job_kind = "restore"
        job.start()

    def _on_restore_result(self, result: OpResult) -> None:
        self.activity.set_restore_busy(False)
        if result.ok:
            self._toast("Restore point created.", "success")
        else:
            self._toast(result.message, "warning")
        self.activity.append_log(result.message)
        self._refresh_applied_views()

    def _on_quick_action(self, action: str) -> None:
        if action == "restore_point":
            self._create_restore_point()
            return
        if action == "revert_all":
            self._revert_all()
            return
        tweak = get_tweak(action)
        if tweak:
            self._apply_tweak(tweak)

    def _cleanup_job(self, job: QThread) -> None:
        if self._job is job:
            self._job = None
            self._job_kind = ""
        job.deleteLater()

    # ------------------------------------------------------------------
    # detection
    # ------------------------------------------------------------------
    def _start_detection(self) -> None:
        if not self._detect_enabled:
            return
        try:
            running = bool(self.detection_job and self.detection_job.isRunning())
        except RuntimeError:
            running = False
            self.detection_job = None
        if running:
            return
        self._detection_started = True
        self.tweaks.set_scanning(True)
        job = DetectionJob(TWEAKS, self.executor.timer_active, self)
        job.finished_detection.connect(self._on_detection)
        job.finished.connect(lambda: self._detection_finished(job))
        self.detection_job = job
        job.start()

    def _detection_finished(self, job: DetectionJob) -> None:
        if self.detection_job is job:
            self.detection_job = None
        job.deleteLater()

    def _on_detection(self, results: dict) -> None:
        self._detected = dict(results)
        for tweak in TWEAKS:
            tid = tweak["id"]
            managed = self.executor.state.is_applied(tid)
            if tweak.get("one_shot"):
                managed = managed or bool(self.executor.state.last_run(tid))
            self.tweaks.set_detected(tid, results.get(tid), applied=managed)
        self.tweaks.set_scanning(False)
        self._refresh_applied_views()
        active = sum(1 for value in results.values() if value)
        self.activity.append_log(f"System scan complete · {active} optimisation(s) already active.")

    # ------------------------------------------------------------------
    # settings
    # ------------------------------------------------------------------
    def _merge_config(self, payload: dict) -> None:
        for key, value in payload.items():
            if isinstance(value, dict) and isinstance(self.cfg.data.get(key), dict):
                self.cfg.data[key].update(value)
            else:
                self.cfg.data[key] = value

    def _on_settings_saved(self, payload: dict) -> None:
        acrylic_before = bool(self.cfg.get("acrylic", True))
        free_before = bool(self.cfg.free_tier)
        blocker_before = is_blocked()
        self._merge_config(payload)
        self.cfg.save()

        # game boost: restart the poller with the new profile list
        self.game_boost.stop()
        self.game_boost.load_config()
        self.game_boost.start()

        # fps / crosshair overlay
        if bool(payload.get("overlay", False)):
            self.overlay.start_overlay()
        else:
            self.overlay.stop_overlay()

        # Discord Rich Presence (connects/closes on a background thread)
        self._sync_discord_rpc(force=True)
        self.discord_rpc.set_enabled(bool(payload.get("discord_rpc", True)))

        # windows update / driver blocker (applied immediately on save)
        if bool(payload.get("update_blocker", False)) != blocker_before:
            self._set_update_blocker(bool(payload.get("update_blocker", False)))

        self._refresh_license_ui()
        self._refresh_applied_views()
        self.activity.append_log("Settings saved.")
        self._toast("Settings saved.", "success")
        if bool(self.cfg.get("acrylic", True)) != acrylic_before:
            self._toast("Acrylic blur will take effect the next time Bleed starts.", "info")
        if free_before and not self.cfg.free_tier and not self._is_licensed():
            self.activation.present(True, "Free mode is disabled. Enter a licence key to continue.")

    def _set_update_blocker(self, enable: bool) -> None:
        ok, message = (apply_block() if enable else remove_block())
        self._toast(message, "success" if ok else "error")
        self.activity.append_log("Windows Update blocker: " + message)
        self.settings.set_blocker_status(is_blocked())

    # ------------------------------------------------------------------
    # profiles (export / import .bleed)
    # ------------------------------------------------------------------
    def _export_profile(self) -> None:
        ids = self.executor.state.applied_ids()
        if not ids:
            self._toast("Nothing to export yet — apply a few tweaks first.", "warning")
            return
        suggested = f"bleed-profile-{len(ids)}-tweaks.bleed"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Bleed profile", suggested,
            "Bleed profile (*.bleed);;JSON (*.json)",
        )
        if not path:
            return
        threads, ram = detect_specs()
        payload = build_profile(
            ids,
            {
                "auto_restore_point": bool(self.cfg.auto_restore_point),
                "acrylic": bool(self.cfg.get("acrylic", False)),
            },
            name=f"Bleed profile · {len(ids)} tweaks",
            author=_pc_name(),
            hardware=f"{threads} threads · {ram} GB RAM",
        )
        if save_profile(Path(path), payload):
            self._toast(f"Exported {len(ids)} tweaks to a .bleed profile.", "success")
            self.activity.append_log(f"Exported profile: {len(ids)} tweaks.")
        else:
            self._toast("Could not write the profile file.", "error")

    def _import_profile(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Bleed profile", "",
            "Bleed profile (*.bleed);;JSON (*.json)",
        )
        if not path:
            return
        data = load_profile(Path(path))
        parsed = parse_profile(data) if data else {"error": "Could not read that file."}
        if parsed.get("error"):
            self._toast(str(parsed["error"]), "error")
            return
        ids = list(parsed["tweaks"])
        licensed = self._is_licensed()
        lines = []
        pro_locked = 0
        for tid in ids[:7]:
            meta = TWEAK_BY_ID.get(tid)
            if not meta:
                continue
            marker = ""
            if meta.get("impact") == "high" and not licensed:
                marker = "  [24h key]"
                pro_locked += 1
            lines.append("•  " + meta["name"] + marker)
        if len(ids) > 7:
            lines.append(f"… and {len(ids) - 7} more")
        if pro_locked:
            lines.append(f"\n{pro_locked} high-impact tweak(s) need a key — they will be skipped on Free mode.")
        meta_lines = []
        if parsed.get("author"):
            meta_lines.append("by " + str(parsed["author"]))
        if parsed.get("hardware"):
            meta_lines.append(str(parsed["hardware"]))
        subtitle = str(parsed["name"]) + (("  ·  " + " · ".join(meta_lines)) if meta_lines else "")
        dlg = ConfirmDialog(
            self,
            f"Apply imported profile ({len(ids)} tweaks)?",
            subtitle,
            "\n".join(lines),
            "Apply profile",
            accent=theme.ACCENT,
            icon="download",
        )
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.action != "apply":
            return
        # Free tier: drop Pro-only tweaks (they stay locked) and tell the user.
        if not licensed:
            skipped = [i for i in ids if TWEAK_BY_ID.get(i, {}).get("impact") == "high"]
            ids = [i for i in ids if i not in skipped]
            if skipped:
                self._toast(
                    f"Skipped {len(skipped)} high-impact tweak(s) — they need a licence key.",
                    "warning",
                )
            if not ids:
                self._toast("No applicable tweaks left on Free mode. Activate a key to apply this profile.", "warning")
                return
        if not is_admin():
            self._ask_elevation("Applying an imported profile changes protected system settings.")
            return
        if self._job and self._job.isRunning():
            self._toast("Another operation is still running. Wait for it to finish.", "warning")
            return
        self.activity.append_log(f"▶ Applying imported profile: {parsed['name']} ({len(ids)} tweaks)")
        progress = ProgressDialog(
            self,
            f"Applying {parsed['name']}",
            "Bleed is creating a restore point, then applying each optimisation safely.",
            icon="download",
            accent=theme.ACCENT,
        )
        progress.set_progress(0, len(ids), "Preparing…")
        progress.show()
        self._progress = progress
        preset = {"name": str(parsed["name"]), "ids": ids}
        job = PresetJob(self.executor, preset, self)
        job.log_line.connect(self.activity.append_log)
        job.progress.connect(progress.set_progress)
        job.finished_result.connect(lambda result: self._on_preset_result(result, preset, progress))
        job.finished.connect(lambda: self._cleanup_job(job))
        self._job = job
        self._job_kind = "preset"
        job.start()

    def _reload_config(self) -> None:
        self.cfg.load()
        self.settings.load_from_config(self.cfg)
        self._refresh_license_ui()
        self._refresh_applied_views()
        self._toast("Configuration reloaded.", "info")

    def _reset_config(self) -> None:
        dlg = ConfirmDialog(
            self,
            "Reset configuration?",
            "Server URLs, toggles and preferences return to defaults",
            "Your licence cache and applied optimisations are kept. Only config.json is reset.",
            "Reset settings",
            accent=theme.WARNING,
            icon="refresh",
        )
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.action != "apply":
            return
        self.cfg.data = copy.deepcopy(DEFAULT_CONFIG)
        self.cfg.save()
        self.settings.load_from_config(self.cfg)
        self._refresh_license_ui()
        self._refresh_applied_views()
        self._toast("Configuration reset to defaults.", "info")

    # ------------------------------------------------------------------
    # misc actions
    # ------------------------------------------------------------------
    def _ask_elevation(self, message: str = "") -> None:
        if is_admin():
            self._toast("Bleed is already running with administrator rights.", "info")
            return
        body = message or (
            "Most system optimisations need administrator rights. Bleed can restart itself "
            "with a Windows UAC prompt."
        )
        dlg = ConfirmDialog(
            self,
            "Administrator rights required",
            "Restart Bleed as administrator",
            body + "\n\nYou can keep using free mode without restarting, but protected tweaks will fail.",
            "Restart as administrator",
            accent=theme.WARNING,
            icon="shield",
        )
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.action != "apply":
            return
        if relaunch_as_admin():
            self.activity.append_log("Relaunching with administrator rights…")
            QTimer.singleShot(180, QApplication.instance().quit)
        else:
            self._toast("Elevation was cancelled or failed.", "warning")

    def _open_system_restore(self) -> None:
        try:
            subprocess.Popen(["rstrui.exe"], close_fds=True)
            self.activity.append_log("Opened Windows System Restore.")
        except Exception as exc:
            self._toast(f"Could not open System Restore: {exc}", "error")

    def _toast(self, message: str, kind: str = "info") -> None:
        try:
            self.toast.show_message(message, kind)
            self.toast.raise_()
            self.toast._recalc()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # window chrome
    # ------------------------------------------------------------------
    def _apply_window_shape(self) -> None:
        if self.isMaximized() or self.isFullScreen():
            apply_rounded_window(self, 0)
        else:
            apply_rounded_window(self, 16)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.bg.setGeometry(self.rect())
        self.root.setGeometry(self.rect())
        self.activation.setGeometry(self.root.rect())
        if self.toast.isVisible():
            self.toast._recalc()
        self._round_timer.start()

    def changeEvent(self, event):  # noqa: N802
        if event.type() == QEvent.Type.WindowStateChange:
            self.titlebar.set_maximized(self.isMaximized())
            self._round_timer.start()
        super().changeEvent(event)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self._start_monitor and not self._monitor_started:
            self._monitor_started = True
            self.statusbar.start()
        self.game_boost.start()
        prefer_dark_titlebar(self)
        if bool(self.cfg.get("acrylic", False)):
            enable_acrylic(self, "#0B0D14", 0xD8)
        # Round immediately so the first visible frame is not a square flash.
        self._apply_window_shape()
        self._round_timer.start()
        if not self._gate_scheduled and self._show_gate and not self._is_licensed():
            QTimer.singleShot(950, self._maybe_show_gate)

    def closeEvent(self, event):  # noqa: N802
        if self._job and self._job.isRunning():
            self._toast("An optimisation is still running. Wait for it to finish before closing.", "warning")
            event.ignore()
            return
        try:
            if self.executor.timer_active:
                self.executor._do_timer(False, lambda _m: None)
        except Exception:
            pass
        try:
            if self._start_monitor:
                self.statusbar.stop()
        except Exception:
            pass
        try:
            self.game_boost.stop()
        except Exception:
            pass
        try:
            self.overlay.stop_overlay()
        except Exception:
            pass
        try:
            self.network.shutdown()
        except Exception:
            pass
        try:
            self.discord_rpc.shutdown()
        except Exception:
            pass
        try:
            job = getattr(self, "detection_job", None)
            if job and job.isRunning():
                job.requestInterruption()
                if not job.wait(2500):
                    job.terminate()
                    job.wait(800)
        except Exception:
            pass
        try:
            job = getattr(self, "_update_job", None)
            if job and job.isRunning():
                job.requestInterruption()
                job.wait(1500)
        except Exception:
            pass
        try:
            self.activation.shutdown()
        except Exception:
            pass
        super().closeEvent(event)
