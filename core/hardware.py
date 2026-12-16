"""Hardware snapshot helpers."""
from __future__ import annotations

import os
import platform
from dataclasses import dataclass, field


@dataclass
class HardwareSnapshot:
    os_name: str = ""
    os_version: str = ""
    machine: str = ""
    processor: str = ""
    cpu_count: int = 0
    ram_gb: float = 0.0
    gpu_names: list[str] = field(default_factory=list)

    def to_spec_lines(self) -> list[str]:
        lines = [
            f"OS: {self.os_name}",
            f"OS Version: {self.os_version}",
            f"Machine: {self.machine}",
            f"Processor: {self.processor}",
            f"CPU Threads: {self.cpu_count}",
            f"RAM (GB): {self.ram_gb:.2f}",
        ]
        if self.gpu_names:
            for i, name in enumerate(self.gpu_names, start=1):
                lines.append(f"GPU {i}: {name}")
        else:
            lines.append("GPU: Unknown")
        return lines


def _ram_gb() -> float:
    if os.name == "nt":
        try:
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return float(stat.ullTotalPhys) / (1024 ** 3)
        except Exception:
            pass
    return 0.0


def _gpu_names() -> list[str]:
    names: list[str] = []
    if os.name != "nt":
        return names
    # Try PowerShell CIM (available on modern Windows) without extra deps.
    try:
        import subprocess

        cmd = [
            "powershell.exe",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10,
                              creationflags=0x08000000)
        if proc.returncode == 0:
            for line in (proc.stdout or "").splitlines():
                name = line.strip()
                if name and name not in names:
                    names.append(name)
    except Exception:
        pass
    return names


def snapshot() -> HardwareSnapshot:
    return HardwareSnapshot(
        os_name=platform.system(),
        os_version=platform.version(),
        machine=platform.machine(),
        processor=platform.processor() or platform.machine(),
        cpu_count=os.cpu_count() or 0,
        ram_gb=_ram_gb(),
        gpu_names=_gpu_names(),
    )
