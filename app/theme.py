"""Bleed visual language: palette, typography and the global stylesheet."""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
BG = "#07070A"
BG_SOFT = "#0D0D12"
PANEL = "#121216"
PANEL_HOVER = "#18181D"
GLASS = "#111117"
BORDER = "#22222E"
BORDER_STRONG = "#343446"

TEXT = "#ECECEF"
TEXT_DIM = "#A2A2AC"
TEXT_FAINT = "#6C6C78"

ACCENT = "#E11D48"
ACCENT_HOVER = "#FB7185"
ACCENT_2 = ACCENT_HOVER
ACCENT_SOFT = "rgba(225, 29, 72, 0.14)"
ACCENT_LINE = "rgba(225, 29, 72, 0.45)"

SUCCESS = "#10B981"
WARNING = "#E0A33F"
DANGER = "#E11D48"
INFO = "#5A8FD0"

HIGH = "#E11D48"
MEDIUM = "#E0A33F"
LOW = "#10B981"

CATEGORY_COLORS = {
    "cpu": "#E11D48",
    "gpu": "#E0902F",
    "memory": "#10B981",
    "input": "#B57BC9",
    "network": "#3F8FD6",
    "debloat": "#D9694F",
}

PRIORITY_COLORS = {"high": HIGH, "medium": MEDIUM, "low": LOW}
PRIORITY_LABELS = {"high": "High impact", "medium": "Medium", "low": "Low impact"}

FONT_MONO = '"Cascadia Mono", "Consolas", monospace'

# The UI family is bundled as OTFs inside the app (see app/fonts.py) and
# registered at startup. Until it loads, or if the bundle is missing, we fall
# back to the system Segoe UI Variable / Segoe UI so the app never renders in a
# generic face.
_FONT_FAMILY = "Segoe UI Variable"

RADIUS = 11


def set_font_family(family: str | None) -> None:
    """Activate a registered UI family (e.g. the bundled Inter)."""
    global _FONT_FAMILY
    if family and family.strip():
        _FONT_FAMILY = family.strip()


def active_font() -> str:
    return _FONT_FAMILY


def no_mnemonic(text: str) -> str:
    """Escape & so Qt never renders a mnemonic underline in a label/button."""
    return str(text).replace("&", "&&")


def ui_font(
    pixel_size: int = 13,
    weight: int = 400,
    family: str | None = None,
    letter_spacing: float = 0.0,
):
    """Return a crisp font at an exact pixel size (whole pixels, no fractions)."""
    from PyQt6.QtGui import QFont

    f = QFont(family or active_font())
    f.setPixelSize(max(8, int(pixel_size)))
    f.setWeight(QFont.Weight(int(weight)))
    if letter_spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, float(letter_spacing))
    return f


