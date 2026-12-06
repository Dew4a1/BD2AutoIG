"""循环抽取参数窗口：按实际步骤画的传统流程图。"""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .config import (
    ACTION_INTERVAL_CEILING_MS,
    ACTION_INTERVAL_FLOOR_MS,
    flow_timing_defaults,
    flow_timing_extreme,
    load_config,
    save_config,
)
from .dialogs import ask_confirm
from .spin_box import NumberEdit

_BG = QColor("#16181d")
_CARD = QColor("#1e2128")
_ASK = QColor("#252830")
_ACCENT = QColor("#2ee6d6")
_ACCENT_INK = QColor("#102022")
_TEXT = QColor("#eceef2")
_LINE = QColor("#3a4150")
_STOP = QColor("#e24b4b")
_STOP_TEXT = QColor("#fff7f7")
_ARROW = QColor("#c5ccd6")

# kind, text, cx, cy。宽高全部相同。
# 0 开始  1 截图  2 已定位  3 刚开始  4 已重试2次  5 等800
# 6 已跳过5次  7 点跳过  8 等1200（补点）  9 识别
# 10 全部认出  11 已重试3次  12 等400  13 采集模式  14 记录
# 15 终止条件  16 停止  17 等聚焦  18 聚焦
# 19 再抽前  20 再抽一次  21 确认前  22 确认  23 跳过前  24 跳过  25 等截图
_BOX_W = 240
_BOX_H = 68
_NODES = (
    ("start", "开始\n（已在结果页）", 344, 214),
    ("proc", "截图并定位\n十连位置", 344, 314),
    ("dia", "已定位到\n十连位置？", 344, 414),
    ("dia", "是否是刚开始？\n（未点过跳过）", 648, 414),
    ("dia", "", 648, 514),
    ("proc", "", 648, 614),
    ("dia", "", 952, 414),
    ("proc", "", 952, 614),
    ("proc", "", 952, 714),
    ("proc", "识别抽取结果", 344, 852),
    ("dia", "已识别到本轮\n所有抽取结果？", 344, 952),
    ("dia", "", 648, 952),
    ("proc", "", 648, 1052),
    ("dia", "是否开启了\n采集模式？", 952, 952),
    ("proc", "记录抽取结果\n并更新统计信息", 344, 1152),
    ("dia", "已达成终止条件？", 344, 1252),
    ("stop", "停止", 1256, 1252),
    ("proc", "", 344, 1352),
    ("proc", "聚焦窗口", 344, 1452),
    ("proc", "", 344, 1552),
    ("proc", "点击「再抽一次」1次", 344, 1652),
    ("proc", "", 344, 1752),
    ("proc", "", 344, 1852),
    ("proc", "", 344, 1952),
    ("proc", "", 344, 2052),
    ("proc", "", 344, 2152),
)

_CANVAS_W = 1556
_CANVAS_H = 2414
_RETURN_Y = 784


def _node(index: int) -> tuple[str, str, float, float, float, float]:
    kind, text, cx, cy = _NODES[index]
    return kind, text, cx, cy, _BOX_W, _BOX_H


def _side(cx: float, cy: float, w: float, h: float, side: str) -> QPointF:
    if side == "top":
        return QPointF(cx, cy - h / 2)
    if side == "bottom":
        return QPointF(cx, cy + h / 2)
    if side == "left":
        return QPointF(cx - w / 2, cy)
    return QPointF(cx + w / 2, cy)


