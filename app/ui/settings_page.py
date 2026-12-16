"""Settings: licence, verification server, safety behaviour, data paths."""
from __future__ import annotations

from datetime import datetime, timezone

from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication, QIcon
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__, theme
from ..config import Config
from ..key_auth import format_remaining, mask_key
from ..paths import data_dir, log_path
from ..update_blocker import is_blocked
from .common import FieldRow, HintBox, Panel, ScrollPage, ToggleRow, rgba, section_title
from .icons import icon_for_label


def _pretty_date(value: str | None) -> str:
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone().strftime("%d %b %Y · %H:%M")
    except Exception:
        return str(value)


class SettingsPage(ScrollPage):
    activate_requested = pyqtSignal()
    deactivate_requested = pyqtSignal()
    settings_saved = pyqtSignal(dict)
    reload_requested = pyqtSignal()
    reset_config_requested = pyqtSignal()
    factory_reset_requested = pyqtSignal()
    open_data_requested = pyqtSignal()
    open_logs_requested = pyqtSignal()
    export_profile_requested = pyqtSignal()
    import_profile_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent, margins=(30, 26, 30, 36))
        self._active = False
        self._hwid = ""
        self._expiry_at: str | None = None
        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._refresh_countdown)
        self._countdown_timer.start()

        title = QLabel("Settings")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 24px; font-weight: 600; letter-spacing: -0.3px;"
        )
        subtitle = QLabel(
            "Licence, verification server and safety preferences. Changes apply immediately after saving."
        )
        subtitle.setWordWrap(True)
        subtitle.setMinimumWidth(0)
        subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        subtitle.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px;")
        self.layout.addWidget(title)
        self.layout.addWidget(subtitle)

        # ---- licence ------------------------------------------------------
        self.layout.addWidget(section_title("Licence & activation", "HWID-locked · 1 PC per key"))
        licence_panel = Panel()
        lp = QHBoxLayout(licence_panel)
        lp.setContentsMargins(18, 16, 18, 16)
        lp.setSpacing(20)

        left = QVBoxLayout()
        left.setSpacing(5)
        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.status_chip = QLabel("Free mode")
        self.status_chip.setStyleSheet(
            "color: #E0C08A; background: rgba(224,163,63,0.09);"
            " border: 1px solid rgba(224,163,63,0.24); border-radius: 7px;"
            " padding: 3px 8px; font-size: 10px; font-weight: 500;"
        )
        status_row.addWidget(self.status_chip)
        self.plan_label = QLabel("No key cached")
        self.plan_label.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 10px;")
        status_row.addWidget(self.plan_label)
        status_row.addStretch(1)
        left.addLayout(status_row)

        self.key_label = QLabel("Activate with a 24h key to unlock high-impact tweaks and presets.")
        self.key_label.setWordWrap(True)
        self.key_label.setMinimumWidth(0)
        self.key_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.key_label.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 11px;")
        left.addWidget(self.key_label)

        self.expiry_label = QLabel("")
        self.expiry_label.setWordWrap(True)
        self.expiry_label.setMinimumWidth(0)
        self.expiry_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.expiry_label.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        left.addWidget(self.expiry_label)

        hwid_row = QHBoxLayout()
        hwid_row.setSpacing(8)
        hwid_caption = QLabel("HWID")
        hwid_caption.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600;"
        )
        hwid_row.addWidget(hwid_caption)
        self.hwid_label = QLabel("—")
        self.hwid_label.setStyleSheet(
            f"color: {theme.TEXT}; font-family: 'Cascadia Mono', 'Consolas', monospace;"
            " font-size: 11px;"
        )
        hwid_row.addWidget(self.hwid_label)
        copy_btn = QPushButton("Copy")
        copy_btn.setProperty("variant", "link")
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.clicked.connect(self._copy_hwid)
        hwid_row.addWidget(copy_btn)
        hwid_row.addStretch(1)
        left.addLayout(hwid_row)

        self.countdown_label = QLabel("No active key")
        self.countdown_label.setStyleSheet(
            f"color: {theme.WARNING}; font-size: 10px; font-weight: 600;"
        )
        left.addWidget(self.countdown_label)
        lp.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(7)
        self.activate_btn = QPushButton("Activate with a key")
        self.activate_btn.setProperty("variant", "primary")
        self.activate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.activate_btn.setMinimumHeight(34)
        self.activate_btn.clicked.connect(self.activate_requested.emit)
        right.addWidget(self.activate_btn)
        self.deactivate_btn = QPushButton("Deactivate this PC")
        self.deactivate_btn.setProperty("variant", "ghost")
        self.deactivate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.deactivate_btn.setMinimumHeight(32)
        self.deactivate_btn.clicked.connect(self.deactivate_requested.emit)
        right.addWidget(self.deactivate_btn)
        right.addStretch(1)
        lp.addLayout(right)
        self.layout.addWidget(licence_panel)

        # ---- server -------------------------------------------------------
        self.layout.addWidget(section_title("Verification server", "REST · Panda Auth / Keyrblx / custom"))
        server_panel = Panel()
        sp = QVBoxLayout(server_panel)
        sp.setContentsMargins(18, 14, 18, 16)
        sp.setSpacing(2)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(0)
        self.f_url = FieldRow(
            "API endpoint",
            "https://your-domain.com/api/verify",
            hint="POST endpoint that receives {key, hwid, product_id, nonce, timestamp}. X-API-Key and optional X-Signature are sent as headers.",
        )
        self.f_api_key = FieldRow(
            "API key (optional)", "sent as X-API-Key", password=True
        )
        self.f_hmac = FieldRow(
            "HMAC secret (optional)",
            "used to sign the JSON body with X-Signature",
            password=True,
        )
        self.f_product = FieldRow("Product ID", "bleed")
        self.f_checkpoint = FieldRow(
            "Free-key checkpoint URL",
            "https://kys.linkvertise.lol/DTOM/4e5d6fc7-fcf5-419e-aa6a-3537aa074a75",
            hint="Opened by “Get Free 24h Key”. Replace only if you rotate the checkpoint link.",
        )
        self.f_timeout = FieldRow("Request timeout", "12", hint="Seconds before the verification request gives up.")
        grid.addWidget(self.f_url, 0, 0, 1, 2)
        grid.addWidget(self.f_api_key, 1, 0)
        grid.addWidget(self.f_hmac, 1, 1)
        grid.addWidget(self.f_product, 2, 0)
        grid.addWidget(self.f_timeout, 2, 1)
        grid.addWidget(self.f_checkpoint, 3, 0, 1, 2)
        sp.addLayout(grid)

        sp.addWidget(
            HintBox(
                "Responses accepted: valid / success / ok / status=active with expires_at, "
                "expiry, expiration, expires_in or duration. Nested {data:{…}} payloads also work.",
                theme.INFO,
                icon="info",
            )
        )

        save_row = QHBoxLayout()
        save_row.setSpacing(8)
        save_row.addStretch(1)
        self.saved_label = QLabel("")
        self.saved_label.setStyleSheet(f"color: {theme.SUCCESS}; font-size: 10px;")
        save_row.addWidget(self.saved_label)
        reload_btn = QPushButton("Reload")
        reload_btn.setProperty("variant", "ghost")
        reload_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reload_btn.clicked.connect(self.reload_requested.emit)
        save_row.addWidget(reload_btn)
        save_btn = QPushButton("Save settings")
        save_btn.setProperty("variant", "primary")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._save)
        save_row.addWidget(save_btn)
        sp.addSpacing(3)
        sp.addLayout(save_row)
        self.layout.addWidget(server_panel)

        # ---- safety -------------------------------------------------------
        self.layout.addWidget(section_title("Safety & behaviour"))
        behaviour_panel = Panel()
        bp = QVBoxLayout(behaviour_panel)
        bp.setContentsMargins(18, 8, 18, 10)
        bp.setSpacing(0)
        self.auto_restore_toggle = ToggleRow(
            "Create System Restore points automatically",
            "A checkpoint is requested before the first change in each cooldown window. Recommended.",
            checked=True,
        )
        self.free_tier_toggle = ToggleRow(
            "Allow free mode",
            "Without a key, users can view all tweaks and run basic cleaning, but high-impact tweaks and presets stay locked.",
            checked=True,
        )
        self.acrylic_toggle = ToggleRow(
            "Native window blur (acrylic)",
            "Uses Windows composition for frosted glass behind the app. Takes effect next launch.",
            checked=True,
        )
        self.discord_rpc_toggle = ToggleRow(
            "Discord Rich Presence",
            "Shows your bleed status in Discord (current page and active tweaks). Connects in the background and fails silently if Discord is closed.",
            checked=True,
        )
        for row in (self.auto_restore_toggle, self.free_tier_toggle, self.acrylic_toggle, self.discord_rpc_toggle):
            bp.addWidget(row)
            line = QFrame()
            line.setFixedHeight(1)
            line.setStyleSheet("background: rgba(255,255,255,0.06);")
            bp.addWidget(line)
        self.layout.addWidget(behaviour_panel)

        # ---- game boost ----------------------------------------------------
        self.layout.addWidget(section_title("Per-game auto boost", "priority + 0.5 ms timer while you play"))
        game_panel = Panel()
        gp = QVBoxLayout(game_panel)
        gp.setContentsMargins(18, 8, 18, 12)
        gp.setSpacing(2)
        self.game_boost_toggle = ToggleRow(
            "Auto-boost games while they run",
            "Raises the game's process priority and holds a 0.5 ms timer resolution, releasing both when the game closes.",
            checked=False,
        )
        gp.addWidget(self.game_boost_toggle)
        gp.addWidget(self._separator())
        self.f_game_exes = FieldRow(
            "Game executables",
            "cs2.exe, valorant.exe, fivem.exe",
            hint="Comma-separated .exe names. Bleed matches the running process name exactly.",
        )
        gp.addWidget(self.f_game_exes)
        self.boost_status = QLabel("Idle — no game configured")
        self.boost_status.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        gp.addWidget(self.boost_status)
        gp.addWidget(self._separator())
        self.overlay_toggle = ToggleRow(
            "FPS overlay & crosshair",
            "Shows live FPS, frame-time graph and a centre crosshair in a click-through overlay. Never hooks the game.",
            checked=False,
        )
        gp.addWidget(self.overlay_toggle)
        self.layout.addWidget(game_panel)

        # ---- windows update blocker ----------------------------------------
        self.layout.addWidget(section_title("Windows Update & driver blocker"))
        update_panel = Panel()
        up = QVBoxLayout(update_panel)
        up.setContentsMargins(18, 8, 18, 12)
        up.setSpacing(2)
        self.update_blocker_toggle = ToggleRow(
            "Pause Windows updates & driver auto-install",
            "Stops forced Windows and driver updates so nothing installs in the middle of a session. Reverts when switched off.",
            checked=False,
        )
        up.addWidget(self.update_blocker_toggle)
        self.blocker_status = QLabel("Checking status…")
        self.blocker_status.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        up.addWidget(self.blocker_status)
        self.layout.addWidget(update_panel)

        # ---- profiles ------------------------------------------------------
        self.layout.addWidget(section_title("Profiles", "share your tweak selection as a .bleed file"))
        profile_panel = Panel()
        pp = QHBoxLayout(profile_panel)
        pp.setContentsMargins(18, 14, 18, 14)
        pp.setSpacing(14)
        pcol = QVBoxLayout()
        pcol.setSpacing(2)
        ptitle = QLabel("Export / import custom profiles")
        ptitle.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px; font-weight: 600;")
        pcol.addWidget(ptitle)
        pdesc = QLabel(
            "Export your active tweak selection as a shareable .bleed file, or load a friend's "
            "profile to apply their exact set in one click."
        )
        pdesc.setWordWrap(True)
        pdesc.setMinimumWidth(0)
        pdesc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        pdesc.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        pcol.addWidget(pdesc)
        pp.addLayout(pcol, 1)
        export_btn = QPushButton("Export profile")
        export_btn.setProperty("variant", "ghost")
        export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        export_btn.setMinimumHeight(34)
        export_btn.setIcon(QIcon(icon_for_label("external", theme.TEXT_DIM, 14)))
        export_btn.setIconSize(QSize(14, 14))
        export_btn.clicked.connect(self.export_profile_requested.emit)
        pp.addWidget(export_btn)
        import_btn = QPushButton("Import profile")
        import_btn.setProperty("variant", "primary")
        import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        import_btn.setMinimumHeight(34)
        import_btn.setIcon(QIcon(icon_for_label("download", theme.ACCENT, 14)))
        import_btn.setIconSize(QSize(14, 14))
        import_btn.clicked.connect(self.import_profile_requested.emit)
        pp.addWidget(import_btn)
        self.layout.addWidget(profile_panel)

        # ---- data ---------------------------------------------------------
        self.layout.addWidget(section_title("Data & about", f"{APP_NAME} v{__version__}"))
        data_panel = Panel()
        dp = QHBoxLayout(data_panel)
        dp.setContentsMargins(18, 14, 18, 14)
        dp.setSpacing(20)
        paths_col = QVBoxLayout()
        paths_col.setSpacing(4)
        caption = QLabel("All data is stored locally")
        caption.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600;"
        )
        paths_col.addWidget(caption)
        for label, value in (
            ("Data", str(data_dir())),
            ("Logs", str(log_path())),
            ("Config", "config.json · state.json · key.dat"),
        ):
            row = QHBoxLayout()
            row.setSpacing(8)
            name = QLabel(label)
            name.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
            name.setFixedWidth(42)
            row.addWidget(name)
            val = QLabel(value)
            val.setWordWrap(True)
            val.setMinimumWidth(0)
            val.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            val.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 10px;")
            val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            row.addWidget(val, 1)
            paths_col.addLayout(row)
        dp.addLayout(paths_col, 1)

        buttons = QVBoxLayout()
        buttons.setSpacing(6)
        for text, icon, slot in (
            ("Open data folder", "folder", self.open_data_requested.emit),
            ("Open logs folder", "folder", self.open_logs_requested.emit),
        ):
            btn = QPushButton(text)
            btn.setProperty("variant", "ghost")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumHeight(31)
            btn.setIcon(QIcon(icon_for_label(icon, theme.TEXT_DIM, 14)))
            btn.setIconSize(QSize(14, 14))
            btn.clicked.connect(slot)
            buttons.addWidget(btn)
        reset_btn = QPushButton("Reset configuration")
        reset_btn.setProperty("variant", "danger")
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.setMinimumHeight(31)
        reset_btn.clicked.connect(self.reset_config_requested.emit)
        buttons.addWidget(reset_btn)
        factory_btn = QPushButton("Factory reset")
        factory_btn.setProperty("variant", "danger")
        factory_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        factory_btn.setMinimumHeight(31)
        factory_btn.clicked.connect(self.factory_reset_requested.emit)
        buttons.addWidget(factory_btn)
        dp.addLayout(buttons)
        self.layout.addWidget(data_panel)

        self.layout.addWidget(
            HintBox(
                "HWID is derived from BIOS UUID, baseboard serial, CPU ID, Windows MachineGuid and the "
                "system volume serial. It identifies the machine, not the user.",
                theme.ACCENT,
                icon="info",
            )
        )
        self.layout.addStretch(1)

    # -- data binding -----------------------------------------------------
    @staticmethod
    def _separator() -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background: rgba(255,255,255,0.06);")
        return line

    @staticmethod
    def _parse_exes(text: str) -> list[str]:
        seen: list[str] = []
        for part in text.replace(";", ",").replace("\n", ",").split(","):
            exe = part.strip().lower()
            if exe and exe not in seen:
                seen.append(exe)
        return seen

    def load_from_config(self, cfg: Config) -> None:
        self.f_url.edit.setText(str(cfg.get("api.url", "")))
        self.f_api_key.edit.setText(str(cfg.get("api.api_key", "")))
        self.f_hmac.edit.setText(str(cfg.get("api.hmac_secret", "")))
        self.f_product.edit.setText(str(cfg.get("api.product_id", "bleed")))
        self.f_timeout.edit.setText(str(cfg.get("api.timeout", 12)))
        self.f_checkpoint.edit.setText(str(cfg.get("checkpoint_url", "")))
        self.auto_restore_toggle.switch.set_silent(bool(cfg.auto_restore_point))
        self.free_tier_toggle.switch.set_silent(bool(cfg.free_tier))
        self.acrylic_toggle.switch.set_silent(bool(cfg.get("acrylic", True)))
        self.discord_rpc_toggle.switch.set_silent(bool(cfg.get("discord_rpc", True)))
        exes = cfg.get("game_profiles.exes", []) or []
        self.game_boost_toggle.switch.set_silent(bool(cfg.get("game_profiles.enabled", False)))
        self.f_game_exes.edit.setText(", ".join(str(e) for e in exes))
        self.update_blocker_toggle.switch.set_silent(bool(cfg.get("update_blocker", False)))
        self.overlay_toggle.switch.set_silent(bool(cfg.get("overlay", False)))
        self.set_blocker_status(is_blocked())
        self.boost_status.setText(
            "Ready — boost applies while a listed game is running" if exes else "Idle — add game .exe names below"
        )
        self.saved_label.setText("")

    def _refresh_countdown(self) -> None:
        if not self._active or not self._expiry_at:
            self.countdown_label.setText("No active key")
            self.countdown_label.setStyleSheet(
                f"color: {theme.WARNING}; font-size: 10px; font-weight: 600;"
            )
            return
        remaining = format_remaining(self._expiry_at)
        self.countdown_label.setText(f"Time remaining: {remaining}")
        self.countdown_label.setStyleSheet(
            f"color: {theme.SUCCESS}; font-size: 10px; font-weight: 600;"
        )

    def set_blocker_status(self, blocked: bool) -> None:
        self.update_blocker_toggle.switch.set_silent(bool(blocked))
        if blocked:
            self.blocker_status.setText("Blocked — updates and driver installs are paused")
            self.blocker_status.setStyleSheet(f"color: {theme.WARNING}; font-size: 10px;")
        else:
            self.blocker_status.setText("Active — updates and driver installs are allowed")
            self.blocker_status.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")

    def set_license_info(
        self, payload: dict | None, hwid: str, active: bool
    ) -> None:
        self._active = active
        self._hwid = hwid
        self._expiry_at = str(payload.get("expires_at", "")) if active and payload else None
        self.hwid_label.setText(hwid)
        self._refresh_countdown()
        if active and payload:
            self.status_chip.setText("Licence active")
            self.status_chip.setStyleSheet(
                "color: #9FD9B6; background: rgba(79,168,112,0.10);"
                " border: 1px solid rgba(79,168,112,0.24); border-radius: 7px;"
                " padding: 3px 8px; font-size: 10px; font-weight: 500;"
            )
            self.plan_label.setText(str(payload.get("plan", "24h")))
            self.key_label.setText(f"Key {mask_key(str(payload.get('key', '')))}")
            self.expiry_label.setText(
                f"Expires {_pretty_date(payload.get('expires_at'))} · "
                f"{format_remaining(payload.get('expires_at'))}"
            )
            self.activate_btn.setText("Change licence key")
            self.deactivate_btn.setEnabled(True)
        else:
            self.status_chip.setText("Free mode")
            self.status_chip.setStyleSheet(
                "color: #E0C08A; background: rgba(224,163,63,0.09);"
                " border: 1px solid rgba(224,163,63,0.24); border-radius: 7px;"
                " padding: 3px 8px; font-size: 10px; font-weight: 600;"
            )
            self.plan_label.setText("No key cached")
            self.key_label.setText(
                "Activate with a 24h key to unlock high-impact tweaks and presets."
            )
            self.expiry_label.setText(
                "Free mode: all tweaks are visible, cleaning tools are available, high-impact changes and presets are locked."
            )
            self.activate_btn.setText("Activate with a key")
            self.deactivate_btn.setEnabled(False)

    def build_payload(self) -> dict:
        try:
            timeout = max(3, int(self.f_timeout.text() or 12))
        except ValueError:
            timeout = 12
        return {
            "api": {
                "url": self.f_url.text(),
                "api_key": self.f_api_key.text(),
                "hmac_secret": self.f_hmac.text(),
                "product_id": self.f_product.text() or "bleed",
                "timeout": timeout,
            },
            "checkpoint_url": self.f_checkpoint.text(),
            "auto_restore_point": self.auto_restore_toggle.is_checked(),
            "free_tier": self.free_tier_toggle.is_checked(),
            "acrylic": self.acrylic_toggle.is_checked(),
            "discord_rpc": self.discord_rpc_toggle.is_checked(),
            "game_profiles": {
                "enabled": self.game_boost_toggle.is_checked(),
                "ask": True,
                "exes": self._parse_exes(self.f_game_exes.text()),
            },
            "update_blocker": self.update_blocker_toggle.is_checked(),
            "overlay": self.overlay_toggle.is_checked(),
        }

    def _save(self) -> None:
        self.settings_saved.emit(self.build_payload())
        self.saved_label.setText("Saved")
        QTimer.singleShot(
            2200, lambda: self.saved_label.setText("") if self.saved_label.text() == "Saved" else None
        )

    def _copy_hwid(self) -> None:
        if self._hwid:
            QGuiApplication.clipboard().setText(self._hwid)