def build_stylesheet() -> str:
    font_stack = f'"{active_font()}", "Segoe UI Variable", "Inter", "Segoe UI", sans-serif'
    return f"""
    * {{
        font-family: {font_stack};
        color: {TEXT};
    }}
    QWidget {{
        background: transparent;
        font-size: 13px;
    }}
    QToolTip {{
        background: #17171B;
        color: {TEXT};
        border: 1px solid {BORDER_STRONG};
        border-radius: 7px;
        padding: 6px 9px;
        font-size: 12px;
    }}

    /* -- text roles ------------------------------------------------------ */
    QLabel[role="title"] {{ font-size: 25px; font-weight: 600; letter-spacing: -0.3px; }}
    QLabel[role="subtitle"] {{ color: {TEXT_DIM}; font-size: 13px; }}
    QLabel[role="section"] {{ font-size: 15px; font-weight: 600; }}
    QLabel[role="muted"] {{ color: {TEXT_DIM}; }}
    QLabel[role="faint"] {{ color: {TEXT_FAINT}; font-size: 12px; }}
    QLabel[role="mono"] {{ font-family: {FONT_MONO}; }}
    QLabel[role="pill"] {{
        background: #17171B;
        border: 1px solid {BORDER};
        border-radius: 7px;
        padding: 3px 9px;
        color: {TEXT_DIM};
        font-size: 11px;
    }}

    /* -- inputs ---------------------------------------------------------- */
    QLineEdit {{
        background: #141418;
        border: 1px solid {BORDER};
        border-radius: 9px;
        padding: 9px 12px;
        selection-background-color: {ACCENT};
        selection-color: #0B0B0D;
        font-size: 13px;
        outline: 0;
    }}
    QLineEdit:hover {{ border-color: {BORDER_STRONG}; }}
    QLineEdit:focus {{ border: 1px solid {ACCENT}; background: #17171B; outline: 0; }}
    QLineEdit[role="search"] {{
        padding-left: 38px;
        background: #141418;
        border-radius: 10px;
    }}
    QLineEdit::placeholder {{ color: {TEXT_FAINT}; }}
    QPlainTextEdit {{
        background: #0D0D10;
        border: 1px solid {BORDER};
        border-radius: 10px;
        padding: 10px;
        font-family: {FONT_MONO};
        font-size: 12px;
        color: #C6C6CE;
        selection-background-color: {ACCENT};
        outline: 0;
    }}
    QComboBox {{
        background: #141418;
        border: 1px solid {BORDER};
        border-radius: 9px;
        padding: 8px 12px;
        outline: 0;
    }}
    QComboBox QAbstractItemView {{
        background: #17171B;
        border: 1px solid {BORDER_STRONG};
        border-radius: 7px;
        selection-background-color: {ACCENT_SOFT};
        padding: 4px;
        outline: 0;
    }}

    /* -- buttons --------------------------------------------------------- */
    QPushButton {{
        background: #1A1A1F;
        border: 1px solid {BORDER};
        border-radius: 9px;
        padding: 8px 14px;
        font-weight: 500;
        font-size: 13px;
        color: {TEXT};
        outline: 0;
    }}
    QPushButton:hover {{ background: #222228; border-color: {BORDER_STRONG}; }}
    QPushButton:pressed {{ background: #26262D; }}
    QPushButton:disabled {{ color: {TEXT_FAINT}; background: #121216; border-color: #1A1A20; }}
    QPushButton:focus, QPushButton:focus-visible {{
        border: 1px solid {ACCENT};
        outline: 0;
    }}

    QPushButton[variant="primary"] {{
        background: {ACCENT};
        border: 1px solid {ACCENT};
        color: #FFFFFF;
        font-weight: 600;
    }}
    QPushButton[variant="primary"]:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
    QPushButton[variant="primary"]:pressed {{ background: #BE123C; border-color: #BE123C; }}
    QPushButton[variant="danger"] {{
        background: rgba(225, 29, 72, 0.10);
        border: 1px solid rgba(225, 29, 72, 0.30);
        color: #F08A8E;
    }}
    QPushButton[variant="danger"]:hover {{ background: rgba(225, 29, 72, 0.18); }}
    QPushButton[variant="ghost"] {{
        background: transparent;
        border: 1px solid {BORDER};
        color: {TEXT_DIM};
    }}
    QPushButton[variant="ghost"]:hover {{ color: {TEXT}; border-color: {BORDER_STRONG}; }}
    QPushButton[variant="link"] {{
        background: transparent;
        border: none;
        color: {TEXT_DIM};
        padding: 2px 4px;
        font-size: 12px;
    }}
    QPushButton[variant="link"]:hover {{ color: {ACCENT}; }}
    QPushButton[variant="pill"] {{
        background: #17171B;
        border: 1px solid {BORDER};
        border-radius: 8px;
        padding: 6px 13px;
        font-size: 12px;
        color: {TEXT_DIM};
        font-weight: 500;
    }}
    QPushButton[variant="pill"]:hover {{ color: {TEXT}; background: #1E1E24; }}
    QPushButton[variant="pill"]:checked {{
        background: {ACCENT_SOFT};
        border-color: {ACCENT_LINE};
        color: #F2B7B9;
    }}

    QToolButton {{
        outline: 0;
    }}
    QToolButton:focus, QToolButton:focus-visible {{
        border: 1px solid {ACCENT};
        outline: 0;
    }}

    /* -- containers ------------------------------------------------------ */
    QScrollArea {{ background: transparent; border: none; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 4px 1px 4px 1px;
    }}
    QScrollBar::handle:vertical {{
        background: rgba(255,255,255,0.12);
        border-radius: 4px;
        min-height: 36px;
    }}
    QScrollBar::handle:vertical:hover {{ background: rgba(255,255,255,0.22); }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
    QScrollBar:horizontal {{ height: 0; }}

    QListWidget, QTreeWidget, QTableView {{
        background: #111117;
        border: 1px solid {BORDER};
        border-radius: 8px;
        outline: 0;
    }}
    QListWidget:focus, QListWidget:focus-visible,
    QTreeWidget:focus, QTreeWidget:focus-visible,
    QTableView:focus, QTableView:focus-visible {{
        border: 1px solid {ACCENT};
        outline: 0;
    }}

    /* -- dialogs / menus ------------------------------------------------- */
    QDialog {{ background: #0E0E11; }}
    QMenu {{
        background: #17171B;
        border: 1px solid {BORDER_STRONG};
        border-radius: 8px;
        padding: 5px;
    }}
    QMenu::item {{ padding: 7px 18px; border-radius: 5px; }}
    QMenu::item:selected {{ background: {ACCENT_SOFT}; }}
    QMessageBox {{ background: #0E0E11; }}
    QCheckBox {{ spacing: 9px; color: {TEXT_DIM}; }}
    QCheckBox::indicator {{
        width: 17px; height: 17px; border-radius: 4px;
        border: 1px solid {BORDER_STRONG}; background: #141418;
    }}
    QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

    QProgressBar {{
        background: rgba(255,255,255,0.06);
        border: none;
        border-radius: 4px;
        min-height: 8px;
        max-height: 8px;
    }}
    QProgressBar::chunk {{
        background: {ACCENT};
        border-radius: 4px;
    }}

    QSplitter::handle {{ background: transparent; }}
    """
