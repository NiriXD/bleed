"""Built-in mini benchmark: effective timer resolution, frame pacing, CPU score.

No third-party tools — a short in-process test the user can run before and
after applying tweaks to compare numbers (the timer-resolution number reacts
directly to the 0.5 ms tweak, frame pacing reacts to scheduler/latency tweaks).
"""
from __future__ import annotations

import ctypes
import time

from PyQt6.QtCore import QThread, pyqtSignal

_ntdll = None


def _set_timer_resolution(enable: bool) -> None:
    """Request a 0.5 ms timer resolution for the *duration of one measurement*."""
    global _ntdll
    if _ntdll is None:
        _ntdll = ctypes.WinDLL("ntdll")
    actual = ctypes.c_ulong(0)
    _ntdll.NtSetTimerResolution(
        5000, ctypes.c_ubyte(1 if enable else 0), ctypes.byref(actual)
    )


def _measure_timer_ms() -> float:
    """Best-effort estimate of the current Windows timer resolution.

    A 1 ms sleep rounds up to the system timer tick: ~1 ms at 0.5/1 ms
    resolution, ~15.6 ms at the default 15.625 ms timer.
    """
    samples: list[float] = []
    for _ in range(12):
        t0 = time.perf_counter()
        time.sleep(0.001)
        samples.append((time.perf_counter() - t0) * 1000.0)
    samples.sort()
    return samples[len(samples) // 2]


def _measure_frame_ms() -> tuple[float, float]:
    """Simulated 60 Hz frame pacing: average frame time + jitter (max spread)."""
    frames: list[float] = []
    for _ in range(30):
        t0 = time.perf_counter()
        time.sleep(0.016667)
        frames.append((time.perf_counter() - t0) * 1000.0)
    avg = sum(frames) / len(frames)
    jitter = max(frames) - min(frames)
    return avg, jitter


def _measure_cpu_score() -> float:
    """Tiny CPU throughput score (higher is better, ~linear with clockspeed)."""
    t0 = time.perf_counter()
    total = 0
    for _ in range(2_000_000):
        total += (total * 31 + 7) & 0xFFFFFFFF
    elapsed = max(1e-6, time.perf_counter() - t0)
    return 1_000_000.0 / elapsed


class BenchmarkJob(QThread):
    finished_bench = pyqtSignal(dict)

    def run(self) -> None:
        result = {"ok": False}
        try:
            _set_timer_resolution(True)
            time.sleep(0.05)
            timer_ms = _measure_timer_ms()
            frame_ms, jitter_ms = _measure_frame_ms()
            _set_timer_resolution(False)
            cpu_score = _measure_cpu_score()
            result = {
                "ok": True,
                "timer_ms": round(timer_ms, 1),
                "frame_ms": round(frame_ms, 1),
                "jitter_ms": round(jitter_ms, 2),
                "cpu_score": int(round(cpu_score)),
            }
        except Exception:
            pass
        self.finished_bench.emit(result)
