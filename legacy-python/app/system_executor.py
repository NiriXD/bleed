"""System executor: safe, snapshot-first tweak application with rollback.

All mutating work runs on QThread workers so the GUI stays at 60 fps. Before a
tweak is applied we snapshot the exact prior state of every registry value,
service, DNS server, power setting and power plan it will touch. Reverting uses
that snapshot (not just hard-coded defaults), which makes "Revert All" reliable.
"""
from __future__ import annotations

import base64
import ctypes
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import QThread, pyqtSignal

from .config import Config
from .key_auth import get_hwid
from .paths import log_path, state_path
from .tweaks_database import TWEAK_BY_ID, TWEAKS, get_tweak
from core.tweaks_engine import TransactionJournal

log = logging.getLogger("bleed.executor")

_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_GUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_BALANCED_GUID = "381b4222-f694-41f0-9685-ff5bb260df2e"
_ULTIMATE_GUID = "e9a42b02-d5df-448d-aa00-03f14749eb61"

REG_TYPES = {
    "dword": 4,  # REG_DWORD
    "sz": 1,  # REG_SZ
    "expand": 2,  # REG_EXPAND_SZ
    "qword": 11,
    "binary": 3,
}


def setup_logging() -> None:
    """Install one rotating file handler on the root logger, idempotently.

    Safe to call from main.py and from MainWindow: the second call sees the
    existing handler and does nothing, so log lines are never duplicated. A
    console handler is only added when a real stream exists (PyInstaller
    --windowed builds expose sys.stdout/sys.stderr as None).
    """
    from logging.handlers import RotatingFileHandler

    root = logging.getLogger()
    target = log_path()
    try:
        target_resolved = target.resolve()
    except Exception:
        target_resolved = target
    for handler in root.handlers:
        base = getattr(handler, "baseFilename", "")
        if not base:
            continue
        try:
            if Path(base).resolve() == target_resolved:
                return
        except Exception:
            continue

    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    handler = RotatingFileHandler(
        target, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(fmt)
    root.addHandler(handler)

    stream = sys.stderr if sys.stderr is not None else sys.stdout
    if stream is not None:
        console = logging.StreamHandler(stream)
        console.setFormatter(fmt)
        root.addHandler(console)


def is_admin() -> bool:
    if os.name != "nt":
        return os.geteuid() == 0  # type: ignore[attr-defined]
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _decode_ps(data: bytes) -> str:
    for enc in ("utf-8", "utf-16-le", "cp437", "mbcs"):
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", errors="replace")


def run_process(args: list[str], timeout: int = 120, stdin: str | None = None) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            args,
            input=stdin,
            capture_output=True,
            timeout=timeout,
            creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        text = _decode_ps(proc.stdout or b"") + _decode_ps(proc.stderr or b"")
        return proc.returncode, text.strip()
    except subprocess.TimeoutExpired:
        return -1, f"Command timed out after {timeout}s"
    except FileNotFoundError:
        return -1, f"Executable not found: {args[0]}"
    except Exception as exc:  # noqa: BLE001
        return -1, str(exc)


def run_powershell(script: str, timeout: int = 240) -> tuple[int, str]:
    if os.name != "nt":
        return -1, "PowerShell is only available on Windows."
    prefix = "$OutputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8;\n"
    encoded = base64.b64encode((prefix + script).encode("utf-16-le")).decode("ascii")
    return run_process(
        [
            "powershell.exe",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-EncodedCommand",
            encoded,
        ],
        timeout=timeout,
    )


def run_cmd(line: str, timeout: int = 120) -> tuple[int, str]:
    if os.name != "nt":
        return -1, "cmd.exe is only available on Windows."
    return run_process(["cmd.exe", "/d", "/s", "/c", line], timeout=timeout)


# ---------------------------------------------------------------------------
# Privileges (standby list purge)
# ---------------------------------------------------------------------------
class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", ctypes.c_ulong), ("HighPart", ctypes.c_long)]


class _LUID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Luid", _LUID), ("Attributes", ctypes.c_ulong)]


class _TOKEN_PRIVILEGES(ctypes.Structure):
    _fields_ = [("PrivilegeCount", ctypes.c_ulong), ("Privileges", _LUID_AND_ATTRIBUTES * 1)]


def enable_privilege(name: str) -> bool:
    if os.name != "nt":
        return False
    try:
        advapi32 = ctypes.windll.advapi32
        kernel32 = ctypes.windll.kernel32
        token = ctypes.c_void_p()
        if not advapi32.OpenProcessToken(
            kernel32.GetCurrentProcess(), 0x0020 | 0x0008, ctypes.byref(token)
        ):
            return False
        luid = _LUID()
        if not advapi32.LookupPrivilegeValueW(None, name, ctypes.byref(luid)):
            return False
        tp = _TOKEN_PRIVILEGES()
        tp.PrivilegeCount = 1
        tp.Privileges[0].Luid = luid
        tp.Privileges[0].Attributes = 0x00000002  # SE_PRIVILEGE_ENABLED
        ok = advapi32.AdjustTokenPrivileges(token, False, ctypes.byref(tp), 0, None, None)
        return bool(ok) and ctypes.get_last_error() == 0
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------
@dataclass
class OpResult:
    ok: bool
    message: str
    tweak_id: str = ""
    code: str = ""
    output: str = ""
    needs_reboot: bool = False
    warning: str = ""
    applied: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


class StateStore:
    def __init__(self):
        self._lock = threading.RLock()
        self.path = state_path()
        self.data: dict = {"applied": {}, "last_runs": {}, "restore": {}}
        self.load()

    def load(self) -> None:
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self.data.setdefault("applied", {})
                    self.data.setdefault("last_runs", {})
                    self.data.setdefault("restore", {})
                    if isinstance(raw.get("applied"), dict):
                        self.data["applied"] = raw["applied"]
                    if isinstance(raw.get("last_runs"), dict):
                        self.data["last_runs"] = raw["last_runs"]
                    if isinstance(raw.get("restore"), dict):
                        self.data["restore"] = raw["restore"]
        except Exception:
            log.exception("Could not read state file")

    def save(self) -> None:
        with self._lock:
            try:
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
                tmp.replace(self.path)
            except Exception:
                log.exception("Could not save state file")

    def is_applied(self, tid: str) -> bool:
        return tid in self.data.get("applied", {})

    def applied_ids(self) -> list[str]:
        items = self.data.get("applied", {})
        return list(items.keys())

    def entry(self, tid: str) -> dict:
        return self.data.get("applied", {}).get(tid, {})

    def mark_applied(self, tid: str, backup: dict) -> None:
        with self._lock:
            self.data.setdefault("applied", {})[tid] = {
                "at": datetime.now(timezone.utc).isoformat(),
                "backup": backup,
            }
            self.save()

    def mark_removed(self, tid: str) -> None:
        with self._lock:
            self.data.setdefault("applied", {}).pop(tid, None)
            self.save()

    def mark_run(self, tid: str) -> None:
        with self._lock:
            self.data.setdefault("last_runs", {})[tid] = datetime.now(timezone.utc).isoformat()
            self.save()

    def last_run(self, tid: str) -> str | None:
        value = self.data.get("last_runs", {}).get(tid)
        return str(value) if value else None


# ---------------------------------------------------------------------------
# Executor
# ---------------------------------------------------------------------------
class Executor:
    def __init__(self, config: Config):
        self.config = config
        self.state = StateStore()
        self.journal = TransactionJournal()
        self.journal.load()
        self.timer_active = False
        self._timer_actual = 0
        self._busy = threading.Lock()
        self._log_lock = threading.Lock()
        self._restore_ok: bool | None = None

    # -- public API ---------------------------------------------------------
    def apply_tweak(self, tweak: dict, emit: Callable[[str], None] | None = None) -> OpResult:
        emit = emit or (lambda _m: None)
        tid = tweak["id"]
        if self.state.is_applied(tid) and not tweak.get("one_shot"):
            return OpResult(True, "Already applied.", tweak_id=tid)
        if tweak.get("admin", True) and not is_admin():
            return OpResult(
                False,
                "Administrator rights are required. Restart Bleed as administrator.",
                tweak_id=tid,
                code="admin",
            )
        with self._busy:
            return self._apply_locked(tweak, emit)

    def _apply_locked(self, tweak: dict, emit: Callable[[str], None]) -> OpResult:
        tid = tweak["id"]
        output_lines: list[str] = []

        def out(msg: str) -> None:
            output_lines.append(msg)
            with self._log_lock:
                log.info("[%s] %s", tid, msg)
            emit(msg)

        if not tweak.get("one_shot"):
            warning = self._ensure_restore_point(out)
        else:
            warning = ""

        backup = self._capture_backup(tweak, out)
        emit("Applying changes…")

        for action in tweak.get("apply", []):
            ok, msg = self._execute(action, out)
            if not ok:
                out(f"Failed: {msg}")
                out("Rolling back captured changes…")
                self._restore_backup(backup, out)
                return OpResult(
                    False,
                    f"{tweak['name']} failed: {msg}",
                    tweak_id=tid,
                    code="apply_failed",
                    output="\n".join(output_lines),
                    warning=warning,
                )
            if msg:
                out(msg)

        if tweak.get("one_shot"):
            self.state.mark_run(tid)
            message = f"{tweak['name']} completed."
        else:
            self._record_journal(tweak, backup)
            self.state.mark_applied(tid, backup)
            message = f"Applied {tweak['name']}."
        if tweak.get("reboot"):
            message += " Reboot required."
        return OpResult(
            True,
            message,
            tweak_id=tid,
            output="\n".join(output_lines),
            needs_reboot=bool(tweak.get("reboot")),
            warning=warning,
            applied=[tid],
        )

    def revert_tweak(self, tweak: dict, emit: Callable[[str], None] | None = None) -> OpResult:
        emit = emit or (lambda _m: None)
        tid = tweak["id"]
        if tweak.get("admin", True) and not is_admin():
            return OpResult(
                False,
                "Administrator rights are required. Restart Bleed as administrator.",
                tweak_id=tid,
                code="admin",
            )
        with self._busy:
            return self._revert_locked(tweak, emit)

    def _revert_locked(self, tweak: dict, emit: Callable[[str], None]) -> OpResult:
        tid = tweak["id"]
        output_lines: list[str] = []

        def out(msg: str) -> None:
            output_lines.append(msg)
            with self._log_lock:
                log.info("[revert:%s] %s", tid, msg)
            emit(msg)

        entry = self.state.entry(tid)
        backup = entry.get("backup", {}) if isinstance(entry, dict) else {}
        emit("Restoring previous settings…")
        restored = self._restore_backup(backup, out)

        skip = set()
        if backup.get("reg"):
            skip.add("reg")
        if backup.get("svc"):
            skip.add("svc")
        if backup.get("power"):
            skip.add("power")
        if backup.get("dns"):
            skip.update({"dns", "dns_restore"})
        if backup.get("power_plan"):
            skip.add("power_plan")

        for action in tweak.get("revert", []):
            if action.get("type") in skip:
                continue
            ok, msg = self._execute(action, out)
            if not ok:
                out(f"Failed: {msg}")
                return OpResult(
                    False,
                    f"Could not fully revert {tweak['name']}: {msg}",
                    tweak_id=tid,
                    output="\n".join(output_lines),
                )
            if msg:
                out(msg)

        if not tweak.get("one_shot"):
            self.state.mark_removed(tid)
            try:
                self.journal.revert_tweak(tid)
            except Exception as exc:  # noqa: BLE001
                out(f"Journal note: {exc}")
        message = f"Reverted {tweak['name']}."
        if not restored and not tweak.get("revert"):
            message = f"{tweak['name']} has no persistent changes to revert."
        return OpResult(True, message, tweak_id=tid, output="\n".join(output_lines))

    def apply_preset(
        self,
        preset_name: str,
        ids: list[str],
        emit: Callable[[str], None] | None = None,
        progress: Callable[[int, int, str], None] | None = None,
    ) -> OpResult:
        emit = emit or (lambda _m: None)
        progress = progress or (lambda _i, _t, _s: None)
        if not is_admin():
            return OpResult(False, "Administrator rights are required. Restart Bleed as administrator.", code="admin")
        with self._busy:
            warning = self._ensure_restore_point(emit)
            applied: list[str] = []
            failed: list[str] = []
            reboot = False
            valid = [t for t in (get_tweak(i) for i in ids) if t]
            for index, tweak in enumerate(valid, start=1):
                if self.state.is_applied(tweak["id"]) and not tweak.get("one_shot"):
                    progress(index, len(valid), f"{tweak['name']} (already on)")
                    continue
                if tweak.get("admin", True) and not is_admin():
                    failed.append(tweak["id"])
                    continue
                progress(index, len(valid), tweak["name"])
                emit(f"── {tweak['name']} ──")
                result = self._apply_locked(tweak, emit)
                if result.ok:
                    applied.append(tweak["id"])
                    reboot = reboot or result.needs_reboot
                else:
                    failed.append(tweak["id"])
                    emit(f"Failed: {result.message}")
            message = f"{preset_name}: applied {len(applied)} optimisations."
            if failed:
                message += f" {len(failed)} failed — see the activity log."
            if reboot:
                message += " Reboot recommended."
            return OpResult(
                True,
                message,
                applied=applied,
                failed=failed,
                needs_reboot=reboot,
                warning=warning,
            )

    def revert_all(self, emit: Callable[[str], None] | None = None) -> OpResult:
        emit = emit or (lambda _m: None)
        if not is_admin():
            return OpResult(False, "Administrator rights are required. Restart Bleed as administrator.", code="admin")
        with self._busy:
            applied = self.state.data.get("applied", {})
            # Replay the mutation journal in reverse order first so every
            # recorded registry value and service start type returns to its
            # captured original, even if state.json lost track of a tweak.
            try:
                journal_result = self.journal.revert_all()
                if not journal_result.get("ok"):
                    for err in journal_result.get("errors", [])[:5]:
                        emit(f"Journal replay warning: {err}")
                elif journal_result.get("reverted"):
                    emit(f"Journal replayed {journal_result['reverted']} mutation(s).")
            except Exception as exc:  # noqa: BLE001
                emit(f"Journal replay warning: {exc}")
            ordered = sorted(
                applied.items(),
                key=lambda kv: str(kv[1].get("at", "")),
                reverse=True,
            )
            reverted: list[str] = []
            failed: list[str] = []
            for index, (tid, _entry) in enumerate(ordered, start=1):
                tweak = get_tweak(tid)
                if not tweak:
                    self.state.mark_removed(tid)
                    continue
                emit(f"── Reverting {tweak['name']} ({index}/{len(ordered)}) ──")
                result = self._revert_locked(tweak, emit)
                if result.ok:
                    reverted.append(tid)
                else:
                    failed.append(tid)
                    emit(f"Failed: {result.message}")
            message = f"Reverted {len(reverted)} optimisations."
            if failed:
                message += f" {len(failed)} could not be reverted — check the log."
            return OpResult(True, message, applied=reverted, failed=failed)

    # -- restore points -----------------------------------------------------
    def _ensure_restore_point(self, emit: Callable[[str], None]) -> str:
        """Create a checkpoint at most once per cooldown. Returns a warning or ''."""
        if not self.config.auto_restore_point:
            return ""
        restore = self.state.data.setdefault("restore", {})
        cooldown = int(self.config.get("restore_point_cooldown_minutes", 30) or 30)
        for key in ("last_success", "last_attempt"):
            raw = restore.get(key)
            if not raw:
                continue
            try:
                when = datetime.fromisoformat(str(raw))
                if datetime.now(timezone.utc) - when < timedelta(minutes=cooldown):
                    return ""
            except Exception:
                pass

        emit("Creating a Windows System Restore point…")
        restore["last_attempt"] = datetime.now(timezone.utc).isoformat()
        self.state.save()
        ok, message = self.create_restore_point("Bleed — before optimisation")
        if ok:
            restore["last_success"] = datetime.now(timezone.utc).isoformat()
            self.state.save()
            emit("Restore point created.")
            return ""
        emit(f"Warning: Restore point unavailable: {message}")
        return message

    def create_restore_point(self, description: str = "Bleed checkpoint") -> tuple[bool, str]:
        if not is_admin():
            return False, "Administrator rights are required to create a restore point."
        script = (
            "$ErrorActionPreference='Stop';"
            "try { Enable-ComputerRestore -Drive \"$env:SystemDrive\\\" -ErrorAction SilentlyContinue } catch {};"
            "try {"
            "  $sr='HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\SystemRestore';"
            "  if (Test-Path $sr) { Set-ItemProperty -Path $sr -Name SystemRestorePointCreationFrequency -Value 0 -Type DWord -Force }"
            "} catch {};"
            f"Checkpoint-Computer -Description \"{description.replace(chr(34), '')}\" -RestorePointType MODIFY_SETTINGS;"
            "Write-Output 'Restore point created.'"
        )
        code, output = run_powershell(script, timeout=300)
        if code == 0 and "Restore point created" in output:
            log.info("Restore point created")
            return True, output
        # Some systems return a non-zero code but still create it; be lenient.
        if "already" in output.lower() or "frequency" in output.lower():
            return True, output
        return False, output or "System Restore is disabled or unavailable."

    # -- snapshots ----------------------------------------------------------
    def _record_journal(self, tweak: dict, backup: dict) -> None:
        """Append every successful registry/service mutation to the journal."""
        tid = tweak["id"]
        try:
            for action in tweak.get("apply", []):
                kind = action.get("type")
                if kind == "reg":
                    key = f"{action['path']}|{action['name']}"
                    record = (backup.get("reg") or {}).get(key) or {}
                    original = record.get("value") if record.get("exists") else None
                    reg_type = record.get("type") if record.get("exists") else None
                    path = str(action.get("path", ""))
                    if "\\" not in path:
                        continue
                    hive, subkey = path.split("\\", 1)
                    target = None if action.get("op") == "del" else action.get("value")
                    self.journal.record_registry(
                        hive, subkey, action["name"], original, reg_type, target, tid
                    )
                elif kind == "svc":
                    name = action["name"]
                    info = (backup.get("svc") or {}).get(name) or {}
                    if not info.get("exists", True):
                        continue
                    self.journal.record_service(name, info.get("start"), action.get("start"), tid)
        except Exception as exc:  # noqa: BLE001
            log.warning("Could not append transaction journal for %s: %s", tid, exc)

    def _capture_backup(self, tweak: dict, emit: Callable[[str], None]) -> dict:
        backup: dict = {}
        existing = self.state.entry(tweak["id"]).get("backup", {})
        for action in tweak.get("apply", []):
            kind = action.get("type")
            try:
                if kind == "reg":
                    record = self._capture_reg(action)
                    backup.setdefault("reg", {}).update(record)
                elif kind == "svc":
                    name = action["name"]
                    backup.setdefault("svc", {})[name] = self._capture_service(name)
                elif kind == "power":
                    key = f"{action['subgroup']}/{action['setting']}"
                    ac, dc = self._power_query(action["subgroup"], action["setting"])
                    if ac is not None:
                        backup.setdefault("power", {})[key] = {"ac": ac, "dc": dc}
                elif kind == "power_plan":
                    guid = self._active_power_plan()
                    if guid:
                        backup["power_plan"] = {"guid": guid}
                elif kind == "dns":
                    servers = self._capture_dns()
                    if servers:
                        backup["dns"] = servers
            except Exception as exc:
                log.debug("Backup failed for %s: %s", action, exc)
        # Never overwrite a snapshot we already have (if state existed)
        if isinstance(existing, dict):
            for key, value in existing.items():
                if key not in backup or not backup[key]:
                    backup[key] = value
        reg_count = len(backup.get("reg", {}))
        svc_count = len(backup.get("svc", {}))
        if reg_count or svc_count:
            emit(f"Snapshot captured ({reg_count} registry values, {svc_count} services).")
        return backup

    def _capture_reg(self, action: dict) -> dict:
        import winreg

        root, subkey = self._split_root(action["path"])
        record = {"path": action["path"], "name": action["name"], "exists": False}
        try:
            with winreg.OpenKey(root, subkey, 0, winreg.KEY_READ) as key:
                value, vtype = winreg.QueryValueEx(key, action["name"])
                record.update({"exists": True, "value": value, "type": int(vtype)})
        except FileNotFoundError:
            pass
        except OSError:
            pass
        return {f"{action['path']}|{action['name']}": record}

    def _restore_backup(self, backup: dict, out: Callable[[str], None]) -> bool:
        restored_any = False
        for record in (backup.get("reg") or {}).values():
            try:
                self._restore_reg_record(record)
                restored_any = True
            except Exception as exc:
                out(f"Warning: Registry restore failed: {exc}")
        for listed in (backup.get("power") or {}).items():
            try:
                key, values = listed
                subgroup, setting = key.split("/", 1)
                self._power_set(subgroup, setting, int(values["ac"]), int(values["dc"]))
                restored_any = True
            except Exception as exc:
                out(f"Warning: Power setting restore failed: {exc}")
        if backup.get("power_plan"):
            guid = backup["power_plan"].get("guid")
            if guid:
                code, _ = run_process(["powercfg", "/setactive", guid])
                restored_any = restored_any or code == 0
        for name, record in (backup.get("svc") or {}).items():
            try:
                if record.get("exists"):
                    self._restore_service(name, record)
                    restored_any = True
            except Exception as exc:
                out(f"Warning: Service restore failed ({name}): {exc}")
        if backup.get("dns"):
            try:
                self._restore_dns(backup["dns"])
                restored_any = True
            except Exception as exc:
                out(f"Warning: DNS restore failed: {exc}")
        return restored_any

    def _restore_reg_record(self, record: dict) -> None:
        import winreg

        root, subkey = self._split_root(record["path"])
        name = record["name"]
        if record.get("exists"):
            with winreg.CreateKeyEx(root, subkey, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, name, 0, int(record["type"]), record["value"])
        else:
            try:
                with winreg.OpenKey(root, subkey, 0, winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass

    # -- actions ------------------------------------------------------------
    def _execute(self, action: dict, out: Callable[[str], None]) -> tuple[bool, str]:
        kind = action.get("type")
        try:
            if kind == "reg":
                return self._do_reg(action)
            if kind == "ps":
                return self._do_ps(action["script"], out)
            if kind == "cmd":
                return self._do_cmd(action["line"], out)
            if kind == "svc":
                return self._do_service(action, out)
            if kind == "power":
                return self._do_power(action)
            if kind == "power_plan":
                return self._do_power_plan(action)
            if kind == "dns":
                return self._do_dns(action)
            if kind == "dns_restore":
                return self._do_dns_restore()
            if kind == "timer":
                return self._do_timer(bool(action.get("enable")), out)
            if kind == "py":
                return self._do_py(action.get("op", ""), out)
            if kind == "noop":
                return True, ""
            return False, f"Unknown action type: {kind}"
        except Exception as exc:  # noqa: BLE001
            log.exception("Action failed: %s", action)
            return False, str(exc)

    def _do_reg(self, action: dict) -> tuple[bool, str]:
        import winreg

        root, subkey = self._split_root(action["path"])
        name = action["name"]
        if action.get("op") == "del":
            try:
                with winreg.OpenKey(root, subkey, 0, winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, name)
                return True, f"Removed {name}."
            except FileNotFoundError:
                return True, f"{name} already absent."
        typ = REG_TYPES.get(str(action.get("value_type", "dword")).lower(), 4)
        value = action.get("value")
        if typ in (1, 2) and value is not None:
            value = str(value)
        with winreg.CreateKeyEx(root, subkey, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, typ, value)
        return True, f"Set {name} = {value}."

    def _split_root(self, path: str):
        import winreg

        upper = path.upper()
        if upper.startswith("HKLM"):
            return winreg.HKEY_LOCAL_MACHINE, path[4:].lstrip("\\")
        if upper.startswith("HKCU"):
            return winreg.HKEY_CURRENT_USER, path[4:].lstrip("\\")
        raise ValueError(f"Unsupported registry root in {path}")

    def _do_ps(self, script: str, out: Callable[[str], None]) -> tuple[bool, str]:
        code, output = run_powershell(script, timeout=300)
        if output:
            for line in output.splitlines()[:40]:
                out(line)
        if code != 0:
            return False, output or f"PowerShell exited with code {code}."
        return True, ""

    def _do_cmd(self, line: str, out: Callable[[str], None]) -> tuple[bool, str]:
        code, output = run_cmd(line, timeout=300)
        if output:
            for part in output.splitlines()[:40]:
                out(part)
        if code != 0:
            return False, output or f"Command exited with code {code}."
        return True, ""

    # -- services -----------------------------------------------------------
    def _service_info(self, name: str) -> dict:
        code, output = run_process(["sc.exe", "qc", name], timeout=20)
        if code != 0:
            return {"exists": False, "start": "manual", "running": False}
        match = re.search(r"START_TYPE\s*:\s*(\d)", output)
        start_map = {0: "boot", 1: "system", 2: "auto", 3: "manual", 4: "disabled"}
        start = start_map.get(int(match.group(1)), "manual") if match else "manual"
        code_q, output_q = run_process(["sc.exe", "query", name], timeout=20)
        state_match = re.search(r"STATE\s*:\s*(\d)", output_q)
        running = bool(state_match and int(state_match.group(1)) == 4)
        return {"exists": True, "start": start, "running": running}

    def _capture_service(self, name: str) -> dict:
        return self._service_info(name)

    def _do_service(self, action: dict, out: Callable[[str], None]) -> tuple[bool, str]:
        name = action["name"]
        info = self._service_info(name)
        if not info.get("exists"):
            return True, f"Service {name} is not present — skipped."
        start = action.get("start")
        if start:
            code, output = run_process(["sc.exe", "config", name, "start=", start], timeout=30)
            if code != 0:
                return False, f"Could not set {name} start type: {output}"
        if action.get("stop"):
            run_process(["sc.exe", "stop", name], timeout=45)
            out(f"Stopped {name}.")
        if action.get("start_now"):
            run_process(["sc.exe", "start", name], timeout=45)
            out(f"Started {name}.")
        out(f"Service {name} set to {start or 'unchanged'}.")
        return True, ""

    def _restore_service(self, name: str, record: dict) -> None:
        start = record.get("start", "manual")
        run_process(["sc.exe", "config", name, "start=", start], timeout=30)
        if record.get("running"):
            run_process(["sc.exe", "start", name], timeout=45)
        else:
            run_process(["sc.exe", "stop", name], timeout=30)

    # -- power --------------------------------------------------------------
    def _power_query(self, subgroup: str, setting: str) -> tuple[int | None, int | None]:
        code, output = run_process(
            ["powercfg", "/query", "SCHEME_CURRENT", subgroup, setting], timeout=25
        )
        if code != 0:
            return None, None
        ac = re.search(r"Current AC Power Setting Index:\s*0x([0-9A-Fa-f]+)", output)
        dc = re.search(r"Current DC Power Setting Index:\s*0x([0-9A-Fa-f]+)", output)
        return (
            int(ac.group(1), 16) if ac else None,
            int(dc.group(1), 16) if dc else None,
        )

    def _power_set(self, subgroup: str, setting: str, ac: int, dc: int) -> None:
        run_process(["powercfg", "/setacvalueindex", "SCHEME_CURRENT", subgroup, setting, str(ac)], timeout=25)
        run_process(["powercfg", "/setdcvalueindex", "SCHEME_CURRENT", subgroup, setting, str(dc)], timeout=25)
        run_process(["powercfg", "/setactive", "SCHEME_CURRENT"], timeout=25)

    def _do_power(self, action: dict) -> tuple[bool, str]:
        subgroup = action["subgroup"]
        setting = action["setting"]
        value = int(action["value"])
        code, output = run_process(
            ["powercfg", "/setacvalueindex", "SCHEME_CURRENT", subgroup, setting, str(value)],
            timeout=25,
        )
        if code != 0:
            return False, output or "powercfg rejected the setting."
        run_process(
            ["powercfg", "/setdcvalueindex", "SCHEME_CURRENT", subgroup, setting, str(value)],
            timeout=25,
        )
        run_process(["powercfg", "/setactive", "SCHEME_CURRENT"], timeout=25)
        return True, f"Power setting updated ({setting} = {value})."

    def _active_power_plan(self) -> str | None:
        code, output = run_process(["powercfg", "/getactivescheme"], timeout=25)
        if code != 0:
            return None
        match = _GUID_RE.search(output)
        return match.group(0) if match else None

    def _do_power_plan(self, action: dict) -> tuple[bool, str]:
        mode = action.get("mode")
        if mode == "restore":
            return True, ""  # handled by snapshot restore
        code, output = run_process(["powercfg", "/list"], timeout=25)
        guid = None
        if code == 0:
            for line in output.splitlines():
                if "Ultimate Performance" in line:
                    match = _GUID_RE.search(line)
                    if match:
                        guid = match.group(0)
                        break
        if not guid:
            code, output = run_process(["powercfg", "-duplicatescheme", _ULTIMATE_GUID], timeout=30)
            match = _GUID_RE.search(output)
            if not match:
                return False, "Windows does not expose the Ultimate Performance plan on this edition."
            guid = match.group(0)
        code, output = run_process(["powercfg", "/setactive", guid], timeout=25)
        if code != 0:
            return False, output or "Could not activate the Ultimate Performance plan."
        return True, f"Activated Ultimate Performance ({guid})."

    # -- DNS ----------------------------------------------------------------
    def _capture_dns(self) -> list[dict]:
        script = (
            "@(Get-DnsClientServerAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | "
            "Select-Object InterfaceIndex,@{n='Servers';e={@($_.ServerAddresses)}} ) | "
            "ConvertTo-Json -Compress -Depth 3"
        )
        code, output = run_powershell(script, timeout=30)
        if code != 0 or not output:
            return []
        try:
            data = json.loads(output)
        except Exception:
            return []
        if isinstance(data, dict):
            data = [data]
        result = []
        for item in data:
            try:
                result.append(
                    {
                        "index": int(item.get("InterfaceIndex")),
                        "servers": [str(s) for s in (item.get("Servers") or [])],
                    }
                )
            except Exception:
                continue
        return result

    def _do_dns(self, action: dict) -> tuple[bool, str]:
        servers = [str(s) for s in action.get("servers", [])]
        if not servers:
            return False, "No DNS servers specified."
        joined = ",".join(f"'{s}'" for s in servers)
        script = (
            "$adapters = @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | "
            "Where-Object { $_.Status -eq 'Up' });"
            "if ($adapters.Count -eq 0) { throw 'No active network adapter found.' };"
            "foreach ($a in $adapters) {"
            f"  Set-DnsClientServerAddress -InterfaceIndex $a.ifIndex -ServerAddresses @({joined}) -ErrorAction Stop;"
            "}"
        )
        code, output = run_powershell(script, timeout=45)
        if code != 0:
            return False, output or "Could not set DNS servers."
        return True, f"DNS set to {', '.join(servers)}."

    def _do_dns_restore(self) -> tuple[bool, str]:
        backup = self.state.data.get("applied", {}).get("dns_cloudflare", {}).get("backup", {})
        servers = backup.get("dns")
        if servers:
            self._restore_dns(servers)
            return True, "Previous DNS settings restored."
        return True, "No DNS snapshot available; leaving current configuration."

    def _restore_dns(self, entries: list[dict]) -> None:
        for entry in entries:
            try:
                index = int(entry["index"])
            except Exception:
                continue
            servers = entry.get("servers") or []
            if servers:
                joined = ",".join(f"'{s}'" for s in servers)
                script = (
                    f"Set-DnsClientServerAddress -InterfaceIndex {index} "
                    f"-ServerAddresses @({joined}) -ErrorAction SilentlyContinue"
                )
            else:
                script = (
                    f"Set-DnsClientServerAddress -InterfaceIndex {index} "
                    "-ResetServerAddresses -ErrorAction SilentlyContinue"
                )
            run_powershell(script, timeout=30)

    # -- timer resolution ---------------------------------------------------
    def _do_timer(self, enable: bool, out: Callable[[str], None]) -> tuple[bool, str]:
        if os.name != "nt":
            return False, "Timer resolution is only supported on Windows."
        try:
            ntdll = ctypes.WinDLL("ntdll")
            actual = ctypes.c_ulong(0)
            status = ntdll.NtSetTimerResolution(
                5000, ctypes.c_ubyte(1 if enable else 0), ctypes.byref(actual)
            )
            if status != 0:
                return False, f"NtSetTimerResolution failed (0x{status & 0xFFFFFFFF:08X})."
            self.timer_active = enable
            self._timer_actual = int(actual.value)
            if enable:
                return True, f"Timer resolution held at {1000 / 5000:.1f} ms (actual {actual.value / 10000:.3f} ms)."
            return True, "Timer resolution released."
        except Exception as exc:  # noqa: BLE001
            return False, f"Timer resolution unavailable: {exc}"

    # -- built-in python ops -------------------------------------------------
    def _do_py(self, op: str, out: Callable[[str], None]) -> tuple[bool, str]:
        if op == "purge_standby":
            return self._purge_standby(out)
        if op == "clean_temp":
            return self._clean_temp(out, shader_only=False)
        if op == "clean_shader_cache":
            return self._clean_temp(out, shader_only=True)
        return False, f"Unknown built-in operation: {op}"

    def _purge_standby(self, out: Callable[[str], None]) -> tuple[bool, str]:
        if os.name != "nt":
            return False, "Standby list purge is Windows-only."
        if not is_admin():
            return False, "Administrator rights are required to purge the standby list."
        if not enable_privilege("SeProfileSingleProcessPrivilege"):
            out("Warning: Could not enable SeProfileSingleProcessPrivilege; trying anyway.")
        try:
            ntdll = ctypes.WinDLL("ntdll")
            command = ctypes.c_ulong(4)  # MemoryPurgeStandbyList
            status = ntdll.NtSetSystemInformation(
                80, ctypes.byref(command), ctypes.sizeof(command)
            )
            if status != 0:
                return False, f"Standby list purge failed (NTSTATUS 0x{status & 0xFFFFFFFF:08X})."
            return True, "Standby memory list purged."
        except Exception as exc:  # noqa: BLE001
            return False, f"Standby list purge failed: {exc}"

    def _clean_dir(self, directory: Path) -> tuple[int, int]:
        freed = 0
        removed = 0
        if not directory.exists():
            return 0, 0
        for root, dirs, files in os.walk(directory, topdown=False):
            for name in files:
                path = Path(root) / name
                try:
                    size = path.stat().st_size
                    path.unlink()
                    freed += size
                    removed += 1
                except Exception:
                    continue
            for name in dirs:
                try:
                    (Path(root) / name).rmdir()
                except Exception:
                    continue
        return freed, removed

    def _clean_temp(self, out: Callable[[str], None], shader_only: bool) -> tuple[bool, str]:
        local = Path(os.environ.get("LOCALAPPDATA", ""))
        roaming = Path(os.environ.get("APPDATA", ""))
        windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
        dirs: list[Path] = []
        if shader_only:
            dirs = [
                local / "D3DSCache",
                local / "Microsoft" / "DirectX Shader Cache",
                local / "NVIDIA" / "DXCache",
                local / "NVIDIA" / "GLCache",
                local / "AMD" / "DxCache",
                local / "AMD" / "DxcCache",
                local / "Intel" / "ShaderCache",
            ]
        else:
            dirs = [
                Path(tempfile.gettempdir()),
                windir / "Temp",
                local / "Microsoft" / "Windows" / "Explorer",
                local / "Microsoft" / "Windows" / "INetCache",
                local / "D3DSCache",
                local / "Microsoft" / "DirectX Shader Cache",
                local / "NVIDIA" / "DXCache",
                local / "NVIDIA" / "GLCache",
                local / "AMD" / "DxCache",
                local / "AMD" / "DxcCache",
                local / "Intel" / "ShaderCache",
                roaming / "Bleed" / "crashdumps",
            ]
        total = 0
        count = 0
        for directory in dirs:
            if not directory.exists():
                continue
            freed, removed = self._clean_dir(directory)
            if removed:
                out(f"Cleaned {directory} — {freed / 1048576:.1f} MB")
            total += freed
            count += removed
        mb = total / 1048576
        if count == 0:
            return True, "Nothing to clean — caches are already tidy."
        return True, f"Removed {count:,} files, freed {mb:.1f} MB."


# ---------------------------------------------------------------------------
# QThread jobs
# ---------------------------------------------------------------------------
class TweakJob(QThread):
    log_line = pyqtSignal(str)
    stage = pyqtSignal(str)
    finished_result = pyqtSignal(object)

    def __init__(self, executor: Executor, tweak: dict, mode: str = "apply", parent=None):
        super().__init__(parent)
        self.executor = executor
        self.tweak = tweak
        self.mode = mode

    def run(self) -> None:
        self.stage.emit("Preparing…")
        try:
            if self.mode == "apply":
                result = self.executor.apply_tweak(self.tweak, self.log_line.emit)
            else:
                result = self.executor.revert_tweak(self.tweak, self.log_line.emit)
        except Exception as exc:  # noqa: BLE001
            log.exception("Tweak job crashed")
            result = OpResult(False, f"Unexpected error: {exc}", tweak_id=self.tweak["id"])
        self.finished_result.emit(result)


class PresetJob(QThread):
    log_line = pyqtSignal(str)
    progress = pyqtSignal(int, int, str)
    finished_result = pyqtSignal(object)

    def __init__(self, executor: Executor, preset: dict, parent=None):
        super().__init__(parent)
        self.executor = executor
        self.preset = preset

    def run(self) -> None:
        try:
            result = self.executor.apply_preset(
                self.preset["name"],
                self.preset["ids"],
                emit=self.log_line.emit,
                progress=lambda i, t, s: self.progress.emit(i, t, s),
            )
        except Exception as exc:  # noqa: BLE001
            log.exception("Preset job crashed")
            result = OpResult(False, f"Unexpected error: {exc}")
        self.finished_result.emit(result)


class RevertAllJob(QThread):
    log_line = pyqtSignal(str)
    finished_result = pyqtSignal(object)

    def __init__(self, executor: Executor, parent=None):
        super().__init__(parent)
        self.executor = executor

    def run(self) -> None:
        try:
            result = self.executor.revert_all(emit=self.log_line.emit)
        except Exception as exc:  # noqa: BLE001
            log.exception("Revert-all job crashed")
            result = OpResult(False, f"Unexpected error: {exc}")
        self.finished_result.emit(result)


class RestorePointJob(QThread):
    log_line = pyqtSignal(str)
    finished_result = pyqtSignal(object)

    def __init__(self, executor: Executor, parent=None):
        super().__init__(parent)
        self.executor = executor

    def run(self) -> None:
        self.log_line.emit("Creating a System Restore point…")
        ok, message = self.executor.create_restore_point("Bleed — manual checkpoint")
        if ok:
            restore = self.executor.state.data.setdefault("restore", {})
            restore["last_success"] = datetime.now(timezone.utc).isoformat()
            self.executor.state.save()
        self.finished_result.emit(OpResult(ok, message if not ok else "Restore point created.", code="" if ok else "restore"))