class CycleFlowChart(QWidget):
    editRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(_CANVAS_W, _CANVAS_H)
        self._edits: dict[str, NumberEdit] = {}
        self._editing = False
        self._build_fields()
        self.set_editing(False)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.fillRect(self.rect(), _BG)
        font = QFont()
        font.setPixelSize(14)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        self._draw_nodes(painter)
        self._draw_edges(painter)
        self._draw_labels(painter)

    def _build_fields(self) -> None:
        ceiling = ACTION_INTERVAL_CEILING_MS
        floor = ACTION_INTERVAL_FLOOR_MS
        self._place(self._count_row("已重试", "locate_retry_max", 1, 20, "次？"), 4)
        self._place(self._ms_row("等待", "locate_retry_ms", ceiling), 5)
        self._place(self._count_row("已重试", "skip_hunt_max", 1, 20, "次？"), 6)
        self._place(self._burst_box("跳过", "extra_skip_clicks", "extra_skip_delay_min_ms", "extra_skip_delay_max_ms", 0), 7)
        self._place(self._ms_row("等待", "extra_skip_after_ms", ceiling), 8)
        self._place(self._count_row("已重试", "identify_retry_max", 1, 20, "次？"), 11)
        self._place(self._ms_row("等待", "identify_retry_ms", ceiling), 12)
        self._place(self._range_row("等待", "focus_delay_min_ms", "focus_delay_max_ms", 0, ceiling), 17)
        self._place(self._range_row("等待", "reroll_delay_min_ms", "reroll_delay_max_ms", floor, ceiling), 19)
        self._place(self._range_row("等待", "confirm_delay_min_ms", "confirm_delay_max_ms", floor, ceiling), 21)
        self._place(
            self._burst_box(
                "确认",
                "confirm_burst_count",
                "confirm_burst_interval_min_ms",
                "confirm_burst_interval_max_ms",
                0,
            ),
            22,
        )
        self._place(self._range_row("等待", "skip_delay_min_ms", "skip_delay_max_ms", floor, ceiling), 23)
        self._place(
            self._burst_box(
                "跳过",
                "skip_burst_count",
                "skip_burst_interval_min_ms",
                "skip_burst_interval_max_ms",
                0,
            ),
            24,
        )
        self._place(self._ms_row("等待", "after_skip_ms", ceiling), 25)

    def _edit(self, key: str, low: int, high: int) -> NumberEdit:
        edit = NumberEdit(self)
        edit.setRange(low, high)
        edit.setFixedSize(46, 22)
        edit.setStyleSheet(
            "QLineEdit { background: #16181d; color: #eceef2; border: 1px solid #5a6270;"
            " border-radius: 4px; padding: 0 2px; }"
            "QLineEdit:read-only { color: #eceef2; border: 1px solid #3a4150; }"
        )
        edit.setValue(int(load_config()[key]))
        edit.installEventFilter(self)
        self._edits[key] = edit
        return edit

    def eventFilter(self, watched, event) -> bool:
        if (
            not self._editing
            and isinstance(watched, NumberEdit)
            and event.type() == QEvent.MouseButtonPress
            and event.button() == Qt.LeftButton
        ):
            self.editRequested.emit()
            return False
        return super().eventFilter(watched, event)

    def _ink_label(self, text: str, parent: QWidget) -> QLabel:
        label = QLabel(text, parent)
        label.setStyleSheet("color: #eceef2; background: transparent; font-size: 14px; font-weight: 600;")
        return label

    def _count_row(self, prefix: str, key: str, low: int, high: int, suffix: str = "次") -> QWidget:
        row = QWidget(self)
        row.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        edit = self._edit(key, low, high)
        if prefix:
            layout.addWidget(self._ink_label(prefix, row))
        layout.addWidget(edit)
        layout.addWidget(self._ink_label(suffix, row))
        return row

    def _ms_row(self, prefix: str, key: str, ceiling: int) -> QWidget:
        row = QWidget(self)
        row.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        edit = self._edit(key, 0, ceiling)
        if prefix:
            layout.addWidget(self._ink_label(prefix, row))
        layout.addWidget(edit)
        layout.addWidget(self._ink_label("ms", row))
        return row

    def _range_row(self, prefix: str, min_key: str, max_key: str, floor: int, ceiling: int) -> QWidget:
        row = QWidget(self)
        row.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        low = self._edit(min_key, floor, ceiling)
        high = self._edit(max_key, floor, ceiling)
        low.valueChanged.connect(lambda value, a=min_key, b=max_key: self._keep_range(a, b, "min", int(value)))
        high.valueChanged.connect(lambda value, a=min_key, b=max_key: self._keep_range(a, b, "max", int(value)))
        if prefix:
            layout.addWidget(self._ink_label(prefix, row))
        layout.addWidget(low)
        layout.addWidget(self._ink_label("–", row))
        layout.addWidget(high)
        layout.addWidget(self._ink_label("ms", row))
        return row

    def _burst_box(self, label: str, count_key: str, min_key: str, max_key: str, floor: int) -> QWidget:
        box = QWidget(self)
        box.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self._count_row(f"连续点击「{label}」", count_key, 1, 20, "次"))
        layout.addWidget(self._range_row("每次间隔", min_key, max_key, floor, ACTION_INTERVAL_CEILING_MS))
        return box

    def set_editing(self, editing: bool) -> None:
        self._editing = editing
        for edit in self._edits.values():
            edit.setReadOnly(not editing)

    def timing_values(self) -> dict[str, int]:
        return {key: int(edit.value()) for key, edit in self._edits.items()}

    def apply_timing(self, values: dict) -> None:
        for key, edit in self._edits.items():
            if key in values:
                edit.setValue(int(values[key]))

    def _keep_range(self, min_key: str, max_key: str, which: str, value: int) -> None:
        low = value if which == "min" else int(self._edits[min_key].value())
        high = value if which == "max" else int(self._edits[max_key].value())
        if which == "min" and high < low:
            self._edits[max_key].setValue(low)
        elif which == "max" and high < low:
            self._edits[min_key].setValue(high)

    def _place(self, widget: QWidget, index: int) -> None:
        _kind, _text, cx, cy, _w, _h = _node(index)
        widget.adjustSize()
        widget.move(int(cx - widget.sizeHint().width() / 2), int(cy - widget.sizeHint().height() / 2))

    def _draw_nodes(self, painter: QPainter) -> None:
        for index in range(len(_NODES)):
            kind, text, cx, cy, w, h = _node(index)
            rect = QRectF(cx - w / 2, cy - h / 2, w, h)
            path = QPainterPath()
            path.addRoundedRect(rect, 10, 10)
            if kind in ("start", "stop"):
                painter.setPen(Qt.NoPen)
                painter.setBrush(_ACCENT if kind == "start" else _STOP)
                painter.drawPath(path)
                painter.setPen(_ACCENT_INK if kind == "start" else _STOP_TEXT)
                text_rect = rect
            else:
                painter.setPen(QPen(_ACCENT if kind == "dia" else _LINE, 1.4))
                painter.setBrush(_ASK if kind == "dia" else _CARD)
                painter.drawPath(path)
                painter.setPen(_TEXT)
                text_rect = rect.adjusted(10, 6, -10, -6)
            flags = Qt.AlignCenter
            if "\n" in text:
                flags |= Qt.TextWordWrap
            painter.drawText(text_rect, flags, text)

    def _draw_edges(self, painter: QPainter) -> None:
        n = [_node(index) for index in range(len(_NODES))]
        a = _side
        bus_x = n[16][2]
        spine_x = 180
        back_y = 2234
        shot_left = a(*n[1][2:], "left")
        # 主路
        self._arrow(painter, [a(*n[0][2:], "bottom"), a(*n[1][2:], "top")])
        self._arrow(painter, [a(*n[1][2:], "bottom"), a(*n[2][2:], "top")])
        self._arrow(painter, [a(*n[2][2:], "bottom"), a(*n[9][2:], "top")])
        self._arrow(painter, [a(*n[9][2:], "bottom"), a(*n[10][2:], "top")])
        self._arrow(painter, [a(*n[10][2:], "bottom"), a(*n[14][2:], "top")])
        self._arrow(painter, [a(*n[14][2:], "bottom"), a(*n[15][2:], "top")])
        self._arrow(painter, [a(*n[15][2:], "bottom"), a(*n[17][2:], "top")])
        for index in range(17, 25):
            self._arrow(painter, [a(*n[index][2:], "bottom"), a(*n[index + 1][2:], "top")])
        # 没定位到十连
        self._arrow(painter, [a(*n[2][2:], "right"), a(*n[3][2:], "left")])
        self._arrow(painter, [a(*n[3][2:], "bottom"), a(*n[4][2:], "top")])
        self._arrow(painter, [a(*n[3][2:], "right"), a(*n[6][2:], "left")])
        self._arrow(painter, [a(*n[4][2:], "bottom"), a(*n[5][2:], "top")])
        self._wire(painter, [a(*n[4][2:], "right"), QPointF(bus_x, n[4][3])], hop_xs=(n[7][2],))
        self._arrow(painter, [a(*n[6][2:], "bottom"), a(*n[7][2:], "top")])
        self._wire(painter, [a(*n[6][2:], "right"), QPointF(bus_x, n[6][3])])
        self._arrow(painter, [a(*n[7][2:], "bottom"), a(*n[8][2:], "top")])
        # 还有格子没认出来
        self._arrow(painter, [a(*n[10][2:], "right"), a(*n[11][2:], "left")])
        self._arrow(painter, [a(*n[11][2:], "bottom"), a(*n[12][2:], "top")])
        self._arrow(painter, [a(*n[11][2:], "right"), a(*n[13][2:], "left")])
        self._arrow(painter, [a(*n[13][2:], "bottom"), QPointF(n[13][2], n[14][3]), a(*n[14][2:], "right")])
        self._wire(painter, [a(*n[13][2:], "right"), QPointF(bus_x, n[13][3])])
        self._arrow(painter, [a(*n[15][2:], "right"), a(*n[16][2:], "left")])
        self._arrow(painter, [QPointF(bus_x, n[6][3]), a(*n[16][2:], "top")])
        # 回到截图
        self._wire(
            painter,
            [a(*n[5][2:], "bottom"), QPointF(n[5][2], _RETURN_Y), QPointF(spine_x, _RETURN_Y)],
            hop_xs=(n[2][2],),
        )
        self._wire(painter, [a(*n[8][2:], "bottom"), QPointF(n[8][2], _RETURN_Y), QPointF(n[5][2], _RETURN_Y)])
        self._wire(
            painter,
            [a(*n[12][2:], "left"), QPointF(spine_x, n[12][3])],
            hop_xs=(n[10][2],),
        )
        self._wire(painter, [a(*n[25][2:], "bottom"), QPointF(n[25][2], back_y), QPointF(spine_x, back_y)])
        self._arrow(painter, [QPointF(spine_x, back_y), QPointF(spine_x, shot_left.y()), shot_left])

    def _draw_labels(self, painter: QPainter) -> None:
        font = QFont()
        font.setPixelSize(13)
        painter.setFont(font)
        painter.setPen(_ACCENT)
        n = [_node(index) for index in range(len(_NODES))]

        def right(index: int) -> float:
            return n[index][2] + n[index][4] / 2

        def left(index: int) -> float:
            return n[index][2] - n[index][4] / 2

        def bottom(index: int) -> float:
            return n[index][3] + n[index][5] / 2

        def tag(x: float, y: float, text: str) -> None:
            painter.drawText(QRectF(x, y - 9, 36, 18), Qt.AlignLeft | Qt.AlignVCenter, text)

        tag((right(2) + left(3)) / 2 - 10, n[2][3] - 14, "否")
        tag(n[2][2] + 8, bottom(2) + 18, "是")
        tag(n[3][2] + 8, bottom(3) + 18, "是")
        tag((right(3) + left(6)) / 2 - 10, n[3][3] - 14, "否")
        tag(right(4) + 8, n[4][3] - 14, "是")
        tag(n[6][2] + 8, bottom(6) + 18, "否")
        tag(n[4][2] + 8, bottom(4) + 18, "否")
        tag(right(6) + 8, n[6][3] - 14, "是")
        tag(n[10][2] + 8, bottom(10) + 18, "是")
        tag(right(10) + 8, n[10][3] - 14, "否")
        tag(right(11) + 8, n[11][3] - 14, "是")
        tag(n[11][2] + 8, bottom(11) + 18, "否")
        tag(n[13][2] + 8, bottom(13) + 18, "是")
        tag(right(13) + 8, n[13][3] - 14, "否")
        tag(right(15) + 8, n[15][3] - 14, "是")
        tag(n[15][2] + 8, bottom(15) + 18, "否")

    def _arrow(
        self,
        painter: QPainter,
        points: list[QPointF],
        hop_xs: tuple[float, ...] = (),
        hop_ys: tuple[float, ...] = (),
    ) -> None:
        self._wire(painter, points, head=True, hop_xs=hop_xs, hop_ys=hop_ys)

    def _wire(
        self,
        painter: QPainter,
        points: list[QPointF],
        head: bool = False,
        hop_xs: tuple[float, ...] = (),
        hop_ys: tuple[float, ...] = (),
    ) -> None:
        painter.setPen(QPen(_ARROW, 1.6))
        painter.setBrush(Qt.NoBrush)
        last = len(points) - 2
        for index, (start, end) in enumerate(zip(points, points[1:])):
            tip = end
            if head and index == last:
                tip = self._trim_for_head(start, end)
            self._segment(painter, start, tip, hop_xs, hop_ys)
            if head and index == last:
                self._head(painter, start, end)

    def _segment(
        self,
        painter: QPainter,
        start: QPointF,
        end: QPointF,
        hop_xs: tuple[float, ...],
        hop_ys: tuple[float, ...],
    ) -> None:
        if abs(start.y() - end.y()) < 0.5:
            y = start.y()
            x1, x2 = sorted((start.x(), end.x()))
            hops = [x for x in hop_xs if x1 + 10 < x < x2 - 10]
            cursor = x1
            for hop in sorted(hops):
                self._draw_line(painter, QPointF(cursor, y), QPointF(hop - 8, y))
                self._hop_over_vertical(painter, hop, y)
                cursor = hop + 8
            self._draw_line(painter, QPointF(cursor, y), QPointF(x2, y))
            return
        if abs(start.x() - end.x()) < 0.5:
            x = start.x()
            y1, y2 = sorted((start.y(), end.y()))
            hops = [y for y in hop_ys if y1 + 10 < y < y2 - 10]
            cursor = y1
            for hop in sorted(hops):
                self._draw_line(painter, QPointF(x, cursor), QPointF(x, hop - 8))
                self._hop_over_horizontal(painter, x, hop)
                cursor = hop + 8
            self._draw_line(painter, QPointF(x, cursor), QPointF(x, y2))
            return
        self._draw_line(painter, start, end)

    def _draw_line(self, painter: QPainter, start: QPointF, end: QPointF) -> None:
        if abs(start.x() - end.x()) < 0.5 and abs(start.y() - end.y()) < 0.5:
            return
        painter.setPen(QPen(_ARROW, 1.6))
        painter.drawLine(start, end)

    def _hop_over_vertical(self, painter: QPainter, x: float, y: float) -> None:
        path = QPainterPath()
        path.moveTo(x - 8, y)
        path.arcTo(x - 8, y - 8, 16, 16, 180, -180)
        painter.setPen(QPen(_ARROW, 1.6))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)

    def _hop_over_horizontal(self, painter: QPainter, x: float, y: float) -> None:
        path = QPainterPath()
        path.moveTo(x, y - 8)
        path.arcTo(x - 8, y - 8, 16, 16, 90, 180)
        painter.setPen(QPen(_ARROW, 1.6))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)

    def _trim_for_head(self, start: QPointF, end: QPointF) -> QPointF:
        angle = math.atan2(end.y() - start.y(), end.x() - start.x())
        return QPointF(end.x() - math.cos(angle) * 9, end.y() - math.sin(angle) * 9)

    def _head(self, painter: QPainter, start: QPointF, end: QPointF) -> None:
        vx = end.x() - start.x()
        vy = end.y() - start.y()
        length = math.hypot(vx, vy) or 1
        ux, uy = vx / length, vy / length
        px, py = -uy, ux
        base_x = end.x() - ux * 10
        base_y = end.y() - uy * 10
        path = QPainterPath()
        path.moveTo(end)
        path.lineTo(base_x + px * 6, base_y + py * 6)
        path.lineTo(base_x - px * 6, base_y - py * 6)
        path.closeSubpath()
        painter.setPen(Qt.NoPen)
        painter.setBrush(_ARROW)
        painter.drawPath(path)


