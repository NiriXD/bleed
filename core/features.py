"""System feature inspection and small Windows control helpers."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from .win32 import get_tick_count64

try:
    import psutil  # type: ignore
except Exception:
    psutil = None


def _is_windows() -> bool:
    return os.name == "nt"


def _run(cmd: list[str], timeout: float = 10.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def list_power_plans() -> list[dict[str, Any]]:
    """Return power plans parsed from `powercfg /list`."""
    if not _is_windows():
        return []
    try:
        proc = _run(["powercfg", "/list"], timeout=10)
        plans: list[dict[str, Any]] = []
        for raw in (proc.stdout or "").splitlines():
            line = raw.strip()
            if not line.lower().startswith("power scheme guid:"):
                continue
            # Example: Power Scheme GUID: xxxxxxxx-...  (Balanced) *
            rest = line[len("Power Scheme GUID:"):].strip()
            guid = rest.split()[0] if rest else ""
            name = ""
            if "(" in rest and ")" in rest:
                name = rest.split("(", 1)[1].split(")", 1)[0].strip()
            active = line.endswith("*")
            if guid:
                plans.append({"guid": guid, "name": name or guid, "active": active})
        return plans
    except Exception:
        return []


def active_power_plan() -> dict[str, Any] | None:
    plans = list_power_plans()
    for p in plans:
        if p.get("active"):
            return p
    if not _is_windows():
        return None
    try:
        proc = _run(["powercfg", "/getactivescheme"], timeout=10)
        line = (proc.stdout or "").strip()
        if "GUID:" in line.upper():
            # Parse similar format
            rest = line.split(":", 1)[1].strip()
            guid = rest.split()[0] if rest else ""
            name = ""
            if "(" in rest and ")" in rest:
                name = rest.split("(", 1)[1].split(")", 1)[0].strip()
            if guid:
                return {"guid": guid, "name": name or guid, "active": True}
    except Exception:
        return None
    return None


def set_power_plan(guid: str) -> tuple[bool, str]:
    if not _is_windows():
        return (False, "Power plans are only supported on Windows.")
    guid = (guid or "").strip()
    if not guid:
        return (False, "Missing power plan GUID.")
    try:
        proc = _run(["powercfg", "/setactive", guid], timeout=10)
        if proc.returncode == 0:
            return (True, f"Active power plan set to {guid}.")
        msg = (proc.stderr or proc.stdout or "powercfg failed").strip()
        return (False, msg)
    except Exception as e:
        return (False, str(e))


def _registry_get(hive: str, subkey: str, name: str):
    try:
        import winreg  # type: ignore

        root_map = {
            "HKLM": winreg.HKEY_LOCAL_MACHINE,
            "HKCU": winreg.HKEY_CURRENT_USER,
            "HKCR": winreg.HKEY_CLASSES_ROOT,
            "HKU": winreg.HKEY_USERS,
            "HKCC": winreg.HKEY_CURRENT_CONFIG,
        }
        root = root_map.get(hive.upper())
        if root is None:
            return None
        with winreg.OpenKey(root, subkey, 0, winreg.KEY_READ) as key:
            value, _reg_type = winreg.QueryValueEx(key, name)
            return value
    except Exception:
        return None


def _iter_registry_subkeys(hive: str, subkey: str) -> list[str]:
    try:
        import winreg  # type: ignore

        root_map = {
            "HKLM": winreg.HKEY_LOCAL_MACHINE,
            "HKCU": winreg.HKEY_CURRENT_USER,
        }
        root = root_map.get(hive.upper())
        if root is None:
            return []
        names: list[str] = []
        with winreg.OpenKey(root, subkey, 0, winreg.KEY_READ) as key:
            i = 0
            while True:
                try:
                    names.append(winreg.EnumKey(key, i))
                    i += 1
                except OSError:
                    break
        return names
    except Exception:
        return []


def gpu_msi_status() -> dict[str, Any]:
    """Scan PCI interrupt management keys for GPU MSI status (best effort)."""
    result = {"supported": False, "devices": [], "message": "Not available"}
    if not _is_windows():
        result["message"] = "Windows only"
        return result
    base = r"SYSTEM\CurrentControlSet\Enum\PCI"
    devices: list[dict[str, Any]] = []
    try:
        for device_key in _iter_registry_subkeys("HKLM", base):
            # Only inspect common display-class vendor IDs heuristically? Keep general but cheap.
            dev_base = f"{base}\\{device_key}"
            for instance in _iter_registry_subkeys("HKLM", dev_base):
                inst_base = f"{dev_base}\\{instance}"
                # Heuristic: include likely display devices by checking class/service keys.
                class_name = _registry_get("HKLM", inst_base, "Class")
                service = _registry_get("HKLM", inst_base, "Service")
                name = _registry_get("HKLM", inst_base, "DeviceDesc") or _registry_get("HKLM", inst_base, "FriendlyName")
                is_display = str(class_name).lower() == "display" or str(service).lower() in {"basicdisplay", "nvlddmkm", "amduw23g", "igfx"}
                if not is_display:
                    continue
                msi_path = inst_base + r"\Device Parameters\Interrupt Management\MessageSignaledInterruptProperties"
                msi_supported = _registry_get("HKLM", msi_path, "MSISupported")
                if msi_supported is None and name is None:
                    continue
                devices.append(
                    {
                        "name": str(name) if name else device_key,
                        "instance": f"PCI\\{device_key}\\{instance}",
                        "msi_supported": None if msi_supported is None else bool(int(msi_supported)),
                        "registry_path": "HKLM\\" + msi_path,
                    }
                )
        result["supported"] = True
        result["devices"] = devices
        result["message"] = "ok" if devices else "No display PCI devices found."
        return result
    except Exception as e:
        result["message"] = str(e)
        return result


def usb_selective_suspend_status() -> dict[str, Any]:
    """Report USB selective suspend setting in current power scheme (AC/DC)."""
    out = {"supported": _is_windows(), "ac": None, "dc": None, "message": "Not available"}
    if not _is_windows():
        return out
    # USB subgroup GUID and selective suspend setting GUID (well-known).
    usb_subgroup = "2a737441-1930-4402-8d77-b2bebba308a3"
    selective = "48e6b7a6-50f5-4782-a5d4-53bb8f07e226"
    try:
        proc = _run(["powercfg", "/q", "SCHEME_CURRENT", usb_subgroup, selective], timeout=10)
        text = proc.stdout or ""
        # Parse "Current AC Power Setting Index: 0x00000000"
        import re

        ac = re.search(r"Current AC Power Setting Index:\s*0x([0-9a-fA-F]+)", text)
        dc = re.search(r"Current DC Power Setting Index:\s*0x([0-9a-fA-F]+)", text)
        if ac:
            out["ac"] = int(ac.group(1), 16)
        if dc:
            out["dc"] = int(dc.group(1), 16)
        out["message"] = "ok" if (ac or dc) else ((proc.stderr or proc.stdout or "Unable to query powercfg").strip())
        return out
    except Exception as e:
        out["message"] = str(e)
        return out


def tcp_offload_status() -> dict[str, Any]:
    """Read TcpAckFrequency/TCPNoDelay across interface keys (best effort)."""
    result = {"supported": _is_windows(), "interfaces": [], "message": "Not available"}
    if not _is_windows():
        return result
    base = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
    interfaces = []
    try:
        for iface in _iter_registry_subkeys("HKLM", base):
            sub = f"{base}\\{iface}"
            ack = _registry_get("HKLM", sub, "TcpAckFrequency")
            nodelay = _registry_get("HKLM", sub, "TCPNoDelay")
            if ack is None and nodelay is None:
                continue
            interfaces.append(
                {
                    "interface": iface,
                    "TcpAckFrequency": ack,
                    "TCPNoDelay": nodelay,
                    "path": "HKLM\\" + sub,
                }
            )
        result["interfaces"] = interfaces
        result["message"] = "ok"
        return result
    except Exception as e:
        result["message"] = str(e)
        return result


def uptime_days() -> float:
    seconds = get_tick_count64()
    try:
        return float(seconds) / 86400.0
    except Exception:
        return 0.0


def monitor_mouse_poll(sample_seconds: float = 1.0, callback: Callable[[int, float], None] | None = None) -> dict[str, Any]:
    """Sample cursor position timestamps and estimate polling rate/jitter."""
    if not _is_windows():
        return {"hz": 0.0, "jitter_ms": 0.0, "samples": 0, "message": "Windows only"}
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        user32.GetCursorPos.restype = wintypes.BOOL

        duration = max(0.1, float(sample_seconds))
        end = time.perf_counter() + duration
        last = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(last))
        last_pos = (int(last.x), int(last.y))
        timestamps: list[float] = []
        polls = 0
        # Poll quickly; record only movement events.
        while time.perf_counter() < end:
            polls += 1
            pt = wintypes.POINT()
            if user32.GetCursorPos(ctypes.byref(pt)):
                pos = (int(pt.x), int(pt.y))
                if pos != last_pos:
                    now = time.perf_counter()
                    timestamps.append(now)
                    last_pos = pos
                    if callback:
                        try:
                            callback(len(timestamps), now)
                        except Exception:
                            pass
            time.sleep(0.001)

        if len(timestamps) < 2:
            return {"hz": 0.0, "jitter_ms": 0.0, "samples": len(timestamps), "poll_loops": polls, "message": "Move the mouse during sampling."}

        deltas = [(timestamps[i] - timestamps[i - 1]) for i in range(1, len(timestamps))]
        deltas = [d for d in deltas if d > 0]
        if not deltas:
            return {"hz": 0.0, "jitter_ms": 0.0, "samples": len(timestamps), "poll_loops": polls, "message": "No movement deltas."}
        avg = sum(deltas) / len(deltas)
        hz = (1.0 / avg) if avg > 0 else 0.0
        mean_ms = avg * 1000.0
        jitter_ms = (sum(abs((d * 1000.0) - mean_ms) for d in deltas) / len(deltas))
        return {
            "hz": round(hz, 2),
            "jitter_ms": round(jitter_ms, 3),
            "samples": len(timestamps),
            "poll_loops": polls,
            "message": "ok",
        }
    except Exception as e:
        return {"hz": 0.0, "jitter_ms": 0.0, "samples": 0, "message": str(e)}


def service_states(names: list[str]) -> dict[str, dict[str, Any]]:
    """Return service status/start info for requested names."""
    out: dict[str, dict[str, Any]] = {}
    if not names:
        return out

    # Prefer psutil for status where available.
    psutil_services = {}
    if psutil is not None:
        try:
            for svc in psutil.win_service_iter():
                try:
                    info = svc.as_dict(attrs=["name", "display_name", "status", "start_type"])
                except Exception:
                    continue
                psutil_services[str(info.get("name", "")).lower()] = info
        except Exception:
            psutil_services = {}

    for name in names:
        key = str(name)
        item: dict[str, Any] = {"name": key, "exists": False, "status": None, "start_type": None, "display_name": None}
        info = psutil_services.get(key.lower())
        if info:
            item.update(
                {
                    "exists": True,
                    "status": info.get("status"),
                    "start_type": info.get("start_type"),
                    "display_name": info.get("display_name"),
                }
            )
            out[key] = item
            continue

        # Registry fallback for start type.
        start = _registry_get("HKLM", fr"SYSTEM\CurrentControlSet\Services\{key}", "Start")
        if start is not None:
            item["exists"] = True
            item["start_type"] = start
        # Query status via sc.exe as fallback.
        if _is_windows():
            try:
                proc = _run(["sc", "query", key], timeout=5)
                text = (proc.stdout or "") + "\n" + (proc.stderr or "")
                if "SERVICE_NAME" in text.upper():
                    item["exists"] = True
                for line in text.splitlines():
                    line = line.strip()
                    if "STATE" in line.upper() and ":" in line:
                        # e.g. STATE : 4 RUNNING
                        parts = line.split()
                        if parts:
                            item["status"] = parts[-1].lower()
                        break
            except Exception:
                pass
        out[key] = item
    return out


def startup_entries() -> list[dict[str, Any]]:
    """Scan common Run keys and Startup folders."""
    entries: list[dict[str, Any]] = []
    if not _is_windows():
        return entries
    try:
        import winreg  # type: ignore

        roots = [
            ("HKCU", winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"),
            ("HKLM", winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run"),
            ("HKCU", winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\RunOnce"),
            ("HKLM", winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\RunOnce"),
        ]
        for hive_name, root, subkey in roots:
            try:
                with winreg.OpenKey(root, subkey, 0, winreg.KEY_READ) as key:
                    i = 0
                    while True:
                        try:
                            name, value, _t = winreg.EnumValue(key, i)
                            i += 1
                            entries.append(
                                {
                                    "name": str(name),
                                    "command": str(value),
                                    "location": f"{hive_name}\\{subkey}",
                                    "enabled": True,
                                    "type": "registry",
                                }
                            )
                        except OSError:
                            break
            except Exception:
                continue
    except Exception:
        pass

    # Startup folders
    startup_dirs = []
    appdata = os.environ.get("APPDATA")
    programdata = os.environ.get("ProgramData")
    if appdata:
        startup_dirs.append(("User Startup", Path(appdata) / "Microsoft/Windows/Start Menu/Programs/Startup"))
    if programdata:
        startup_dirs.append(("Common Startup", Path(programdata) / "Microsoft/Windows/Start Menu/Programs/Startup"))
    for label, folder in startup_dirs:
        try:
            if folder.exists():
                for p in folder.iterdir():
                    if p.is_file():
                        entries.append(
                            {
                                "name": p.stem,
                                "command": str(p),
                                "location": f"{label} ({folder})",
                                "enabled": not p.name.lower().endswith(".disabled"),
                                "type": "startup_folder",
                            }
                        )
        except Exception:
            continue
    return entries
