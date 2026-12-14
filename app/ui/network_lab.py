"""Network Lab: live game-server ping matrix + DNS benchmark/switcher."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..network import DNS_SERVERS, GAME_SERVERS, DnsBenchJob, PingJob, color_for_ms
from ..system_executor import is_admin, run_powershell
from .common import HintBox, Panel, ScrollPage, section_title
from .icons import icon_for_label


def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


class ServerTile(QWidget):
    """One region card: plain labels on the panel surface, no inner boxes."""

    def __init__(self, region: str, host: str, parent=None):
        super().__init__(parent)
        box = QVBoxLayout(self)
        box.setContentsMargins(4, 2, 4, 2)
        box.setSpacing(4)
        name = QLabel(region)
        name.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 12px; font-weight: 600;"
            " background: transparent; border: none;"
        )
        box.addWidget(name)
        host_label = QLabel(host)
        host_label.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 9px; background: transparent; border: none;"
        )
        box.addWidget(host_label)
        self.result = QLabel("—")
        self.result.setStyleSheet(
            f"color: {theme.TEXT_DIM}; font-size: 13px; font-weight: 600;"
            " padding-top: 4px; background: transparent; border: none;"
        )
        box.addWidget(self.result)
        self.sub = QLabel("idle — press Test Ping")
        self.sub.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 9px; background: transparent; border: none;"
        )
        box.addWidget(self.sub)

    def set_result(self, data: dict) -> None:
        if not data.get("ok"):
            self.result.setText("Unreachable")
            self.result.setStyleSheet(
                f"color: {theme.DANGER}; font-size: 13px; font-weight: 600;"
                " padding-top: 4px; background: transparent; border: none;"
            )
            self.sub.setText(data.get("host", ""))
            return
        color = color_for_ms(data["min"])
        self.result.setText(f"{data['min']:.0f} ms")
        self.result.setStyleSheet(
            f"color: {color}; font-size: 13px; font-weight: 600;"
            " padding-top: 4px; background: transparent; border: none;"
        )
        self.sub.setText(f"avg {data['avg']:.0f} ms · jitter {data['jitter']:.1f} ms")

    def set_busy(self) -> None:
        self.result.setText("Testing…")
        self.result.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 13px; font-weight: 600;"
            " padding-top: 4px; background: transparent; border: none;"
        )
        self.sub.setText("3 samples")


class NetworkLabPage(ScrollPage):
    dns_applied = pyqtSignal(str, str)  # (resolver, server)

    def __init__(self, parent=None):
        super().__init__(parent, margins=(30, 26, 30, 36))
        self._ping_jobs: list[PingJob] = []
        self._dns_job: DnsBenchJob | None = None
        self._dns_results: dict[str, float | None] = {}
        self._closed = False

        title = QLabel("Network Lab")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 24px; font-weight: 600; letter-spacing: -0.3px;"
        )
        subtitle = QLabel(
            "Test real latency to game regions and benchmark resolvers — then measure again after tweaks."
        )
        subtitle.setWordWrap(True)
        subtitle.setMinimumWidth(0)
        subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        subtitle.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px;")
        self.layout.addWidget(title)
        self.layout.addWidget(subtitle)

        # ---- server ping matrix -------------------------------------------
        self.layout.addWidget(section_title("Live game-server ping matrix", "TCP · min / avg / jitter"))
        ping_panel = Panel()
        pp = QVBoxLayout(ping_panel)
        pp.setContentsMargins(18, 14, 18, 14)
        pp.setSpacing(12)

        grid = QHBoxLayout()
        grid.setSpacing(12)
        self.tiles: dict[str, ServerTile] = {}
        for region, host in GAME_SERVERS:
            tile = ServerTile(region, host)
            self.tiles[region] = tile
            grid.addWidget(tile, 1)
        pp.addLayout(grid)

        ping_row = QHBoxLayout()
        ping_row.setSpacing(8)
        self.ping_btn = QPushButton("Test Ping")
        self.ping_btn.setProperty("variant", "primary")
        self.ping_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ping_btn.setFixedHeight(34)
        self.ping_btn.clicked.connect(self._test_ping)
        ping_row.addWidget(self.ping_btn)
        hint = QLabel("Badges: <35 ms green · 35–70 ms yellow · >70 ms crimson")
        hint.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        ping_row.addWidget(hint)
        ping_row.addStretch(1)
        pp.addLayout(ping_row)
        self.layout.addWidget(ping_panel)

        # ---- DNS benchmark ------------------------------------------------
        self.layout.addWidget(section_title("DNS benchmark & switcher", "real UDP query latency"))
        dns_panel = Panel()
        dp = QVBoxLayout(dns_panel)
        dp.setContentsMargins(18, 12, 18, 12)
        dp.setSpacing(2)

        head = QHBoxLayout()
        self.dns_btn = QPushButton("Benchmark DNS")
        self.dns_btn.setProperty("variant", "ghost")
        self.dns_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dns_btn.setFixedHeight(32)
        self.dns_btn.clicked.connect(self._bench_dns)
        head.addWidget(self.dns_btn)
        self.fastest_label = QLabel("")
        self.fastest_label.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        head.addWidget(self.fastest_label)
        head.addStretch(1)
        dp.addLayout(head)

        self.dns_rows: dict[str, tuple[QLabel, QLabel, QPushButton]] = {}
        for name, server in DNS_SERVERS:
            row = QHBoxLayout()
            row.setSpacing(10)
            rn = QLabel(name)
            rn.setStyleSheet(f"color: {theme.TEXT}; font-size: 12px; font-weight: 600;")
            rn.setFixedWidth(110)
            row.addWidget(rn)
            rs = QLabel(server)
            rs.setStyleSheet(
                f"color: {theme.TEXT_FAINT}; font-family: 'Cascadia Mono', 'Consolas', monospace; font-size: 10px;"
            )
            row.addWidget(rs)
            row.addStretch(1)
            value = QLabel("—")
            value.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px; font-weight: 600;")
            value.setFixedWidth(120)
            value.setAlignment(Qt.AlignmentFlag.AlignRight)
            row.addWidget(value)
            use = QPushButton("Use")
            use.setCursor(Qt.CursorShape.PointingHandCursor)
            use.setFixedSize(46, 26)
            use.setStyleSheet(
                "QPushButton { background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.09);"
                " border-radius: 7px; color: #A2A2AC; font-size: 10px; font-weight: 500; }"
                "QPushButton:hover { color: #ECECEF; background: rgba(255,255,255,0.08); }"
            )
            use.clicked.connect(lambda _=False, s=server, n=name: self._apply_dns(n, s))
            row.addWidget(use)
            dp.addLayout(row)
            self.dns_rows[name] = (value, rs, use)
            sep = QFrame()
            sep.setFixedHeight(1)
            sep.setStyleSheet("background: rgba(255,255,255,0.05);")
            dp.addWidget(sep)

        dp.addWidget(
            HintBox(
                "Applying DNS changes the resolver on your active network adapter and needs administrator rights.",
                theme.INFO,
                icon="info",
            )
        )
        self.layout.addWidget(dns_panel)

        self.layout.addStretch(1)

    # -- actions -----------------------------------------------------------
    def _test_ping(self) -> None:
        if any(j.isRunning() for j in self._ping_jobs):
            return
        self.ping_btn.setEnabled(False)
        self.ping_btn.setText("Testing…")
        # Keep every worker referenced on self until it finishes, so Python/Qt
        # never garbage-collects the C++ PingJob while a ping is in flight.
        jobs: list[PingJob] = []
        for region, host in GAME_SERVERS:
            self.tiles[region].set_busy()
            job = PingJob(region, host, self)
            job.finished_ping.connect(self._on_ping)
            job.finished.connect(self._ping_done)
            jobs.append(job)
            job.start()
        self._ping_jobs = jobs

    def _ping_done(self) -> None:
        # A worker finished; only when the last one completes do we tidy up and
        # re-enable the button.
        still_running = [j for j in self._ping_jobs if j.isRunning()]
        if still_running:
            return
        for job in self._ping_jobs:
            job.deleteLater()
        self._ping_jobs = []
        if not self._closed:
            self.ping_btn.setEnabled(True)
            self.ping_btn.setText("Test Ping")

    def _on_ping(self, data: dict) -> None:
        if self._closed:
            return
        try:
            tile = self.tiles.get(data.get("region"))
            if tile is not None:
                tile.set_result(data)
        except RuntimeError:
            pass

    def _bench_dns(self) -> None:
        if self._dns_job and self._dns_job.isRunning():
            return
        self.dns_btn.setEnabled(False)
        self.dns_btn.setText("Benchmarking…")
        for value, _rs, _use in self.dns_rows.values():
            value.setText("…")
        job = DnsBenchJob(self)
        job.finished_dns.connect(self._on_dns)
        job.finished.connect(self._dns_done)
        self._dns_job = job
        job.start()

    def _dns_done(self) -> None:
        job = self._dns_job
        self._dns_job = None
        if not self._closed:
            self.dns_btn.setEnabled(True)
            self.dns_btn.setText("Benchmark DNS")
        if job is not None:
            job.deleteLater()

    def shutdown(self) -> None:
        """Stop workers and drop signal connections when the window closes."""
        self._closed = True
        for job in self._ping_jobs:
            try:
                job.finished_ping.disconnect()
            except Exception:
                pass
            try:
                job.finished.disconnect(self._ping_done)
            except Exception:
                pass
        job = self._dns_job
        if job is not None:
            try:
                job.finished_dns.disconnect()
            except Exception:
                pass
            try:
                job.finished.disconnect(self._dns_done)
            except Exception:
                pass

    def _on_dns(self, data: dict) -> None:
        results = data.get("results", {})
        self._dns_results = results
        best: tuple[str, float] | None = None
        for name, ms in results.items():
            value, _rs, _use = self.dns_rows.get(name, (None, None, None))
            if value is None:
                continue
            if ms is None:
                value.setText("timeout")
                value.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 12px; font-weight: 600;")
                continue
            color = color_for_ms(ms)
            value.setText(f"{ms:.0f} ms")
            value.setStyleSheet(f"color: {color}; font-size: 12px; font-weight: 600;")
            if best is None or ms < best[1]:
                best = (name, ms)
        if best:
            self.fastest_label.setText(f"Fastest: {best[0]} · {best[1]:.0f} ms")
        else:
            self.fastest_label.setText("No resolver responded")

    def _apply_dns(self, name: str, server: str) -> None:
        if not is_admin():
            self.dns_applied.emit("error", "Administrator rights are required to change DNS.")
            return
        script = (
            f"$idx = (Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue |"
            " Sort-Object RouteMetric | Select-Object -First 1 -ExpandProperty InterfaceIndex);"
            f"if ($idx) {{ Set-DnsClientServerAddress -InterfaceIndex $idx -ServerAddresses ('{server}') -ErrorAction SilentlyContinue;"
            " Write-Output 'DNS set' }}"
        )
        ok, output = run_powershell(script, timeout=20)
        if ok:
            self.dns_applied.emit("success", f"DNS switched to {name} ({server})")
        else:
            self.dns_applied.emit("error", output or "Could not change DNS")
