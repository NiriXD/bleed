"""Tiny local licence server for testing Bleed's activation flow.

Start it, point Bleed at it (Settings -> Licence & API) and activate with one
of the printed keys. It implements the same contract as the production server:

    POST /v1/verify
    {
      "key": "BLEED-TEST-24H",
      "hwid": "BLEED-0344-497D-3528",
      "product_id": "bleed",
      "nonce": "…",
      "timestamp": "2026-01-01T00:00:00+00:00"
    }

    -> 200 {"valid": true, "plan": "24h", "expires_at": "2026-01-02T00:00:00Z"}

Optional hardening (matches app/config.py):

    --api-key SECRET     require X-API-Key or Authorization: Bearer SECRET
    --hmac-secret SECRET require X-Signature = hex(HMAC_SHA256(secret, raw_body))

Key binding: the first HWID that redeems a key is remembered in memory. Later
requests from a different HWID get code "hwid_mismatch", which is what the app
maps to "This key is locked to a different PC."

Usage:
    python tools/mock_auth_server.py
    python tools/mock_auth_server.py --port 9000 --api-key dev-secret
    python tools/mock_auth_server.py --key "BLEED-CUSTOM-24H:24" --accept-any
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class KeyBook:
    """In-memory key store with one-HWID-per-key binding."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._keys: dict[str, dict[str, Any]] = {}
        self.accept_any = False

    def add(self, key: str, hours: float = 24, plan: str | None = None) -> None:
        key = key.strip().upper()
        self._keys[key] = {
            "hours": float(hours),
            "plan": plan or (f"{hours:g}h" if hours < 48 else f"{hours / 24:g}d"),
            "expires_at": utcnow() + timedelta(hours=float(hours)),
            "hwid": None,
            "uses": 0,
        }

    def describe(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    "key": k,
                    "plan": v["plan"],
                    "expires_at": v["expires_at"].isoformat(),
                    "hwid": v["hwid"],
                    "uses": v["uses"],
                }
                for k, v in self._keys.items()
            ]

    def verify(self, key: str, hwid: str) -> tuple[int, dict[str, Any]]:
        key = key.strip().upper()
        with self._lock:
            entry = self._keys.get(key)
            if entry is None and self.accept_any and key.startswith("BLEED-"):
                self.add(key, hours=24, plan="24h")
                entry = self._keys[key]
            if entry is None:
                return 404, {"valid": False, "code": "invalid", "message": "Unknown key"}
            if entry["expires_at"] <= utcnow():
                return 403, {"valid": False, "code": "expired", "message": "Key expired"}
            if entry["hwid"] is None:
                entry["hwid"] = hwid
                entry["expires_at"] = utcnow() + timedelta(hours=entry["hours"])
            elif entry["hwid"] != hwid:
                return 403, {
                    "valid": False,
                    "code": "hwid_mismatch",
                    "message": "Key is locked to another device",
                }
            entry["uses"] += 1
            return 200, {
                "valid": True,
                "plan": entry["plan"],
                "expires_at": entry["expires_at"].isoformat(),
                "hwid": hwid,
            }


class Handler(BaseHTTPRequestHandler):
    server_version = "BleedMockAuth/1.0"
    book: KeyBook
    api_key: str = ""
    hmac_secret: str = ""

    # -- helpers -----------------------------------------------------------
    def _json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        sys.stdout.write("[mock-auth] %s - %s\n" % (self.address_string(), fmt % args))

    def _authorised(self) -> bool:
        if not self.api_key:
            return True
        supplied = self.headers.get("X-API-Key", "")
        auth = self.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            supplied = auth[7:].strip()
        return hmac.compare_digest(supplied, self.api_key)

    def _signature_ok(self, raw: bytes) -> bool:
        if not self.hmac_secret:
            return True
        supplied = self.headers.get("X-Signature", "").strip().lower()
        expected = hmac.new(
            self.hmac_secret.encode("utf-8"), raw, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(supplied, expected)

    # -- routes ------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path in {"/", "/health"}:
            self._json(
                200,
                {
                    "service": "Bleed mock auth",
                    "status": "ok",
                    "endpoint": "/v1/verify",
                    "keys": self.book.describe() if self._authorised() else "protected",
                },
            )
        elif path in {"/v1/keys", "/keys"}:
            if not self._authorised():
                self._json(401, {"valid": False, "code": "unauthorized"})
                return
            self._json(200, {"keys": self.book.describe()})
        else:
            self._json(404, {"valid": False, "code": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path.rstrip("/")
        if path not in {"/v1/verify", "/verify", "/api/verify"}:
            self._json(404, {"valid": False, "code": "not_found"})
            return
        if not self._authorised():
            self._json(401, {"valid": False, "code": "unauthorized", "message": "Bad API key"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        raw = self.rfile.read(max(0, min(length, 64 * 1024)))
        if not self._signature_ok(raw):
            self._json(401, {"valid": False, "code": "bad_signature", "message": "Bad signature"})
            return
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            self._json(400, {"valid": False, "code": "bad_request", "message": "Invalid JSON"})
            return
        if not isinstance(payload, dict):
            self._json(400, {"valid": False, "code": "bad_request"})
            return
        key = str(payload.get("key", ""))
        hwid = str(payload.get("hwid", ""))
        if not key or not hwid:
            self._json(400, {"valid": False, "code": "bad_request", "message": "key and hwid required"})
            return
        status, result = self.book.verify(key, hwid)
        self._json(status, result)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Mock licence server for Bleed")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--api-key", default="", help="Require this X-API-Key / Bearer token")
    parser.add_argument("--hmac-secret", default="", help="Require X-Signature HMAC-SHA256 of the body")
    parser.add_argument(
        "--key",
        action="append",
        default=[],
        metavar="KEY[:HOURS]",
        help="Add a key, e.g. BLEED-TEST-24H:24 (repeatable)",
    )
    parser.add_argument("--accept-any", action="store_true", help="Accept any unknown BLEED-* key for 24h")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    book = KeyBook()
    book.accept_any = args.accept_any
    configured = args.key or ["BLEED-TEST-24H:24", "BLEED-WEEK-7D:168"]
    for spec in configured:
        key, _, hours = spec.partition(":")
        try:
            duration = float(hours) if hours else 24.0
        except ValueError:
            print(f"ignoring bad duration in {spec!r}")
            duration = 24.0
        book.add(key, duration)

    Handler.book = book
    Handler.api_key = args.api_key
    Handler.hmac_secret = args.hmac_secret

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{args.host}:{args.port}/v1/verify"
    print("Bleed mock licence server")
    print(f"  endpoint : {url}")
    print(f"  api key  : {args.api_key or '(not required)'}")
    print(f"  signature: {'required' if args.hmac_secret else '(not required)'}")
    print("  keys     :")
    for entry in book.describe():
        print(f"    {entry['key']:<24} plan={entry['plan']:<6} expires={entry['expires_at']}")
    print("\nPoint Settings -> Licence & API -> Verification URL at the endpoint above.")
    print("Press Ctrl+C to stop.\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
