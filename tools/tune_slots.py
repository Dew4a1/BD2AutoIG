"""临时工具：在 gacha_result.png 上按比率标定 10 个等大服装框。

运行：
  .venv\\Scripts\\python.exe tools\\tune_slots.py

操作：
  只能左右拖动；点选后左右方向键微移（Shift 步进更大）
  宽高、顶边都是相对整张图的比率，10 个框共用
  Ctrl+滚轮缩放画面
  点「保存坐标」写出 slot_tune.json 和 gacha_result_boxes.png
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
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

from app.config import save_calibration
from app.jsonutil import read_json, write_json

TOOL_DIR = Path(__file__).resolve().parent
IMAGE_PATH = TOOL_DIR / "gacha_result.png"
JSON_PATH = TOOL_DIR / "slot_tune.json"
PREVIEW_PATH = TOOL_DIR / "gacha_result_boxes.png"

# 相对整张图的起始比率（0~1）
START_SIZE_RATIO = (0.056, 0.445)
START_TOP_RATIO = 0.2825
START_CENTERS_X = [
    0.2162,
    0.2787,
    0.3412,
    0.4037,
    0.4662,
    0.5371,
    0.5996,
    0.6621,
    0.7246,
    0.7871,
]


class SlotBox(QGraphicsRectItem):
    def __init__(self, index: int, x: float, y: float, w: float, h: float) -> None:
        super().__init__(0, 0, w, h)
        self.index = index
        self.locked_y = y
        self.setPos(x, y)
        self.setFlags(
            QGraphicsItem.ItemIsMovable
            | QGraphicsItem.ItemIsSelectable
            | QGraphicsItem.ItemSendsGeometryChanges
        )
        self.setPen(QPen(QColor("#2ee6d6"), 2))
        self.setBrush(QColor(46, 230, 214, 40))
        self.setZValue(1)
        label = QGraphicsSimpleTextItem(str(index + 1), self)
        label.setBrush(QColor("#102022"))
        font = QFont("Microsoft YaHei UI", 12)
        font.setBold(True)
        label.setFont(font)
        label.setPos(6, 4)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange:
            pos = QPointF(value)
            pos.setY(self.locked_y)
            return pos
        return super().itemChange(change, value)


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
        self.setWindowTitle("服装格子校准（临时）")
        self.resize(1280, 800)
        self.boxes: list[SlotBox] = []
        self._syncing = False

        if not IMAGE_PATH.exists():
            raise FileNotFoundError(f"找不到 {IMAGE_PATH}")

        self.pixmap = QPixmap(str(IMAGE_PATH))
        self.scene = QGraphicsScene(self)
        self.scene.addPixmap(self.pixmap)
        self.scene.setSceneRect(QRectF(self.pixmap.rect()))

        self.view = ImageView(self.scene)
        self.view.setDragMode(QGraphicsView.NoDrag)
        self.view.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.view.setBackgroundBrush(QColor("#16181d"))

        self.width_spin = self._ratio_spin("宽 ", " %", 1.0, 20.0, 3)
        self.height_spin = self._ratio_spin("高 ", " %", 10.0, 80.0, 3)
        self.top_spin = self._ratio_spin("顶 ", " %", 0.0, 80.0, 3)
        self.step_spin = self._ratio_spin("步进 ", " %", 0.005, 1.0, 3)
        self.step_spin.setSingleStep(0.005)
        self.step_spin.setValue(0.02)
        self.width_spin.valueChanged.connect(self._apply_layout)
        self.height_spin.valueChanged.connect(self._apply_layout)
        self.top_spin.valueChanged.connect(self._apply_layout)

        save_btn = QPushButton("保存坐标")
        save_btn.clicked.connect(self.save)
        reset_btn = QPushButton("恢复初始")
        reset_btn.clicked.connect(self.reset_boxes)
        fit_btn = QPushButton("适应窗口")
        fit_btn.clicked.connect(self.fit_view)

        hint = QLabel("只能左右移。方向键按「步进」；按住 Shift 为 10 倍。Ctrl+滚轮缩放。")
        hint.setStyleSheet("color:#8b909c;")

        bar = QHBoxLayout()
        bar.addWidget(self.width_spin)
        bar.addWidget(self.height_spin)
        bar.addWidget(self.top_spin)
        bar.addWidget(self.step_spin)
        bar.addWidget(save_btn)
        bar.addWidget(reset_btn)
        bar.addWidget(fit_btn)
        bar.addStretch()
        bar.addWidget(hint)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addLayout(bar)
        layout.addWidget(self.view, stretch=1)
        self.setCentralWidget(root)

        self._load_or_start()
        self._fitted = False

    @staticmethod
    def _ratio_spin(prefix: str, suffix: str, lo: float, hi: float, decimals: int) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(lo, hi)
        spin.setDecimals(decimals)
        spin.setSingleStep(0.1)
        spin.setPrefix(prefix)
        spin.setSuffix(suffix)
        spin.setFocusPolicy(Qt.ClickFocus)
        return spin

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._fitted:
            self.fit_view()
            self._fitted = True

    def keyPressEvent(self, event) -> None:
        self.nudge_selected(event)
        if not event.isAccepted():
            super().keyPressEvent(event)

    def nudge_selected(self, event) -> None:
        img_w = max(1, self.pixmap.width())
        step_ratio = self.step_spin.value() / 100.0
        if event.modifiers() & Qt.ShiftModifier:
            step_ratio *= 10
        step_px = img_w * step_ratio
        if event.key() == Qt.Key_Left:
            dx = -step_px
        elif event.key() == Qt.Key_Right:
            dx = step_px
        else:
            event.ignore()
            return
        moved = False
        for box in self.boxes:
            if box.isSelected():
                box.moveBy(dx, 0)
                moved = True
        if moved:
            event.accept()
        else:
            event.ignore()

    def fit_view(self) -> None:
        self.view.setTransform(QTransform())
        self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)

    def _img_size(self) -> tuple[int, int]:
        return self.pixmap.width(), self.pixmap.height()

    def _px(self) -> tuple[float, float, float]:
        img_w, img_h = self._img_size()
        width = img_w * self.width_spin.value() / 100.0
        height = img_h * self.height_spin.value() / 100.0
        top = img_h * self.top_spin.value() / 100.0
        return width, height, top

    def _load_or_start(self) -> None:
        data = read_json(JSON_PATH, default={})
        if isinstance(data, dict) and data:
            size = data.get("box_size_ratio") or list(START_SIZE_RATIO)
            top = data.get("top_ratio")
            if top is None and data.get("rel_image"):
                top = data["rel_image"][0][1]
            centers = data.get("centers_x")
            if not centers and data.get("rel_image"):
                width_r = size[0]
                centers = [rect[0] + width_r / 2 for rect in data["rel_image"]]
            self._build_boxes(
                centers or START_CENTERS_X,
                float(size[0]),
                float(size[1]),
                float(top if top is not None else START_TOP_RATIO),
            )
            return
        self.reset_boxes()

    def reset_boxes(self) -> None:
        self._build_boxes(
            START_CENTERS_X,
            START_SIZE_RATIO[0],
            START_SIZE_RATIO[1],
            START_TOP_RATIO,
        )

    def _build_boxes(
        self,
        centers_x: list[float],
        width_ratio: float,
        height_ratio: float,
        top_ratio: float,
    ) -> None:
        for box in self.boxes:
            self.scene.removeItem(box)
        self.boxes = []
        self._syncing = True
        self.width_spin.setValue(width_ratio * 100.0)
        self.height_spin.setValue(height_ratio * 100.0)
        self.top_spin.setValue(top_ratio * 100.0)
        self._syncing = False
        img_w, img_h = self._img_size()
        width = img_w * width_ratio
        height = img_h * height_ratio
        top = img_h * top_ratio
        for index, cx in enumerate(list(centers_x)[:10]):
            x = float(cx) * img_w - width / 2
            box = SlotBox(index, x, top, width, height)
            self.scene.addItem(box)
            self.boxes.append(box)
        if self.boxes:
            self.boxes[0].setSelected(True)

    def _apply_layout(self) -> None:
        if self._syncing or not self.boxes:
            return
        width, height, top = self._px()
        img_w, _img_h = self._img_size()
        for box in self.boxes:
            cx = box.pos().x() + box.rect().width() / 2
            box.locked_y = top
            box.setRect(0, 0, width, height)
            box.setPos(cx - width / 2, top)

    def _dump(self) -> dict:
        img_w, img_h = self._img_size()
        width, height, top = self._px()
        width_ratio = width / img_w
        height_ratio = height / img_h
        top_ratio = top / img_h
        top_left = []
        centers = []
        centers_x = []
        rel_image = []
        for box in sorted(self.boxes, key=lambda item: item.index):
            x = box.pos().x()
            y = top
            top_left.append([round(x, 1), round(y, 1)])
            cx = x + width / 2
            cy = y + height / 2
            centers.append([round(cx, 1), round(cy, 1)])
            centers_x.append(round(cx / img_w, 6))
            rel_image.append(
                [
                    round(x / img_w, 6),
                    round(y / img_h, 6),
                    round(width_ratio, 6),
                    round(height_ratio, 6),
                ]
            )
        return {
            "image": IMAGE_PATH.name,
            "image_size": [img_w, img_h],
            "box_size_ratio": [round(width_ratio, 6), round(height_ratio, 6)],
            "top_ratio": round(top_ratio, 6),
            "centers_x": centers_x,
            "center_y": round((top + height / 2) / img_h, 6),
            "top_left_px": top_left,
            "center_px": centers,
            "rel_image": rel_image,
        }

    def save(self) -> None:
        data = self._dump()
        write_json(JSON_PATH, data)
        save_calibration(
            {
                "result_slots": {
                    "count": 10,
                    "centers_x": data["centers_x"],
                    "center_y": data["center_y"],
                    "size": data["box_size_ratio"],
                }
            }
        )
        preview = QPixmap(self.pixmap)
        painter = QPainter(preview)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor("#2ee6d6"))
        pen.setWidth(max(2, self.pixmap.width() // 600))
        painter.setPen(pen)
        font = QFont("Microsoft YaHei UI", max(10, self.pixmap.width() // 120))
        font.setBold(True)
        painter.setFont(font)
        width = int(round(data["box_size_ratio"][0] * self.pixmap.width()))
        height = int(round(data["box_size_ratio"][1] * self.pixmap.height()))
        for index, (x, y) in enumerate(data["top_left_px"], start=1):
            painter.fillRect(int(x), int(y), width, height, QColor(46, 230, 214, 40))
            painter.drawRect(int(x), int(y), width, height)
            painter.fillRect(int(x) + 4, int(y) + 4, 22, 20, QColor(16, 20, 24, 180))
            painter.drawText(int(x) + 4, int(y) + 4, 22, 20, Qt.AlignCenter, str(index))
        painter.end()
        preview.save(str(PREVIEW_PATH))
        QMessageBox.information(
            self,
            "已保存",
            f"坐标：{JSON_PATH.name}\n预览：{PREVIEW_PATH.name}\n已写入 data/calibration.json。",
        )


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = TuneWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
