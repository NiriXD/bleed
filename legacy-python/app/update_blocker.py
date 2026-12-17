"""Pause Windows Update + driver auto-install (reversible dedicated switch).

Applied when the toggle is on: group-policy flags stop automatic updates,
reboots and driver downloads, and the Windows Update services are stopped.
Toggling off restores the previous policy values and services.
"""
from __future__ import annotations

import winreg

AU_KEY = r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU"
DRIVER_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\DriverSearching"

_POLICY = {
    "NoAutoUpdate": 1,
    "NoAutoRebootWithLoggedOnUsers": 1,
    "ExcludeWUDriversInQualityUpdate": 1,
    "SetDisableUXWUAccess": 0,
}


def _set_reg_value(key: winreg.HKEYType, path: str, name: str, value: int) -> None:
    try:
        with winreg.OpenKey(key, path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value)
    except FileNotFoundError:
        with winreg.CreateKey(key, path) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value)


def _delete_value(key: winreg.HKEYType, path: str, name: str) -> None:
    try:
        with winreg.OpenKey(key, path, 0, winreg.KEY_SET_VALUE) as k:
            try:
                winreg.DeleteValue(k, name)
            except FileNotFoundError:
                pass
    except FileNotFoundError:
        pass


def _query_dword(key: winreg.HKEYType, path: str, name: str, default: int = 0) -> int:
    try:
        with winreg.OpenKey(key, path) as k:
            value, _ = winreg.QueryValueEx(k, name)
            return int(value)
    except OSError:
        return default


def _set_service(service: str, stop: bool = False, start_now: bool = False) -> None:
    from .system_executor import run_powershell  # noqa: PLC0415

    actions = []
    if stop:
        actions.append(f"sc.exe stop {service}")
    if start_now:
        actions.append(f"sc.exe start {service}")
    if actions:
        run_powershell("; ".join(actions), timeout=30)


def is_blocked() -> bool:
    try:
        return _query_dword(winreg.HKEY_LOCAL_MACHINE, AU_KEY, "NoAutoUpdate", 0) == 1
    except Exception:
        return False


def apply_block() -> tuple[bool, str]:
    """Turn the blocker on. Returns (ok, message). Needs administrator."""
    try:
        _set_reg_value(winreg.HKEY_LOCAL_MACHINE, AU_KEY, "NoAutoUpdate", 1)
        _set_reg_value(winreg.HKEY_LOCAL_MACHINE, AU_KEY, "NoAutoRebootWithLoggedOnUsers", 1)
        _set_reg_value(winreg.HKEY_LOCAL_MACHINE, AU_KEY, "ExcludeWUDriversInQualityUpdate", 1)
        _set_reg_value(winreg.HKEY_LOCAL_MACHINE, DRIVER_KEY, "SearchOrderConfig", 0)
        _set_service("wuauserv", stop=True)
        _set_service("bits", stop=True)
        return True, "Windows updates and driver auto-install paused."
    except OSError as exc:
        return False, f"Could not apply (administrator required?): {exc}"


def remove_block() -> tuple[bool, str]:
    """Turn the blocker off and restore defaults."""
    try:
        for name in ("NoAutoUpdate", "NoAutoRebootWithLoggedOnUsers", "ExcludeWUDriversInQualityUpdate"):
            _delete_value(winreg.HKEY_LOCAL_MACHINE, AU_KEY, name)
        _set_reg_value(winreg.HKEY_LOCAL_MACHINE, DRIVER_KEY, "SearchOrderConfig", 1)
        _set_service("wuauserv", start_now=True)
        _set_service("bits", start_now=True)
        return True, "Windows updates and driver installs restored."
    except OSError as exc:
        return False, f"Could not restore: {exc}"
