"""Startup manager: scan + freeze Windows startup entries safely.

Scans the four Run registry keys and the two Startup folders. Freezing moves an
entry to a Bleed-managed "disabled" store; enabling moves it back — no msconfig,
no Task Manager, fully reversible.
"""
from __future__ import annotations

import os
import shutil
import winreg
from pathlib import Path

RUN_KEYS = [
    (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"),
    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"),
    (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\RunOnce"),
    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\RunOnce"),
]
DISABLED_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\BleedDisabled"

_HIGH_IMPACT_KEYWORDS = (
    "discord", "edge", "onedrive", "adobe", "creative", "icue", "rgb", "razer",
    "gigabyte", "msi", "aura", "synapse", "nvidia", "overwolf", "epic",
    "webhelper", "dropbox", "spotify", "teamviewer", "skype", "steam",
)

FOLDER_STARTUP = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
FOLDER_DISABLED = FOLDER_STARTUP / "BleedDisabled"


def _iter_run_entries() -> list[dict]:
    items: list[dict] = []
    for root, path in RUN_KEYS:
        try:
            with winreg.OpenKey(root, path, 0, winreg.KEY_READ) as key:
                for i in range(winreg.QueryInfoKey(key)[1]):
                    name, value, _ = winreg.EnumValue(key, i)
                    items.append(
                        {
                            "kind": "reg",
                            "root": root,
                            "path": path,
                            "name": str(name),
                            "command": str(value),
                            "enabled": True,
                        }
                    )
        except OSError:
            continue
    # Bleed-disabled store (mirror)
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, DISABLED_SUBKEY, 0, winreg.KEY_READ) as key:
                for i in range(winreg.QueryInfoKey(key)[1]):
                    name, value, _ = winreg.EnumValue(key, i)
                    items.append(
                        {
                            "kind": "reg",
                            "root": root,
                            "path": DISABLED_SUBKEY,
                            "name": str(name),
                            "command": str(value),
                            "enabled": False,
                        }
                    )
        except OSError:
            continue
    return items


def _iter_folder_entries() -> list[dict]:
    items: list[dict] = []
    try:
        if FOLDER_STARTUP.is_dir():
            for child in FOLDER_STARTUP.iterdir():
                if child.name == "BleedDisabled":
                    continue
                items.append(
                    {"kind": "folder", "path": str(child), "name": child.name, "enabled": True}
                )
        if FOLDER_DISABLED.is_dir():
            for child in FOLDER_DISABLED.iterdir():
                items.append(
                    {"kind": "folder", "path": str(child), "name": child.name, "enabled": False}
                )
    except Exception:
        pass
    return items


def scan_startup() -> list[dict]:
    items = _iter_run_entries() + _iter_folder_entries()
    for item in items:
        hay = (item.get("name", "") + " " + item.get("command", "")).lower()
        score = sum(1 for kw in _HIGH_IMPACT_KEYWORDS if kw in hay)
        item["impact"] = "high" if score else ("medium" if item.get("command") else "low")
    items.sort(key=lambda it: (it.get("impact") != "high", str(it["name"]).lower()))
    return items


def freeze_entry(item: dict) -> bool:
    try:
        if item["kind"] == "reg":
            with winreg.OpenKey(item["root"], item["path"], 0, winreg.KEY_SET_VALUE) as src:
                value, _ = winreg.QueryValueEx(src, item["name"])
            if item["path"] != DISABLED_SUBKEY:
                with winreg.OpenKey(item["root"], DISABLED_SUBKEY, 0, winreg.KEY_SET_VALUE) as dst:
                    winreg.SetValueEx(dst, item["name"], 0, winreg.REG_SZ, str(value))
                with winreg.OpenKey(item["root"], item["path"], 0, winreg.KEY_SET_VALUE) as src:
                    winreg.DeleteValue(src, item["name"])
        else:
            src = Path(item["path"])
            if src.exists():
                FOLDER_DISABLED.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(FOLDER_DISABLED / src.name))
        return True
    except Exception:
        return False


def unfreeze_entry(item: dict) -> bool:
    try:
        if item["kind"] == "reg":
            with winreg.OpenKey(item["root"], DISABLED_SUBKEY, 0, winreg.KEY_SET_VALUE) as src:
                value, _ = winreg.QueryValueEx(src, item["name"])
            if item["path"] == DISABLED_SUBKEY:
                # re-add to the live Run key it was frozen from
                live = RUN_KEYS[0][1] if item["root"] == winreg.HKEY_CURRENT_USER else RUN_KEYS[1][1]
                with winreg.OpenKey(item["root"], live, 0, winreg.KEY_SET_VALUE) as dst:
                    winreg.SetValueEx(dst, item["name"], 0, winreg.REG_SZ, str(value))
                with winreg.OpenKey(item["root"], DISABLED_SUBKEY, 0, winreg.KEY_SET_VALUE) as src:
                    winreg.DeleteValue(src, item["name"])
        else:
            src = Path(item["path"])
            if src.exists():
                FOLDER_STARTUP.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(FOLDER_STARTUP / src.name))
        return True
    except Exception:
        return False
