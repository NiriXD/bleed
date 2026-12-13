"""Bleed — application entry point.

Run from source:
    python main.py

The app is designed to be packaged with PyInstaller (see build.ps1 / README).
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import traceback
from pathlib import Path

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QMessageBox

# Make imports work when launched from any working directory.
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import APP_NAME, __version__, theme  # noqa: E402
from app.config import Config  # noqa: E402
from app.fonts import load_fonts  # noqa: E402
from app.paths import data_dir, ensure_dirs, log_path  # noqa: E402
from app.system_executor import setup_logging  # noqa: E402
from app.ui.icons import logo_pixmap  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402


def _install_excepthook() -> None:
    log = logging.getLogger("bleed")

    def hook(exc_type, exc, tb):  # noqa: ANN001
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log.error("Unhandled exception:\n%s", text)
        try:
            if QApplication.instance() is None:
                return
            QMessageBox.critical(
                None,
                f"{APP_NAME} — unexpected error",
                "Bleed hit an unexpected error and may be unstable.\n\n"
                f"{exc_type.__name__}: {exc}\n\n"
                f"Details were written to:\n{log_path()}",
            )
        except Exception:
            pass

    sys.excepthook = hook


def _standard_icon() -> QIcon:
    """Multi-resolution icon built from the painted logo (no asset files needed)."""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(logo_pixmap(size, 1.0))
    return icon


def _write_icon(path: Path) -> bool:
    """Write a 256px PNG of the logo (used by build tooling if present)."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        pm = logo_pixmap(256, 1.0)
        return pm.save(str(path), "PNG")
    except Exception:
        return False


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="bleed", add_help=True)
    parser.add_argument("--no-detect", action="store_true", help="Skip the startup system scan.")
    parser.add_argument("--no-monitor", action="store_true", help="Do not start live CPU/RAM/GPU meters.")
    parser.add_argument("--no-gate", action="store_true", help="Do not show the activation gate at launch.")
    parser.add_argument("--minimized", action="store_true", help="Start minimized to the taskbar.")
    parser.add_argument("--reset-config", action="store_true", help="Reset config.json to defaults before launch.")
    parser.add_argument("--make-icon", metavar="PATH", help="Write the app logo as a PNG and exit.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))

    ensure_dirs()
    setup_logging()
    log = logging.getLogger("bleed.main")
    _install_excepthook()

    # Qt 6 already opts into per-monitor-v2 DPI awareness. Calling the Win32
    # API ourselves makes Qt's own call fail ("Access is denied") and prints a
    # qpa.window warning at startup, so we deliberately leave it to Qt.

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("Bleed")
    app.setStyle("Fusion")

    # Register the bundled Inter faces (shipped inside the executable) so the
    # whole UI renders in Inter without the user installing anything. Falls
    # back to Segoe UI if the bundle is missing.
    inter_family = load_fonts()
    if inter_family:
        theme.set_font_family(inter_family)

    app.setFont(theme.ui_font(13, 400))
    app.setWindowIcon(_standard_icon())
    app.setStyleSheet(theme.build_stylesheet())

    # QPixmap rendering needs a live QGuiApplication, so the icon tool runs
    # after Qt has been initialised.
    if args.make_icon:
        ok = _write_icon(Path(args.make_icon))
        print(f"icon written: {args.make_icon}" if ok else "icon could not be written")
        return 0 if ok else 1

    cfg = Config()
    if args.reset_config:
        from app.config import DEFAULT_CONFIG
        import copy

        cfg.data = copy.deepcopy(DEFAULT_CONFIG)
        cfg.save()
        log.info("Configuration reset to defaults")

    log.info("Starting %s v%s (data: %s)", APP_NAME, __version__, data_dir())

    window = MainWindow(
        cfg,
        detect=not args.no_detect,
        start_monitor=not args.no_monitor,
        show_gate=not args.no_gate,
    )
    if args.minimized:
        window.showMinimized()
        return app.exec()

    # No window-opacity intro: animating windowOpacity makes Windows treat the
    # top-level as a layered window, and layered windows cannot use ClearType.
    # The whole UI is built and sized before show(), so it maps fully painted.
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
