"""Optimisation library: live search, impact + domain filters, card grid."""
from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon
from PyQt6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..tweaks_database import CATEGORIES, CATEGORY_BY_ID, TWEAKS
from .common import Panel, rgba
from .icons import icon_for_label
from .tweak_card import TweakCard
from .widgets import SearchField


class PillButton(QPushButton):
    def __init__(self, text: str, accent: str = theme.ACCENT, parent=None):
        # Escaped so domain labels like "FPS & Performance" never show a
        # mnemonic underline (Qt treats & as an accelerator prefix).
        super().__init__(theme.no_mnemonic(text), parent)
        self.accent = accent
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(28)
        self.setStyleSheet(self._style(False))
        self.toggled.connect(self._refresh)

    def _style(self, checked: bool) -> str:
        if checked:
            return (
                f"QPushButton {{ background: {rgba(self.accent, 0.16)};"
                f" border: 1px solid {rgba(self.accent, 0.42)}; border-radius: 14px;"
                f" color: {self.accent}; padding: 4px 12px; font-size: 11px; font-weight: 600; }}"
            )
        return (
            f"QPushButton {{ background: rgba(255,255,255,0.035);"
            f" border: 1px solid rgba(255,255,255,0.08); border-radius: 14px;"
            f" color: {theme.TEXT_DIM}; padding: 4px 12px; font-size: 11px; font-weight: 550; }}"
            f"QPushButton:hover {{ background: rgba(255,255,255,0.075); color: {theme.TEXT}; }}"
        )

    def _refresh(self, checked: bool) -> None:
        self.setStyleSheet(self._style(checked))

    def set_checked_silent(self, checked: bool) -> None:
        self.blockSignals(True)
        self.setChecked(checked)
        self.blockSignals(False)
        self.setStyleSheet(self._style(checked))


