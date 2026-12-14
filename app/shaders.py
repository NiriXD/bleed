"""GPU shader cache & DirectX cleaner: find, size and safely purge caches."""
from __future__ import annotations

import os
from pathlib import Path

SHADER_ROOTS: list[tuple[str, str]] = [
    ("NVIDIA", r"%LOCALAPPDATA%\NVIDIA\DXCache"),
    ("NVIDIA", r"%LOCALAPPDATA%\NVIDIA\GLCache"),
    ("NVIDIA", r"%LOCALAPPDATA%\NVIDIA Corporation\NV_Cache"),
    ("AMD", r"%LOCALAPPDATA%\AMD\DxCache"),
    ("AMD", r"%LOCALAPPDATA%\AMD\VkCache"),
    ("AMD", r"%LOCALAPPDATA%\AMD\GLCache"),
    ("Intel", r"%LOCALAPPDATA%\Intel\ShaderCache"),
    ("Intel", r"%LOCALAPPDATA%\Intel\GraphicsCache"),
    ("DirectX", r"%LOCALAPPDATA%\D3DSCache"),
    ("DirectX", r"%LOCALAPPDATA%\DirectXShaderCache"),
]

_BASE = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")


def _resolve(raw: str) -> Path:
    return Path(raw.replace("%LOCALAPPDATA%", _BASE))


def _dir_size(path: Path) -> int:
    total = 0
    try:
        for root, _dirs, files in os.walk(path):
            for name in files:
                try:
                    total += (Path(root) / name).stat().st_size
                except OSError:
                    continue
    except OSError:
        return 0
    return total


def scan_shader_caches() -> list[dict]:
    """Returns {vendor, path, bytes} for every existing cache directory."""
    results: list[dict] = []
    seen: set[str] = set()
    for vendor, raw in SHADER_ROOTS:
        path = _resolve(raw)
        try:
            if not path.is_dir():
                continue
        except OSError:
            continue
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        results.append({"vendor": vendor, "path": str(path), "bytes": _dir_size(path)})
    results.sort(key=lambda r: r["bytes"], reverse=True)
    return results


def purge_shader_cache(entry: dict) -> tuple[int, int]:
    """Delete files in one cache; returns (freed_bytes, deleted_count)."""
    freed = 0
    removed = 0
    path = Path(entry["path"])
    if not path.is_dir():
        return 0, 0
    for root, dirs, files in os.walk(path, topdown=False):
        for name in files:
            target = Path(root) / name
            try:
                freed += target.stat().st_size
                target.unlink()
                removed += 1
            except OSError:
                continue
        for name in dirs:
            try:
                (Path(root) / name).rmdir()
            except OSError:
                continue
    return freed, removed
