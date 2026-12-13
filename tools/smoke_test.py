"""Offscreen visual smoke test: builds every page and saves screenshots."""
from __future__ import annotations

import os
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="bleed-smoke-"))
os.environ["LOCALAPPDATA"] = str(TMP)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QEvent, QTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from app import theme  # noqa: E402
from app.config import Config  # noqa: E402
from app.fonts import load_fonts  # noqa: E402
from app.paths import ensure_dirs  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402

OUT = ROOT / "screenshots"
OUT.mkdir(exist_ok=True)


def pump(app: QApplication, rounds: int = 12) -> None:
    for _ in range(rounds):
        app.processEvents()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def shot(widget, name: str) -> None:
    widget.repaint()
    pump(QApplication.instance(), 3)
    image = widget.grab()
    path = OUT / name
    image.save(str(path))
    print(f"saved {path} ({image.width()}x{image.height()})")


def main() -> int:
    ensure_dirs()
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    inter = load_fonts()
    if inter:
        theme.set_font_family(inter)
    app.setFont(theme.ui_font(13, 400))
    app.setStyleSheet(theme.build_stylesheet())

    cfg = Config()
    cfg.set("api.demo_mode", True)
    cfg.set("free_tier", True)
    cfg.save()

    try:
        win = MainWindow(cfg, detect=False, start_monitor=False, show_gate=False)
    except Exception:
        traceback.print_exc()
        return 2

    win.resize(1440, 920)
    win.show()
    pump(app, 20)

    win._navigate("dashboard")
    pump(app)
    specs = {
        "gpu": win.dashboard.row_gpu.raw(),
        "ram": win.dashboard.row_ram.raw(),
        "disk": win.dashboard.row_disk.raw(),
    }
    print("this-pc:", specs)
    stuck = [key for key, value in specs.items() if value in ("", "—", "Detecting…")]
    if stuck:
        print(f"WARNING: system snapshot still unresolved: {', '.join(stuck)}")
    shot(win, "01_dashboard.png")

    win._navigate("all")
    pump(app)
    shot(win, "02_library_all.png")

    win.tweaks._set_priority("high")
    pump(app)
    shot(win, "03_library_high.png")
    win.tweaks._set_priority("all")

    win.tweaks._toggle_domain("Network & Ping", True)
    pump(app)
    shot(win, "04_library_network.png")
    win.tweaks._clear_domains()
    pump(app)

    win.tweaks.focus_search("timer")
    pump(app)
    shot(win, "05_library_search.png")
    win.tweaks.focus_search("")
    pump(app)

    win._navigate("cat:gpu")
    pump(app)
    shot(win, "06_category_gpu.png")

    win._navigate("activity")
    pump(app)
    shot(win, "07_activity.png")

    win._navigate("settings")
    pump(app)
    shot(win, "08_settings.png")

    win.activation.present(False)
    pump(app, 25)
    shot(win.activation, "09_activation.png")
    win.activation.dismiss()
    pump(app, 25)

    # second pass at the smaller minimum size to verify responsiveness
    win.resize(1080, 720)
    win._navigate("dashboard")
    pump(app, 20)
    shot(win, "10_dashboard_compact.png")
    win._navigate("all")
    pump(app, 20)
    shot(win, "11_library_compact.png")

    win.close()
    pump(app, 10)
    print("smoke test OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
