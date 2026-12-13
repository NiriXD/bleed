"""Key activation overlay: HWID binding, paste & verify, checkpoint link."""
from __future__ import annotations

from PyQt6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QThread,
    QTimer,
    pyqtProperty,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QGuiApplication, QIcon, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..config import Config
from ..key_auth import AuthResult, KeyCache, mask_key, verify_key
from .effects import open_url
from .icons import icon_for_label, logo_pixmap
from .widgets import BusySpinner, IconButton


class VerifyJob(QThread):
    finished_result = pyqtSignal(object)

    def __init__(self, key: str, hwid: str, cfg: Config, parent=None):
        super().__init__(parent)
        self.key = key
        self.hwid = hwid
        self.cfg = cfg

    def run(self) -> None:
        try:
            result = verify_key(self.key, self.hwid, self.cfg)
        except Exception as exc:  # noqa: BLE001
            result = AuthResult(False, f"Verification error: {exc}", code="error")
        self.finished_result.emit(result)


class ActivationOverlay(QWidget):
    activated = pyqtSignal(dict)
    toast_requested = pyqtSignal(str, str)
    free_mode_requested = pyqtSignal()
    quit_requested = pyqtSignal()

    def __init__(self, parent, cfg: Config, hwid: str):
        super().__init__(parent)
        self.cfg = cfg
        self.hwid = hwid
        self._blocking = False
        self._job: VerifyJob | None = None
        self._panel_offset = 24.0
        self._anim = QPropertyAnimation(self, b"panelOffset", self)
        self._anim.setDuration(340)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._effect = None
        self._fade = None

        self.panel = QFrame(self)
        self.panel.setObjectName("activationPanel")
        self.panel.setStyleSheet(
            "QFrame#activationPanel { background: #131317;"
            " border: 1px solid rgba(255,255,255,0.09); border-radius: 16px; }"
        )
        self.panel.setFixedWidth(492)
        # NOTE: no graphics effects here. An opacity effect on the overlay forces
        # the whole window through Qt's effect renderer on every repaint, which
        # made the activation screen burn CPU while it was open. The scrim is
        # opaque, the panel slides in, and the shadow is painted by hand below.

        root = QVBoxLayout(self.panel)
        root.setContentsMargins(30, 28, 30, 24)
        root.setSpacing(0)

        top = QHBoxLayout()
        top.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(34))
        logo.setFixedSize(36, 36)
        top.addWidget(logo)
        brand = QLabel("Bleed")
        brand.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 15px; font-weight: 600;"
        )
        top.addWidget(brand)
        top.addStretch(1)
        self.close_btn = IconButton("close", 30, 13, theme.TEXT_FAINT, self.panel, "Close")
        self.close_btn.clicked.connect(self._close)
        top.addWidget(self.close_btn)
        root.addLayout(top)
        root.addSpacing(22)

        lock_tile = QLabel()
        lock_tile.setFixedSize(46, 46)
        lock_tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lock_tile.setPixmap(icon_for_label("lock", "#F0A0A2", 23))
        lock_tile.setStyleSheet(
            "background: rgba(229,72,77,0.14); border: 1px solid rgba(229,72,77,0.28);"
            " border-radius: 12px;"
        )
        root.addWidget(lock_tile, 0, Qt.AlignmentFlag.AlignLeft)
        root.addSpacing(13)

        self.title = QLabel("Activate Bleed")
        self.title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 23px; font-weight: 600; letter-spacing: -0.3px;"
        )
        root.addWidget(self.title)
        root.addSpacing(5)
        self.subtitle = QLabel(
            "Enter your licence key to unlock every optimization, preset and latency tweak. "
            "Your key is locked to this PC."
        )
        self.subtitle.setWordWrap(True)
        self.subtitle.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px; line-height: 1.5;")
        root.addWidget(self.subtitle)
        root.addSpacing(18)

        # HWID card
        hwid_box = QFrame()
        hwid_box.setStyleSheet(
            "QFrame { background: rgba(0,0,0,0.24); border: 1px solid rgba(255,255,255,0.08);"
            " border-radius: 12px; }"
        )
        hb = QVBoxLayout(hwid_box)
        hb.setContentsMargins(14, 10, 12, 10)
        hb.setSpacing(2)
        hwid_label = QLabel("This PC · Hardware ID")
        hwid_label.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600; border: none;"
        )
        hb.addWidget(hwid_label)
        hwid_row = QHBoxLayout()
        hwid_row.setSpacing(8)
        self.hwid_value = QLabel(self.hwid)
        self.hwid_value.setProperty("role", "mono")
        self.hwid_value.setStyleSheet(
            f"color: {theme.TEXT}; font-family: 'Cascadia Mono', 'Consolas', monospace;"
            " font-size: 13px; font-weight: 500; border: none;"
        )
        hwid_row.addWidget(self.hwid_value)
        hwid_row.addStretch(1)
        copy_btn = IconButton("copy", 28, 13, theme.TEXT_FAINT, hwid_box, "Copy HWID")
        copy_btn.clicked.connect(self._copy_hwid)
        hwid_row.addWidget(copy_btn)
        hb.addLayout(hwid_row)
        root.addWidget(hwid_box)
        root.addSpacing(13)

        # key input
        input_row = QHBoxLayout()
        input_row.setSpacing(8)
        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("BLEED-XXXX-XXXX-XXXX")
        self.key_input.setMinimumHeight(44)
        self.key_input.setStyleSheet(
            "QLineEdit { background: #141418; border: 1px solid rgba(255,255,255,0.10);"
            " border-radius: 9px; padding: 0 14px; font-family: 'Cascadia Mono', 'Consolas', monospace;"
            " font-size: 13px; }"
            "QLineEdit:focus { border-color: rgba(229,72,77,0.55); background: #17171B; }"
        )
        self.key_input.returnPressed.connect(self._verify)
        input_row.addWidget(self.key_input, 1)
        self.paste_btn = QPushButton("Paste")
        self.paste_btn.setFixedHeight(44)
        self.paste_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.paste_btn.clicked.connect(self._paste)
        input_row.addWidget(self.paste_btn)
        root.addLayout(input_row)
        root.addSpacing(8)

        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        self.error_label.setStyleSheet(
            "color: #FF9CAC; font-size: 11px; background: rgba(255,107,129,0.09);"
            " border: 1px solid rgba(255,107,129,0.20); border-radius: 8px; padding: 7px 10px;"
        )
        root.addWidget(self.error_label)

        self.success_label = QLabel("")
        self.success_label.setWordWrap(True)
        self.success_label.setVisible(False)
        self.success_label.setStyleSheet(
            "color: #9FD9B6; font-size: 11px; background: rgba(79,168,112,0.09);"
            " border: 1px solid rgba(79,168,112,0.24); border-radius: 8px; padding: 7px 10px;"
        )
        root.addWidget(self.success_label)
        root.addSpacing(12)

        self.verify_btn = QPushButton("Verify && activate")
        self.verify_btn.setProperty("variant", "primary")
        self.verify_btn.setMinimumHeight(44)
        self.verify_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.verify_btn.clicked.connect(self._verify)
        root.addWidget(self.verify_btn)
        root.addSpacing(10)

        # The external-link glyph lives INSIDE the button so nothing floats past
        # the right border, and the button sits clear of the one above it.
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.get_key_btn = QPushButton("Get a free 24h key")
        self.get_key_btn.setMinimumHeight(38)
        self.get_key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.get_key_btn.setIcon(QIcon(icon_for_label("external", theme.TEXT_FAINT, 13)))
        self.get_key_btn.setIconSize(QSize(13, 13))
        self.get_key_btn.setStyleSheet(
            "QPushButton { background: transparent; border: 1px solid rgba(255,255,255,0.10);"
            " border-radius: 9px; color: #C9CEDF; font-size: 12px; font-weight: 500;"
            " padding: 0 13px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.06); border-color: rgba(255,255,255,0.18); }"
        )
        self.get_key_btn.clicked.connect(self._get_key)
        btn_row.addWidget(self.get_key_btn, 1)
        root.addLayout(btn_row)
        root.addSpacing(16)

        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background: rgba(255,255,255,0.07);")
        root.addWidget(divider)
        root.addSpacing(13)

        bottom = QHBoxLayout()
        bottom.setSpacing(7)
        shield = QLabel()
        shield.setPixmap(icon_for_label("shield", theme.TEXT_FAINT, 13))
        shield.setFixedSize(14, 14)
        bottom.addWidget(shield)
        note = QLabel("HWID-locked · 1 PC per key · 24h access")
        note.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        bottom.addWidget(note)
        bottom.addStretch(1)
        self.free_btn = QPushButton("Explore in free mode")
        self.free_btn.setProperty("variant", "link")
        self.free_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.free_btn.clicked.connect(self._free_mode)
        bottom.addWidget(self.free_btn)
        root.addLayout(bottom)

        self.spinner = BusySpinner(14, theme.ACCENT, self.panel)
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(16)
        self._spin_timer.timeout.connect(self._place_spinner)

        self.hide()

    # -- geometry / paint ---------------------------------------------------
    def _get_offset(self) -> float:
        return self._panel_offset

    def _set_offset(self, value: float) -> None:
        self._panel_offset = value
        self._reposition()

    panelOffset = pyqtProperty(float, fget=_get_offset, fset=_set_offset)

    def _reposition(self) -> None:
        self.panel.adjustSize()
        h = max(520, self.panel.sizeHint().height())
        self.panel.setFixedHeight(h)
        x = max(0, (self.width() - self.panel.width()) // 2)
        y = max(12, (self.height() - self.panel.height()) // 2 + int(self._panel_offset))
        self.panel.move(x, y)
        self.spinner.move(
            self.verify_btn.x() + 14,
            self.verify_btn.y() + (self.verify_btn.height() - 14) // 2,
        )

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.setGeometry(self.parent().rect())
        self._reposition()

    def _place_spinner(self) -> None:
        self.spinner.raise_()
        self.spinner.move(
            self.verify_btn.x() + 14,
            self.verify_btn.y() + (self.verify_btn.height() - 14) // 2,
        )

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor(4, 5, 8, 218))

        # Soft painted shadow under the activation panel. A few flat, stacked
        # rounded rectangles read as a blur without a graphics effect and
        # without the coloured halo the overlay used to have.
        geo = self.panel.geometry()
        if self.panel.isVisible():
            for step, alpha in ((10, 26), (6, 22), (2, 30)):
                spread = step * 3.0
                shadow_rect = QRectF(
                    geo.x() - spread,
                    geo.y() - spread * 0.3 + 12,
                    geo.width() + spread * 2,
                    geo.height() + spread * 1.4,
                )
                p.setBrush(QColor(0, 0, 0, alpha))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(shadow_rect, 24 + spread * 0.4, 24 + spread * 0.4)
        p.end()

    # -- show / hide --------------------------------------------------------
    def present(self, blocking: bool, message: str = "") -> None:
        self._blocking = blocking
        self.free_btn.setVisible(not blocking)
        self.close_btn.setVisible(True)
        self.title.setText("Activate Bleed")
        self.subtitle.setText(
            "Enter your licence key to unlock every optimization, preset and latency tweak. "
            "Your key is locked to this PC."
        )
        if message:
            self._show_error(message)
        else:
            self.error_label.hide()
            self.success_label.hide()
        self.key_input.clear()
        self.verify_btn.setEnabled(True)
        self.verify_btn.setText("Verify && activate")
        self.verify_btn.setStyleSheet("")
        self.spinner.set_busy(False)
        self.setGeometry(self.parent().rect())
        self.show()
        self.raise_()
        self.panel.adjustSize()
        self._reposition()
        if self._effect:
            self._fade.stop()
            try:
                self._fade.finished.disconnect()
            except Exception:
                pass
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._fade.start()
        self._anim.stop()
        self._anim.setStartValue(30.0)
        self._anim.setEndValue(0.0)
        self._anim.start()
        QTimer.singleShot(220, self.key_input.setFocus)

    def dismiss(self) -> None:
        if self._effect:
            self._fade.stop()
            try:
                self._fade.finished.disconnect()
            except Exception:
                pass
            self._fade.setStartValue(self._effect.opacity())
            self._fade.setEndValue(0.0)
            self._fade.finished.connect(self.hide)
            self._fade.start()
        else:
            self.hide()

    # -- actions ------------------------------------------------------------
    def _copy_hwid(self) -> None:
        QGuiApplication.clipboard().setText(self.hwid)
        self.toast_requested.emit("Hardware ID copied to clipboard", "success")

    def _paste(self) -> None:
        text = QGuiApplication.clipboard().text().strip()
        if text:
            self.key_input.setText(text)
            self.key_input.setFocus()
            self.key_input.setCursorPosition(len(text))

    def _show_error(self, message: str) -> None:
        self.success_label.hide()
        self.error_label.setText(message)
        self.error_label.show()

    def _show_success(self, message: str) -> None:
        self.error_label.hide()
        self.success_label.setText(message)
        self.success_label.show()

    def _verify(self) -> None:
        if self._job and self._job.isRunning():
            return
        key = self.key_input.text().strip()
        if not key:
            self._show_error("Paste or type your licence key first.")
            self.key_input.setFocus()
            return
        self.error_label.hide()
        self.success_label.hide()
        self.verify_btn.setEnabled(False)
        self.verify_btn.setText("Verifying with server…")
        self.spinner.set_busy(True)
        self._job = VerifyJob(key, self.hwid, self.cfg, self)
        self._job.finished_result.connect(self._on_verified)
        self._job.finished.connect(self._job_finished)
        self._job.start()

    def _job_finished(self) -> None:
        job = self._job
        self._job = None
        if job is not None:
            job.deleteLater()

    def shutdown(self) -> None:
        """Stop an in-flight verification so the overlay can be destroyed safely."""
        job = self._job
        self._job = None
        if job is not None and job.isRunning():
            job.requestInterruption()
            if not job.wait(2500):
                job.terminate()
                job.wait(700)

    def _on_verified(self, result: AuthResult) -> None:
        self.spinner.set_busy(False)
        self.verify_btn.setEnabled(True)
        if result.ok and result.expires_at:
            cache = KeyCache(self.hwid)
            payload = cache.save(
                self.key_input.text().strip().upper(),
                result.expires_at,
                result.plan or "24h",
                source="api",
            )
            self.verify_btn.setText("Activated ✓")
            self.verify_btn.setStyleSheet(
                "QPushButton { background: rgba(79,168,112,0.18); border: 1px solid rgba(79,168,112,0.45);"
                " border-radius: 9px; color: #B7E8CC; font-size: 13px; font-weight: 600; }"
            )
            self._show_success(
                f"Licence activated · {result.plan or '24h'} · {mask_key(payload['key'])}"
            )
            self.activated.emit(payload)
            QTimer.singleShot(900, self.dismiss)
        else:
            self.verify_btn.setText("Verify && Activate")
            self._show_error(result.message)
            if result.code in {"hwid_mismatch", "expired", "used", "invalid"}:
                self.key_input.selectAll()

    def _get_key(self) -> None:
        url = str(self.cfg.get("checkpoint_url", "") or "").strip()
        if not url or "your-checkpoint" in url:
            self._show_error(
                theme.no_mnemonic("Checkpoint URL is not configured. Set 'checkpoint_url' in Settings → Licence & API.")
            )
            return
        if open_url(url):
            self.toast_requested.emit("Opened key checkpoint in your browser", "info")
        else:
            self._show_error("Could not open your default browser.")

    def _close(self) -> None:
        if self._blocking:
            self.quit_requested.emit()
        else:
            self._free_mode()

    def _free_mode(self) -> None:
        if self._blocking:
            self.quit_requested.emit()
            return
        self.dismiss()
        self.free_mode_requested.emit()
