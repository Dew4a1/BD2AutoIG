"""预期结果设置：达标阈值与常驻服装的 wanted 状态。"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .collection import ELEMENT_LABELS, ELEMENTS
from .collection_page import CARD_ICON, PLUS_FILTERS, CostumeCardFrame, FixedIcon, FlowHost, FlowLayout
from .dialogs import ask_confirm, show_alert
from .config import load_config, save_config
from .spin_box import NumberEdit
from .icon_image import costume_pixmap
from .wanted import (
    WANT_ACCEPT,
    WANT_LABELS,
    WANT_REJECT,
    WANT_STAR,
    load_wanted,
    resident_costumes,
    resolve_wanted,
    save_wanted,
)

WANTED_PLUS_FILTERS = PLUS_FILTERS + (("lt5", "未满+5"),)
SORT_OPTIONS = (("default", "默认"), ("plus", "加值"))


def _sort_dir_icon(ascending: bool, size: int = 16, color: str = "#eceef2") -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    scale = size / 16.0
    painter.scale(scale, scale)
    pen = QPen(QColor(color), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setPen(pen)

    # 左侧箭头（正序向上，反序向下）
    arrow = QPainterPath()
    arrow.moveTo(4.5, 3.0)
    arrow.lineTo(4.5, 13.0)
    if ascending:
        arrow.moveTo(2.0, 5.5)
        arrow.lineTo(4.5, 3.0)
        arrow.lineTo(7.0, 5.5)
    else:
        arrow.moveTo(2.0, 10.5)
        arrow.lineTo(4.5, 13.0)
        arrow.lineTo(7.0, 10.5)
    painter.drawPath(arrow)

    # 右侧阶梯横线（正序上短下长，反序上长下短）
    widths = (2.5, 4.2, 6.0) if ascending else (6.0, 4.2, 2.5)
    for y, width in zip((4.0, 8.0, 12.0), widths):
        painter.drawLine(8.5, y, 8.5 + width, y)

    painter.end()
    return QIcon(pixmap)


class WantedCard(CostumeCardFrame):
    def __init__(
        self,
        costume,
        status: str,
        parent: QWidget | None = None,
        mode: str = "view",
        selected: bool = False,
    ) -> None:
        super().__init__(parent)
        self.costume = costume
        self.status = status
        self.mode = mode
        if mode in {"single", "batch"}:
            self.setCursor(Qt.PointingHandCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 8)
        layout.setSpacing(4)
        character = QLabel(costume.character_label())
        character.setObjectName("CostumeCharacter")
        character.setAlignment(Qt.AlignCenter)
        character.setWordWrap(True)
        character.setContentsMargins(4, 0, 4, 0)
        layout.addWidget(character)
        wrap = QWidget()
        wrap.setFixedSize(CARD_ICON, CARD_ICON)
        icon = FixedIcon(wrap)
        icon.setGeometry(0, 0, CARD_ICON, CARD_ICON)
        pixmap = costume_pixmap(costume.element, costume.id, costume.plus, size=CARD_ICON)
        if pixmap is None:
            icon.setText("无图")
        else:
            icon.setPixmap(pixmap)
        self.mask = QLabel(wrap)
        self.mask.setObjectName("WantedMask")
        self.mask.setGeometry(0, 0, CARD_ICON, CARD_ICON)
        self.mask.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.mask.setVisible(selected)
        self.badge = QLabel(WANT_LABELS[status], wrap)
        self.badge.setObjectName("WantedBadge")
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.setGeometry(CARD_ICON - 26, CARD_ICON - 26, 22, 22)
        self.badge.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.badge.setVisible(mode != "view")
        layout.addWidget(wrap, alignment=Qt.AlignHCenter)
        name = QLabel(costume.costume_label())
        name.setObjectName("CostumeName")
        name.setAlignment(Qt.AlignCenter)
        name.setWordWrap(True)
        name.setContentsMargins(4, 0, 4, 0)
        layout.addWidget(name)

    def set_selected(self, selected: bool) -> None:
        self.mask.setVisible(selected)

    def set_status(self, status: str) -> None:
        self.status = status
        self.badge.setText(WANT_LABELS[status])

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.mode == "batch":
            dialog = self.window()
            if isinstance(dialog, WantedDialog):
                dialog.toggle_select(self)
            return
        if event.button() == Qt.LeftButton and self.mode == "single":
            self._cycle()
            return
        super().mousePressEvent(event)

    def _cycle(self) -> None:
        order = (WANT_REJECT, WANT_ACCEPT, WANT_STAR)
        status = order[(order.index(self.status) + 1) % len(order)]
        dialog = self.window()
        if isinstance(dialog, WantedDialog):
            dialog.update_status(self.costume, status)
        self.set_status(status)


class WantedDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("预期结果设置")
        self.resize(960, 680)
        self.cfg = load_config()
        self.mapping = load_wanted()
        self.costumes = [item for item in resident_costumes() if item.stars >= 5]
        self._default_order = {item.key: idx for idx, item in enumerate(self.costumes)}
        self.mode = "view"
        self.edit_kind = "single"
        self.selected_keys: set[str] = set()
        self.pending: dict[str, str] = {}
        self.element_filter = "all"
        self.plus_filter = "all"
        sort_by = self.cfg.get("wanted_sort_by", "default")
        self.sort_by = sort_by if sort_by in {"default", "plus"} else "default"
        self.sort_asc = bool(self.cfg.get("wanted_sort_asc", True))

        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.addTab(self._build_expected_page(), "预期结果")
        tabs.addTab(self._build_wanted_page(), "服装需求度")
        layout.addWidget(tabs)
        legend = QLabel("⭐：非常想要    ⭕：可以接受    ❌：不想要")
        legend.setObjectName("Muted")
        layout.addWidget(legend)
        self.reload()

    def _build_expected_page(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(24, 24, 16, 16)
        box.setSpacing(0)
        hint = QLabel("至少勾选并设置一种预期结果才能生效；同时勾选多项，满足任意一项即算作达成预期。")
        hint.setObjectName("ExpectedHint")
        box.addWidget(hint)
        box.addSpacing(24)
        block = QWidget()
        block.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        inner = QVBoxLayout(block)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(10)
        any_spin = self._spin("want_any_min", 0, 10, 6)
        inner.addWidget(self._formula_row(
            "want_any_enabled",
            [self._formula_label("⭐+⭕+❌ ≥"), any_spin],
            [any_spin],
            "任意5星服装总数达到指定数量",
        ))
        ok_spin = self._spin("want_ok_min", 0, 10, 4)
        inner.addWidget(self._formula_row(
            "want_ok_enabled",
            [self._formula_label("⭐+⭕ ≥"), ok_spin],
            [ok_spin],
            "需要的5星服装总数达到指定数量",
        ))
        star_spin = self._spin("want_star_min", 0, 10, 1)
        star_ok_spin = self._spin("want_star_ok_min", 0, 10, 2)
        inner.addWidget(self._formula_row(
            "want_star_enabled",
            [
                self._formula_label("⭐+⭕ ≥"),
                star_ok_spin,
                self._formula_label("&& ⭐ ≥"),
                star_spin,
            ],
            [star_spin, star_ok_spin],
            "需要的5星服装数量以及其中非常想要的5星服装数量均达到指定数量",
        ))
        box.addWidget(block, alignment=Qt.AlignLeft)
        box.addStretch()
        return page

    def _build_wanted_page(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(12, 12, 12, 12)
        box.setSpacing(8)
        toolbar = QHBoxLayout()
        title = QLabel("只列出常驻 5 星。未设置时默认 ❌。")
        title.setObjectName("Muted")
        title.setWordWrap(True)
        toolbar.addWidget(title, stretch=1)
        self.edit_btn = QPushButton("编辑")
        self.edit_btn.setObjectName("Chip")
        self.edit_btn.clicked.connect(self._enter_edit)
        self.single_btn = QPushButton("逐个编辑")
        self.single_btn.setObjectName("Chip")
        self.single_btn.setCheckable(True)
        self.single_btn.clicked.connect(lambda: self._set_edit_kind("single"))
        self.batch_btn = QPushButton("批量编辑")
        self.batch_btn.setObjectName("Chip")
        self.batch_btn.setCheckable(True)
        self.batch_btn.clicked.connect(lambda: self._set_edit_kind("batch"))
        self.done_btn = QPushButton("保存")
        self.done_btn.setObjectName("Chip")
        self.done_btn.clicked.connect(self._save_edits)
        toolbar.addWidget(self.edit_btn)
        toolbar.addWidget(self.single_btn)
        toolbar.addWidget(self.batch_btn)
        toolbar.addWidget(self.done_btn)
        box.addLayout(toolbar)
        self.filter_panel = QWidget()
        filter_box = QVBoxLayout(self.filter_panel)
        filter_box.setContentsMargins(0, 0, 0, 0)
        filter_box.setSpacing(8)
        filter_box.addLayout(self._filter_row("属性", self._element_filters()))
        filter_box.addLayout(self._filter_row("加值", self._plus_filters()))
        box.addWidget(self.filter_panel)
        box.addLayout(self._filter_row("排序", self._sort_controls()))
        self.batch_bar = QWidget()
        batch_row = QHBoxLayout(self.batch_bar)
        batch_row.setContentsMargins(0, 0, 0, 0)
        batch_row.setSpacing(8)
        self.select_all_btn = QPushButton("全选")
        self.select_all_btn.setObjectName("Chip")
        self.select_all_btn.clicked.connect(self._select_visible)
        batch_row.addWidget(self.select_all_btn)
        self.clear_all_btn = QPushButton("取消全选")
        self.clear_all_btn.setObjectName("Chip")
        self.clear_all_btn.clicked.connect(self._deselect_visible)
        batch_row.addWidget(self.clear_all_btn)
        self.batch_count = QLabel("已选 0")
        self.batch_count.setObjectName("Muted")
        batch_row.addWidget(self.batch_count)
        batch_row.addStretch()
        self.batch_status_buttons: dict[str, QPushButton] = {}
        for key, label in WANT_LABELS.items():
            button = QPushButton(label)
            button.setObjectName("Chip")
            button.clicked.connect(lambda _checked=False, value=key: self._preview_batch(value))
            self.batch_status_buttons[key] = button
            batch_row.addWidget(button)
        box.addWidget(self.batch_bar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        box.addWidget(self.scroll, stretch=1)
        self._sync_wanted_chrome()
        return page

    def _chip(self, text: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("Chip")
        button.setCheckable(True)
        button.setAutoExclusive(True)
        return button

    def _filter_row(self, caption: str, group: QWidget) -> QHBoxLayout:
        line = QHBoxLayout()
        line.addWidget(self._field_label(caption))
        line.addWidget(group)
        line.addStretch()
        return line

    def _element_filters(self) -> QWidget:
        group = QWidget()
        row = QHBoxLayout(group)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.element_buttons: dict[str, QPushButton] = {}
        for key, label in (("all", "全部"),) + tuple(
            (element, ELEMENT_LABELS[element]) for element in ELEMENTS
        ):
            button = self._chip(label)
            button.clicked.connect(lambda _checked=False, value=key: self._set_element(value))
            self.element_buttons[key] = button
            row.addWidget(button)
        self.element_buttons["all"].setChecked(True)
        return group

    def _plus_filters(self) -> QWidget:
        group = QWidget()
        row = QHBoxLayout(group)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.plus_buttons: dict[str, QPushButton] = {}
        for key, label in WANTED_PLUS_FILTERS:
            button = self._chip(label)
            button.setMinimumWidth(40)
            button.clicked.connect(lambda _checked=False, value=key: self._set_plus_filter(value))
            self.plus_buttons[key] = button
            row.addWidget(button)
        self.plus_buttons["all"].setChecked(True)
        return group

    def _sort_controls(self) -> QWidget:
        group = QWidget()
        row = QHBoxLayout(group)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.sort_buttons: dict[str, QPushButton] = {}
        for key, label in SORT_OPTIONS:
            button = self._chip(label)
            button.clicked.connect(lambda _checked=False, value=key: self._set_sort_by(value))
            self.sort_buttons[key] = button
            row.addWidget(button)
        self.sort_buttons[self.sort_by].setChecked(True)
        self.sort_dir_btn = QPushButton()
        self.sort_dir_btn.setObjectName("Chip")
        self.sort_dir_btn.setFixedWidth(36)
        self.sort_dir_btn.setStyleSheet("padding: 4px 0;")
        self.sort_dir_btn.setIconSize(QSize(16, 16))
        self.sort_dir_btn.setCursor(Qt.PointingHandCursor)
        self.sort_dir_btn.clicked.connect(self._toggle_sort_dir)
        self._sync_sort_dir_btn()
        row.addWidget(self.sort_dir_btn, alignment=Qt.AlignVCenter)
        return group

    def _sync_sort_dir_btn(self) -> None:
        self.sort_dir_btn.setIcon(_sort_dir_icon(self.sort_asc))
        self.sort_dir_btn.setToolTip(
            "当前：正序（点击切换反序）" if self.sort_asc else "当前：反序（点击切换正序）"
        )

    def _set_sort_by(self, value: str) -> None:
        if self.sort_by == value:
            return
        self.sort_by = value
        self._save_expected({"wanted_sort_by": value})
        self.reload()

    def _toggle_sort_dir(self) -> None:
        self.sort_asc = not self.sort_asc
        self._sync_sort_dir_btn()
        self._save_expected({"wanted_sort_asc": self.sort_asc})
        self.reload()

    @staticmethod
    def _plus_rank(costume) -> int:
        return -1 if costume.plus is None else int(costume.plus)

    def _sorted_items(self, items: list) -> list:
        if self.sort_by == "plus":
            if self.sort_asc:
                return sorted(items, key=lambda c: (self._plus_rank(c), self._default_order[c.key]))
            return sorted(items, key=lambda c: (-self._plus_rank(c), self._default_order[c.key]))
        return list(items) if self.sort_asc else list(reversed(items))

    def _set_element(self, value: str) -> None:
        self.element_filter = value
        self.reload()

    def _set_plus_filter(self, value: str) -> None:
        self.plus_filter = value
        self.reload()

    def _visible(self) -> list:
        items = self.costumes
        if self.element_filter != "all":
            items = [item for item in items if item.element == self.element_filter]
        if self.plus_filter == "none":
            items = [item for item in items if item.plus is None]
        elif self.plus_filter == "lt5":
            items = [item for item in items if item.plus is None or item.plus < 5]
        elif self.plus_filter != "all":
            plus = int(self.plus_filter)
            items = [item for item in items if item.plus == plus]
        return self._sorted_items(items)

    def _field_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("FilterLabel")
        return label

    def _formula_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("ExpectedFormula")
        return label

    def _spin(self, key: str, low: int, high: int, default: int) -> NumberEdit:
        spin = NumberEdit()
        spin.setObjectName("ExpectedSpin")
        spin.setRange(low, high)
        spin.setValue(int(self.cfg.get(key, default)))
        spin.setFixedSize(80, 28)
        spin.setAlignment(Qt.AlignCenter)
        spin.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        spin.valueChanged.connect(lambda value, name=key: self._save_expected({name: value}))
        return spin

    def _formula_row(
        self,
        enabled_key: str,
        widgets: list[QWidget],
        extras: list[QWidget],
        caption: str = "",
    ) -> QWidget:
        check = QCheckBox(caption)
        check.setObjectName("ExpectedCheck")
        check.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        enabled = bool(self.cfg.get(enabled_key, False))
        check.setChecked(enabled)
        check.toggled.connect(
            lambda on, name=enabled_key, targets=extras: self._toggle_formula(name, on, targets)
        )
        formula = QWidget()
        formula.setFixedHeight(28)
        formula_row = QHBoxLayout(formula)
        formula_row.setContentsMargins(24 if caption else 0, 0, 0, 0)
        formula_row.setSpacing(8)
        for widget in widgets:
            formula_row.addWidget(widget, alignment=Qt.AlignVCenter)
        formula_row.addStretch()
        for widget in extras:
            widget.setEnabled(enabled)
        group = QWidget()
        col = QVBoxLayout(group)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)
        col.addWidget(check, alignment=Qt.AlignLeft)
        col.addWidget(formula)
        return group

    def _toggle_formula(self, key: str, enabled: bool, extras: list[QWidget]) -> None:
        self._save_expected({key: enabled})
        for widget in extras:
            widget.setEnabled(enabled)

    def _save_expected(self, updates: dict) -> None:
        self.cfg = save_config(updates)

    def _enter_edit(self) -> None:
        self.mode = "edit"
        self.edit_kind = "single"
        self.selected_keys.clear()
        self.pending.clear()
        self._sync_wanted_chrome()
        self.reload()

    def _leave_edit(self) -> None:
        self.mode = "view"
        self.edit_kind = "single"
        self.selected_keys.clear()
        self.pending.clear()
        self._sync_wanted_chrome()
        self.reload()

    def _save_edits(self) -> None:
        if self.pending:
            updated = dict(self.mapping)
            updated.update(self.pending)
            save_wanted(updated)
            self.mapping = updated
        self._leave_edit()

    def _set_edit_kind(self, kind: str) -> None:
        self.edit_kind = kind
        self.selected_keys.clear()
        self._sync_wanted_chrome()
        self.reload()

    def _sync_wanted_chrome(self) -> None:
        editing = self.mode == "edit"
        batch = editing and self.edit_kind == "batch"
        self.edit_btn.setVisible(not editing)
        self.single_btn.setVisible(editing)
        self.batch_btn.setVisible(editing)
        self.done_btn.setVisible(editing)
        self.filter_panel.setVisible(editing)
        self.batch_bar.setVisible(batch)
        self.single_btn.setChecked(self.edit_kind == "single")
        self.batch_btn.setChecked(self.edit_kind == "batch")
        if batch:
            self._refresh_batch_count()

    def _preview_batch(self, status: str) -> None:
        if not self.selected_keys:
            show_alert(self, "无法应用", "请先选择要修改的服装")
            return
        for key in self.selected_keys:
            self.pending[key] = status
        root = self.scroll.widget()
        if root is None:
            return
        for card in root.findChildren(WantedCard):
            if card.costume.key in self.selected_keys:
                card.set_status(status)

    def _refresh_batch_count(self) -> None:
        self.batch_count.setText(f"已选 {len(self.selected_keys)}")

    def _sync_card_selection(self) -> None:
        root = self.scroll.widget()
        if root is None:
            return
        for card in root.findChildren(WantedCard):
            card.set_selected(card.costume.key in self.selected_keys)

    def _select_visible(self) -> None:
        self.selected_keys.update(item.key for item in self._visible())
        self._sync_card_selection()
        self._refresh_batch_count()

    def _deselect_visible(self) -> None:
        visible = {item.key for item in self._visible()}
        self.selected_keys.difference_update(visible)
        self._sync_card_selection()
        self._refresh_batch_count()

    def toggle_select(self, card: WantedCard) -> None:
        key = card.costume.key
        if key in self.selected_keys:
            self.selected_keys.discard(key)
        else:
            self.selected_keys.add(key)
        card.set_selected(key in self.selected_keys)
        self._refresh_batch_count()

    def update_status(self, costume, status: str) -> None:
        if self.mode != "edit" or self.edit_kind != "single":
            return
        self.pending[costume.key] = status

    def _status_of(self, costume) -> str:
        return self.pending.get(costume.key) or resolve_wanted(costume, self.mapping)

    def _card_mode(self) -> str:
        if self.mode != "edit":
            return "view"
        return self.edit_kind

    def _make_flow(self, costumes: list) -> FlowHost:
        host = FlowHost()
        flow = FlowLayout(host, spacing=9)
        host.setLayout(flow)
        mode = self._card_mode()
        for costume in costumes:
            flow.addWidget(
                WantedCard(
                    costume,
                    self._status_of(costume),
                    mode=mode,
                    selected=costume.key in self.selected_keys,
                )
            )
        return host

    def reload(self) -> None:
        root = QWidget()
        box = QVBoxLayout(root)
        box.setContentsMargins(8, 8, 8, 8)
        box.setSpacing(14)
        if self.mode == "view":
            buckets = {WANT_STAR: [], WANT_ACCEPT: [], WANT_REJECT: []}
            for costume in self.costumes:
                buckets[resolve_wanted(costume, self.mapping)].append(costume)
            sections = (
                (WANT_LABELS[WANT_STAR], buckets[WANT_STAR]),
                (WANT_LABELS[WANT_ACCEPT], buckets[WANT_ACCEPT]),
                (WANT_LABELS[WANT_REJECT], buckets[WANT_REJECT]),
            )
            for heading, items in sections:
                ordered = self._sorted_items(items)
                label = QLabel(f"{heading}（{len(ordered)}）")
                label.setObjectName("Heading")
                box.addWidget(label)
                box.addWidget(self._make_flow(ordered))
        else:
            box.addWidget(self._make_flow(self._visible()))
        box.addStretch()
        self.scroll.setWidget(root)
        for host in root.findChildren(FlowHost):
            host.sync_height()

    def _has_unsaved_edits(self) -> bool:
        if self.mode != "edit" or not self.pending:
            return False
        return any(
            costume.key in self.pending
            and self.pending[costume.key] != resolve_wanted(costume, self.mapping)
            for costume in self.costumes
        )

    def _confirm_discard(self) -> bool:
        if not self._has_unsaved_edits():
            return True
        return ask_confirm(
            self,
            "预期结果设置",
            "似乎没有保存服装需求度设置，确认关闭窗口吗？",
        )

    def reject(self) -> None:
        if not self._confirm_discard():
            return
        super().reject()
