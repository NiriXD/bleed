"""Windows helpers for startup, elevation, and single-instance control."""
from __future__ import annotations

import ctypes
import logging
import os
import sys

from .constants import APP_MUTEX_NAME, APP_WINDOW_TITLE

log = logging.getLogger("bleed.win32")

_MUTEX_HANDLE = None


def set_high_dpi_awareness() -> None:
    """Enable Per-Monitor DPI awareness before Qt initializes."""
    if os.name != "nt":
        return
    # Try Per-Monitor V2 (DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4)
    try:
        user32 = ctypes.windll.user32
        if hasattr(user32, "SetProcessDpiAwarenessContext"):
            DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)
            if user32.SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2):
                return
    except Exception:
        pass
    # Fallback: SetProcessDpiAwareness (PROCESS_PER_MONITOR_DPI_AWARE = 2)
    try:
        shcore = ctypes.windll.shcore
        shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    # Fallback: legacy system DPI aware
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def is_admin() -> bool:
    if os.name != "nt":
        try:
            return os.geteuid() == 0  # type: ignore[attr-defined]
        except Exception:
            return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(argv: list[str] | None = None) -> bool:
    """Relaunch the current process elevated. Returns True if launch was requested."""
    if os.name != "nt":
        return False
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if getattr(sys, "frozen", False):
            executable = sys.executable
            params = subprocess_list_to_string(args)
        else:
            executable = sys.executable
            params = subprocess_list_to_string([str(os.path.abspath(sys.argv[0])), *args])
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", executable, params, None, 1)
        return int(rc) > 32
    except Exception:
        log.exception("Failed to relaunch as admin")
        return False


def subprocess_list_to_string(args: list[str]) -> str:
    # Minimal quoting for ShellExecute params.
    out = []
    for a in args:
        a = str(a)
        if not a:
            out.append('""')
            continue
        if any(ch in a for ch in (' ', '\t', '"')):
            out.append('"' + a.replace('"', '\\"') + '"')
        else:
            out.append(a)
    return " ".join(out)


def acquire_single_instance_mutex(name: str = APP_MUTEX_NAME) -> bool:
    """Return True if this is the first instance; False if already running."""
    global _MUTEX_HANDLE
    if os.name != "nt":
        return True
    kernel32 = ctypes.windll.kernel32
    ERROR_ALREADY_EXISTS = 183
    handle = kernel32.CreateMutexW(None, False, name)
    _MUTEX_HANDLE = handle
    last = kernel32.GetLastError()
    if not handle:
        return True
    if last == ERROR_ALREADY_EXISTS:
        return False
    return True


def release_single_instance_mutex() -> None:
    global _MUTEX_HANDLE
    if os.name != "nt":
        _MUTEX_HANDLE = None
        return
    handle = _MUTEX_HANDLE
    _MUTEX_HANDLE = None
    if handle:
        try:
            ctypes.windll.kernel32.ReleaseMutex(handle)
            ctypes.windll.kernel32.CloseHandle(handle)
        except Exception:
            pass


def focus_existing_window(title: str = APP_WINDOW_TITLE) -> bool:
    """Best-effort focus of an existing top-level window by exact title."""
    if os.name != "nt":
        return False
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, title)
    if not hwnd:
        return False
    SW_RESTORE = 9
    try:
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False

# ---------------------------------------------------------------------------
# Registry, timer, restore and tick helpers used by the core engine.
# ---------------------------------------------------------------------------

def _open_hive(hive):
    import winreg
    if not isinstance(hive, str):
        return hive
    key = hive.strip().upper().replace("HKEY_", "")
    mapping = {
        "HKLM": winreg.HKEY_LOCAL_MACHINE,
        "LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE,
        "HKCU": winreg.HKEY_CURRENT_USER,
        "CURRENT_USER": winreg.HKEY_CURRENT_USER,
        "HKCR": winreg.HKEY_CLASSES_ROOT,
        "CLASSES_ROOT": winreg.HKEY_CLASSES_ROOT,
        "HKU": winreg.HKEY_USERS,
        "USERS": winreg.HKEY_USERS,
        "HKCC": winreg.HKEY_CURRENT_CONFIG,
        "CURRENT_CONFIG": winreg.HKEY_CURRENT_CONFIG,
    }
    return mapping.get(key)


