"""服装收集页：查看并设置持有情况和加值。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .collection import (
    ELEMENT_LABELS,
    ELEMENTS,
    SOURCE_LABELS,
    SOURCE_NORMAL,
    SOURCE_SPECIAL,
    Costume,
    load_collection,
    load_progress,
    set_owned,
)
from .icon_image import costume_pixmap

PLUS_CHOICES = (("X", None),) + tuple((f"+{n}", n) for n in range(6))
PLUS_FILTERS = (("all", "全部"), ("none", "X")) + tuple((str(n), f"+{n}") for n in range(6))
SOURCE_FILTERS = (
    ("all", "全部"),
    (SOURCE_NORMAL, "常驻"),
) + tuple((key, SOURCE_LABELS[key]) for key in SOURCE_SPECIAL)
STAR_FILTERS = (("all", "全部"), ("3", "3 星"), ("4", "4 星"), ("5", "5 星"))
ACCENT = QColor("#2ee6d6")


class FlowLayout(QLayout):
    def __init__(self, parent: QWidget | None = None, spacing: int = 10) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientations:
        return Qt.Orientations(Qt.Orientation(0))

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._reflow(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._reflow(rect, apply=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            if item.widget() is not None and item.widget().isHidden():
                continue
            size = size.expandedTo(item.minimumSize())
        margin = self.contentsMargins()
        size += QSize(margin.left() + margin.right(), margin.top() + margin.bottom())
        return size

    def _reflow(self, rect: QRect, apply: bool) -> int:
        left, top, right, bottom = self.getContentsMargins()
        effective = rect.adjusted(left, top, -right, -bottom)
        x = effective.x()
        y = effective.y()
        row_height = 0
        space = self.spacing()
        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.isHidden():
                continue
            hint = self._item_size(item)
            next_x = x + hint.width() + space
            if row_height and next_x - space > effective.right() + 1:
                x = effective.x()
                y += row_height + space
                next_x = x + hint.width() + space
                row_height = 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            row_height = max(row_height, hint.height())
        if row_height == 0:
            return top + bottom
        return y + row_height - rect.y() + bottom

    def _item_size(self, item: QLayoutItem) -> QSize:
        widget = item.widget()
        if widget is not None:
            minimum = widget.minimumSize()
            maximum = widget.maximumSize()
            if minimum.isValid() and minimum == maximum:
                return QSize(minimum)
        return item.sizeHint()


class FlowHost(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        layout = self.layout()
        if layout is not None and layout.hasHeightForWidth():
            return layout.heightForWidth(max(width, 1))
        return super().heightForWidth(width)

    def sizeHint(self) -> QSize:
        layout = self.layout()
        card = layout.minimumSize() if layout is not None else QSize(CARD_SIZE[0], CARD_SIZE[1])
        width = self.width() if self.width() > 1 else card.width()
        return QSize(card.width(), self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:
        layout = self.layout()
        if layout is not None:
            return layout.minimumSize()
        return QSize(CARD_SIZE[0], CARD_SIZE[1])

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        layout = self.layout()
        if layout is not None:
            layout.invalidate()
        self.sync_height()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.sync_height()

    def sync_height(self) -> None:
        width = self.width()
        if width <= 1:
            parent = self.parentWidget()
            if parent is not None:
                width = parent.width()
        height = self.heightForWidth(max(width, 1))
        if self.minimumHeight() != height:
            self.setMinimumHeight(height)
            self.updateGeometry()


class PlusDot(QWidget):
    clicked = Signal(object)

    def __init__(self, label: str, value: int | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.value = value
        self.selected = False
        self.setFixedSize(40, 52)
        self.setCursor(Qt.PointingHandCursor)

    def set_selected(self, selected: bool) -> None:
        self.selected = selected
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(ACCENT if self.selected else QColor("#eceef2"))
        painter.drawText(QRect(0, 0, self.width(), 18), Qt.AlignCenter, self.label)
        painter.setPen(QPen(ACCENT, 2))
        painter.setBrush(ACCENT if self.selected else Qt.NoBrush)
        painter.drawEllipse(QPoint(self.width() // 2, 34), 8, 8)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.value)


class PlusPicker(QFrame):
    picked = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("PlusPicker")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("QFrame#PlusPicker { background: transparent; border: none; }")
        self.dots: list[PlusDot] = []
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(2)
        for label, value in PLUS_CHOICES:
            dot = PlusDot(label, value)
            dot.clicked.connect(self._on_pick)
            self.dots.append(dot)
            row.addWidget(dot)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 12, 12)
        painter.fillPath(path, QColor("#1e2128"))
        painter.setPen(QPen(QColor("#2ee6d6"), 1))
        painter.drawPath(path)

    def set_value(self, plus: int | None) -> None:
        for dot in self.dots:
            dot.set_selected(dot.value == plus)

    def popup_at(self, global_pos: QPoint, plus: int | None) -> None:
        self.set_value(plus)
        self.adjustSize()
        self.move(global_pos)
        self.show()

    def _on_pick(self, plus: int | None) -> None:
        self.picked.emit(plus)
        self.hide()


CARD_ICON = 105
CARD_SIZE = (113, 181)
CARD_BORDER = 2
CARD_ICON_GAP = 2


def card_icon_fit(card_width: int, preferred: int | None = None) -> int:
    """图标必须小于卡片内宽，否则会往右溢出盖住右边框。"""
    inner = card_width - CARD_BORDER * 2 - CARD_ICON_GAP * 2
    size = CARD_ICON if preferred is None else preferred
    return max(1, min(size, inner))


class CostumeCardFrame(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CostumeCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedSize(*CARD_SIZE)


class FixedIcon(QWidget):
    def __init__(self, parent: QWidget | None = None, size: int = CARD_ICON) -> None:
        super().__init__(parent)
        self._pixmap = QPixmap()
        self._text = ""
        self._text_color = QColor("#eceef2")
        self.setFixedSize(size, size)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def setPixmap(self, pixmap: QPixmap) -> None:
        self._pixmap = QPixmap(pixmap) if pixmap is not None else QPixmap()
        self.update()

    def setText(self, text: str) -> None:
        self._text = text
        self.update()

    def setTextColor(self, color: str) -> None:
        self._text_color = QColor(color)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setClipRect(self.rect())
        if not self._pixmap.isNull():
            painter.drawPixmap(self.rect(), self._pixmap)
            return
        if self._text:
            painter.setPen(self._text_color)
            painter.drawText(self.rect(), Qt.AlignCenter, self._text)


class CostumeCard(CostumeCardFrame):
    clicked = Signal(object)
    changed = Signal()

    def __init__(self, costume: Costume, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.costume = costume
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

        self.icon = FixedIcon()
        layout.addWidget(self.icon, alignment=Qt.AlignHCenter)

        self.name = QLabel(costume.costume_label())
        self.name.setObjectName("CostumeName")
        self.name.setAlignment(Qt.AlignCenter)
        self.name.setWordWrap(True)
        self.name.setContentsMargins(4, 0, 4, 0)
        layout.addWidget(self.name)
        self.refresh()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self)

    def refresh(self) -> None:
        pixmap = costume_pixmap(
            self.costume.element,
            self.costume.id,
            self.costume.plus,
            size=111,
        )
        if pixmap is None:
            self.icon.setText("无图")
            self.icon.setPixmap(QPixmap())
        else:
            self.icon.setText("")
            self.icon.setPixmap(pixmap)



class CollectionPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.costumes: list[Costume] = []
        self.element_filter = "all"
        self.plus_filter = "all"
        self.source_filter = "all"
        self.stars_filter = "all"
        self.cards: list[CostumeCard] = []
        self.picker = PlusPicker(self)
        self.picker.picked.connect(self._on_plus_picked)
        self._editing: CostumeCard | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        toolbar = QHBoxLayout()
        heading = QLabel("服装图鉴")
        heading.setObjectName("Heading")
        toolbar.addWidget(heading)
        self.summary = QLabel()
        self.summary.setObjectName("SummaryChip")
        self.summary.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        toolbar.addWidget(self.summary)
        toolbar.addStretch()
        layout.addLayout(toolbar)

        filter_card = QFrame()
        filter_card.setObjectName("Card")
        filters = QVBoxLayout(filter_card)
        filters.setContentsMargins(14, 12, 14, 12)
        filters.setSpacing(10)

        element_line = QHBoxLayout()
        element_caption = QLabel("属性")
        element_caption.setObjectName("FilterLabel")
        element_line.addWidget(element_caption)
        element_group = QWidget()
        element_row = QHBoxLayout(element_group)
        element_row.setContentsMargins(0, 0, 0, 0)
        element_row.setSpacing(6)
        self.element_buttons: dict[str, QPushButton] = {}
        for key, label in (("all", "全部"),) + tuple(
            (element, ELEMENT_LABELS[element]) for element in ELEMENTS
        ):
            button = self._chip(label)
            button.clicked.connect(lambda checked, value=key: self._set_element(value))
            self.element_buttons[key] = button
            element_row.addWidget(button)
        self.element_buttons["all"].setChecked(True)
        element_line.addWidget(element_group)
        element_line.addStretch()
        refresh_btn = self._chip("刷新")
        refresh_btn.setCheckable(False)
        refresh_btn.setAutoExclusive(False)
        refresh_btn.clicked.connect(self.reload)
        element_line.addWidget(refresh_btn)
        filters.addLayout(element_line)

        plus_line = QHBoxLayout()
        plus_caption = QLabel("加值")
        plus_caption.setObjectName("FilterLabel")
        plus_line.addWidget(plus_caption)
        plus_group = QWidget()
        plus_row = QHBoxLayout(plus_group)
        plus_row.setContentsMargins(0, 0, 0, 0)
        plus_row.setSpacing(6)
        self.plus_buttons: dict[str, QPushButton] = {}
        for key, label in PLUS_FILTERS:
            button = self._chip(label)
            button.setMinimumWidth(40)
            button.clicked.connect(lambda checked, value=key: self._set_plus_filter(value))
            self.plus_buttons[key] = button
            plus_row.addWidget(button)
        self.plus_buttons["all"].setChecked(True)
        plus_line.addWidget(plus_group)
        plus_line.addStretch()
        filters.addLayout(plus_line)

        source_line = QHBoxLayout()
        source_caption = QLabel("来源")
        source_caption.setObjectName("FilterLabel")
        source_line.addWidget(source_caption)
        source_group = QWidget()
        source_row = QHBoxLayout(source_group)
        source_row.setContentsMargins(0, 0, 0, 0)
        source_row.setSpacing(6)
        self.source_buttons: dict[str, QPushButton] = {}
        for key, label in SOURCE_FILTERS:
            button = self._chip(label)
            button.clicked.connect(lambda checked, value=key: self._set_source_filter(value))
            self.source_buttons[key] = button
            source_row.addWidget(button)
        self.source_buttons["all"].setChecked(True)
        source_line.addWidget(source_group)
        source_line.addStretch()
        filters.addLayout(source_line)

        stars_line = QHBoxLayout()
        stars_caption = QLabel("星级")
        stars_caption.setObjectName("FilterLabel")
        stars_line.addWidget(stars_caption)
        stars_group = QWidget()
        stars_row = QHBoxLayout(stars_group)
        stars_row.setContentsMargins(0, 0, 0, 0)
        stars_row.setSpacing(6)
        self.stars_buttons: dict[str, QPushButton] = {}
        for key, label in STAR_FILTERS:
            button = self._chip(label)
            button.clicked.connect(lambda checked, value=key: self._set_stars_filter(value))
            self.stars_buttons[key] = button
            stars_row.addWidget(button)
        self.stars_buttons["all"].setChecked(True)
        stars_line.addWidget(stars_group)
        stars_line.addStretch()
        filters.addLayout(stars_line)
        layout.addWidget(filter_card)

        self.hint = QLabel("还没有从图标库读到服装。请确认 data/avatars/{属性}/ 下有图片。")
        self.hint.setObjectName("Hint")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setWordWrap(True)

        self.flow_host = FlowHost()
        self.flow = FlowLayout(self.flow_host, spacing=9)
        self.flow_host.setLayout(self.flow)
        self.flow_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(self.flow_host)
        layout.addWidget(self.hint)
        layout.addWidget(scroll, stretch=1)
        self.scroll = scroll
        self.reload()

    def _chip(self, text: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("Chip")
        button.setCheckable(True)
        button.setAutoExclusive(True)
        return button

    def reload(self) -> None:
        self.costumes = load_collection()
        self._rebuild_cards()

    def _set_element(self, value: str) -> None:
        self.element_filter = value
        self._rebuild_cards()

    def _set_plus_filter(self, value: str) -> None:
        self.plus_filter = value
        self._rebuild_cards()

    def _set_source_filter(self, value: str) -> None:
        self.source_filter = value
        self._rebuild_cards()

    def _set_stars_filter(self, value: str) -> None:
        self.stars_filter = value
        self._rebuild_cards()

    def _visible(self) -> list[Costume]:
        items = self.costumes
        if self.element_filter != "all":
            items = [item for item in items if item.element == self.element_filter]
        if self.plus_filter == "none":
            items = [item for item in items if item.plus is None]
        elif self.plus_filter != "all":
            plus = int(self.plus_filter)
            items = [item for item in items if item.plus == plus]
        if self.source_filter != "all":
            items = [item for item in items if item.source == self.source_filter]
        if self.stars_filter != "all":
            stars = int(self.stars_filter)
            items = [item for item in items if item.stars == stars]
        return items

    def _rebuild_cards(self) -> None:
        while self.flow.count():
            item = self.flow.takeAt(0)
            if item is None:
                break
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.cards.clear()

        visible = self._visible()
        owned = sum(1 for item in self.costumes if item.plus is not None)
        self.summary.setText(f"已持有 {owned} / {len(self.costumes)}")
        empty = not self.costumes or not visible
        self.hint.setVisible(not self.costumes)
        self.scroll.setVisible(bool(self.costumes))

        if empty and self.costumes:
            self.hint.setText("当前筛选下没有服装。")
            self.hint.setVisible(True)
            self.flow.invalidate()
            self.flow_host.sync_height()
            return
        if not self.costumes:
            self.flow.invalidate()
            self.flow_host.sync_height()
            return

        for costume in visible:
            card = CostumeCard(costume)
            card.clicked.connect(self._open_picker)
            card.changed.connect(self._refresh_summary)
            self.flow.addWidget(card)
            self.cards.append(card)
        self.flow.invalidate()
        self.flow_host.sync_height()

    def _open_picker(self, card: CostumeCard) -> None:
        self._editing = card
        picker_width = self.picker.sizeHint().width()
        local = QPoint((card.width() - picker_width) // 2, card.height() - 6)
        self.picker.popup_at(card.mapToGlobal(local), card.costume.plus)

    def _on_plus_picked(self, plus: int | None) -> None:
        card = self._editing
        self._editing = None
        if card is None or plus == card.costume.plus:
            return
        set_owned(load_progress(), card.costume, plus)
        card.refresh()
        card.changed.emit()
        if self.plus_filter != "all":
            self._rebuild_cards()

    def _refresh_summary(self) -> None:
        owned = sum(1 for item in self.costumes if item.plus is not None)
        self.summary.setText(f"已持有 {owned} / {len(self.costumes)}")
