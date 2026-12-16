from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(r"C:\Users\Niri\Desktop\coider\bleed_optimizer")
sys.path.insert(0, str(ROOT))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="bleed-shots-")
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="bleed-shots-roam-")
os.environ.pop("QT_QPA_PLATFORM", None)

from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QFont  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from app import theme  # noqa: E402
from app.config import Config  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402

OUT = ROOT / "screenshots"
OUT.mkdir(exist_ok=True)


def pump(app, n=15):
    for _ in range(n):
        app.processEvents()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def shot(win, name):
    win.repaint()
    pump(QApplication.instance(), 4)
    pm = win.grab()
    pm.save(str(OUT / name), "PNG")
    print("saved", name, pm.width(), pm.height())


def main():
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(theme.build_stylesheet())
    cfg = Config()
    cfg.set("api.demo_mode", True)
    cfg.set("free_tier", True)

    win = MainWindow(cfg, detect=False, start_monitor=False, show_gate=False)
    win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    win.resize(1440, 920)
    win.show()
    pump(app, 25)

    win._navigate("dashboard")
    pump(app)
    shot(win, "12_dashboard_real.png")

    win._navigate("all")
    pump(app)
    shot(win, "13_library_real.png")

    win._navigate("activity")
    pump(app)
    shot(win, "14_activity_real.png")

    win._navigate("settings")
    pump(app)
    shot(win, "15_settings_real.png")

    win.activation.present(False)
    pump(app, 25)
    shot(win.activation, "16_activation_real.png")
    win.activation.dismiss()
    pump(app, 20)

    win.resize(1080, 720)
    win._navigate("dashboard")
    pump(app, 20)
    shot(win, "17_dashboard_compact_real.png")
    win._navigate("all")
    pump(app, 20)
    shot(win, "18_library_compact_real.png")

    # Measure real font layout widths
    for page, label in ((win.dashboard, "dashboard"), (win.activity, "activity"), (win.settings, "settings"), (win.tweaks, "tweaks")):
        win.stack.setCurrentWidget(page)
        pump(app, 10)
        if hasattr(page, "scroll"):
            vp = page.scroll.viewport()
            body = getattr(page, "body", None)
            print(label, "viewport", vp.width(), "body", body.width() if body else "-", "vscroll", page.scroll.verticalScrollBar().maximum())
        else:
            print(label, "page", page.width(), page.height(), "min", page.minimumSizeHint().width())

    win.close()
    pump(app)


if __name__ == "__main__":
    main()