class FlowView(QGraphicsView):
    _MIN_ZOOM = 0.4
    _MAX_ZOOM = 2.5

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._zoom = 1.0
        self._panning = False
        self._in_pan = False
        self._pan_pos = None
        chart = CycleFlowChart()
        self._chart = chart
        chart.setCursor(Qt.OpenHandCursor)
        chart.installEventFilter(self)
        for child in chart.findChildren(QWidget):
            child.installEventFilter(self)
        scene = QGraphicsScene(self)
        scene.addWidget(chart)
        self.setScene(scene)
        self.setSceneRect(QRectF(chart.rect()))
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setBackgroundBrush(_BG)
        self.setAlignment(Qt.AlignCenter)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorUnderMouse)
        self.setRenderHint(QPainter.Antialiasing)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.viewport().installEventFilter(self)
        self.viewport().setCursor(Qt.OpenHandCursor)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Wheel:
            self._apply_zoom(event.angleDelta().y())
            return True
        if self._in_pan and event.type() in (QEvent.MouseMove, QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
            return True
        if self._panning or (watched is not self.viewport() and not self._over_editor(watched)):
            if self._pan(event):
                return True
        return super().eventFilter(watched, event)

    def _over_editor(self, watched) -> bool:
        widget = watched
        while isinstance(widget, QWidget):
            if isinstance(widget, NumberEdit):
                return True
            widget = widget.parentWidget()
        return False

    def _pan(self, event) -> bool:
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._panning = True
            self._pan_pos = event.globalPosition().toPoint()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            self.viewport().grabMouse()
            return True
        if event.type() == QEvent.MouseMove and self._panning and self._pan_pos is not None:
            pos = event.globalPosition().toPoint()
            delta = pos - self._pan_pos
            self._pan_pos = pos
            self._in_pan = True
            try:
                self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
                self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            finally:
                self._in_pan = False
            return True
        if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton and self._panning:
            self._panning = False
            self.viewport().releaseMouse()
            self.viewport().setCursor(Qt.OpenHandCursor)
            return True
        return False

    def wheelEvent(self, event) -> None:
        self._apply_zoom(event.angleDelta().y())
        event.accept()

    def _apply_zoom(self, delta: int) -> None:
        if delta == 0:
            return
        factor = 1.12 if delta > 0 else 1 / 1.12
        zoom = min(self._MAX_ZOOM, max(self._MIN_ZOOM, self._zoom * factor))
        if abs(zoom - self._zoom) < 1e-4:
            return
        self.scale(zoom / self._zoom, zoom / self._zoom)
        self._zoom = zoom

    def center_on_chart(self) -> None:
        self.centerOn(self.sceneRect().center())

    def set_editing(self, editing: bool) -> None:
        self._chart.set_editing(editing)

    def save_timing(self) -> None:
        saved = save_config(self._chart.timing_values())
        self._chart.apply_timing(saved)

    def reset_timing(self) -> None:
        self._chart.apply_timing(flow_timing_defaults())

    def apply_extreme_timing(self) -> None:
        self._chart.apply_timing(flow_timing_extreme())


class FlowDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("参数设置")
        self.resize(1080, 760)
        self.setStyleSheet("QDialog#FlowDialog { background: #16181d; }")
        self.setObjectName("FlowDialog")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        bar_host = QWidget()
        bar_host.setObjectName("FlowBar")
        bar_host.setAutoFillBackground(True)
        bar_host.setFixedHeight(56)
        bar_host.setStyleSheet("#FlowBar { background: #16181d; }")
        bar = QHBoxLayout(bar_host)
        bar.setContentsMargins(12, 12, 12, 12)
        bar.setSpacing(16)
        self._editing = False
        self._reset_btn = self._danger_button("还原默认设置", self._reset_timing)
        self._extreme_btn = self._danger_button("使用极限设置", self._apply_extreme_timing)
        self._edit_btn = QPushButton("编辑")
        self._edit_btn.setCursor(Qt.PointingHandCursor)
        self._edit_btn.setFixedSize(72, 32)
        self._edit_btn.clicked.connect(self._toggle_edit)
        self._show_edit_button()
        bar.addStretch()
        bar.addWidget(self._reset_btn)
        bar.addWidget(self._extreme_btn)
        bar.addWidget(self._edit_btn)
        layout.addWidget(bar_host)
        self._view = FlowView()
        self._view._chart.editRequested.connect(self._begin_edit)
        layout.addWidget(self._view)

    def _begin_edit(self) -> None:
        if self._editing:
            return
        self._editing = True
        self._view.set_editing(True)
        self._show_save_button()

    def _show_save_button(self) -> None:
        self._edit_btn.setText("保存")
        self._edit_btn.setStyleSheet(
            "QPushButton { background: #2ee6d6; color: #102022; border: 1px solid #2ee6d6;"
            " border-radius: 8px; padding: 4px 12px; min-height: 32px; max-height: 32px; font-weight: 700; }"
            "QPushButton:hover { background: #5ff0e3; border-color: #5ff0e3; }"
        )
    def _show_edit_button(self) -> None:
        self._edit_btn.setText("编辑")
        self._edit_btn.setStyleSheet(
            "QPushButton { background: #353a45; color: #eceef2; border: 1px solid #4d5362;"
            " border-radius: 8px; padding: 4px 12px; min-height: 32px; max-height: 32px; font-weight: 500; }"
            "QPushButton:hover { background: #404652; }"
        )

    def _toggle_edit(self) -> None:
        if not self._editing:
            self._begin_edit()
            return
        self._view.save_timing()
        self._editing = False
        self._view.set_editing(False)
        self._show_edit_button()

    def closeEvent(self, event) -> None:
        if self._editing and not ask_confirm(self, "参数设置", "似乎没有保存参数设置，确认关闭窗口吗？"):
            event.ignore()
            return
        super().closeEvent(event)

    def _danger_button(self, text: str, handler) -> QPushButton:
        btn = QPushButton(text)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedSize(132, 32)
        btn.setStyleSheet(
            "QPushButton { background: #e24b4b; color: #eceef2; border: 1px solid #e24b4b;"
            " border-radius: 8px; padding: 4px 12px; min-height: 32px; max-height: 32px; font-weight: 500; }"
            "QPushButton:hover { background: #ff6b6b; border-color: #ff6b6b; color: #eceef2; }"
            "QPushButton:pressed { background: #c93b3b; border-color: #c93b3b; }"
        )
        btn.clicked.connect(handler)
        return btn

    def _finish_preset_apply(self) -> None:
        self._view.save_timing()
        if self._editing:
            self._editing = False
            self._view.set_editing(False)
            self._show_edit_button()

    def _reset_timing(self) -> None:
        self._view.reset_timing()
        self._finish_preset_apply()

    def _apply_extreme_timing(self) -> None:
        if not ask_confirm(
            self,
            "使用极限设置",
            "此操作将清空当前参数设置并应用极限参数。\n"
            "在配置较低的电脑或网络环境下可能效果不佳，需自行微调。\n\n"
            "确认继续吗？",
            danger=True,
        ):
            return
        self._view.apply_extreme_timing()
        self._finish_preset_apply()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._view.center_on_chart)
