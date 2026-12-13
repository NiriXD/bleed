"""Top system strip: live CPU / RAM / GPU / disk meters + licence and admin."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from .. import theme
from ..monitor import SystemMonitor
from .icons import icon_for_label


class PulseDot(QWidget):
    def __init__(self, color: str = theme.SUCCESS, parent=None):
        super().__init__(parent)
        self.setFixedSize(14, 14)
        self._color = QColor(color)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        halo = QColor(self._color)
        halo.setAlpha(38)
        p.setBrush(halo)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(0, 0, 14, 14))
        core = QColor(self._color)
        p.setBrush(core)
        p.drawEllipse(QRectF(4, 4, 6, 6))
        p.end()


class MiniMeter(QWidget):
    def __init__(self, label: str, color: str, parent=None):
        super().__init__(parent)
        self.label = label
        self.color = QColor(color)
        self._fill = 0.0
        self._value_text = "—"
        self.setFixedSize(122, 36)
        self.setToolTip(label)

    def set_value(self, percent: float | None, text: str | None = None) -> None:
        # Snap instead of tweening: the frameless translucent window recomposes
        # the whole surface on every child repaint, so a 60 fps meter animation
        # cost several percent of a core while idle.
        target = 0.0 if percent is None else max(0.0, min(100.0, float(percent))) / 100.0
        self._value_text = text if text is not None else ("—" if percent is None else f"{percent:.0f}%")
        if abs(self._fill - target) > 0.003:
            self._fill = target
        self.update()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(theme.ui_font(10, 500))
        p.setPen(QColor(theme.TEXT_FAINT))
        p.drawText(
            QRectF(0, 1, 70, 14),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self.label,
        )
        p.setFont(theme.ui_font(11, 600))
        p.setPen(QColor(theme.TEXT if self._value_text != "—" else theme.TEXT_FAINT))
        p.drawText(
            QRectF(0, 0, self.width(), 15),
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            self._value_text,
        )
        bar = QRectF(0, self.height() - 6, self.width(), 3.5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 18))
        p.drawRoundedRect(bar, 1.8, 1.8)
        if self._fill > 0.005:
            fill_rect = QRectF(bar.x(), bar.y(), max(4.0, bar.width() * self._fill), bar.height())
            p.setBrush(self.color)
            p.drawRoundedRect(fill_rect, 1.8, 1.8)
        p.end()


class SystemBar(QWidget):
    license_clicked = pyqtSignal()
    elevate_clicked = pyqtSignal()

    def __init__(self, is_admin: bool, parent=None):
        super().__init__(parent)
        self.setFixedHeight(54)
        self._gpu_name = "GPU"
        self._gpu_percent: float | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 0, 16, 0)
        layout.setSpacing(0)

        layout.addWidget(PulseDot(theme.SUCCESS, self))
        live = QLabel("Live")
        live.setStyleSheet(
            f"color: {theme.TEXT_DIM}; font-size: 11px; font-weight: 500;"
            "padding-left: 5px;"
        )
        layout.addWidget(live)
        layout.addSpacing(18)

        self.m_cpu = MiniMeter("CPU", "#E5484D", self)
        self.m_ram = MiniMeter("RAM", "#5A8FD0", self)
        self.m_gpu = MiniMeter("GPU", "#4FA870", self)
        self.m_disk = MiniMeter("Disk", "#E0A33F", self)
        for meter in (self.m_cpu, self.m_ram, self.m_gpu, self.m_disk):
            layout.addWidget(meter)
            layout.addSpacing(20)

        layout.addStretch(1)

        self.key_chip = QPushButton("Free mode")
        self.key_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.key_chip.setFixedHeight(28)
        self.key_chip.setIcon(QIcon(icon_for_label("key", theme.TEXT_DIM, 14)))
        self.key_chip.setIconSize(QSize(14, 14))
        self.key_chip.clicked.connect(self.license_clicked.emit)
        self.key_chip.setStyleSheet(
            f"QPushButton {{ color: {theme.TEXT_DIM}; background: rgba(255,255,255,0.05);"
            f" border: 1px solid {theme.BORDER}; border-radius: 8px; padding: 4px 12px;"
            " font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background: rgba(255,255,255,0.09); color: " + theme.TEXT + "; }"
        )
        layout.addWidget(self.key_chip)
        layout.addSpacing(8)

        self.admin_chip = QPushButton("Admin" if is_admin else "Run as admin")
        self.admin_chip.setCursor(
            Qt.CursorShape.ArrowCursor if is_admin else Qt.CursorShape.PointingHandCursor
        )
        self.admin_chip.setFixedHeight(28)
        self.admin_chip.setIcon(
            QIcon(
                icon_for_label(
                    "shield", theme.SUCCESS if is_admin else theme.WARNING, 14
                )
            )
        )
        self.admin_chip.setIconSize(QSize(14, 14))
        if is_admin:
            self.admin_chip.setStyleSheet(
                "QPushButton { color: #9FD9B6; background: rgba(79,168,112,0.09);"
                " border: 1px solid rgba(79,168,112,0.24); border-radius: 8px;"
                " padding: 4px 11px; font-size: 10px; font-weight: 600; }"
            )
        else:
            self.admin_chip.clicked.connect(self.elevate_clicked.emit)
            self.admin_chip.setStyleSheet(
                "QPushButton { color: #E0C08A; background: rgba(224,163,63,0.10);"
                " border: 1px solid rgba(224,163,63,0.28); border-radius: 8px;"
                " padding: 4px 11px; font-size: 10px; font-weight: 600; }"
                "QPushButton:hover { background: rgba(224,163,63,0.18); }"
            )
        layout.addWidget(self.admin_chip)

        self.monitor = SystemMonitor(self)
        self.monitor.updated.connect(self._on_metrics)
        self.monitor.gpu_updated.connect(self._on_gpu)

    def start(self) -> None:
        self.monitor.start()

    def stop(self) -> None:
        self.monitor.stop()

    def _on_metrics(self, stats: dict) -> None:
        self.m_cpu.set_value(stats.get("cpu"), f"{stats.get('cpu', 0):.0f}%")
        self.m_ram.set_value(stats.get("ram"), f"{stats.get('ram', 0):.0f}%")
        self.m_ram.setToolTip(
            f"RAM: {stats.get('ram', 0):.0f}%  ·  {stats.get('ram_used', 0):.1f} / {stats.get('ram_total', 0):.1f} GB"
        )
        self.m_disk.set_value(stats.get("disk"), f"{stats.get('disk', 0):.0f}%")
        self.m_disk.setToolTip(f"System drive used: {stats.get('disk', 0):.0f}%  ·  {stats.get('disk_free', 0):.1f} GB free")
        self.m_gpu.set_value(self._gpu_percent, "—" if self._gpu_percent is None else f"{self._gpu_percent:.0f}%")

    def _on_gpu(self, stats: dict) -> None:
        self._gpu_percent = stats.get("usage")
        self._gpu_name = stats.get("name", "GPU")
        if self._gpu_percent is not None:
            self.m_gpu.set_value(self._gpu_percent, f"{self._gpu_percent:.0f}%")
        detail = self._gpu_name
        if stats.get("mem_used") and stats.get("mem_total"):
            detail += f"  ·  {stats['mem_used']:.0f}/{stats['mem_total']:.0f} MB VRAM"
        if stats.get("temp") is not None:
            detail += f"  ·  {stats['temp']:.0f}°C"
        self.m_gpu.setToolTip(detail)

    def set_license(self, active: bool, text: str) -> None:
        self.key_chip.setText(text)
        color = theme.SUCCESS if active else theme.TEXT_DIM
        self.key_chip.setIcon(QIcon(icon_for_label("key", color, 14)))
        if active:
            self.key_chip.setStyleSheet(
                "QPushButton { color: #9FD9B6; background: rgba(79,168,112,0.10);"
                " border: 1px solid rgba(79,168,112,0.26); border-radius: 8px;"
                " padding: 4px 12px; font-size: 11px; font-weight: 600; }"
                "QPushButton:hover { background: rgba(79,168,112,0.16); }"
            )
        else:
            self.key_chip.setStyleSheet(
                f"QPushButton {{ color: {theme.TEXT_DIM}; background: rgba(255,255,255,0.05);"
                f" border: 1px solid {theme.BORDER}; border-radius: 8px; padding: 4px 12px;"
                " font-size: 11px; font-weight: 600; }"
                "QPushButton:hover { background: rgba(255,255,255,0.09); color: " + theme.TEXT + "; }"
            )

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor(0, 0, 0, 46))
        p.setPen(QPen(QColor(255, 255, 255, 16), 1))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        # vertical separators between meter groups handled visually by spacing
        p.end()
