"""抽抽乐数据统计。"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractScrollArea,
    QFrame,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .collection_page import CARD_ICON, CARD_SIZE, CostumeCardFrame, FixedIcon, FlowHost, FlowLayout
from .dialogs import ask_confirm
from .icon_image import costume_pixmap
from .recognize import catalog_map
from .stats import (
    PROBABILITY_START_CYCLE,
    average_cycle_seconds,
    five_star_histogram,
    load_stats,
    reset_stats,
    running_probabilities,
)


LINE_COLORS = [
    QColor("#2ee6d6"),
    QColor("#7aa2ff"),
    QColor("#f0c36e"),
    QColor("#e86b9a"),
    QColor("#9bdb7a"),
    QColor("#c792ea"),
    QColor("#ff9e64"),
    QColor("#89ddff"),
    QColor("#d5d8de"),
    QColor("#ff7a7a"),
    QColor("#b4b8c2"),
]


def _axis_step(total: int) -> int:
    total = max(1, int(total))
    raw = total / 6
    if raw <= 1:
        return 1
    magnitude = 10 ** int(math.floor(math.log10(raw)))
    for nice in (1, 2, 5, 10):
        step = nice * magnitude
        if total / step <= 8:
            return max(1, int(step))
    return max(1, 10 * magnitude)


def _axis_ticks(start: int, end: int) -> list[int]:
    start = max(1, int(start))
    end = max(start, int(end))
    if end == start:
        return [start]
    step = _axis_step(end)
    ticks = [start]
    current = start + step
    if current == start:
        current += step
    while current < end:
        ticks.append(current)
        current += step
    if ticks[-1] != end:
        if end - ticks[-1] >= step * 0.45:
            ticks.append(end)
        else:
            ticks[-1] = end
    return ticks


class ProbabilityChart(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(360)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._series: dict[int, list[float]] = {}
        self._start = PROBABILITY_START_CYCLE

    def set_series(self, series: dict[int, list[float]]) -> None:
        self._series = {key: values for key, values in series.items() if key > 0}
        self.update()

    def _x_at(self, cycle: int, start: int, end: int, plot: QRect) -> float:
        if end <= start:
            return float(plot.left())
        return plot.left() + plot.width() * (cycle - start) / (end - start)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("#1e2128"))
        keys = sorted(self._series)
        plot = self.rect().adjusted(58, 8, -16, -42)
        painter.setPen(QColor("#2e323c"))
        painter.drawRect(plot)
        if not self._series:
            painter.setPen(QColor("#eceef2"))
            painter.drawText(plot, Qt.AlignCenter, f"满 {self._start} 轮后显示概率")
            return
        length = max(len(values) for values in self._series.values())
        if length <= 0:
            return
        first_cycle = self._start
        last_cycle = first_cycle + length - 1

        painter.save()
        painter.translate(12, plot.center().y())
        painter.rotate(-90)
        painter.setFont(QFont("Microsoft YaHei UI", 8))
        painter.setPen(QColor("#eceef2"))
        painter.drawText(
            QRect(-160, -12, 320, 20),
            Qt.AlignCenter,
            "单轮抽出 X 个5星服装的概率",
        )
        painter.restore()

        painter.setFont(QFont("Microsoft YaHei UI", 8))
        for frac in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0):
            py = int(plot.bottom() - plot.height() * frac)
            painter.setPen(QColor("#2e323c"))
            painter.drawLine(plot.left(), py, plot.right(), py)
            painter.setPen(QColor("#eceef2"))
            painter.drawLine(plot.left() - 4, py, plot.left(), py)
            painter.drawText(
                QRect(plot.left() - 42, py - 8, 38, 16),
                Qt.AlignRight | Qt.AlignVCenter,
                f"{int(frac * 100)}%",
            )

        for index, key in enumerate(keys):
            values = self._series[key]
            if len(values) < 1:
                continue
            color = LINE_COLORS[index % len(LINE_COLORS)]
            painter.setPen(QPen(color, 2))
            points: list[QPointF] = []
            for step, value in enumerate(values):
                px = self._x_at(first_cycle + step, first_cycle, last_cycle, plot)
                py = plot.bottom() - plot.height() * value
                points.append(QPointF(px, py))
            if len(points) == 1:
                painter.drawEllipse(points[0], 3, 3)
            else:
                for left, right in zip(points, points[1:]):
                    painter.drawLine(left, right)

        painter.setFont(QFont("Microsoft YaHei UI", 9))
        gap = 16
        items: list[tuple[QColor, str, int]] = []
        for index, key in enumerate(keys):
            text = f"抽出 {key} 个"
            width = 14 + painter.fontMetrics().horizontalAdvance(text)
            items.append((LINE_COLORS[index % len(LINE_COLORS)], text, width))
        rows: list[tuple[list[tuple[QColor, str, int]], int]] = []
        row: list[tuple[QColor, str, int]] = []
        row_width = 0
        inner = max(1, plot.width() - 16)
        for item in items:
            if row and row_width + gap + item[2] > inner:
                rows.append((row, row_width))
                row = [item]
                row_width = item[2]
            else:
                if row:
                    row_width += gap
                row.append(item)
                row_width += item[2]
        if row:
            rows.append((row, row_width))
        y = plot.top() + 4
        for row, row_width in rows:
            x = plot.left() + (plot.width() - row_width) / 2
            for color, text, width in row:
                painter.fillRect(int(x), y + 3, 10, 10, color)
                painter.setPen(QColor("#eceef2"))
                painter.drawText(int(x) + 14, y + 12, text)
                x += width + gap
            y += 18

        painter.setFont(QFont("Microsoft YaHei UI", 8))
        painter.setPen(QColor("#eceef2"))
        for tick in _axis_ticks(first_cycle, last_cycle):
            px = int(self._x_at(tick, first_cycle, last_cycle, plot))
            painter.drawLine(px, plot.bottom(), px, plot.bottom() + 4)
            painter.drawText(
                QRect(px - 24, plot.bottom() + 4, 48, 16),
                Qt.AlignHCenter | Qt.AlignTop,
                str(tick),
            )
        painter.setFont(QFont("Microsoft YaHei UI", 9))
        painter.drawText(
            QRect(plot.left(), plot.bottom() + 20, plot.width(), 18),
            Qt.AlignHCenter | Qt.AlignTop,
            "抽取轮数",
        )


class StatsHitCard(CostumeCardFrame):
    def __init__(self, name: str, pixmap: QPixmap | None, count: int) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 8)
        layout.setSpacing(4)
        title = QLabel(name)
        title.setObjectName("CostumeCharacter")
        title.setAlignment(Qt.AlignCenter)
        title.setWordWrap(True)
        title.setContentsMargins(4, 0, 4, 0)
        layout.addWidget(title)
        icon = FixedIcon()
        if pixmap is not None and not pixmap.isNull():
            icon.setPixmap(pixmap)
        else:
            icon.setText("无图")
        layout.addWidget(icon, alignment=Qt.AlignHCenter)
        times = QLabel(f"x {count}")
        times.setObjectName("CostumeName")
        times.setAlignment(Qt.AlignCenter)
        times.setWordWrap(True)
        times.setContentsMargins(4, 0, 4, 0)
        layout.addWidget(times)


class ChevronMark(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.down = True
        self.setFixedSize(CARD_ICON, CARD_ICON)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        cx = self.width() / 2
        cy = self.height() / 2
        span, drop = 32.0, 18.0
        path = QPainterPath()
        if self.down:
            path.moveTo(cx - span, cy - drop)
            path.lineTo(cx, cy + drop)
            path.lineTo(cx + span, cy - drop)
        else:
            path.moveTo(cx - span, cy + drop)
            path.lineTo(cx, cy - drop)
            path.lineTo(cx + span, cy + drop)
        painter.setPen(QPen(QColor("#2ee6d6"), 8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(path)


class HitsToggleCard(CostumeCardFrame):
    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 8)
        layout.setSpacing(4)
        self.title = QLabel("展开")
        self.title.setObjectName("CostumeCharacter")
        self.title.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.title)
        self.mark = ChevronMark()
        layout.addWidget(self.mark, alignment=Qt.AlignHCenter)
        self.caption = QLabel("显示全部")
        self.caption.setObjectName("CostumeName")
        self.caption.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.caption)
        self.set_expanded(False)

    def set_expanded(self, expanded: bool) -> None:
        self.mark.down = not expanded
        self.mark.update()
        if expanded:
            self.title.setText("收起")
            self.caption.setText("收起列表")
            self.setToolTip("收起")
        else:
            self.title.setText("展开")
            self.caption.setText("显示全部")
            self.setToolTip("展开")

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()


class HitsPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._expanded = False
        self._cards: list[QWidget] = []
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.host = FlowHost()
        self.flow = FlowLayout(self.host, spacing=10)
        self.host.setLayout(self.flow)
        self.toggle = HitsToggleCard()
        self.toggle.clicked.connect(self._toggle)
        box.addWidget(self.host)

    def set_cards(self, cards: list[QWidget]) -> None:
        while self.flow.count():
            item = self.flow.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None and widget is not self.toggle:
                widget.deleteLater()
        self._cards = cards
        self._expanded = False
        for card in cards:
            self.flow.addWidget(card)
        self.flow.addWidget(self.toggle)
        self._apply()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply()

    def _toggle(self) -> None:
        self._expanded = not self._expanded
        self._apply()

    def _capacity(self, with_button: bool) -> int:
        width = self.host.width()
        if width <= 1:
            width = max(self.width(), CARD_SIZE[0])
        gap = 10
        card = CARD_SIZE[0]
        if with_button:
            return max(1, (width - self.toggle.width()) // (card + gap))
        return max(1, (width + gap) // (card + gap))

    def _apply(self) -> None:
        total = len(self._cards)
        fit_all = self._capacity(False)
        if total == 0:
            self.toggle.hide()
            self.host.sync_height()
            return
        if total <= fit_all:
            for card in self._cards:
                card.show()
            self.toggle.hide()
            self.host.sync_height()
            return
        if self._expanded:
            for card in self._cards:
                card.show()
            self.toggle.set_expanded(True)
            self.toggle.show()
        else:
            shown = min(total - 1, self._capacity(True))
            for index, card in enumerate(self._cards):
                card.setVisible(index < shown)
            self.toggle.set_expanded(False)
            self.toggle.show()
        self.host.sync_height()


class StatsPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        page_scroll = QScrollArea()
        page_scroll.setWidgetResizable(True)
        page_scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        hist_card = QFrame()
        hist_card.setObjectName("Card")
        hist_box = QVBoxLayout(hist_card)
        self.summary = QLabel()
        self.summary.setObjectName("StatsCycles")
        hist_box.addWidget(self.summary)
        hist_caption = QLabel("其中一轮出 X 个 5 星的轮数分别为：")
        hist_caption.setObjectName("StatsHist")
        hist_box.addWidget(hist_caption)
        self.hist_table = QTableWidget(3, 0)
        self.hist_table.horizontalHeader().setVisible(False)
        self.hist_table.verticalHeader().setVisible(False)
        self.hist_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.hist_table.setSelectionMode(QAbstractItemView.NoSelection)
        self.hist_table.setFocusPolicy(Qt.NoFocus)
        self.hist_table.setShowGrid(True)
        self.hist_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.hist_table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.hist_table.setSizeAdjustPolicy(QAbstractScrollArea.AdjustToContents)
        self.hist_table.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.hist_table.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.hist_table.verticalHeader().setDefaultSectionSize(28)
        hist_box.addWidget(self.hist_table, alignment=Qt.AlignLeft)
        layout.addWidget(hist_card)

        chart_card = QFrame()
        chart_card.setObjectName("Card")
        chart_box = QVBoxLayout(chart_card)
        chart_title = QLabel("概率统计（单轮抽出X个5星服装的概率）")
        chart_title.setObjectName("Heading")
        chart_box.addWidget(chart_title)
        self.chart = ProbabilityChart()
        chart_box.addWidget(self.chart, stretch=1)
        layout.addWidget(chart_card, stretch=3)

        hits_card = QFrame()
        hits_card.setObjectName("Card")
        hits_box = QVBoxLayout(hits_card)
        hits_title = QLabel("各5星服装出现次数")
        hits_title.setObjectName("Heading")
        hits_box.addWidget(hits_title)
        self.hits_panel = HitsPanel()
        hits_box.addWidget(self.hits_panel)
        layout.addWidget(hits_card)
        page_scroll.setWidget(body)
        outer.addWidget(page_scroll)
        self.refresh()

    def _hist_cell(self, text: str, heading: bool = False) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setTextAlignment(Qt.AlignCenter)
        if heading:
            item.setBackground(QColor("#252830"))
            font = item.font()
            font.setBold(True)
            item.setFont(font)
        return item

    def reset(self) -> None:
        if not ask_confirm(self, "重置统计", "确定从零开始统计？当前记录会被清空。", danger=True):
            return
        reset_stats()
        self.refresh()

    def refresh(self) -> None:
        stats = load_stats()
        cycles = int(stats.get("cycles") or 0)
        avg_sec = average_cycle_seconds(stats)
        avg_text = f"{avg_sec:.2f} 秒/轮" if avg_sec is not None else "暂无"
        self.summary.setText(f"循环抽取轮数：{cycles}    平均单轮耗时：{avg_text}")
        hist = five_star_histogram(stats)
        columns: list[tuple[str, str]] = []
        highest = max([1, 3, *hist.keys()], default=3)
        for count in range(1, highest + 1):
            times = int(hist.get(count) or 0)
            if count <= 3 or times > 0:
                columns.append((str(count), str(times)))
        self.hist_table.setColumnCount(len(columns) + 1)
        self.hist_table.setRowCount(3)
        self.hist_table.setItem(0, 0, self._hist_cell("X", heading=True))
        self.hist_table.setItem(1, 0, self._hist_cell("轮数", heading=True))
        self.hist_table.setItem(2, 0, self._hist_cell("占比", heading=True))
        for index, (label, value) in enumerate(columns, start=1):
            times = int(value)
            share = (100.0 * times / cycles) if cycles else 0.0
            self.hist_table.setItem(0, index, self._hist_cell(label, heading=True))
            self.hist_table.setItem(1, index, self._hist_cell(value))
            self.hist_table.setItem(2, index, self._hist_cell(f"{share:.1f}%"))
        width = 68
        for column in range(self.hist_table.columnCount()):
            self.hist_table.setColumnWidth(column, width)
        self.hist_table.resizeRowsToContents()
        self.hist_table.setFixedWidth(self.hist_table.columnCount() * width + 2)
        self.hist_table.adjustSize()
        self.chart.set_series(running_probabilities(stats))

        catalog = catalog_map()
        by_id = {item.id: item for item in catalog.values()}
        hits = stats.get("five_star_hits") or {}
        ranked = sorted(hits.items(), key=lambda item: (-int(item[1]), item[0]))
        cards: list[QWidget] = []
        for key, count in ranked:
            costume = catalog.get(key) or by_id.get(key)
            if costume is not None:
                name = costume.costume_label()
                pixmap = costume_pixmap(costume.element, costume.id, 0, size=111)
            else:
                name = key.split(":", 1)[-1]
                pixmap = None
            cards.append(StatsHitCard(name, pixmap, int(count)))
        self.hits_panel.set_cards(cards)