_REG_TYPES = {
    "REG_SZ": 1,
    "SZ": 1,
    "STRING": 1,
    "REG_EXPAND_SZ": 2,
    "EXPAND_SZ": 2,
    "REG_BINARY": 3,
    "BINARY": 3,
    "REG_DWORD": 4,
    "DWORD": 4,
    "REG_MULTI_SZ": 7,
    "MULTI_SZ": 7,
    "REG_QWORD": 11,
    "QWORD": 11,
}


def registry_get(hive, subkey: str, name: str):
    """Read a registry value. Returns (value, type); (None, None) when missing."""
    if os.name != "nt":
        return (None, None)
    try:
        import winreg

        root = _open_hive(hive)
        if root is None:
            return (None, None)
        with winreg.OpenKey(root, subkey, 0, winreg.KEY_READ) as key:
            value, reg_type = winreg.QueryValueEx(key, name)
            return (value, reg_type)
    except Exception:
        return (None, None)


def registry_set(hive, subkey: str, name: str, value, reg_type=None) -> tuple[bool, str]:
    """Write a registry value. Returns (ok, message)."""
    if os.name != "nt":
        return (False, "Registry is only available on Windows.")
    try:
        import winreg

        root = _open_hive(hive)
        if root is None:
            return (False, f"Unknown registry hive: {hive!r}")
        if reg_type is None:
            if isinstance(value, int) and not isinstance(value, bool):
                reg_type = winreg.REG_DWORD
            else:
                reg_type = winreg.REG_SZ
        elif isinstance(reg_type, str):
            reg_type = _REG_TYPES.get(reg_type.strip().upper(), winreg.REG_SZ)
        with winreg.CreateKeyEx(root, subkey, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, int(reg_type), value)
        return (True, "ok")
    except Exception as exc:  # noqa: BLE001
        return (False, str(exc))


def enable_restore_on_c() -> tuple[bool, str]:
    """Enable System Protection on the C: drive. Never raises."""
    if os.name != "nt":
        return (False, "System Restore is only available on Windows.")
    try:
        import subprocess

        script = (
            "Enable-ComputerRestore -Drive 'C:\\'; "
            "vssadmin resize shadowstorage /for=C: /on=C: /maxsize=5% | Out-Null"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proc.returncode == 0:
            return (True, "System protection is enabled on C:.")
        msg = (proc.stderr or proc.stdout or "Enable-ComputerRestore failed").strip()
        return (False, msg)
    except Exception as exc:  # noqa: BLE001
        return (False, str(exc))


def get_tick_count64() -> int:
    """Milliseconds since system start."""
    if os.name == "nt":
        try:
            fn = ctypes.windll.kernel32.GetTickCount64
            fn.restype = ctypes.c_ulonglong
            return int(fn())
        except Exception:
            pass
    import time

    return int(time.monotonic() * 1000)


def query_timer_resolution() -> dict[str, float]:
    """Read live Windows timer resolution through NtQueryTimerResolution."""
    if os.name != "nt":
        return {"current_ms": 0.0, "min_ms": 0.0, "max_ms": 0.0}
    try:
        ntdll = ctypes.windll.ntdll
        minimum = ctypes.c_ulong()
        maximum = ctypes.c_ulong()
        current = ctypes.c_ulong()
        status = ntdll.NtQueryTimerResolution(
            ctypes.byref(minimum), ctypes.byref(maximum), ctypes.byref(current)
        )
        if int(status) != 0:
            return {"current_ms": 0.0, "min_ms": 0.0, "max_ms": 0.0}
        # Values are in 100-nanosecond units.
        return {
            "current_ms": round(current.value / 10000.0, 4),
            "min_ms": round(maximum.value / 10000.0, 4),
            "max_ms": round(minimum.value / 10000.0, 4),
        }
    except Exception:
        return {"current_ms": 0.0, "min_ms": 0.0, "max_ms": 0.0}
