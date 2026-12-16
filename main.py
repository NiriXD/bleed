"""Bleed - application entry point.

Run from source:
    python main.py
"""
from __future__ import annotations

import argparse
import inspect
import logging
import os
import sys
import traceback
from pathlib import Path

from PyQt6.QtCore import Qt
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
from app.system_executor import Executor, is_admin, setup_logging  # noqa: E402
from app.ui.icons import logo_pixmap  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from core.constants import APP_WINDOW_TITLE  # noqa: E402
from core.win32 import (  # noqa: E402
    acquire_single_instance_mutex,
    focus_existing_window,
    release_single_instance_mutex,
    relaunch_as_admin,
    set_high_dpi_awareness,
)


def _display_version() -> str:
    """Short version shown in the title bar (v1.1)."""
    return ".".join(str(__version__).split(".")[:2])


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
                f"{APP_NAME} - unexpected error",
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
    parser.add_argument("--silent-boost", action="store_true", help="Apply the beginner preset without launching the GUI.")
    parser.add_argument("--revert-all", action="store_true", help="Revert all applied tweaks without launching the GUI.")
    parser.add_argument("--export-specs", action="store_true", help="Export hardware specs and exit.")
    parser.add_argument("--tray", action="store_true", help="Start minimized to tray mode.")
    parser.add_argument("--elevate", action="store_true", help="Relaunch Bleed as administrator.")
    return parser.parse_args(argv)


def _set_qt_high_dpi_attributes() -> None:
    # Qt 6 handles DPI well by default; set attributes only when available.
    for name in ("AA_EnableHighDpiScaling", "AA_UseHighDpiPixmaps"):
        attr = getattr(Qt.ApplicationAttribute, name, None)
        if attr is None:
            continue
        try:
            QApplication.setAttribute(attr, True)
        except Exception:
            pass


def _export_specs() -> int:
    from core.hardware import snapshot

    snap = snapshot()
    lines = snap.to_spec_lines()
    text = "\n".join(lines) + "\n"
    try:
        sys.stdout.write(text)
    except Exception:
        pass
    try:
        from app.paths import data_dir

        out_dir = data_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "specs.txt").write_text(text, encoding="utf-8")
    except Exception as exc:
        logging.getLogger("bleed.main").error("Failed to write specs.txt: %s", exc)
        return 1
    return 0


def _run_headless(action: str) -> int:
    """Run a tweak action without GUI. Returns process exit code."""
    log = logging.getLogger("bleed.main")
    cfg = Config()
    executor = Executor(cfg)

    if action == "revert-all":
        if not is_admin():
            log.error("Revert-all requires administrator rights.")
            print("Administrator rights are required for --revert-all.", file=sys.stderr)
            return 2
        result = executor.revert_all(lambda msg: log.info("%s", msg))
        if result.ok:
            print(result.message)
            return 0
        log.error("Revert-all failed: %s", result.message)
        print(result.message, file=sys.stderr)
        return 1

    if action == "silent-boost":
        if not is_admin():
            log.error("Silent boost requires administrator rights.")
            print("Administrator rights are required for --silent-boost.", file=sys.stderr)
            return 2
        from app.tweaks_database import PRESETS

        preset = PRESETS.get("beginner") or PRESETS.get("safe")
        if not preset:
            log.error("No preset available for silent boost.")
            print("No preset available for --silent-boost.", file=sys.stderr)
            return 1
        result = executor.apply_preset(
            preset.get("name", "Silent Boost"),
            list(preset.get("ids", [])),
            emit=lambda msg: log.info("%s", msg),
            progress=lambda i, t, s: log.info("[%s/%s] %s", i, t, s),
        )
        if result.ok:
            print(result.message)
            return 0
        log.error("Silent boost failed: %s", result.message)
        print(result.message, file=sys.stderr)
        return 1

    log.error("Unknown headless action: %s", action)
    print(f"Unknown action: {action}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))

    ensure_dirs()
    setup_logging()
    log = logging.getLogger("bleed.main")
    _install_excepthook()

    if args.elevate:
        if is_admin():
            log.info("Already running as administrator.")
            return 0
        ok = relaunch_as_admin(sys.argv[1:])
        if not ok:
            log.error("Elevation request was not started.")
            print("Could not request administrator elevation.", file=sys.stderr)
            return 1
        return 0

    if args.export_specs:
        return _export_specs()

    if args.revert_all:
        return _run_headless("revert-all")
    if args.silent_boost:
        return _run_headless("silent-boost")

    set_high_dpi_awareness()

    got_mutex = acquire_single_instance_mutex()
    if not got_mutex:
        focus_existing_window(APP_WINDOW_TITLE)
        return 0

    try:
        _set_qt_high_dpi_attributes()
        qt_args = [sys.argv[0]] if argv is not None and sys.argv else sys.argv[:1]
        app = QApplication(qt_args)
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

        admin = is_admin()
        if not admin:
            log.info("Running without administrator rights (limited mode).")
        else:
            log.info("Running with administrator rights.")

        log.info("Starting %s v%s (data: %s)", APP_NAME, _display_version(), data_dir())

        window_kwargs = {
            "detect": not args.no_detect,
            "start_monitor": not args.no_monitor,
            "show_gate": not args.no_gate,
            "limited_mode": not admin,
        }
        try:
            sig = inspect.signature(MainWindow.__init__)
            accepted = set(sig.parameters)
            for name, enabled in (
                ("tray_mode", True),
                ("start_minimized", args.minimized or args.tray),
            ):
                if name not in accepted:
                    window_kwargs.pop(name, None)
                else:
                    window_kwargs[name] = enabled
            if "limited_mode" not in accepted:
                window_kwargs.pop("limited_mode", None)
        except Exception:
            window_kwargs.pop("limited_mode", None)

        window = MainWindow(cfg, **window_kwargs)
        if not hasattr(window, "limited_mode"):
            try:
                setattr(window, "limited_mode", not admin)
            except Exception:
                pass
        if args.minimized or args.tray:
            if hasattr(window, "showMinimized"):
                window.showMinimized()
            else:
                window.show()
        else:
            window.show()
        return app.exec()
    finally:
        release_single_instance_mutex()


if __name__ == "__main__":
    raise SystemExit(main())
