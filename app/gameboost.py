"""Per-game auto-boost: raise priority + hold 0.5 ms timer while a game runs.

Polls the process list every two seconds (cheap with psutil) and, while any
configured .exe is running, sets that process to HIGH priority class and holds
a 0.5 ms timer resolution. Everything is released when the last game closes.
"""
from __future__ import annotations

import ctypes
import time
from typing import Callable

import psutil
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

_OPEN_PROCESS = 0x0200
_HIGH_PRIORITY_CLASS = 0x80
_ntdll = None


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

    # -- config -------------------------------------------------------------
    def load_config(self) -> None:
        self._enabled = bool(self.cfg.get("game_profiles.enabled", False))
        exes = self.cfg.get("game_profiles.exes", []) or []
        self._exes = sorted({str(e).strip().lower() for e in exes if str(e).strip()})

    def start(self) -> None:
        self.load_config()
        if self._enabled and self._exes:
            self._timer.start()
            self._scan()

    def stop(self) -> None:
        self._timer.stop()
        self._release_timer()
        self._boosted_pids.clear()
        self._active.clear()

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
            # last game closed → release timer and clear stale boosts
            self._boosted_pids.clear()
            self._release_timer()
            if self._active:
                self._active = []
                self.status_changed.emit("Idle — no boosted games running")
            return

        now = time.monotonic()
        self._active = names
        for pid in running:
            if pid not in self._boosted_pids:
                if set_process_high_priority(pid):
                    self._boosted_pids.add(pid)
        if not self._timer_held:
            _set_timer(True)
            self._timer_held = True
        self.status_changed.emit(
            "Boosting " + ", ".join(names) + " · 0.5 ms timer"
        )

    def _release_timer(self) -> None:
        # Never undo a 0.5 ms timer held by the global timer_resolution tweak.
        if self._timer_held and not self._global_timer_active():
            _set_timer(False)
            self._timer_held = False

    def is_holding(self) -> bool:
        return bool(self._timer_held)

    # -- status helpers -----------------------------------------------------
    def active_label(self) -> str:
        if self._active:
            return "Boosting " + ", ".join(self._active)
        return "Idle"