class TweaksPage(QWidget):
    apply_requested = pyqtSignal(dict)
    revert_requested = pyqtSignal(dict)
    details_requested = pyqtSignal(dict)
    lock_requested = pyqtSignal(dict)
    preset_requested = pyqtSignal(str)
    category_cleared = pyqtSignal()
    category_action_requested = pyqtSignal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cards: dict[str, TweakCard] = {}
        self._licensed = True
        self._category: str | None = None
        self._priority = "all"
        self._query = ""
        self._domains: set[str] = set()
        self._cols = 2
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(90)
        self._resize_timer.timeout.connect(self._maybe_relayout)

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 20, 26, 0)
        root.setSpacing(12)

        # ---- header ------------------------------------------------------
        header = QHBoxLayout()
        header.setSpacing(10)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.title = QLabel("Optimisation library")
        self.title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 24px; font-weight: 600; letter-spacing: -0.3px;"
        )
        self.subtitle = QLabel(
            f"{len(TWEAKS)} real, reversible tweaks · every change is snapshotted first"
        )
        self.subtitle.setWordWrap(True)
        self.subtitle.setMinimumWidth(0)
        self.subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.subtitle.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 12px;")
        title_col.addWidget(self.title)
        title_col.addWidget(self.subtitle)
        header.addLayout(title_col, 1)

        self.search = SearchField("Search by name, tag or benefit…")
        self.search.setMinimumWidth(300)
        self.search.textChanged.connect(self._apply_filters)
        header.addWidget(self.search, 0, Qt.AlignmentFlag.AlignVCenter)

        safe_btn = QPushButton("Safe preset")
        safe_btn.setProperty("variant", "ghost")
        safe_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        safe_btn.setFixedHeight(36)
        safe_btn.setIcon(QIcon(icon_for_label("shield", theme.SUCCESS, 14)))
        safe_btn.setIconSize(QSize(14, 14))
        safe_btn.clicked.connect(lambda: self.preset_requested.emit("safe"))
        header.addWidget(safe_btn)

        max_btn = QPushButton("Max FPS preset")
        max_btn.setProperty("variant", "primary")
        max_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        max_btn.setFixedHeight(36)
        max_btn.setIcon(QIcon(icon_for_label("rocket", "#0A0B10", 14)))
        max_btn.setIconSize(QSize(14, 14))
        max_btn.clicked.connect(lambda: self.preset_requested.emit("competitive"))
        header.addWidget(max_btn)
        root.addLayout(header)

        # ---- filters -----------------------------------------------------
        filter_panel = Panel(
            fill=QColor(255, 255, 255, 7),
            border=QColor(255, 255, 255, 18),
            radius=13,
        )
        filters = QVBoxLayout(filter_panel)
        filters.setContentsMargins(14, 10, 14, 10)
        filters.setSpacing(7)

        priority_row = QHBoxLayout()
        priority_row.setSpacing(6)
        priority_label = QLabel("Impact")
        priority_label.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600;"
        )
        priority_label.setFixedWidth(58)
        priority_row.addWidget(priority_label)
        self.priority_group = QButtonGroup(self)
        self.priority_group.setExclusive(True)
        self.priority_buttons: dict[str, PillButton] = {}
        for key, label, accent in (
            ("all", "All", theme.ACCENT),
            ("high", "Important", theme.HIGH),
            ("medium", "Medium", theme.MEDIUM),
            ("low", "Less important", theme.LOW),
        ):
            pill = PillButton(label, accent)
            pill.clicked.connect(lambda _=False, k=key: self._set_priority(k))
            self.priority_group.addButton(pill)
            self.priority_buttons[key] = pill
            priority_row.addWidget(pill)
        self.priority_buttons["all"].setChecked(True)
        priority_row.addStretch(1)

        self.scope_chip = PillButton("All tweaks", theme.TEXT_DIM)
        self.scope_chip.clicked.connect(self._clear_category)
        self.scope_chip.hide()
        priority_row.addWidget(self.scope_chip)

        self.category_apply_btn = QPushButton("Apply category")
        self.category_apply_btn.setProperty("variant", "ghost")
        self.category_apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.category_apply_btn.setMinimumHeight(28)
        self.category_apply_btn.hide()
        self.category_apply_btn.clicked.connect(
            lambda: self._emit_category_action("apply")
        )
        priority_row.addWidget(self.category_apply_btn)

        self.category_reset_btn = QPushButton("Reset category")
        self.category_reset_btn.setProperty("variant", "ghost")
        self.category_reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.category_reset_btn.setMinimumHeight(28)
        self.category_reset_btn.hide()
        self.category_reset_btn.clicked.connect(
            lambda: self._emit_category_action("reset")
        )
        priority_row.addWidget(self.category_reset_btn)

        self.results_label = QLabel("")
        self.results_label.setStyleSheet(f"color: {theme.TEXT_FAINT}; font-size: 10px;")
        priority_row.addWidget(self.results_label)
        filters.addLayout(priority_row)

        domain_row = QHBoxLayout()
        domain_row.setSpacing(6)
        domain_label = QLabel("Domain")
        domain_label.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 10px; font-weight: 600;"
        )
        domain_label.setFixedWidth(58)
        domain_row.addWidget(domain_label)
        self.all_domains = PillButton("All domains", theme.TEXT_DIM)
        self.all_domains.setChecked(True)
        self.all_domains.clicked.connect(self._clear_domains)
        domain_row.addWidget(self.all_domains)
        self.domain_buttons: dict[str, PillButton] = {}
        domain_pills: list[PillButton] = []
        seen: set[str] = set()
        for cat in CATEGORIES:
            domain = cat["domain"]
            if domain in seen:
                continue
            seen.add(domain)
            pill = PillButton(domain, cat["color"])
            pill.clicked.connect(lambda checked, d=domain: self._toggle_domain(d, checked))
            self.domain_buttons[domain] = pill
            domain_pills.append(pill)
        # Keep the filter bar responsive: the first row holds the two widest
        # domains, the remaining pills wrap onto a second row. This avoids a
        # giant minimum width that clips filters on 1080p screens.
        for pill in domain_pills[:2]:
            domain_row.addWidget(pill)
        domain_row.addStretch(1)
        filters.addLayout(domain_row)

        if domain_pills[2:]:
            domain_row2 = QHBoxLayout()
            domain_row2.setSpacing(6)
            spacer = QLabel("")
            spacer.setFixedWidth(58)
            domain_row2.addWidget(spacer)
            for pill in domain_pills[2:]:
                domain_row2.addWidget(pill)
            domain_row2.addStretch(1)
            filters.addLayout(domain_row2)
        root.addWidget(filter_panel)

        # ---- scrollable card grid ---------------------------------------
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.grid_widget = QWidget()
        self.grid_widget.setStyleSheet("background: transparent;")
        self.grid = QGridLayout(self.grid_widget)
        self.grid.setContentsMargins(0, 2, 4, 30)
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(16)
        for col in range(3):
            self.grid.setColumnStretch(col, 1)
        self.scroll.setWidget(self.grid_widget)
        root.addWidget(self.scroll, 1)

        self.empty = QLabel(
            "No optimisations match these filters.\nTry a different domain or clear the search."
        )
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet(
            f"color: {theme.TEXT_FAINT}; font-size: 12px; padding: 70px 10px;"
        )
        self.empty.hide()

        # Cards are the most expensive part of the window, and this page is not
        # the landing page, so build them in small batches just after the first
        # frame is on screen. Any call that needs them (navigation, filtering,
        # licence or detection state) finishes the build synchronously.
        self._built = False
        self._built_count = 0
        self._pending_detected: dict[str, tuple[bool | None, bool]] = {}
        self._pending_applied: dict[str, bool] = {}
        QTimer.singleShot(150, self._build_step)

    # -- card construction -------------------------------------------------
    def _make_card(self, tweak: dict) -> None:
        card = TweakCard(tweak, licensed=self._licensed)
        card.apply_requested.connect(self.apply_requested.emit)
        card.revert_requested.connect(self.revert_requested.emit)
        card.details_requested.connect(self.details_requested.emit)
        card.lock_requested.connect(self.lock_requested.emit)
        self.cards[tweak["id"]] = card

    def _finalize_cards(self) -> None:
        self._built = True
        for tid, applied in list(self._pending_applied.items()):
            card = self.cards.get(tid)
            if card is not None:
                card.set_applied(applied)
        for tid, (detected, applied) in list(self._pending_detected.items()):
            card = self.cards.get(tid)
            if card is not None:
                card.set_detected(detected, applied=applied)
        self._pending_applied.clear()
        self._pending_detected.clear()
        self._apply_filters()

    def _build_step(self) -> None:
        """Incremental build: a handful of cards per event-loop tick."""
        if self._built:
            return
        end = min(self._built_count + 8, len(TWEAKS))
        for tweak in TWEAKS[self._built_count:end]:
            self._make_card(tweak)
        self._built_count = end
        if end >= len(TWEAKS):
            self._finalize_cards()
        else:
            QTimer.singleShot(12, self._build_step)

    def _build_cards(self) -> None:
        """Finish the build now (used whenever the page must be complete)."""
        if self._built:
            return
        for tweak in TWEAKS[self._built_count:]:
            self._make_card(tweak)
        self._built_count = len(TWEAKS)
        self._finalize_cards()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self._build_cards()

    # -- filtering ---------------------------------------------------------
    def _set_priority(self, key: str) -> None:
        self._priority = key
        self._apply_filters()

    def _toggle_domain(self, domain: str, checked: bool) -> None:
        if checked:
            self._domains.add(domain)
        else:
            self._domains.discard(domain)
        self._sync_domain_buttons()
        self._apply_filters()

    def _clear_domains(self) -> None:
        self._domains.clear()
        self._sync_domain_buttons()
        self._apply_filters()

    def _sync_domain_buttons(self) -> None:
        self.all_domains.set_checked_silent(not self._domains)
        for domain, pill in self.domain_buttons.items():
            pill.set_checked_silent(domain in self._domains)

    def _clear_category(self) -> None:
        self.set_category(None)
        self.category_cleared.emit()

    def _emit_category_action(self, mode: str) -> None:
        if self._category:
            self.category_action_requested.emit(self._category, mode)

    def set_category(self, category: str | None) -> None:
        self._category = category if category in CATEGORY_BY_ID else None
        if self._category:
            cat = CATEGORY_BY_ID[self._category]
            # scope_chip is a QPushButton: escape & so no mnemonic underline.
            self.scope_chip.setText(theme.no_mnemonic(f"{cat['name']}  ×"))
            self.scope_chip.accent = cat.get("color", theme.ACCENT)
            self.scope_chip.set_checked_silent(True)
            self.scope_chip.show()
            self.category_apply_btn.show()
            self.category_reset_btn.show()
            self.title.setText(cat["name"])
            self.subtitle.setText(cat.get("blurb", ""))
        else:
            self.scope_chip.hide()
            self.category_apply_btn.hide()
            self.category_reset_btn.hide()
            self.title.setText("Optimisation library")
            self.subtitle.setText(
                f"{len(TWEAKS)} real, reversible tweaks · every change is snapshotted first"
            )
        self._apply_filters()

    def focus_search(self, query: str = "") -> None:
        self.search.edit.setText(query)
        self.search.edit.setFocus()
        self.search.edit.setCursorPosition(len(query))

    def _visible_tweaks(self) -> list[dict]:
        query = self.search.text().strip().lower()
        visible: list[dict] = []
        for tweak in TWEAKS:
            if self._category and tweak["category"] != self._category:
                continue
            if self._priority != "all" and tweak["impact"] != self._priority:
                continue
            if self._domains:
                domain = CATEGORY_BY_ID.get(tweak["category"], {}).get("domain", "")
                if domain not in self._domains:
                    continue
            if query:
                haystack = " ".join(
                    [
                        tweak.get("name", ""),
                        tweak.get("summary", ""),
                        tweak.get("benefit", ""),
                        " ".join(tweak.get("tags", [])),
                        CATEGORY_BY_ID.get(tweak["category"], {}).get("name", ""),
                    ]
                ).lower()
                if query not in haystack:
                    continue
            visible.append(tweak)
        return visible

    def _apply_filters(self, *_args) -> None:
        self._query = self.search.text().strip().lower()
        if not self._built:
            self._build_cards()
            return
        visible = self._visible_tweaks()
        total = len(TWEAKS)
        count = len(visible)
        if self._category:
            total = sum(1 for t in TWEAKS if t["category"] == self._category)
        self.results_label.setText(f"Showing {count} of {total}")

        cols = max(1, self._cols)
        wanted = {t["id"] for t in visible}

        # Batch the whole relayout: disable the layout and updates so each
        # addWidget/show does not trigger a full grid pass over every card.
        # Without this, filtering 50 cards costs well over a second.
        self.grid.setEnabled(False)
        self.grid_widget.setUpdatesEnabled(False)
        try:
            while self.grid.count():
                item = self.grid.takeAt(0)
                widget = item.widget()
                if widget is not None and widget is not self.empty:
                    widget.hide()
            self.empty.hide()
            if not visible:
                self.empty.show()
                self.grid.addWidget(self.empty, 0, 0, 1, cols)
            else:
                for index, tweak in enumerate(visible):
                    card = self.cards[tweak["id"]]
                    card.set_highlight(self._query)
                    self.grid.addWidget(card, index // cols, index % cols)
                    card.show()
            for tid, card in self.cards.items():
                if tid not in wanted:
                    card.set_highlight("")
                    card.hide()
        finally:
            self.grid.setEnabled(True)
            self.grid_widget.setUpdatesEnabled(True)
        self.grid.invalidate()
        self.grid_widget.updateGeometry()
        viewport = self.scroll.viewport()
        if viewport is not None:
            viewport.update()

    def _columns_for_width(self) -> int:
        # Never more than two columns: a three-column row of cards can exceed
        # the viewport on smaller windows and clip badges/toggles. Two wide
        # columns always fit inside the visible area.
        width = self.scroll.viewport().width() if self.scroll.viewport() else self.width()
        if width >= 700:
            return 2
        return 1

    def _maybe_relayout(self) -> None:
        cols = self._columns_for_width()
        if cols != self._cols:
            self._cols = cols
            if self._built:
                self._apply_filters()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._resize_timer.start()

    # -- state -------------------------------------------------------------
    def set_license(self, licensed: bool) -> None:
        self._licensed = licensed
        for card in self.cards.values():
            card.set_license(licensed)

    def set_scanning(self, scanning: bool) -> None:
        if scanning:
            self.results_label.setText("Scanning your PC…")
        else:
            self._apply_filters()

    def set_detected(self, tid: str, detected: bool | None, applied: bool = False) -> None:
        self._pending_detected[tid] = (detected, applied)
        card = self.cards.get(tid)
        if not card:
            return
        if detected is None and not applied:
            card.set_applied(self._licensed and False)
            return
        card.set_detected(detected, applied=applied)

    def set_applied(self, tid: str, applied: bool) -> None:
        self._pending_applied[tid] = applied
        card = self.cards.get(tid)
        if card:
            card.set_applied(applied)

    def set_busy(self, tid: str, busy: bool, label: str = "") -> None:
        card = self.cards.get(tid)
        if card:
            card.set_busy(busy, label)

    def set_cards_busy(self, ids: list[str], busy: bool, label: str = "") -> None:
        for tid in ids:
            self.set_busy(tid, busy, label)

    def show_result(self, tid: str, ok: bool, message: str = "") -> None:
        card = self.cards.get(tid)
        if card:
            card.show_result(ok, message)
