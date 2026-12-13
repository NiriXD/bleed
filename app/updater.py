"""Silent GitHub release check on launch (banner shown only if newer)."""
from __future__ import annotations

import json
import urllib.request

from PyQt6.QtCore import QThread, pyqtSignal

from . import __version__

_API = "https://api.github.com/repos/{repo}/releases/latest"


def _parse_version(tag: str) -> tuple[int, ...]:
    digits: list[int] = []
    for part in str(tag or "").lstrip("vV").split("."):
        number = ""
        for char in part:
            if char.isdigit():
                number += char
            else:
                break
        if not number:
            break
        digits.append(int(number))
    return tuple(digits)


def is_newer(tag: str) -> bool:
    try:
        theirs = _parse_version(tag)
        ours = _parse_version(__version__)
    except Exception:
        return False
    return bool(theirs and ours) and theirs > ours


class UpdateCheckJob(QThread):
    result = pyqtSignal(object)  # dict | None

    def __init__(self, repo: str, parent=None):
        super().__init__(parent)
        self.repo = (repo or "").strip().strip("/")

    def run(self) -> None:
        if not self.repo:
            self.result.emit(None)
            return
        try:
            req = urllib.request.Request(
                _API.format(repo=self.repo),
                headers={
                    "User-Agent": "Bleed/1.1",
                    "Accept": "application/vnd.github+json",
                },
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                if resp.status != 200:
                    self.result.emit(None)
                    return
                raw = json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception:
            self.result.emit(None)
            return
        tag = str(raw.get("tag_name", "") or "")
        if not is_newer(tag):
            self.result.emit(None)
            return
        self.result.emit(
            {
                "version": tag,
                "name": str(raw.get("name", "") or tag),
                "url": str(raw.get("html_url", "") or f"https://github.com/{self.repo}/releases"),
                "notes": str(raw.get("body", "") or "")[:300],
            }
        )
