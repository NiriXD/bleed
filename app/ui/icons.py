"""Crisp vector icons rendered from inline SVG (no binary assets required).

Two rules keep these sharp on every display:

* the pixmap is rendered at an exact integer physical size and tagged with the
  real device-pixel ratio, so Qt never rescales a finished bitmap;
* anything solid (dots, keyholes, switch knobs) declares ``fill`` explicitly.
  Without it SVG falls back to black, which made icons look broken on a dark UI.
"""
from __future__ import annotations

from functools import lru_cache

from PyQt6.QtCore import QByteArray, QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtSvg import QSvgRenderer

# ``@c@`` is replaced with the requested colour. Line art is stroked, dots and
# knobs are filled, and both sit on a 24x24 grid so they share one optical size.
_SVG_BODY = {
    "dashboard": (
        '<rect x="3.5" y="3.5" width="7" height="7" rx="2"/>'
        '<rect x="13.5" y="3.5" width="7" height="7" rx="2"/>'
        '<rect x="3.5" y="13.5" width="7" height="7" rx="2"/>'
        '<rect x="13.5" y="13.5" width="7" height="7" rx="2"/>'
    ),
    "cpu": (
        '<rect x="6.5" y="6.5" width="11" height="11" rx="2.2"/>'
        '<rect x="9.5" y="9.5" width="5" height="5" rx="1.2"/>'
        '<path d="M9.5 3v3.5M14.5 3v3.5M9.5 17.5V21M14.5 17.5V21M3 9.5h3.5M3 14.5h3.5M17.5 9.5H21M17.5 14.5H21"/>'
    ),
    "gpu": (
        '<rect x="2.8" y="6.5" width="18.4" height="11" rx="2.4"/>'
        '<circle cx="9.2" cy="12" r="2.7"/>'
        '<path d="M14.8 10h3.4M14.8 14h3.4M7 17.5V21M17 17.5V21"/>'
    ),
    "memory": (
        '<rect x="3.2" y="7" width="17.6" height="10" rx="2.2"/>'
        '<path d="M7.2 10v4M10.9 10v4M14.6 10v4M18.3 10v4M7 17v3.5M12 17v3.5M17 17v3.5"/>'
    ),
    "input": (
        '<rect x="8.2" y="2.8" width="7.6" height="18.4" rx="3.8"/>'
        '<path d="M12 6.6v3.4"/>'
    ),
    "network": (
        '<path d="M4.6 9.3a11 11 0 0 1 14.8 0"/>'
        '<path d="M7.6 12.7a7 7 0 0 1 8.8 0"/>'
        '<path d="M10.5 16.1a3 3 0 0 1 3 0"/>'
        '<circle cx="12" cy="19.4" r="1" fill="@c@" stroke="none"/>'
    ),
    "debloat": (
        '<path d="M4 7h16M9.5 7V4.5h5V7M6.8 7l.9 13h8.6l.9-13"/>'
        '<path d="M10.2 10.8v5.6M13.8 10.8v5.6"/>'
    ),
    "activity": '<path d="M2.8 12h3.8l2.4-6 4.2 12 2.4-6h5.6"/>',
    "settings": (
        '<path d="M4 7.2h8.2M17.4 7.2H20M4 16.8h2.6M11.8 16.8H20"/>'
        '<circle cx="14.8" cy="7.2" r="2.4"/>'
        '<circle cx="9.2" cy="16.8" r="2.4"/>'
    ),
    "search": '<circle cx="10.8" cy="10.8" r="6.3"/><path d="M15.4 15.4 20.6 20.6"/>',
    "chevron-left": '<path d="m14.4 5.2-6.8 6.8 6.8 6.8"/>',
    "chevron-right": '<path d="m9.6 5.2 6.8 6.8-6.8 6.8"/>',
    "chevron-down": '<path d="m5.2 9.6 6.8 6.8 6.8-6.8"/>',
    "chevron-up": '<path d="m5.2 14.4 6.8-6.8 6.8 6.8"/>',
    "lock": (
        '<rect x="4.8" y="10.2" width="14.4" height="10.2" rx="2.5"/>'
        '<path d="M8.2 10.2V7.6a3.8 3.8 0 0 1 7.6 0v2.6"/>'
        '<circle cx="12" cy="15.1" r="1.35" fill="@c@" stroke="none"/>'
    ),
    "unlock": (
        '<rect x="4.8" y="10.2" width="14.4" height="10.2" rx="2.5"/>'
        '<path d="M8.2 10.2V7.6a3.8 3.8 0 0 1 7.2-1.6"/>'
        '<circle cx="12" cy="15.1" r="1.35" fill="@c@" stroke="none"/>'
    ),
    "key": (
        '<circle cx="7.6" cy="12" r="3.5"/>'
        '<path d="M11.1 12h9.4M17.2 12v3.1M20.1 12v2.3"/>'
    ),
    "shield": (
        '<path d="M12 2.9 19.3 6v5.6c0 4.5-3.1 7.7-7.3 9.4-4.2-1.7-7.3-4.9-7.3-9.4V6Z"/>'
        '<path d="m9.1 11.9 2.1 2.1 4.1-4.2"/>'
    ),
    "check": '<path d="m4.8 12.4 4.9 4.9L19.4 6.7"/>',
    "x": '<path d="M6.2 6.2 17.8 17.8M17.8 6.2 6.2 17.8"/>',
    "copy": (
        '<rect x="8.5" y="8.5" width="11.7" height="11.7" rx="2.1"/>'
        '<path d="M15.5 8.5V6.3a2.1 2.1 0 0 0-2.1-2.1H6.3a2.1 2.1 0 0 0-2.1 2.1v7.1a2.1 2.1 0 0 0 2.1 2.1h2.2"/>'
    ),
    "external": (
        '<path d="M14.2 4.2h5.6v5.6M19.6 4.4l-8.4 8.4"/>'
        '<path d="M17.8 14v4.2a1.8 1.8 0 0 1-1.8 1.8H5.8A1.8 1.8 0 0 1 4 18.2V8a1.8 1.8 0 0 1 1.8-1.8h4.2"/>'
    ),
    "download": '<path d="M12 3.6v9.8M7.9 9.8l4.1 4.2 4.1-4.2"/><path d="M4.6 18.4h14.8"/>',
    "refresh": '<path d="M19.8 12a7.8 7.8 0 1 1-2.2-5.5M19.8 3.4v4.4h-4.4"/>',
    "play": '<path d="M8.4 5.4 18.6 12 8.4 18.6Z"/>',
    "bolt": '<path d="M13.4 2.6 5.6 13.2h5.2L9.9 21.4 18.4 10.6h-5.2Z"/>',
    "minimize": '<path d="M5.4 12h13.2"/>',
    "maximize": '<rect x="5.4" y="5.4" width="13.2" height="13.2" rx="1.6"/>',
    "restore": (
        '<rect x="8.2" y="4.4" width="11.4" height="11.4" rx="1.8"/>'
        '<path d="M15.8 15.8v3.8H4.4V8.2h3.8"/>'
    ),
    "close": '<path d="M6.2 6.2 17.8 17.8M17.8 6.2 6.2 17.8"/>',
    "trash": (
        '<path d="M4.6 6.6h14.8M9.4 6.6V4.5h5.2v2.1M6.9 6.6l.8 12.9h8.6l.8-12.9"/>'
        '<path d="M10.3 10.4v5.6M13.7 10.4v5.6"/>'
    ),
    "warning": (
        '<path d="M12 3.6 21.8 20H2.2Z"/>'
        '<path d="M12 9.6v4.6"/>'
        '<circle cx="12" cy="17.2" r="1" fill="@c@" stroke="none"/>'
    ),
    "info": (
        '<circle cx="12" cy="12" r="8.9"/>'
        '<path d="M12 10.7v5.9"/>'
        '<circle cx="12" cy="7.8" r="1" fill="@c@" stroke="none"/>'
    ),
    "gauge": (
        '<path d="M4.4 17.2a9 9 0 1 1 15.2 0"/>'
        '<path d="m12 13 4.2-4.2"/>'
        '<circle cx="12" cy="14" r="1.4" fill="@c@" stroke="none"/>'
    ),
    "rocket": (
        '<path d="M13.3 3.7c3.3-.8 6-.2 6.6.4.6.6 1.2 3.3.4 6.6-1 4.1-5.1 7.2-7.9 8.4l-5.3-5.3c1.2-2.8 4.3-6.9 8.4-7.9Z"/>'
        '<path d="M8.4 15.5c-1.5 1.5-1.8 4.4-1.8 4.4s2.9-.3 4.4-1.8"/>'
        '<circle cx="15.4" cy="8.6" r="1.5" fill="@c@" stroke="none"/>'
    ),
    "window": '<rect x="3.6" y="4.6" width="16.8" height="14.8" rx="2.2"/><path d="M3.6 9.1h16.8"/>',
    "folder": '<path d="M3.6 7.3A2.2 2.2 0 0 1 5.8 5.1h4l2 2.4h6.4a2.2 2.2 0 0 1 2.2 2.2v8a2.2 2.2 0 0 1-2.2 2.2H5.8a2.2 2.2 0 0 1-2.2-2.2Z"/>',
    "clock": '<circle cx="12" cy="12" r="8.9"/><path d="M12 7.1v5.2l3.5 2.1"/>',
    "globe": (
        '<circle cx="12" cy="12" r="8.9"/>'
        '<path d="M3.3 12h17.4M12 3.1a14.6 14.6 0 0 1 0 17.8M12 3.1a14.6 14.6 0 0 0 0 17.8"/>'
    ),
    "power": '<path d="M12 3.2v8.4"/><path d="M6.6 6.6a7.9 7.9 0 1 0 10.8 0"/>',
}


