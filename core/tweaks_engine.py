"""Transaction journal and restore-point helpers for tweak operations."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from .win32 import enable_restore_on_c, registry_get, registry_set

try:
    from app.paths import data_dir as _app_data_dir  # type: ignore
except Exception:
    _app_data_dir = None


def _default_journal_path() -> Path:
    if _app_data_dir is not None:
        try:
            return Path(_app_data_dir()) / "transaction_log.json"
        except Exception:
            pass
    appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
    return Path(appdata) / "bleed" / "transaction_log.json"


def _now_ts() -> int:
    return int(time.time())


def _normalize_hive_name(hive: Any) -> str:
    if isinstance(hive, str):
        return hive.upper()
    return str(hive)


def _reg_path(hive: Any, subkey: str) -> str:
    return f"{_normalize_hive_name(hive)}\\{subkey}"


class TransactionJournal:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else _default_journal_path()
        self._data: dict[str, Any] = {"version": 1, "entries": []}
        self._loaded = False

    def load(self) -> dict[str, Any]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._data = {"version": 1, "entries": []}
            self._loaded = True
            return self._data
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("entries"), list):
                self._data = {"version": int(raw.get("version", 1)), "entries": list(raw.get("entries", []))}
            else:
                raise ValueError("invalid journal shape")
        except Exception:
            # Preserve corrupted file for debugging and regenerate clean journal.
            try:
                corrupt = self.path.with_suffix(self.path.suffix + ".corrupt")
                shutil.copy2(self.path, corrupt)
            except Exception:
                pass
            self._data = {"version": 1, "entries": []}
            self.save()
        self._loaded = True
        return self._data

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        payload = json.dumps(self._data, indent=2, ensure_ascii=False)
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(self.path)

    def _entries(self) -> list[dict[str, Any]]:
        entries = self._data.get("entries")
        if not isinstance(entries, list):
            entries = []
            self._data["entries"] = entries
        return entries

    def _append(self, entry: dict[str, Any]) -> None:
        if not self._loaded:
            self.load()
        entry.setdefault("ts", _now_ts())
        self._entries().append(entry)
        self.save()

    def record_registry(self, hive: Any, subkey: str, value_name: str, original: Any, reg_type: Any, target: Any, tweak_id: str) -> None:
        """Record a registry mutation. Captures current value if original is None and caller didn't provide it."""
        before = original
        before_type = reg_type
        if before is None:
            current, current_type = registry_get(hive, subkey, value_name)
            before = current
            if before_type is None:
                before_type = current_type
        entry = {
            "kind": "registry",
            "tweak_id": str(tweak_id),
            "hive": _normalize_hive_name(hive),
            "subkey": str(subkey),
            "value_name": str(value_name),
            "original": before,
            "reg_type": before_type,
            "target": target,
        }
        self._append(entry)

    def record_service(self, name: str, original_start: Any, target_start: Any, tweak_id: str) -> None:
        entry = {
            "kind": "service",
            "tweak_id": str(tweak_id),
            "name": str(name),
            "original_start": original_start,
            "target_start": target_start,
        }
        self._append(entry)

    def rows(self) -> list[dict[str, Any]]:
        """Return diff rows for UI consumption: path/name/before/after/type."""
        if not self._loaded:
            self.load()
        out: list[dict[str, Any]] = []
        for e in self._entries():
            kind = e.get("kind")
            if kind == "registry":
                out.append(
                    {
                        "path": _reg_path(e.get("hive", ""), str(e.get("subkey", ""))),
                        "name": e.get("value_name", ""),
                        "before": e.get("original"),
                        "after": e.get("target"),
                        "type": e.get("reg_type") or "REGISTRY",
                        "tweak_id": e.get("tweak_id", ""),
                    }
                )
            elif kind == "service":
                out.append(
                    {
                        "path": f"SERVICE\\{e.get('name', '')}",
                        "name": "Start",
                        "before": e.get("original_start"),
                        "after": e.get("target_start"),
                        "type": "SERVICE",
                        "tweak_id": e.get("tweak_id", ""),
                    }
                )
        return out

    def revert_tweak(self, tweak_id: str) -> dict[str, Any]:
        self.load()
        entries = self._entries()
        keep: list[dict[str, Any]] = []
        target_entries = [e for e in entries if str(e.get("tweak_id")) == str(tweak_id)]
        if not target_entries:
            return {"ok": True, "reverted": 0, "errors": [], "message": "No matching journal entries."}
        errors = self._replay_entries(list(reversed(target_entries)))
        # Drop reverted entries (all matching tweak_id) only if fully successful; otherwise keep failed ones.
        if errors:
            # Keep entries that failed and also keep ones not targeted.
            failed_ids = {id(x) for x in target_entries}  # not enough to identify failures; retain all target entries
            # Safer: keep target entries when errors occurred.
            keep = entries
        else:
            keep = [e for e in entries if str(e.get("tweak_id")) != str(tweak_id)]
        self._data["entries"] = keep
        self.save()
        return {"ok": len(errors) == 0, "reverted": 0 if errors else len(target_entries), "errors": errors}

    def revert_all(self) -> dict[str, Any]:
        self.load()
        entries = list(self._entries())
        errors = self._replay_entries(list(reversed(entries)))
        if not errors:
            self._data["entries"] = []
            self.save()
            return {"ok": True, "reverted": len(entries), "errors": []}
        # Keep journal intact on failure to avoid losing recovery info.
        return {"ok": False, "reverted": 0, "errors": errors}

    def _replay_entries(self, entries: list[dict[str, Any]]) -> list[str]:
        errors: list[str] = []
        for e in entries:
            kind = e.get("kind")
            try:
                if kind == "registry":
                    err = self._revert_registry_entry(e)
                elif kind == "service":
                    err = self._revert_service_entry(e)
                else:
                    err = f"Unknown journal entry kind: {kind!r}"
                if err:
                    errors.append(err)
            except Exception as ex:
                errors.append(str(ex))
        return errors

    def _revert_registry_entry(self, entry: dict[str, Any]) -> str | None:
        hive = entry.get("hive")
        subkey = str(entry.get("subkey", ""))
        value_name = str(entry.get("value_name", ""))
        original = entry.get("original", None)
        reg_type = entry.get("reg_type")

        # If original is None, best effort delete the value (meaning it likely did not exist).
        if original is None:
            try:
                import winreg  # type: ignore

                root_map = {
                    "HKLM": winreg.HKEY_LOCAL_MACHINE,
                    "HKEY_CURRENT_USER": winreg.HKEY_CURRENT_USER,
                    "HKCU": winreg.HKEY_CURRENT_USER,
                    "HKEY_LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE,
                    "HKCR": winreg.HKEY_CLASSES_ROOT,
                    "HKU": winreg.HKEY_USERS,
                    "HKCC": winreg.HKEY_CURRENT_CONFIG,
                }
                root = root_map.get(str(hive).upper())
                if root is None:
                    return f"Unknown hive for revert: {hive!r}"
                with winreg.OpenKey(root, subkey, 0, winreg.KEY_SET_VALUE) as key:
                    try:
                        winreg.DeleteValue(key, value_name)
                    except FileNotFoundError:
                        return None
                return None
            except Exception as e:
                return f"Registry delete failed for {hive}\\{subkey}\\{value_name}: {e}"

        if reg_type is None:
            # Infer common cases.
            reg_type = "DWORD" if isinstance(original, int) and not isinstance(original, bool) else "SZ"
        ok, msg = registry_set(hive, subkey, value_name, original, reg_type)
        if ok:
            return None
        return f"Registry revert failed for {hive}\\{subkey}\\{value_name}: {msg}"

    def _revert_service_entry(self, entry: dict[str, Any]) -> str | None:
        name = str(entry.get("name", "")).strip()
        original_start = entry.get("original_start")
        if not name:
            return "Service revert failed: missing service name"
        if original_start is None:
            return None
        # Map numeric start types to sc.exe start= values where possible.
        start_map = {
            2: "auto",
            3: "demand",
            4: "disabled",
            "2": "auto",
            "3": "demand",
            "4": "disabled",
            "auto": "auto",
            "demand": "demand",
            "manual": "demand",
            "disabled": "disabled",
        }
        start_val = start_map.get(original_start, None)
        if start_val is None:
            # Accept raw strings that sc may understand.
            start_val = str(original_start)
        try:
            proc = subprocess.run(
                ["sc", "config", name, f"start={start_val}"],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if proc.returncode == 0:
                return None
            msg = (proc.stderr or proc.stdout or "sc config failed").strip()
            return f"Service revert failed for {name}: {msg}"
        except Exception as e:
            return f"Service revert failed for {name}: {e}"


def ensure_restore_point(reason: str = "bleed_v1.1_snapshot") -> tuple[bool, str]:
    """Enable restore on C: then create a restore point. Never raises."""
    if os.name != "nt":
        return (False, "Restore points are only supported on Windows.")

    ok_enable, msg_enable = enable_restore_on_c()
    # Continue even if enable fails? Usually creation will fail, but we still try and report both.
    ps_script = (
        "$ErrorActionPreference='Stop'; "
        f"Checkpoint-Computer -Description '{reason.replace("'", "''")}' -RestorePointType 'MODIFY_SETTINGS'"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if proc.returncode == 0:
            suffix = f" ({msg_enable})" if msg_enable else ""
            return (True, f"Restore point created: {reason}{suffix}")
        msg = (proc.stderr or proc.stdout or "Checkpoint-Computer failed.").strip()
        combined = msg
        if not ok_enable and msg_enable:
            combined = f"{msg} | Enable-SystemRestore: {msg_enable}"
        elif ok_enable and msg_enable:
            combined = f"{msg} | {msg_enable}"
        return (False, combined)
    except Exception as e:
        if not ok_enable:
            return (False, f"{e} | Enable-SystemRestore: {msg_enable}")
        return (False, str(e))
