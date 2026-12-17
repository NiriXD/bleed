"""Render Bleed's painted logo to PNG + multi-size Windows ICO files.

No third-party image tooling is needed: Qt renders the vector logo and the
ICO container is assembled here from embedded PNG frames (Vista+ format).

    python tools/make_icon.py            # -> assets/bleed.ico, assets/bleed.png
    python tools/make_icon.py out.ico    # custom path
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PyQt6.QtGui import QGuiApplication  # noqa: E402

from app.ui.icons import logo_pixmap  # noqa: E402

SIZES = (16, 24, 32, 48, 64, 128, 256)


def _png_bytes(size: int) -> bytes:
    pixmap = logo_pixmap(size, 1.0)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not pixmap.save(buffer, "PNG"):
        raise RuntimeError(f"could not render {size}px PNG")
    buffer.close()
    return bytes(data)


def build_ico(path: Path) -> None:
    frames = [(size, _png_bytes(size)) for size in SIZES]
    count = len(frames)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    entries = bytearray()
    payload = bytearray()
    for size, png in frames:
        # width/height are stored as 0 for 256px
        dim = 0 if size >= 256 else size
        entries += struct.pack(
            "<BBBBHHII",
            dim,
            dim,
            0,  # palette
            0,  # reserved
            1,  # colour planes
            32,  # bits per pixel
            len(png),
            offset,
        )
        payload += png
        offset += len(png)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + bytes(entries) + bytes(payload))


def main(argv: list[str]) -> int:
    _app = QGuiApplication(sys.argv[:1])
    target = Path(argv[0]) if argv else ROOT / "assets" / "bleed.ico"
    target = target if target.is_absolute() else (Path.cwd() / target)
    build_ico(target)
    png = target.with_suffix(".png")
    logo_pixmap(512, 1.0).save(str(png), "PNG")
    hi_res = target.parent / "bleed_logo_1024.png"
    logo_pixmap(1024, 1.0).save(str(hi_res), "PNG")
    print(f"icon  -> {target}")
    print(f"image -> {png}")
    print(f"image -> {hi_res}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
