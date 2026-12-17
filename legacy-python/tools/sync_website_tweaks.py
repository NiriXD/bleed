"""Inject the desktop app's exact tweak list into website/index.html.

Keeps the "Inspect All 50 Tweaks" explorer in sync with app/tweaks_database.py
— the website pulls from the same data the app uses.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.tweaks_database import TWEAKS  # noqa: E402

INDEX = ROOT / "website" / "index.html"


def _js_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def build_array() -> str:
    rows = []
    for tweak in TWEAKS:
        rows.append(
            "{"
            f"name:{_js_str(tweak['name'])},"
            f"cat:{_js_str(tweak['category'])},"
            f"impact:{_js_str(tweak['impact'])},"
            f"tags:{json.dumps(tweak.get('tags', []))},"
            f"desc:{_js_str(tweak['summary'])}"
            "}"
        )
    return "const TWEAKS = [\n  " + ",\n  ".join(rows) + "\n];"


def main() -> int:
    html = INDEX.read_text(encoding="utf-8")
    new_array = build_array()
    pattern = re.compile(r"const TWEAKS = \[[^\]]*\];", re.S)
    if not pattern.search(html):
        print("ERROR: placeholder not found")
        return 1
    html = pattern.sub(new_array, html)
    INDEX.write_text(html, encoding="utf-8")
    count = len(TWEAKS)
    print(f"website tweaks synced: {count} entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
