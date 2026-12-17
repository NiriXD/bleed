"""Per-game auto-boost: priority + 0.5 ms timer + Ultimate power plan while a game runs.

Polling (2 s) is only active when the feature is toggled on. When a configured
game launches, bleed asks once, then boosts (High priority, 0.5 ms timer,
Ultimate Performance power plan). Everything is restored when the last game
closes, so laptop battery and idle temps stay low.
"""
from __future__ import annotations

import ctypes
import time
from typing import Callable

import psutil
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from .system_executor import is_admin, run_powershell

_OPEN_PROCESS = 0x0200
_HIGH_PRIORITY_CLASS = 0x80
_ULTIMATE_GUID = "e9a42b02-d5df-448d-aa00-03f14749eb61"
_ntdll = None

DEFAULT_EXES = [
    "cs2.exe",
    "valorant.exe",
    "FortniteClient-Win64-Shipping.exe",
    "gta5.exe",
]


def _set_timer(enable: bool) -> None:
    global _ntdll
    try:
        if _ntdll is None:
            _ntdll = ctypes.WinDLL("ntdll")
        actual = ctypes.c_ulong(0)
        _ntdll.NtSetTimerResolution(
            5000, ctypes.c_ubyte(1 if enable else 0), ctypes.byref(actual)
        )
    except Exception:
        pass


def set_process_high_priority(pid: int) -> bool:
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(_OPEN_PROCESS, False, int(pid))
        if not handle:
            return False
        try:
            return bool(kernel32.SetPriorityClass(handle, _HIGH_PRIORITY_CLASS))
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return False


class GameBoostManager(QObject):
    status_changed = pyqtSignal(str)
    game_detected = pyqtSignal(str, str)  # (name, exe)

    def __init__(self, cfg, parent=None, global_timer_active: Callable[[], bool] | None = None):
        super().__init__(parent)
        self.cfg = cfg
        self._global_timer_active = global_timer_active or (lambda: False)
        self._exes: list[str] = []
        self._enabled = False
        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._scan)
        self._boosted_pids: set[int] = set()
        self._timer_held = False
        self._active: list[str] = []
        self._approved: set[str] = set()
        self._declined: set[str] = set()
        self._pending: str | None = None
        self._power_before: str | None = None

    # -- config -------------------------------------------------------------
    def load_config(self) -> None:
        self._enabled = bool(self.cfg.get("game_profiles.enabled", False))
        exes = self.cfg.get("game_profiles.exes", None)
        if exes is None:
            exes = DEFAULT_EXES
        self._exes = sorted({str(e).strip().lower() for e in exes if str(e).strip()})

    def start(self) -> None:
        self.load_config()
        if self._enabled and self._exes:
            self._timer.start()
            self._scan()

    def stop(self) -> None:
        self._timer.stop()
        self._release_timer()
        self._restore_power()
        self._boosted_pids.clear()
        self._active.clear()
        self._pending = None

    def approve(self, name: str) -> None:
        self._approved.add(name)
        self._pending = None
        self._scan()

    def decline(self, name: str) -> None:
        self._declined.add(name)
        self._pending = None

    # -- internals ----------------------------------------------------------
    def _match(self, name: str) -> bool:
        low = (name or "").lower()
        for exe in self._exes:
            if low == exe or low.endswith("\\" + exe) or low.endswith("/" + exe):
                return True
        return False

    def _scan(self) -> None:
        if not self._enabled:
            return
        running: dict[int, str] = {}
        try:
            for proc in psutil.process_iter(["pid", "name"]):
                try:
                    name = proc.info["name"] or ""
                    if self._match(name):
                        running[int(proc.info["pid"])] = name
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        except Exception:
            return

        names = sorted(set(running.values()))
        if not names:
            self._boosted_pids.clear()
            self._release_timer()
            self._restore_power()
            if self._active:
                self._active = []
                self.status_changed.emit("Idle — no boosted games running")
            return

        self._active = names
        ask = bool(self.cfg.get("game_profiles.ask", True))
        unapproved = [n for n in names if n not in self._approved and n not in self._declined]
        if ask and unapproved and not self._pending:
            self._pending = unapproved[0]
            self.game_detected.emit(unapproved[0], "")
            return

        to_boost = [n for n in names if (n in self._approved or not ask) and n not in self._declined]
        if not to_boost:
            self.status_changed.emit("Waiting — " + ", ".join(names))
            return

        for pid, name in running.items():
            if name in to_boost and pid not in self._boosted_pids:
                if set_process_high_priority(pid):
                    self._boosted_pids.add(pid)
        if not self._timer_held:
            _set_timer(True)
            self._timer_held = True
        self._activate_ultimate()
        self.status_changed.emit(
            "Boosting " + ", ".join(sorted(set(to_boost))) + " · 0.5 ms timer · Ultimate power"
        )

    def _activate_ultimate(self) -> None:
        if self._power_before is not None:
            return
        if not is_admin():
            return
        try:
            out = run_powershell("powercfg /getactivescheme", timeout=10)
            for line in (out or "").splitlines():
                start = line.find("{")
                end = line.find("}", start)
                if start >= 0 and end > start:
                    self._power_before = line[start:end + 1]
                    break
            run_powershell(
                f"powercfg /setactive {{{_ULTIMATE_GUID}}}", timeout=15
            )
        except Exception:
            pass

    def _restore_power(self) -> None:
        if self._power_before is not None:
            try:
                run_powershell(
                    f"powercfg /setactive {self._power_before}", timeout=15
                )
            except Exception:
                pass
            self._power_before = None

    def _release_timer(self) -> None:
        if self._timer_held and not self._global_timer_active():
            _set_timer(False)
            self._timer_held = False

    def is_holding(self) -> bool:
        return bool(self._timer_held)

    def active_label(self) -> str:
        return "Boosting " + ", ".join(self._active) if self._active else "Idle"
