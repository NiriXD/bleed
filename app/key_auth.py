"""HWID generation, key validation and tamper-resistant local licence cache.

The cache file (`key.dat`) is signed with a secret derived from the local HWID,
so copying it to another machine immediately invalidates it. Server responses
are normalised for Panda Auth, Keyrblx and simple custom REST APIs.
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import hmac
import json
import os
import platform
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import Config
from .paths import hwid_cache_path, key_path

APP_SALT = "NovaOptimizer::license::v1"
_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


# ---------------------------------------------------------------------------
# HWID
# ---------------------------------------------------------------------------
def _run(cmd: list[str], timeout: int = 12) -> str:
    try:
        flags = _CREATE_NO_WINDOW
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=flags if os.name == "nt" else 0,
        )
        return (proc.stdout or "").strip()
    except Exception:
        return ""


def _wmi_components() -> dict[str, str]:
    script = (
        "$cs=Get-CimInstance Win32_ComputerSystemProduct -ErrorAction SilentlyContinue;"
        "$bb=Get-CimInstance Win32_BaseBoard -ErrorAction SilentlyContinue;"
        "$cpu=Get-CimInstance Win32_Processor -ErrorAction SilentlyContinue | Select-Object -First 1;"
        "[pscustomobject]@{"
        "uuid=$cs.UUID;serial=$bb.SerialNumber;board=$bb.Product;"
        "cpu=$cpu.ProcessorId;cpuName=$cpu.Name"
        "} | ConvertTo-Json -Compress"
    )
    raw = _run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script])
    try:
        data = json.loads(raw) if raw else {}
        return {str(k): str(v) for k, v in data.items() if v}
    except Exception:
        return {}


def _machine_guid() -> str:
    if os.name != "nt":
        return "linux"
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography"
        ) as key:
            return str(winreg.QueryValueEx(key, "MachineGuid")[0])
    except Exception:
        return ""


def _volume_serial() -> str:
    if os.name != "nt":
        return ""
    try:
        serial = ctypes.c_uint(0)
        sysroot = os.environ.get("SystemDrive", "C:") + "\\"
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(sysroot),
            None,
            0,
            ctypes.byref(serial),
            None,
            None,
            None,
            0,
        )
        return f"{serial.value:08X}" if ok else ""
    except Exception:
        return ""


def _compute_hwid() -> str:
    parts = _wmi_components()
    blob = "|".join(
        [
            parts.get("uuid", ""),
            parts.get("serial", ""),
            parts.get("board", ""),
            parts.get("cpu", ""),
            _machine_guid(),
            _volume_serial(),
            platform.node(),
        ]
    )
    digest = hashlib.sha256((APP_SALT + blob).encode("utf-8")).hexdigest().upper()
    groups = [digest[i : i + 4] for i in range(0, 12, 4)]
    return "BLEED-" + "-".join(groups)


def get_hwid(refresh: bool = False) -> str:
    """Stable, non-reversible hardware fingerprint cached under LOCALAPPDATA."""
    cache = hwid_cache_path()
    if not refresh and cache.exists():
        try:
            value = cache.read_text(encoding="utf-8").strip()
            if re.fullmatch(r"(?:BLEED|NOVA)-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}", value):
                return value
        except Exception:
            pass

    value = _compute_hwid()
    try:
        cache.write_text(value, encoding="utf-8")
    except Exception:
        pass
    return value


# ---------------------------------------------------------------------------
# Cache signing
# ---------------------------------------------------------------------------
def _cache_secret(hwid: str) -> bytes:
    return hashlib.sha256((APP_SALT + "|cache|" + hwid).encode("utf-8")).digest()


def _sign(payload: dict, hwid: str) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(_cache_secret(hwid), body, hashlib.sha256).hexdigest()


# ---------------------------------------------------------------------------
# Validation result
# ---------------------------------------------------------------------------
@dataclass
class AuthResult:
    ok: bool
    message: str
    code: str = ""
    expires_at: datetime | None = None
    plan: str = ""
    server_message: str = ""

    @property
    def is_terminal(self) -> bool:
        return self.code in {"invalid", "expired", "hwid_mismatch", "used"}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_time(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        # Heuristic: milliseconds vs seconds
        ts = float(value)
        if ts > 10_000_000_000:
            ts /= 1000.0
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    text = str(value).strip().replace("Z", "+00:00")
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return _parse_time(float(text))
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Local key cache
# ---------------------------------------------------------------------------
class KeyCache:
    def __init__(self, hwid: str, path: Path | None = None):
        self.hwid = hwid
        self.path = path or key_path()

    def _read(self) -> dict | None:
        try:
            if not self.path.exists():
                return None
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def load(self) -> dict | None:
        """Return a valid, unexpired, correctly signed entry or None."""
        data = self._read()
        if not data:
            return None
        payload = data.get("payload")
        signature = data.get("signature", "")
        if not isinstance(payload, dict) or not signature:
            return None
        if not hmac.compare_digest(str(signature), _sign(payload, self.hwid)):
            return None
        if payload.get("hwid") != self.hwid:
            return None
        expires = _parse_time(payload.get("expires_at"))
        if not expires or expires <= _utcnow():
            return None
        # Clock-rollback guard (10 minutes tolerance)
        last_seen = _parse_time(payload.get("last_seen"))
        if last_seen and _utcnow() < last_seen - timedelta(minutes=10):
            return None
        payload["expires_at"] = expires.isoformat()
        return payload

    def save(self, key: str, expires_at: datetime, plan: str, source: str = "api") -> dict:
        payload = {
            "key": key,
            "hwid": self.hwid,
            "plan": plan,
            "source": source,
            "issued_at": _utcnow().isoformat(),
            "expires_at": expires_at.astimezone(timezone.utc).isoformat(),
            "last_seen": _utcnow().isoformat(),
        }
        data = {"v": 1, "payload": payload, "signature": _sign(payload, self.hwid)}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(self.path)
        return payload

    def touch(self) -> None:
        data = self._read()
        if not data or not isinstance(data.get("payload"), dict):
            return
        payload = data["payload"]
        payload["last_seen"] = _utcnow().isoformat()
        data["signature"] = _sign(payload, self.hwid)
        try:
            self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def clear(self) -> None:
        try:
            self.path.unlink(missing_ok=True)
        except Exception:
            pass


def time_remaining(expires_at: datetime | str | None) -> timedelta:
    dt = _parse_time(expires_at)
    if not dt:
        return timedelta(0)
    return max(timedelta(0), dt - _utcnow())


def format_remaining(expires_at: datetime | str | None) -> str:
    delta = time_remaining(expires_at)
    secs = int(delta.total_seconds())
    if secs <= 0:
        return "expired"
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days}d {hours}h left"
    if hours:
        return f"{hours}h {minutes}m left"
    return f"{minutes}m left"


def mask_key(key: str) -> str:
    key = (key or "").strip()
    if len(key) <= 8:
        return key[:2] + "•" * max(0, len(key) - 4) + key[-2:]
    return key[:4] + "•" * max(0, len(key) - 8) + key[-4:]


# ---------------------------------------------------------------------------
# Server verification
# ---------------------------------------------------------------------------
def _http_post_json(
    url: str,
    body: dict,
    headers: dict[str, str],
    timeout: int,
) -> tuple[int, dict | str]:
    # Compact separators must match the bytes the HMAC was computed over in
    # verify_key(); otherwise signed requests are rejected by the server.
    raw = json.dumps(body, separators=(",", ":")).encode("utf-8")
    req = urllib.request.Request(url, data=raw, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(text)
            except Exception:
                return resp.status, text
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, json.loads(text)
        except Exception:
            return exc.code, text
    except urllib.error.URLError as exc:
        raise ConnectionError(str(exc.reason)) from exc


def _normalise_response(status: int, body: dict | str, hwid: str) -> AuthResult:
    if isinstance(body, str):
        if status >= 400:
            return AuthResult(False, "License server rejected the request.", code="server")
        return AuthResult(False, "The license server returned an unexpected response.", code="server")

    data = body.get("data") if isinstance(body.get("data"), dict) else body
    combined = {**body, **data}

    error_code = str(
        combined.get("error_code")
        or combined.get("code")
        or body.get("error_code")
        or ""
    ).upper()
    message = str(
        combined.get("message")
        or combined.get("error")
        or body.get("message")
        or ""
    ).strip()

    valid = bool(
        combined.get("valid")
        or combined.get("success")
        or combined.get("ok")
        or str(combined.get("status", "")).lower() in {"success", "active", "valid", "ok"}
    )

    if status == 429:
        return AuthResult(False, "Too many attempts. Wait a minute and try again.", code="rate_limit")
    if status >= 500:
        return AuthResult(False, "The license server is temporarily unavailable.", code="server", server_message=message)

    haystack = f"{error_code} {message}".lower()
    if not valid or status >= 400:
        if status == 401:
            return AuthResult(
                False,
                message or "That key is not valid.",
                code="invalid",
                server_message=message,
            )
        if status == 403:
            return AuthResult(
                False,
                "Access denied. The license server rejected the request.",
                code="server",
                server_message=message,
            )
        if "hwid" in haystack or "device" in haystack or "machine" in haystack:
            return AuthResult(
                False,
                "This key is locked to a different PC. Use the key on its original machine or contact support.",
                code="hwid_mismatch",
                server_message=message,
            )
        if "expire" in haystack or "duration" in haystack or "ended" in haystack:
            return AuthResult(False, "This key has expired.", code="expired", server_message=message)
        if "used" in haystack or "already" in haystack or "redeem" in haystack:
            return AuthResult(False, "This key has already been used.", code="used", server_message=message)
        if "invalid" in haystack or "not found" in haystack or "unknown" in haystack:
            return AuthResult(False, "That key is not valid.", code="invalid", server_message=message)
        return AuthResult(
            False,
            message or "The key could not be verified.",
            code=error_code.lower() or "invalid",
            server_message=message,
        )

    expires = _parse_time(
        combined.get("expires_at")
        or combined.get("expiresAt")
        or combined.get("expiry")
        or combined.get("expires")
        or combined.get("expiration")
    )
    if not expires:
        minutes = combined.get("expires_in") or combined.get("expiresIn") or combined.get("duration")
        try:
            if minutes is not None:
                expires = _utcnow() + timedelta(seconds=float(minutes))
        except Exception:
            expires = None
    if not expires:
        # Free 24h keys and simple APIs often only say "valid".
        expires = _utcnow() + timedelta(hours=24)

    plan = str(combined.get("plan") or combined.get("tier") or combined.get("type") or "24h")
    return AuthResult(
        True,
        "Activated successfully.",
        expires_at=expires,
        plan=plan,
        server_message=message,
    )


def verify_key(key: str, hwid: str, cfg: Config) -> AuthResult:
    key = re.sub(r"\s+", "", (key or "")).upper()
    if not key:
        return AuthResult(False, "Enter a key first.", code="invalid")
    if len(key) < 8:
        return AuthResult(False, "That key looks too short.", code="invalid")

    url = cfg.api_url
    if not url or "example.com" in url.lower():
        return AuthResult(
            False,
            "No verification server is configured. Add your API URL in Settings.",
            code="config",
        )

    timeout = int(cfg.get("api.timeout", 12) or 12)
    payload = {"key": key, "hwid": hwid}
    body_text = json.dumps(payload, separators=(",", ":"))
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "Bleed/1.0",
    }
    api_key = str(cfg.get("api.api_key", "") or "")
    if api_key:
        headers["X-API-Key"] = api_key
    secret = str(cfg.get("api.hmac_secret", "") or "")
    if secret:
        headers["X-Signature"] = hmac.new(
            secret.encode("utf-8"), body_text.encode("utf-8"), hashlib.sha256
        ).hexdigest()

    try:
        status, body = _http_post_json(url, payload, headers, timeout)
    except ConnectionError:
        return AuthResult(
            False,
            "Could not reach the license server. Check your internet connection or try again shortly.",
            code="network",
        )
    except TimeoutError:
        return AuthResult(False, "The license server timed out. Try again.", code="network")
    except Exception as exc:  # noqa: BLE001
        return AuthResult(False, f"License check failed: {exc}", code="network")

    return _normalise_response(status, body, hwid)


def fingerprint_probe() -> dict[str, str]:
    """Diagnostics for the Settings page (non-sensitive, truncated)."""
    parts = _wmi_components()
    return {
        "bios_uuid": parts.get("uuid", "unavailable"),
        "baseboard": parts.get("board", "unavailable"),
        "cpu": parts.get("cpuName", platform.processor() or "unavailable"),
        "machine_guid": _machine_guid()[:8] + "…" if _machine_guid() else "unavailable",
        "volume": _volume_serial() or "unavailable",
    }
