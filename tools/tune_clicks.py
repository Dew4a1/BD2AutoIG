"""临时工具：截取游戏窗口，拖出三个点击安全框。

运行：
  .venv\\Scripts\\python.exe tools\\tune_clicks.py

三个按钮不在同一画面：
  结果页调「再抽一次」
  弹出确认框时再截一次调「确认」
  抽卡动画时再截一次调「跳过」

操作：
  拖框中间移动，拖边或角自由改大小
  点选后方向键微移；Ctrl+方向键改宽高（Shift 步进更大）
  Ctrl+滚轮缩放画面
  保存后写入 click_tune.json，并更新 data/calibration.json
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGraphicsItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.config import load_calibration, load_config, save_calibration
from app.game_window import capture_window, find_game_window, in_forbidden_zone
from app.jsonutil import read_json, write_json

ROOT = _ROOT
TOOL_DIR = Path(__file__).resolve().parent
JSON_PATH = TOOL_DIR / "click_tune.json"
CAPTURE_PATH = TOOL_DIR / "click_tune.png"
PREVIEW_PATH = TOOL_DIR / "click_tune_boxes.png"

FORBIDDEN = (0.82, 0.85, 1.0, 1.0)

TARGETS = (
    ("click_reroll", "再抽一次", "#2ee6d6", (0.735, 0.905, 0.790, 0.948)),
    ("click_dialog_confirm", "确认", "#f0c24b", (0.530, 0.618, 0.590, 0.662)),
    ("click_skip", "跳过", "#6ea8ff", (0.912439, 0.042783, 0.932532, 0.068681)),
)

_STYLE = """
QMainWindow, QWidget {
    background-color: #16181d;
    color: #eceef2;
}
QLabel { color: #eceef2; }
QLabel#hint { color: #8b909c; }
QPushButton {
    background: #252830;
    color: #eceef2;
    border: 1px solid #5a6270;
    border-radius: 6px;
    padding: 4px 12px;
    min-height: 28px;
}
QPushButton:hover { border-color: #2ee6d6; color: #2ee6d6; }
QComboBox, QDoubleSpinBox {
    background: #1e2128;
    color: #eceef2;
    border: 1px solid #5a6270;
    border-radius: 4px;
    min-height: 28px;
    padding: 0 6px;
}
QCheckBox { color: #eceef2; spacing: 6px; }
"""


def _as_box(value, fallback: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    if isinstance(value, (list, tuple)) and len(value) >= 4:
        x0, y0, x1, y1 = (float(value[0]), float(value[1]), float(value[2]), float(value[3]))
        if x1 > x0 and y1 > y0:
            return x0, y0, x1, y1
    return fallback


_CURSORS = {
    "tl": Qt.SizeFDiagCursor,
    "tr": Qt.SizeBDiagCursor,
    "bl": Qt.SizeBDiagCursor,
    "br": Qt.SizeFDiagCursor,
    "l": Qt.SizeHorCursor,
    "r": Qt.SizeHorCursor,
    "t": Qt.SizeVerCursor,
    "b": Qt.SizeVerCursor,
    "move": Qt.SizeAllCursor,
}


class ClickBox(QGraphicsRectItem):
    def __init__(
        self,
        key: str,
        title: str,
        color: str,
        ratios: tuple[float, float, float, float],
        image_size,
    ) -> None:
        super().__init__(0, 0, 10, 10)
        self.key = key
        self.title = title
        self.color = QColor(color)
        self._image_size = image_size
        self._drag: tuple[str, QPointF, QRectF] | None = None
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.SizeAllCursor)
        self.setZValue(2)
        label = QGraphicsSimpleTextItem(title, self)
        label.setBrush(QColor("#102022"))
        font = QFont("Microsoft YaHei UI", 11)
        font.setBold(True)
        label.setFont(font)
        label.setPos(8, 4)
        label.setAcceptedMouseButtons(Qt.NoButton)
        self._label = label
        self.set_ratios(ratios)
        self._refresh_style()

    def _view_scale(self) -> float:
        if self.scene() is None or not self.scene().views():
            return 1.0
        return max(abs(self.scene().views()[0].transform().m11()), 0.05)

    def _margin(self) -> float:
        return max(10.0, 12.0 / self._view_scale())

    def boundingRect(self):
        pad = self._margin() + 2.0
        return self.rect().adjusted(-pad, -pad, pad, pad)

    def shape(self):
        path = QPainterPath()
        path.addRect(self.boundingRect())
        return path

    def _refresh_style(self) -> None:
        selected = self.isSelected()
        self.setPen(QPen(self.color, 3 if selected else 2))
        fill = QColor(self.color)
        fill.setAlpha(70 if selected else 40)
        self.setBrush(fill)
        self.update()

    def paint(self, painter, option, widget=None) -> None:
        super().paint(painter, option, widget)
        size = self._margin()
        painter.setBrush(QColor("#f4f6f8"))
        painter.setPen(QPen(QColor("#102022"), 0))
        rect = self.rect()
        for x, y in (
            (rect.left(), rect.top()),
            (rect.center().x(), rect.top()),
            (rect.right(), rect.top()),
            (rect.left(), rect.center().y()),
            (rect.right(), rect.center().y()),
            (rect.left(), rect.bottom()),
            (rect.center().x(), rect.bottom()),
            (rect.right(), rect.bottom()),
        ):
            painter.drawRect(QRectF(x - size / 2, y - size / 2, size, size))

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemSelectedHasChanged:
            self._refresh_style()
        return super().itemChange(change, value)

    def _notify_window(self) -> None:
        if self.scene() is None or not self.scene().views():
            return
        window = self.scene().views()[0].window()
        if isinstance(window, TuneWindow):
            window._refresh_spins()

    def set_ratios(self, ratios: tuple[float, float, float, float]) -> None:
        img_w, img_h = self._image_size()
        x0, y0, x1, y1 = ratios
        self._apply_box(x0 * img_w, y0 * img_h, (x1 - x0) * img_w, (y1 - y0) * img_h)

    def ratios(self) -> tuple[float, float, float, float]:
        img_w, img_h = self._image_size()
        x = self.pos().x()
        y = self.pos().y()
        w = self.rect().width()
        h = self.rect().height()
        return (
            x / max(1.0, img_w),
            y / max(1.0, img_h),
            (x + w) / max(1.0, img_w),
            (y + h) / max(1.0, img_h),
        )

    def scene_rect(self) -> QRectF:
        return QRectF(self.pos().x(), self.pos().y(), self.rect().width(), self.rect().height())

    def _hit_mode(self, local: QPointF) -> str:
        rect = self.rect()
        m = self._margin()
        x, y = local.x(), local.y()
        left = abs(x - rect.left()) <= m
        right = abs(x - rect.right()) <= m
        top = abs(y - rect.top()) <= m
        bottom = abs(y - rect.bottom()) <= m
        if left and top:
            return "tl"
        if right and top:
            return "tr"
        if left and bottom:
            return "bl"
        if right and bottom:
            return "br"
        if left:
            return "l"
        if right:
            return "r"
        if top:
            return "t"
        if bottom:
            return "b"
        if rect.contains(local):
            return "move"
        return ""

    def hoverMoveEvent(self, event) -> None:
        mode = self._hit_mode(event.pos())
        self.setCursor(_CURSORS.get(mode, Qt.ArrowCursor))
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        mode = self._hit_mode(event.pos())
        if not mode:
            super().mousePressEvent(event)
            return
        self.setSelected(True)
        self._drag = (mode, event.scenePos(), self.scene_rect())
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag is None:
            super().mouseMoveEvent(event)
            return
        mode, origin, start = self._drag
        delta = event.scenePos() - origin
        x, y, w, h = start.x(), start.y(), start.width(), start.height()
        if "l" in mode:
            x += delta.x()
            w -= delta.x()
        if "r" in mode:
            w += delta.x()
        if "t" in mode:
            y += delta.y()
            h -= delta.y()
        if "b" in mode:
            h += delta.y()
        if mode == "move":
            x += delta.x()
            y += delta.y()
        self._apply_box(x, y, w, h)
        self._notify_window()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag = None
        super().mouseReleaseEvent(event)

    def nudge(self, dx: float, dy: float) -> None:
        rect = self.scene_rect()
        self._apply_box(rect.x() + dx, rect.y() + dy, rect.width(), rect.height())

    def nudge_size(self, dw: float, dh: float) -> None:
        rect = self.scene_rect()
        self._apply_box(rect.x(), rect.y(), rect.width() + dw, rect.height() + dh)

    def _apply_box(self, x: float, y: float, w: float, h: float) -> None:
        img_w, img_h = self._image_size()
        if w < 0:
            x += w
            w = -w
        if h < 0:
            y += h
            h = -h
        self.prepareGeometryChange()
        w = min(max(w, 12.0), max(12.0, img_w))
        h = min(max(h, 12.0), max(12.0, img_h))
        x = min(max(x, 0.0), max(0.0, img_w - w))
        y = min(max(y, 0.0), max(0.0, img_h - h))
        self.setPos(x, y)
        self.setRect(0, 0, w, h)


class ImageView(QGraphicsView):
    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.ControlModifier:
            factor = 1.12 if event.angleDelta().y() > 0 else 1 / 1.12
            self.scale(factor, factor)
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event) -> None:
        window = self.window()
        if isinstance(window, TuneWindow):
            window.nudge_selected(event)
            if event.isAccepted():
                return
        super().keyPressEvent(event)


class TuneWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("点击框校准（临时）")
        self.resize(1320, 860)
        self.pixmap = QPixmap()
        self.boxes: dict[str, ClickBox] = {}
        self._bg = None
        self._forbidden_item = None
        self._syncing = False
        self._fitted = False

        self.scene = QGraphicsScene(self)
        self.view = ImageView(self.scene)
        self.view.setDragMode(QGraphicsView.NoDrag)
        self.view.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.view.setBackgroundBrush(QColor("#16181d"))

        self.target = QComboBox()
        for key, title, _color, _box in TARGETS:
            self.target.addItem(title, key)
        self.target.currentIndexChanged.connect(self._on_target_changed)

        self.only_current = QCheckBox("只显示当前")
        self.only_current.toggled.connect(self._apply_visibility)

        self.left_spin = self._ratio_spin("左 ")
        self.top_spin = self._ratio_spin("上 ")
        self.right_spin = self._ratio_spin("右 ")
        self.bottom_spin = self._ratio_spin("下 ")
        for spin in (self.left_spin, self.top_spin, self.right_spin, self.bottom_spin):
            spin.valueChanged.connect(self._apply_spins)

        self.step_spin = self._ratio_spin("步进 ", lo=0.005, hi=2.0)
        self.step_spin.setSingleStep(0.005)
        self.step_spin.setValue(0.02)

        capture_btn = QPushButton("截取游戏")
        capture_btn.clicked.connect(self.capture_game)
        open_btn = QPushButton("打开图片")
        open_btn.clicked.connect(self.open_image)
        save_btn = QPushButton("保存并写入配置")
        save_btn.clicked.connect(self.save)
        reset_btn = QPushButton("恢复默认")
        reset_btn.clicked.connect(self.reset_boxes)
        fit_btn = QPushButton("适应窗口")
        fit_btn.clicked.connect(self.fit_view)

        hint = QLabel("拖中间移动，拖边或角改大小。方向键微移，Ctrl+方向键改宽高，Shift 十倍。Ctrl+滚轮缩放。")
        hint.setObjectName("hint")

        bar = QHBoxLayout()
        bar.addWidget(capture_btn)
        bar.addWidget(open_btn)
        bar.addWidget(self.target)
        bar.addWidget(self.only_current)
        bar.addWidget(self.left_spin)
        bar.addWidget(self.top_spin)
        bar.addWidget(self.right_spin)
        bar.addWidget(self.bottom_spin)
        bar.addWidget(self.step_spin)
        bar.addWidget(save_btn)
        bar.addWidget(reset_btn)
        bar.addWidget(fit_btn)
        bar.addStretch()

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addLayout(bar)
        layout.addWidget(hint)
        layout.addWidget(self.view, stretch=1)
        self.setCentralWidget(root)

        self.scene.selectionChanged.connect(self._on_selection_changed)
        self._load_image_and_boxes()

    @staticmethod
    def _ratio_spin(prefix: str, lo: float = 0.0, hi: float = 100.0) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(lo, hi)
        spin.setDecimals(3)
        spin.setSingleStep(0.05)
        spin.setPrefix(prefix)
        spin.setSuffix(" %")
        spin.setFocusPolicy(Qt.ClickFocus)
        spin.setMinimumWidth(110)
        return spin

    def _image_size(self) -> tuple[float, float]:
        if self.pixmap.isNull():
            return 1600.0, 900.0
        return float(self.pixmap.width()), float(self.pixmap.height())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._fitted and not self.pixmap.isNull():
            self.fit_view()
            self._fitted = True

    def keyPressEvent(self, event) -> None:
        self.nudge_selected(event)
        if not event.isAccepted():
            super().keyPressEvent(event)

    def nudge_selected(self, event) -> None:
        img_w, img_h = self._image_size()
        step = self.step_spin.value() / 100.0
        if event.modifiers() & Qt.ShiftModifier:
            step *= 10
        dx = dy = dw = dh = 0.0
        if event.key() == Qt.Key_Left:
            dx = -img_w * step
            dw = -img_w * step
        elif event.key() == Qt.Key_Right:
            dx = img_w * step
            dw = img_w * step
        elif event.key() == Qt.Key_Up:
            dy = -img_h * step
            dh = -img_h * step
        elif event.key() == Qt.Key_Down:
            dy = img_h * step
            dh = img_h * step
        else:
            event.ignore()
            return
        resize = bool(event.modifiers() & Qt.ControlModifier)
        moved = False
        for box in self.boxes.values():
            if not box.isSelected():
                continue
            if resize:
                box.nudge_size(dw, dh)
            else:
                box.nudge(dx, dy)
            moved = True
        if moved:
            self._refresh_spins()
            event.accept()
        else:
            event.ignore()

    def fit_view(self) -> None:
        if self.pixmap.isNull():
            return
        self.view.setTransform(QTransform())
        self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)

    def _load_image_and_boxes(self) -> None:
        if self._try_capture(silent=True):
            return
        if CAPTURE_PATH.exists():
            self._set_pixmap(QPixmap(str(CAPTURE_PATH)))
            return
        QMessageBox.information(
            self,
            "还没有截图",
            "没找到游戏窗口。把无限抽抽乐开到窗口化，再点「截取游戏」。",
        )

    def capture_game(self) -> None:
        if not self._try_capture(silent=False):
            return

    def _try_capture(self, silent: bool) -> bool:
        cfg = load_config()
        keywords = cfg.get("window_title_keywords") or ["BrownDust", "棕色尘埃"]
        game = find_game_window(keywords)
        if game is None:
            if not silent:
                QMessageBox.warning(self, "截不到", "找不到棕色尘埃2 窗口。请先窗口化打开游戏。")
            return False
        shot = capture_window(game.hwnd)
        if shot is None or shot.isNull():
            if not silent:
                QMessageBox.warning(self, "截不到", "已找到窗口，但截图失败。")
            return False
        shot.save(str(CAPTURE_PATH), "PNG")
        self._set_pixmap(shot)
        return True

    def open_image(self) -> None:
        path, _ok = QFileDialog.getOpenFileName(
            self,
            "打开截图",
            str(ROOT),
            "图片 (*.png *.jpg *.jpeg *.bmp)",
        )
        if not path:
            return
        pixmap = QPixmap(path)
        if pixmap.isNull():
            QMessageBox.warning(self, "打不开", "这张图读不出来。")
            return
        self._set_pixmap(pixmap)

    def _set_pixmap(self, pixmap: QPixmap) -> None:
        old_ratios = {key: box.ratios() for key, box in self.boxes.items()}
        self.pixmap = pixmap
        if self._bg is not None:
            self.scene.removeItem(self._bg)
        self._bg = self.scene.addPixmap(pixmap)
        self._bg.setZValue(0)
        self.scene.setSceneRect(QRectF(pixmap.rect()))
        self._draw_forbidden()
        if self.boxes:
            for key, box in self.boxes.items():
                box.set_ratios(old_ratios[key])
        else:
            self._build_boxes(self._initial_ratios())
        self._apply_visibility()
        self._refresh_spins()
        self.fit_view()
        self._fitted = True

    def _draw_forbidden(self) -> None:
        if self._forbidden_item is not None:
            self.scene.removeItem(self._forbidden_item)
            self._forbidden_item = None
        if self.pixmap.isNull():
            return
        img_w, img_h = self._image_size()
        x0, y0, x1, y1 = FORBIDDEN
        item = QGraphicsRectItem(x0 * img_w, y0 * img_h, (x1 - x0) * img_w, (y1 - y0) * img_h)
        item.setPen(QPen(QColor("#ff5a6a"), 2, Qt.DashLine))
        item.setBrush(QColor(255, 90, 106, 50))
        item.setZValue(1)
        item.setFlag(QGraphicsItem.ItemIsSelectable, False)
        label = QGraphicsSimpleTextItem("禁区：确定结果", item)
        label.setBrush(QColor("#ffd0d4"))
        font = QFont("Microsoft YaHei UI", 11)
        font.setBold(True)
        label.setFont(font)
        label.setPos(8, 8)
        self.scene.addItem(item)
        self._forbidden_item = item

    def _initial_ratios(self) -> dict[str, tuple[float, float, float, float]]:
        ratios = {key: default for key, _title, _color, default in TARGETS}
        data = read_json(JSON_PATH, default={})
        if isinstance(data, dict) and data.get("boxes"):
            boxes = data.get("boxes") or {}
            for key in ratios:
                if key in boxes:
                    ratios[key] = _as_box(boxes[key], ratios[key])
            return ratios
        calib = load_calibration()
        for key in ratios:
            ratios[key] = _as_box(calib.get(f"{key}_box"), ratios[key])
        return ratios

    def reset_boxes(self) -> None:
        defaults = {key: default for key, _title, _color, default in TARGETS}
        if self.boxes:
            for key, box in self.boxes.items():
                box.set_ratios(defaults[key])
            self._refresh_spins()
            return
        if not self.pixmap.isNull():
            self._build_boxes(defaults)

    def _build_boxes(self, ratios: dict[str, tuple[float, float, float, float]]) -> None:
        for box in self.boxes.values():
            self.scene.removeItem(box)
        self.boxes = {}
        for key, title, color, default in TARGETS:
            box = ClickBox(key, title, color, ratios.get(key, default), self._image_size)
            self.scene.addItem(box)
            self.boxes[key] = box
        first = self.boxes[TARGETS[0][0]]
        first.setSelected(True)
        self._refresh_spins()

    def _current_box(self) -> ClickBox | None:
        key = self.target.currentData()
        return self.boxes.get(key)

    def _on_target_changed(self) -> None:
        box = self._current_box()
        if box is None:
            return
        self.scene.clearSelection()
        box.setSelected(True)
        box.setZValue(4)
        for other in self.boxes.values():
            if other is not box:
                other.setZValue(2)
        self._apply_visibility()
        self._refresh_spins()

    def _on_selection_changed(self) -> None:
        for box in self.boxes.values():
            if box.isSelected():
                index = self.target.findData(box.key)
                if index >= 0 and index != self.target.currentIndex():
                    self._syncing = True
                    self.target.setCurrentIndex(index)
                    self._syncing = False
                break
        self._refresh_spins()

    def _apply_visibility(self) -> None:
        current = self.target.currentData()
        only = self.only_current.isChecked()
        for key, box in self.boxes.items():
            box.setVisible((not only) or key == current)

    def _refresh_spins(self) -> None:
        box = self._current_box()
        if box is None:
            return
        x0, y0, x1, y1 = box.ratios()
        self._syncing = True
        self.left_spin.setValue(x0 * 100.0)
        self.top_spin.setValue(y0 * 100.0)
        self.right_spin.setValue(x1 * 100.0)
        self.bottom_spin.setValue(y1 * 100.0)
        self._syncing = False

    def _apply_spins(self) -> None:
        if self._syncing:
            return
        box = self._current_box()
        if box is None:
            return
        x0 = self.left_spin.value() / 100.0
        y0 = self.top_spin.value() / 100.0
        x1 = self.right_spin.value() / 100.0
        y1 = self.bottom_spin.value() / 100.0
        if x1 <= x0 + 0.002 or y1 <= y0 + 0.002:
            return
        box.set_ratios((x0, y0, x1, y1))

    def _dump(self) -> dict:
        img_w, img_h = self._image_size()
        boxes = {}
        centers = {}
        for key, _title, _color, _default in TARGETS:
            box = self.boxes[key]
            ratios = [round(value, 6) for value in box.ratios()]
            boxes[key] = ratios
            centers[key] = [round((ratios[0] + ratios[2]) / 2, 6), round((ratios[1] + ratios[3]) / 2, 6)]
        return {
            "image": CAPTURE_PATH.name,
            "image_size": [int(img_w), int(img_h)],
            "boxes": boxes,
            "centers": centers,
            "forbidden": list(FORBIDDEN),
        }

    def save(self) -> None:
        if self.pixmap.isNull() or not self.boxes:
            QMessageBox.warning(self, "还没截图", "先截取游戏窗口，再调框、再保存。")
            return
        data = self._dump()
        hits_forbidden = []
        for key, title, _color, _default in TARGETS:
            x0, y0, x1, y1 = data["boxes"][key]
            samples = (
                (x0, y0),
                (x1, y0),
                (x0, y1),
                (x1, y1),
                ((x0 + x1) / 2, (y0 + y1) / 2),
            )
            if any(in_forbidden_zone(px, py) for px, py in samples):
                hits_forbidden.append(title)
        if hits_forbidden:
            QMessageBox.warning(
                self,
                "碰到禁区",
                "这些框碰到了金色「确定结果」区域：\n" + "、".join(hits_forbidden) + "\n先缩小或左移，再保存。",
            )
            return
        write_json(JSON_PATH, data)
        self.pixmap.save(str(CAPTURE_PATH), "PNG")
        updates = {}
        for key, ratios in data["boxes"].items():
            updates[f"{key}_box"] = ratios
            updates[key] = data["centers"][key]
        save_calibration(updates)
        self._save_preview(data)
        QMessageBox.information(
            self,
            "已保存",
            f"坐标：{JSON_PATH.name}\n预览：{PREVIEW_PATH.name}\n已写入 data/calibration.json，主程序下次点击会用这些框。",
        )

    def _save_preview(self, data: dict) -> None:
        preview = QPixmap(self.pixmap)
        painter = QPainter(preview)
        painter.setRenderHint(QPainter.Antialiasing)
        img_w, img_h = self._image_size()
        fx0, fy0, fx1, fy1 = FORBIDDEN
        painter.fillRect(
            int(fx0 * img_w),
            int(fy0 * img_h),
            int((fx1 - fx0) * img_w),
            int((fy1 - fy0) * img_h),
            QColor(255, 90, 106, 50),
        )
        font = QFont("Microsoft YaHei UI", max(12, int(img_w) // 90))
        font.setBold(True)
        painter.setFont(font)
        for key, title, color, _default in TARGETS:
            x0, y0, x1, y1 = data["boxes"][key]
            px, py = int(x0 * img_w), int(y0 * img_h)
            pw, ph = int((x1 - x0) * img_w), int((y1 - y0) * img_h)
            fill = QColor(color)
            fill.setAlpha(50)
            painter.fillRect(px, py, pw, ph, fill)
            pen = QPen(QColor(color))
            pen.setWidth(max(2, int(img_w) // 600))
            painter.setPen(pen)
            painter.drawRect(px, py, pw, ph)
            painter.setPen(QColor("#102022"))
            painter.drawText(px + 6, py + 22, title)
        painter.end()
        preview.save(str(PREVIEW_PATH))


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(_STYLE)
    window = TuneWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
