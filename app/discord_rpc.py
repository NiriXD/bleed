"""Discord Rich Presence (native Windows named-pipe IPC, zero extra deps).

Non-blocking: connects/retries on a daemon thread. If Discord is not running,
it fails silently and retries every 30 seconds. Never raises into the UI.
"""
from __future__ import annotations

import json
import os
import struct
import threading
import time
import uuid
from typing import Any

# Paste your Discord Developer Application ID here.
DISCORD_CLIENT_ID = "1582415427181486112"

# Asset key uploaded in the Discord Developer Portal (Rich Presence > Art Assets).
LARGE_IMAGE_KEY = "bleed_logo"
LARGE_IMAGE_TEXT = "bleed v1.1 · Windows Optimizer"
DETAILS_LINE = "strip the bloat. bleed every frame."

DOWNLOAD_URL = "https://" + "getbleed.surge.sh/"
GITHUB_URL = "https://" + "github.com/NiriXD/bleed"

_RETRY_SECONDS = 30.0
_OP_HANDSHAKE = 0
_OP_FRAME = 1
_OP_CLOSE = 2


def _now_ms() -> int:
    return int(time.time() * 1000)


class _WinPipe:
    """Minimal Windows named-pipe client for Discord IPC."""

    def __init__(self) -> None:
        self._handle = None
        self._kernel32 = None

    def connect(self) -> bool:
        if os.name != "nt":
            return False
        try:
            import ctypes
            from ctypes import wintypes

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self._kernel32 = k32
            GENERIC_READ = 0x80000000
            GENERIC_WRITE = 0x40000000
            OPEN_EXISTING = 3
            INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

            k32.CreateFileW.argtypes = [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.LPVOID,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.HANDLE,
            ]
            k32.CreateFileW.restype = wintypes.HANDLE
            k32.ReadFile.argtypes = [
                wintypes.HANDLE,
                wintypes.LPVOID,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
                wintypes.LPVOID,
            ]
            k32.ReadFile.restype = wintypes.BOOL
            k32.WriteFile.argtypes = [
                wintypes.HANDLE,
                wintypes.LPCVOID,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
                wintypes.LPVOID,
            ]
            k32.WriteFile.restype = wintypes.BOOL
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            k32.CloseHandle.restype = wintypes.BOOL
            k32.PeekNamedPipe.argtypes = [
                wintypes.HANDLE,
                wintypes.LPVOID,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
                ctypes.POINTER(wintypes.DWORD),
                ctypes.POINTER(wintypes.DWORD),
            ]
            k32.PeekNamedPipe.restype = wintypes.BOOL
            k32.SetNamedPipeHandleState.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(wintypes.DWORD),
                wintypes.LPVOID,
                wintypes.LPVOID,
            ]
            k32.SetNamedPipeHandleState.restype = wintypes.BOOL

            for i in range(10):
                path = f"\\\\?\\pipe\\discord-ipc-{i}"
                handle = k32.CreateFileW(
                    path,
                    GENERIC_READ | GENERIC_WRITE,
                    0,
                    None,
                    OPEN_EXISTING,
                    0,
                    None,
                )
                if handle and handle != INVALID_HANDLE_VALUE:
                    mode = wintypes.DWORD(0)  # PIPE_READMODE_BYTE
                    k32.SetNamedPipeHandleState(handle, ctypes.byref(mode), None, None)
                    self._handle = handle
                    return True
            return False
        except Exception:
            self._handle = None
            return False

    def send(self, op: int, payload: dict[str, Any]) -> bool:
        if not self._handle or not self._kernel32:
            return False
        try:
            import ctypes
            from ctypes import wintypes

            raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            header = struct.pack("<II", op, len(raw))
            data = header + raw
            total = 0
            written = wintypes.DWORD(0)
            while total < len(data):
                chunk = data[total:]
                buf = (ctypes.c_char * len(chunk)).from_buffer_copy(chunk)
                ok = self._kernel32.WriteFile(
                    self._handle, buf, len(chunk), ctypes.byref(written), None
                )
                if not ok or written.value == 0:
                    return False
                total += written.value
            return True
        except Exception:
            return False

    def read(self) -> dict[str, Any] | None:
        # Try to read one frame; on failure/no data return None.
        if not self._handle or not self._kernel32:
            return None
        try:
            import ctypes
            from ctypes import wintypes

            avail = wintypes.DWORD(0)
            peek_ok = self._kernel32.PeekNamedPipe(
                self._handle, None, 0, None, ctypes.byref(avail), None
            )
            if not peek_ok or avail.value < 8:
                return None
            header_buf = (ctypes.c_char * 8)()
            read = wintypes.DWORD(0)
            ok = self._kernel32.ReadFile(self._handle, header_buf, 8, ctypes.byref(read), None)
            if not ok or read.value != 8:
                return None
            _op, length = struct.unpack("<II", bytes(header_buf))
            if length <= 0 or length > 1024 * 1024:
                return None
            deadline = time.time() + 1.0
            while time.time() < deadline:
                avail = wintypes.DWORD(0)
                peek_ok = self._kernel32.PeekNamedPipe(
                    self._handle, None, 0, None, ctypes.byref(avail), None
                )
                if peek_ok and avail.value >= length:
                    break
                time.sleep(0.02)
            payload_buf = (ctypes.c_char * length)()
            ok = self._kernel32.ReadFile(self._handle, payload_buf, length, ctypes.byref(read), None)
            if not ok or read.value != length:
                return None
            return json.loads(bytes(payload_buf).decode("utf-8", errors="replace"))
        except Exception:
            return None

    def close(self) -> None:
        handle = self._handle
        self._handle = None
        k32 = self._kernel32
        if handle and k32:
            try:
                k32.CloseHandle(handle)
            except Exception:
                pass


