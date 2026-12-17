"""Qt worker tracking and safe UI callback helpers."""

from __future__ import annotations

from typing import Any, Callable

try:
    from PyQt6 import sip as _sip  # type: ignore
except Exception:
    try:
        from PyQt6 import QtCore as _QtCore  # type: ignore

        _sip = getattr(_QtCore, "sip", None)
    except Exception:
        _sip = None


def _is_deleted(widget: Any) -> bool:
    if widget is None:
        return True
    if _sip is None:
        return False
    try:
        return bool(_sip.isdeleted(widget))
    except Exception:
        return False


def safe_call(widget: Any, callback: Callable[..., Any], *args: Any, **kwargs: Any) -> bool:
    """Call a Qt callback only if the target widget/object is still alive."""
    try:
        if _is_deleted(widget):
            return False
        callback(*args, **kwargs)
        return True
    except RuntimeError:
        return False
    except Exception:
        # Caller owns error handling; we only guarantee no hard Qt deleted crash.
        return False


class WorkerRegistry:
    """Track active Qt workers and provide best-effort graceful shutdown."""

    def __init__(self) -> None:
        self._active_workers: set[int] = set()
        self._refs: dict[int, object] = {}

    def track(self, worker: Any) -> Any:
        if worker is None:
            return worker
        wid = id(worker)
        self._active_workers.add(wid)
        self._refs[wid] = worker

        # Auto-untrack on common Qt lifecycle signals.
        for signal_name in ("finished", "destroyed"):
            signal = getattr(worker, signal_name, None)
            if signal is None or not hasattr(signal, "connect"):
                continue
            try:
                if signal_name == "finished":
                    signal.connect(lambda *_args, w=worker: self.untrack(w))
                else:
                    signal.connect(lambda *_args, w=worker: self.untrack(w))
            except Exception:
                pass
        return worker

    def untrack(self, worker: Any) -> None:
        if worker is None:
            return
        wid = id(worker)
        self._active_workers.discard(wid)
        self._refs.pop(wid, None)

    def shutdown(self, timeout_ms: int = 2000) -> None:
        """Request graceful stop/interruption; never force-terminate threads."""
        workers = list(self._refs.values())
        for worker in workers:
            # Prefer cooperative cancellation APIs.
            for method_name in ("requestInterruption", "stop", "cancel", "quit"):
                method = getattr(worker, method_name, None)
                if callable(method):
                    try:
                        method()
                    except Exception:
                        pass

            # QThread-like objects: request interruption then quit event loop.
            try:
                if hasattr(worker, "isRunning") and callable(worker.isRunning) and worker.isRunning():
                    quit_method = getattr(worker, "quit", None)
                    if callable(quit_method):
                        quit_method()
            except Exception:
                pass

        # Best-effort wait without killing threads.
        for worker in workers:
            wait = getattr(worker, "wait", None)
            if callable(wait):
                try:
                    wait(timeout_ms)
                except TypeError:
                    try:
                        wait()
                    except Exception:
                        pass
                except Exception:
                    pass
            self.untrack(worker)

    def active_count(self) -> int:
        return len(self._active_workers)
