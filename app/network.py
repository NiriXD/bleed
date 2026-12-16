"""Network lab: TCP latency to game regions + DNS query benchmark.

Everything runs in worker threads so the UI never freezes. DNS latency is a
real UDP query (not ICMP), so it reflects actual resolver round-trips.
"""
from __future__ import annotations

import random
import socket
import struct
import time

from PyQt6.QtCore import QThread, pyqtSignal

# Representative game-infra hosts per region (TCP 27015 game port).
GAME_SERVERS = [
    ("EU Frankfurt", "185.60.174.14"),
    ("EU Paris", "155.133.248.34"),
    ("NA East · Virginia", "162.254.197.1"),
    ("Middle East · Bahrain", "162.254.197.141"),
]
GAME_PORT = 27015

DNS_SERVERS = [
    ("Cloudflare", "1.1.1.1"),
    ("Google", "8.8.8.8"),
    ("Quad9", "9.9.9.9"),
    ("NextDNS", "45.90.28.0"),
]

_QUERY_HOST = b"steamcommunity.com"


def tcp_ping(host: str, port: int = GAME_PORT, timeout: float = 3.5) -> float | None:
    t0 = time.perf_counter()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((host, port))
        return (time.perf_counter() - t0) * 1000.0
    except Exception:
        return None
    finally:
        sock.close()


def _build_query() -> tuple[bytes, int]:
    qid = random.randint(0, 0xFFFF)
    header = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0)
    qname = b"".join(bytes([len(p)]) + p for p in _QUERY_HOST.split(b".")) + b"\x00"
    question = qname + struct.pack(">HH", 1, 1)
    return header + question, qid


def dns_query_ms(server: str, timeout: float = 3.5) -> float | None:
    query, _ = _build_query()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        t0 = time.perf_counter()
        sock.sendto(query, (server, 53))
        sock.recvfrom(512)
        return (time.perf_counter() - t0) * 1000.0
    except Exception:
        return None
    finally:
        sock.close()


def color_for_ms(ms: float | None) -> str:
    if ms is None:
        return "#6C6C78"
    if ms < 35:
        return "#4FA870"
    if ms <= 70:
        return "#E0A33F"
    return "#E5484D"


class PingJob(QThread):
    """One region, three samples set to min / avg / jitter."""
    finished_ping = pyqtSignal(dict)

    def __init__(self, region: str, host: str, parent=None):
        super().__init__(parent)
        self.region = region
        self.host = host

    def run(self) -> None:
        samples = []
        for _ in range(3):
            value = tcp_ping(self.host, GAME_PORT)
            if value is not None:
                samples.append(value)
        if not samples:
            self.finished_ping.emit({"region": self.region, "ok": False})
            return
        minimum = min(samples)
        average = sum(samples) / len(samples)
        jitter = max(samples) - min(samples)
        self.finished_ping.emit(
            {
                "region": self.region,
                "ok": True,
                "min": minimum,
                "avg": average,
                "jitter": jitter,
                "host": self.host,
            }
        )


class DnsBenchJob(QThread):
    """Benchmark all resolvers (fast; runs once)."""
    finished_dns = pyqtSignal(dict)  # {"results": {name: ms or None}}

    def run(self) -> None:
        results: dict[str, float | None] = {}
        for name, server in DNS_SERVERS:
            results[name] = dns_query_ms(server)
        self.finished_dns.emit({"results": results})