class DiscordRPC:
    """Background Discord Rich Presence manager.

    All public methods are safe to call from the Qt UI thread.
    """

    def __init__(self, client_id: str = DISCORD_CLIENT_ID) -> None:
        self.client_id = str(client_id or "").strip()
        self._enabled = False
        self._state = "Idle"
        self._details = DETAILS_LINE
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._dirty = True
        self._connected = False
        self._pipe: _WinPipe | None = None
        self._start_ts = int(time.time())

    @property
    def enabled(self) -> bool:
        return self._enabled

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="bleed-discord-rpc", daemon=True)
            self._thread.start()

    def set_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        with self._lock:
            self._enabled = enabled
            self._dirty = True
            if enabled:
                self._start_ts = int(time.time())
        self._wake.set()
        if enabled:
            self.start()
        else:
            # Close socket on a background path; never block UI.
            threading.Thread(target=self._disconnect, name="bleed-discord-rpc-close", daemon=True).start()

    def update(self, *, state: str | None = None, details: str | None = None) -> None:
        changed = False
        with self._lock:
            if state is not None and state != self._state:
                self._state = state
                changed = True
            if details is not None and details != self._details:
                self._details = details
                changed = True
            if changed:
                self._dirty = True
        if changed:
            self._wake.set()

    def shutdown(self) -> None:
        self._stop.set()
        self._wake.set()
        self._disconnect()
        t = self._thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=1.5)

    # -- internals ---------------------------------------------------------

    def _disconnect(self) -> None:
        pipe = None
        with self._lock:
            pipe = self._pipe
            self._pipe = None
            self._connected = False
        if pipe:
            try:
                pipe.send(_OP_CLOSE, {"v": 1, "client_id": self.client_id})
            except Exception:
                pass
            pipe.close()

    def _build_activity(self) -> dict[str, Any]:
        with self._lock:
            state = self._state
            details = self._details
            start_ts = self._start_ts
        activity: dict[str, Any] = {
            "details": details,
            "state": state,
            "timestamps": {"start": start_ts},
            "assets": {
                "large_image": LARGE_IMAGE_KEY,
                "large_text": LARGE_IMAGE_TEXT,
            },
            "buttons": [
                {"label": "Download bleed", "url": DOWNLOAD_URL},
                {"label": "GitHub Source", "url": GITHUB_URL},
            ],
        }
        return activity

    def _send_activity(self, pipe: _WinPipe) -> bool:
        payload = {
            "cmd": "SET_ACTIVITY",
            "args": {
                "pid": os.getpid(),
                "activity": self._build_activity(),
            },
            "nonce": str(uuid.uuid4()),
        }
        ok = pipe.send(_OP_FRAME, payload)
        if ok:
            # Drain any pending reply without blocking.
            for _ in range(2):
                pipe.read()
        return ok

    def _connect(self) -> _WinPipe | None:
        if not self.client_id or set(self.client_id) == {"0"}:
            return None
        pipe = _WinPipe()
        if not pipe.connect():
            return None
        if not pipe.send(_OP_HANDSHAKE, {"v": 1, "client_id": self.client_id}):
            pipe.close()
            return None
        # Give Discord a moment to answer the handshake, then drain reply.
        deadline = time.time() + 1.0
        while time.time() < deadline:
            msg = pipe.read()
            if msg is not None:
                break
            time.sleep(0.05)
        return pipe

    def _run(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                enabled = self._enabled
                dirty = self._dirty
                connected = self._connected
            if not enabled:
                # Sleep until re-enabled; cheap wake.
                self._wake.wait(timeout=1.0)
                self._wake.clear()
                continue

            if not connected:
                pipe = self._connect()
                if pipe is None:
                    # Discord closed/missing or invalid client id: silent retry.
                    self._wake.wait(timeout=_RETRY_SECONDS)
                    self._wake.clear()
                    continue
                with self._lock:
                    self._pipe = pipe
                    self._connected = True
                    self._dirty = True
                continue

            if dirty:
                with self._lock:
                    pipe = self._pipe
                    self._dirty = False
                if pipe is None:
                    with self._lock:
                        self._connected = False
                    continue
                if not self._send_activity(pipe):
                    self._disconnect()
                    # Retry soon, but not hot-loop.
                    self._wake.wait(timeout=5.0)
                    self._wake.clear()
                    continue

            # Idle wait; wake on updates/stop/disable.
            self._wake.wait(timeout=15.0)
            self._wake.clear()
