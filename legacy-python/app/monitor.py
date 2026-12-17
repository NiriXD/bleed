"""Live system metrics (CPU/RAM/disk via psutil, GPU via nvidia-smi or PDH)."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import shutil
import subprocess
import threading
from typing import Any

import psutil
from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal

_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class _PdhCounterValue(ctypes.Structure):
    _fields_ = [("status", wt.DWORD), ("value", ctypes.c_double)]


class _PdhCounterItem(ctypes.Structure):
    _fields_ = [("name", wt.LPWSTR), ("value", _PdhCounterValue)]


class _PdhGpuUsage:
    """GPU utilisation from the native PDH counters (AMD/Intel, no PowerShell).

    Spawning a PowerShell/WMI query every few seconds cost ~4% of a core, which
    made the app look busy while idle. PDH reads the same counters in-process.
    """

    _FMT_DOUBLE = 0x00000200
    _MORE_DATA = 0x800007D2
    _VALID = (0x00000000, 0x00000001)

    def __init__(self) -> None:
        self._pdh = None
        self._query = ctypes.c_void_p()
        self._counter = ctypes.c_void_p()
        self._open = False
        if os.name != "nt":
            return
        try:
            pdh = ctypes.WinDLL("pdh.dll")
        except OSError:
            return

        c_void_p, c_uint32, c_wchar_p = ctypes.c_void_p, ctypes.c_uint32, wt.LPCWSTR
        pdh.PdhOpenQueryW.argtypes = [c_wchar_p, ctypes.c_size_t, ctypes.POINTER(c_void_p)]
        pdh.PdhOpenQueryW.restype = c_uint32
        pdh.PdhCollectQueryData.argtypes = [c_void_p]
        pdh.PdhCollectQueryData.restype = c_uint32
        pdh.PdhGetFormattedCounterArrayW.argtypes = [
            c_void_p,
            c_uint32,
            ctypes.POINTER(c_uint32),
            ctypes.POINTER(c_uint32),
            c_void_p,
        ]
        pdh.PdhGetFormattedCounterArrayW.restype = c_uint32
        pdh.PdhCloseQuery.argtypes = [c_void_p]
        pdh.PdhCloseQuery.restype = c_uint32
        add = getattr(pdh, "PdhAddEnglishCounterW", None) or pdh.PdhAddCounterW
        add.argtypes = [c_void_p, c_wchar_p, ctypes.c_size_t, ctypes.POINTER(c_void_p)]
        add.restype = c_uint32

        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)) != 0:
            return
        path = r"\GPU Engine(*)\Utilization Percentage"
        if add(self._query, path, 0, ctypes.byref(self._counter)) != 0:
            pdh.PdhCloseQuery(self._query)
            return
        self._pdh = pdh
        self._open = True

    @property
    def ok(self) -> bool:
        return self._open

    def read(self) -> float | None:
        if not self._open:
            return None
        if self._pdh.PdhCollectQueryData(self._query) != 0:
            return None
        size: Any = wt.DWORD(0)
        count: Any = wt.DWORD(0)
        status = self._pdh.PdhGetFormattedCounterArrayW(
            self._counter, self._FMT_DOUBLE, ctypes.byref(size), ctypes.byref(count), None
        )
        if status != self._MORE_DATA or size.value == 0 or count.value == 0:
            return None
        buf = ctypes.create_string_buffer(size.value)
        status = self._pdh.PdhGetFormattedCounterArrayW(
            self._counter, self._FMT_DOUBLE, ctypes.byref(size), ctypes.byref(count), buf
        )
        if status != 0:
            return None
        items = ctypes.cast(buf, ctypes.POINTER(_PdhCounterItem))
        total = 0.0
        for i in range(count.value):
            item = items[i]
            if item.value.status in self._VALID and item.value.value > 0:
                total += item.value.value
        return min(100.0, total)

    def close(self) -> None:
        if self._open:
            self._open = False
            try:
                self._pdh.PdhCloseQuery(self._query)
            except Exception:
                pass


def _run(cmd: list[str], timeout: int = 8) -> str:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        return (proc.stdout or b"").decode("utf-8", errors="replace").strip()
    except Exception:
        return ""


def gpu_name() -> str:
    """Public adapter-name lookup (registry read, no subprocess)."""
    return _gpu_name()


def _gpu_name() -> str:
    """Adapter name from the display class registry key (no subprocess)."""
    if os.name != "nt":
        return "GPU"
    try:
        import winreg
    except ImportError:  # pragma: no cover
        return "GPU"
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base)
    except OSError:
        return "GPU"
    names: list[str] = []
    try:
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            if not sub.isdigit():
                continue
            try:
                with winreg.OpenKey(root, sub) as key:
                    desc = winreg.QueryValueEx(key, "DriverDesc")[0]
            except OSError:
                continue
            if desc and "Microsoft Basic" not in desc:
                names.append(str(desc))
    finally:
        root.Close()
    return names[0] if names else "GPU"


class GpuSampler(QThread):
    gpu_stats = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stop = threading.Event()
        self._smi = shutil.which("nvidia-smi")
        self._name = "GPU"
        self._fallback = False

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:  # noqa: D401
        if self._smi:
            name = _run([self._smi, "--query-gpu=name", "--format=csv,noheader"], timeout=6)
            if name:
                self._name = name.splitlines()[0].strip()
            self.gpu_stats.emit(
                {"usage": None, "name": self._name, "source": "nvidia-smi",
                 "mem_used": None, "mem_total": None, "temp": None}
            )
            while not self._stop.is_set():
                raw = _run(
                    [
                        self._smi,
                        "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                        "--format=csv,noheader,nounits",
                    ],
                    timeout=6,
                )
                if raw:
                    parts = [p.strip() for p in raw.splitlines()[0].split(",")]
                    try:
                        self.gpu_stats.emit(
                            {
                                "usage": float(parts[0]),
                                "mem_used": float(parts[1]),
                                "mem_total": float(parts[2]),
                                "temp": float(parts[3]) if len(parts) > 3 else None,
                                "name": self._name,
                                "source": "nvidia-smi",
                            }
                        )
                    except Exception:
                        pass
                self._stop.wait(2.0)
            return

        # Windows fallback: native PDH counters (AMD/Intel), no subprocess in the
        # sampling loop and no PowerShell just to read the adapter name.
        if os.name != "nt":
            return
        self._name = _gpu_name()
        self.gpu_stats.emit(
            {"usage": None, "name": self._name, "source": "registry",
             "mem_used": None, "mem_total": None, "temp": None}
        )

        pdh = _PdhGpuUsage()
        if pdh.ok:
            # Rate counters need two samples spaced in time before they report.
            self._stop.wait(1.0)
            while not self._stop.is_set():
                usage = pdh.read()
                if usage is not None:
                    self.gpu_stats.emit(
                        {
                            "usage": usage,
                            "name": self._name,
                            "source": "pdh",
                            "mem_used": None,
                            "mem_total": None,
                        }
                    )
                self._stop.wait(2.0)
            pdh.close()
            return

        script = (
            "$s=(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine "
            "-ErrorAction SilentlyContinue | Measure-Object -Property UtilizationPercentage -Sum).Sum;"
            "if ($null -eq $s) { $s=0 }; Write-Output $s"
        )
        while not self._stop.is_set():
            raw = _run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                timeout=10,
            )
            try:
                usage = min(100.0, float(raw.strip() or 0))
            except Exception:
                usage = None
            if usage is not None:
                self.gpu_stats.emit(
                    {"usage": usage, "name": self._name, "source": "wmi", "mem_used": None, "mem_total": None}
                )
            self._stop.wait(8.0)


class SystemMonitor(QObject):
    updated = pyqtSignal(dict)
    gpu_updated = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setInterval(1500)
        self._timer.timeout.connect(self._poll)
        self._gpu = GpuSampler(self)
        self._gpu.gpu_stats.connect(self._on_gpu)
        psutil.cpu_percent(interval=None)
        self._disk_mount = (os.environ.get("SystemDrive") or "C:") + "\\"

    def start(self) -> None:
        self._timer.start()
        self._poll()
        self._gpu.start()

    def stop(self) -> None:
        self._timer.stop()
        self._gpu.stop()
        self._gpu.wait(1200)

    def _poll(self) -> None:
        try:
            cpu = psutil.cpu_percent(interval=None)
            mem = psutil.virtual_memory()
            try:
                disk = psutil.disk_usage(self._disk_mount)
                disk_pct = disk.percent
                disk_free = disk.free / (1024**3)
            except Exception:
                disk_pct, disk_free = 0.0, 0.0
            self.updated.emit(
                {
                    "cpu": cpu,
                    "ram": mem.percent,
                    "ram_used": mem.used / (1024**3),
                    "ram_total": mem.total / (1024**3),
                    "disk": disk_pct,
                    "disk_free": disk_free,
                }
            )
        except Exception:
            pass

    def _on_gpu(self, stats: dict) -> None:
        self.gpu_updated.emit(stats)
