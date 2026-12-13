"""Fast status detection for tweak cards (registry, services, power, fsutil)."""
from __future__ import annotations

import os
import re
from pathlib import Path

from .system_executor import run_process

_START_MAP = {0: "boot", 1: "system", 2: "auto", 3: "manual", 4: "disabled"}


def _read_registry(path: str, name: str):
    try:
        import winreg

        upper = path.upper()
        if upper.startswith("HKLM"):
            root, sub = winreg.HKEY_LOCAL_MACHINE, path[4:].lstrip("\\")
        elif upper.startswith("HKCU"):
            root, sub = winreg.HKEY_CURRENT_USER, path[4:].lstrip("\\")
        else:
            return None
        with winreg.OpenKey(root, sub, 0, winreg.KEY_READ) as key:
            return winreg.QueryValueEx(key, name)[0]
    except Exception:
        return None


def _service_start(name: str) -> str | None:
    code, output = run_process(["sc.exe", "qc", name], timeout=15)
    if code != 0:
        return None
    match = re.search(r"START_TYPE\s*:\s*(\d)", output)
    return _START_MAP.get(int(match.group(1))) if match else None


def _fsutil(setting: str) -> str | None:
    code, output = run_process(["fsutil", "behavior", "query", setting], timeout=15)
    if code != 0:
        return None
    match = re.search(r"=\s*(\d+)", output)
    return match.group(1) if match else None


def _active_plan() -> str | None:
    code, output = run_process(["powercfg", "/getactivescheme"], timeout=20)
    return output if code == 0 else None


def _power_setting(subgroup: str, setting: str) -> int | None:
    code, output = run_process(
        ["powercfg", "/query", "SCHEME_CURRENT", subgroup, setting], timeout=20
    )
    if code != 0:
        return None
    match = re.search(r"Current AC Power Setting Index:\s*0x([0-9A-Fa-f]+)", output)
    return int(match.group(1), 16) if match else None


def detect_tweak(tweak: dict, timer_active: bool = False) -> bool | None:
    rule = tweak.get("detect")
    if not rule:
        return None
    kind = rule.get("type")
    try:
        if kind == "registry":
            value = _read_registry(rule["path"], rule["name"])
            if value is None:
                return False
            expected = rule.get("equals")
            if isinstance(expected, int):
                try:
                    return int(value) == expected
                except Exception:
                    return str(value) == str(expected)
            return str(value) == str(expected)
        if kind == "service":
            start = _service_start(rule["name"])
            if start is None:
                return None
            return start == rule.get("start")
        if kind == "fsutil":
            value = _fsutil(rule["setting"])
            return None if value is None else value == str(rule.get("equals"))
        if kind == "file_missing":
            return not Path(rule["path"]).exists()
        if kind == "active_plan":
            plan = _active_plan()
            return None if plan is None else (rule.get("contains", "").lower() in plan.lower())
        if kind == "power_setting":
            value = _power_setting(rule["subgroup"], rule["setting"])
            return None if value is None else str(value) == str(rule.get("equals"))
        if kind == "custom":
            if rule.get("key") == "timer":
                return bool(timer_active)
        return None
    except Exception:
        return None


def detect_all(tweaks: list[dict], timer_active: bool = False) -> dict[str, bool | None]:
    results: dict[str, bool | None] = {}
    for tweak in tweaks:
        results[tweak["id"]] = detect_tweak(tweak, timer_active=timer_active)
    return results