# A few shapes sit off-centre on the 24-unit grid once their strokes are
# rasterised (mounting feet, a triangle's optical weight, chevrons). Nudge the
# artwork so every icon shares the same visual centre inside its box.
_OPTICAL_OFFSETS = {
    "gpu": (0.0, -1.5),
    "memory": (0.0, -1.2),
    "chevron-left": (1.0, 0.0),
    "chevron-right": (-1.0, 0.0),
    "play": (-1.45, 0.0),
    "gauge": (0.0, 1.6),
    "rocket": (-1.6, 0.0),
    "network": (0.0, -1.0),
    "chevron-down": (0.0, -1.0),
    "chevron-up": (0.0, -1.0),
}


def ui_dpr() -> float:
    """Device-pixel ratio of the primary screen (safe before/after app init)."""
    try:
        app = QGuiApplication.instance()
        screen = app.primaryScreen() if app is not None else None
        if screen is not None:
            return max(1.0, float(screen.devicePixelRatio()))
    except Exception:
        pass
    return 1.0


@lru_cache(maxsize=768)
def icon_pixmap(
    name: str,
    color: str = "#ECECEF",
    size: int = 20,
    dpr: float = 0.0,
) -> QPixmap:
    """Render one icon at an exact pixel size.

    ``dpr`` defaults to the real screen ratio. Passing the painter's ratio in a
    ``paintEvent`` is preferred for widgets that draw the pixmap themselves.
    """
    if dpr <= 0:
        dpr = ui_dpr()
    size = max(8, int(size))
    body = _SVG_BODY.get(name, _SVG_BODY["info"]).replace("@c@", color)
    dx, dy = _OPTICAL_OFFSETS.get(name, (0.0, 0.0))
    if dx or dy:
        body = f'<g transform="translate({dx} {dy})">{body}</g>'
    # Slightly heavier strokes at small sizes keep the shape readable once the
    # 24-unit grid is scaled down to 12-16 physical pixels.
    stroke = 2.1 if size <= 14 else (1.95 if size <= 18 else 1.8)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        'viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" '
        f'stroke-linejoin="round">{body}</svg>'
    )
    px_size = max(2, round(size * dpr))
    px = QPixmap(px_size, px_size)
    px.setDevicePixelRatio(px_size / size)
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    renderer.render(painter)
    painter.end()
    return px


