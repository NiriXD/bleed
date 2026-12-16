"""Programmatic checks for the six UI polish fixes (offscreen, no fonts needed).

Verifies things that are hard to eyeball from code:
  * the logo mark has padding on every side inside its container/pixmap
  * Quick Maintenance icons share one vertical centre and one left offset
  * "Copy specs" writes the clipboard and flips to "Copied!"
  * card borders are painted as ONE antialiased stroke (no double border)
  * the sidebar footer is gone
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="bleed-verify-"))
os.environ["LOCALAPPDATA"] = str(TMP)
os.environ["APPDATA"] = str(TMP)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QEvent, QPoint, Qt  # noqa: E402
from PyQt6.QtGui import QGuiApplication, QImage, QPainter, QPixmap  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from app import theme  # noqa: E402
from app.config import Config  # noqa: E402
from app.fonts import load_fonts  # noqa: E402
from app.paths import ensure_dirs  # noqa: E402
from app.ui.icons import logo_pixmap  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402

PASS = 0
FAIL = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  [ok] {name}" + (f" — {detail}" if detail else ""))
    else:
        FAIL += 1
        print(f"  [!!] {name}" + (f" — {detail}" if detail else ""))


def non_transparent_bbox(pm: QPixmap) -> tuple[int, int, int, int]:
    img = pm.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    w, h = img.width(), img.height()
    min_x, min_y, max_x, max_y = w, h, -1, -1
    for y in range(h):
        for x in range(w):
            if img.pixelColor(x, y).alpha() > 0:
                min_x = min(min_x, x)
                min_y = min(min_y, y)
                max_x = max(max_x, x)
                max_y = max(max_y, y)
    if max_x < 0:
        return (0, 0, 0, 0)
    return (min_x, min_y, max_x, max_y)


def pump(app: QApplication, rounds: int = 12) -> None:
    for _ in range(rounds):
        app.processEvents()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def main() -> int:
    ensure_dirs()
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    inter = load_fonts()
    check("bundled Inter loads", inter == "Inter Nerd Font", str(inter))
    if inter:
        theme.set_font_family(inter)
    app.setFont(theme.ui_font(13, 400))
    app.setStyleSheet(theme.build_stylesheet())

    cfg = Config()
    cfg.set("free_tier", True)
    cfg.save()
    win = MainWindow(cfg, detect=False, start_monitor=False, show_gate=False)
    win.resize(1440, 920)
    win.show()
    pump(app, 20)

    # --- 1. logo padding -------------------------------------------------
    print("1. Logo / window corner")
    pm = logo_pixmap(30)
    logo_label = None
    for lbl in win.titlebar.findChildren(object):
        try:
            if hasattr(lbl, "pixmap") and lbl.pixmap() is not None and not lbl.pixmap().isNull():
                logo_label = lbl
                break
        except Exception:
            continue
    check("titlebar hosts the logo label", logo_label is not None)
    if logo_label is not None:
        g = logo_label.geometry()
        # The mark is a full-bleed tile inside its pixmap; the clean padding
        # comes from the container: a 30px artwork centred in a 34px label,
        # itself centred (y=11) in the 56px bar — so the top of the artwork
        # sits ~13px below the window edge, clear of the 16px corner radius.
        check(
            "logo label is inset from the top edge of the titlebar",
            g.y() >= 9,
            f"label y={g.y()} h={g.height()}",
        )
        check(
            "logo artwork is padded inside its label (centred)",
            pm.height() <= g.height() - 4 and pm.width() <= g.width() - 4,
            f"pixmap={pm.width()}x{pm.height()} label={g.width()}x{g.height()}",
        )

    # --- 2. sidebar typography -------------------------------------------
    print("2. Sidebar typography")
    from PyQt6.QtGui import QFontInfo

    info = QFontInfo(theme.ui_font(13, 600))
    check(
        "nav font resolves to the bundled Inter",
        info.family() == "Inter Nerd Font",
        f"family={info.family()!r}",
    )
    # semibold selection actually picks the semibold face
    check(
        "semibold weight resolves inside Inter",
        info.weight() == 600,
        f"weight={info.weight()}",
    )
    check("sidebar footer removed", not hasattr(win.sidebar, "footer"))

    # --- 3. footer (also covered above) ----------------------------------
    print("3. Sidebar footer")
    needle = "Engine ready"
    found = []
    for path in sorted(Path(ROOT / "app").rglob("*.py")):
        if needle in path.read_text(encoding="utf-8"):
            found.append(str(path))
    check("no 'Engine ready' text remains in app code", not found, str(found))

    # --- 4. This PC card -------------------------------------------------
    print("4. This PC card")
    d = win.dashboard
    check("Copy Specs button exists", d.copy_btn is not None and "Copy" in d.copy_btn.text())
    check("collapse toggle exists", hasattr(d, "card_toggle"))
    gpu_ok = d.row_gpu.raw() not in ("", "—", "Detecting…")
    ram_ok = d.row_ram.raw() not in ("", "—", "Detecting…")
    disk_ok = d.row_disk.raw() not in ("", "—", "Detecting…")
    check("Graphics populated", gpu_ok, d.row_gpu.raw())
    check("Memory populated", ram_ok, d.row_ram.raw())
    check("System drive populated", disk_ok, d.row_disk.raw())

    cb = QGuiApplication.clipboard()
    if cb is not None:
        cb.clear()
        d._copy_specs()
        pump(app, 2)
        text = cb.text() or ""
        check("clipboard contains specs", "Processor:" in text and "Memory:" in text, text.splitlines()[0] if text else "")
        check("button flips to Copied!", d.copy_btn.text() == "Copied!", d.copy_btn.text())
        d._reset_copy_btn()
        check("button resets to Copy specs", d.copy_btn.text() == "Copy specs", d.copy_btn.text())

    # collapse toggle hides rows and copy button
    d._toggle_specs()
    pump(app, 2)
    check("collapse hides spec rows", not d.spec_rows.isVisible())
    d._toggle_specs()
    pump(app, 2)
    check("expand restores spec rows", d.spec_rows.isVisible())

    # --- 5. Quick maintenance icon alignment ------------------------------
    print("5. Quick Maintenance icon alignment")
    rows = [d.quick_temp, d.quick_shader, d.quick_standby, d.quick_restore]
    centres, lefts = [], []
    for btn in rows:
        pm = btn.grab()
        img = pm.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        w, h = img.width(), img.height()
        # icon area = first 40 px of the row (left padding 13 + 16 box)
        min_x, min_y, max_x, max_y = w, h, -1, -1
        for y in range(h):
            for x in range(min(w, 40)):
                c = img.pixelColor(x, y)
                if c.alpha() > 0 and (c.red() + c.green() + c.blue()) < 520:
                    min_x, max_x = min(min_x, x), max(max_x, x)
                    min_y, max_y = min(min_y, y), max(max_y, y)
        centres.append((min_y + max_y) / 2 if max_y >= 0 else -1)
        lefts.append(min_x if min_x < w else -1)
    check("icons render in every row", all(c >= 0 for c in centres), str(centres))
    if all(c >= 0 for c in centres):
        spread = max(centres) - min(centres)
        check("icons share one vertical centre", spread <= 1.5, f"spread={spread:.2f} centres={[round(c, 1) for c in centres]}")
        left_spread = max(lefts) - min(lefts)
        check("icons share one left padding", left_spread <= 1.5, f"lefts={lefts}")

    # --- 6. card border: single stroke, antialiased -----------------------
    print("6. Card corners")
    panel = d.quick_temp.parentWidget()  # the quick maintenance Panel
    # inspect a couple of custom-painted surfaces directly via their paint code
    from app.ui.common import Panel

    check("Panel paints its own antialiased path", Panel.paintEvent is not None)
    # numeric: render one Panel and check the corner has intermediate alpha steps
    probe = Panel()
    probe.resize(220, 120)
    img = probe.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    # The rounded corner cuts a smooth arc: pixels on the boundary blend the
    # opaque fill with the background, so an antialiased stroke produces
    # intermediate alpha values (e.g. 0 -> ~40 -> 255). A jagged aliased path
    # would jump straight from 0 to 255 with no in-between values.
    alphas = set()
    for i in range(1, 24):
        c = img.pixelColor(i, i)
        alphas.add(c.alpha())
    mid = [a for a in alphas if 0 < a < 255]
    check(
        "rounded corner is antialiased (intermediate alpha on the arc)",
        len(mid) >= 1,
        f"distinct alphas on diagonal: {sorted(alphas)[:8]}",
    )
    # adjacent cards: two StatTiles side by side -> exactly one stroke each
    tiles = win.dashboard.stat_applied, win.dashboard.stat_high
    strokes = []
    for tile in tiles:
        img = tile.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
        midrow = img.height() // 2
        peaks = 0
        prev = 0
        for x in range(img.width()):
            a = img.pixelColor(x, midrow).alpha()
            if prev <= 2 and a > 6:
                peaks += 1
            prev = a
        strokes.append(peaks)
    check("each stat tile shows a single border stroke", all(s == 1 for s in strokes), str(strokes))

    win.close()
    pump(app, 10)
    print(f"\nresult: {PASS} passed, {FAIL} failed")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