def icon_for_label(name: str, color: str, size: int) -> QPixmap:
    """Pixmap for a ``QLabel``/``QIcon`` (Qt draws it, so use the screen ratio)."""
    return icon_pixmap(name, color, size, ui_dpr())


def paint_icon(
    painter: QPainter,
    name: str,
    color: str,
    size: int,
    x: float,
    y: float,
) -> None:
    """Draw an icon with its top-left corner at (x, y), using float geometry."""
    try:
        dpr = float(painter.device().devicePixelRatioF())
    except Exception:
        dpr = ui_dpr()
    pm = icon_pixmap(name, color, size, dpr or 1.0)
    painter.drawPixmap(QPointF(float(x), float(y)), pm)


def paint_icon_centered(
    painter: QPainter,
    name: str,
    color: str,
    size: int,
    rect: QRectF,
) -> None:
    """Draw an icon dead-centre inside ``rect``."""
    paint_icon(
        painter,
        name,
        color,
        size,
        rect.x() + (rect.width() - size) / 2.0,
        rect.y() + (rect.height() - size) / 2.0,
    )


@lru_cache(maxsize=16)
def logo_pixmap(size: int = 36, dpr: float = 0.0) -> QPixmap:
    """Bleed mark: a flat dark tile with a solid crimson droplet."""
    if dpr <= 0:
        dpr = ui_dpr()
    size = max(12, int(size))
    px_size = max(2, round(size * dpr))
    px = QPixmap(px_size, px_size)
    px.setDevicePixelRatio(px_size / size)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    s = float(size)
    rect = QRectF(0.5, 0.5, s - 1.0, s - 1.0)

    p.setBrush(QColor("#09090D"))
    p.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
    p.drawRoundedRect(rect, s * 0.24, s * 0.24)

    k = s / 36.0
    drop = QPainterPath()
    drop.moveTo(18.0 * k, 8.6 * k)
    drop.cubicTo(18.0 * k, 8.6 * k, 27.4 * k, 18.2 * k, 27.4 * k, 22.9 * k)
    drop.cubicTo(27.4 * k, 28.2 * k, 23.2 * k, 30.8 * k, 18.0 * k, 30.8 * k)
    drop.cubicTo(12.8 * k, 30.8 * k, 8.6 * k, 28.2 * k, 8.6 * k, 22.9 * k)
    drop.cubicTo(8.6 * k, 18.2 * k, 18.0 * k, 8.6 * k, 18.0 * k, 8.6 * k)
    drop.closeSubpath()
    grad = QLinearGradient(9.0 * k, 8.0 * k, 27.0 * k, 31.0 * k)
    grad.setColorAt(0.0, QColor("#FB7185"))
    grad.setColorAt(0.28, QColor("#E11D48"))
    grad.setColorAt(1.0, QColor("#881337"))
    p.setBrush(QBrush(grad))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPath(drop)

    gloss = QPainterPath()
    gloss.moveTo(18.0 * k, 10.4 * k)
    gloss.cubicTo(16.4 * k, 13.4 * k, 13.4 * k, 16.8 * k, 13.4 * k, 20.2 * k)
    gloss.cubicTo(13.4 * k, 22.2 * k, 14.4 * k, 23.8 * k, 15.6 * k, 24.8 * k)
    gloss.cubicTo(14.6 * k, 21.0 * k, 17.2 * k, 15.0 * k, 18.0 * k, 10.4 * k)
    gloss.closeSubpath()
    p.setBrush(QColor(255, 255, 255, 54))
    p.drawPath(gloss)
    p.end()
    return px
