"""手动框出图集上的 +0～+5。六个框始终是同样大的正方形。

运行：
  .venv\\Scripts\\python.exe tools\\tune_plus_badges.py

操作：
  拖框移动；点选后方向键微移（Shift 十倍）
  改「边长」会同时改六个框
  Ctrl+滚轮缩放画面
  保存后写入 tools/plus_tune.json，并裁到 data/plus/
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
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.jsonutil import read_json, write_json

ROOT = _ROOT
TOOL_DIR = Path(__file__).resolve().parent
JSON_PATH = TOOL_DIR / "plus_tune.json"
DEST_DIR = ROOT / "data" / "plus"
DEFAULT_ATLAS = (
    ROOT.parent
    / "Brown-Dust-2-Asset"
    / "ui"
    / "atlas"
    / "gui"
    / "sactx-3-1024x1024-Uncompressed-GUI1-3bf46b76.png"
)

# 先前自动裁的中心，边长 88，方便你接着微调
DEFAULT_SIZE = 88
DEFAULT_CENTERS = {
    0: (569, 788),
    1: (908, 823),
    2: (766, 905),
    3: (672, 905),
    4: (566, 714),
    5: (439, 687),
}
COLORS = {
    0: "#c8ccd4",
    1: "#6ea8ff",
    2: "#5ad0ff",
    3: "#c08cff",
    4: "#b07cff",
    5: "#2ee6d6",
}

_STYLE = """
QMainWindow, QWidget {
    background-color: #16181d;
    color: #eceef2;
}
QLabel { color: #eceef2; }
QLabel#hint { color: #8b909c; }
QLabel#preview {
    background: #12141a;
    border: 1px solid #2e323c;
    border-radius: 6px;
}
QPushButton {
    background: #252830;
    color: #eceef2;
    border: 1px solid #5a6270;
    border-radius: 6px;
    padding: 4px 12px;
    min-height: 28px;
}
QPushButton:hover { border-color: #2ee6d6; color: #2ee6d6; }
QSpinBox {
    background: #1e2128;
    color: #eceef2;
    border: 1px solid #5a6270;
    border-radius: 4px;
    min-height: 28px;
    padding: 0 6px;
}
"""


def _center_to_topleft(cx: float, cy: float, size: float, img_w: float, img_h: float) -> tuple[float, float]:
    x = min(max(cx - size / 2, 0.0), max(0.0, img_w - size))
    y = min(max(cy - size / 2, 0.0), max(0.0, img_h - size))
    return x, y


class SquareBox(QGraphicsRectItem):
    def __init__(self, plus: int, color: str, x: float, y: float, size: float) -> None:
        super().__init__(0, 0, size, size)
        self.plus = plus
        self.color = QColor(color)
        self._drag_origin: QPointF | None = None
        self._drag_start: QPointF | None = None
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.SizeAllCursor)
        self.setZValue(2)
        self.setPos(x, y)
        label = QGraphicsSimpleTextItem(f"+{plus}", self)
        label.setBrush(QColor("#102022"))
        font = QFont("Microsoft YaHei UI", 10)
        font.setBold(True)
        label.setFont(font)
        label.setPos(6, 4)
        label.setAcceptedMouseButtons(Qt.NoButton)
        self._refresh_style()

    def _refresh_style(self) -> None:
        selected = self.isSelected()
        self.setPen(QPen(self.color, 3 if selected else 2))
        fill = QColor(self.color)
        fill.setAlpha(70 if selected else 36)
        self.setBrush(fill)
        self.update()

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemSelectedHasChanged:
            self._refresh_style()
        return super().itemChange(change, value)

    def window(self) -> TuneWindow | None:
        if self.scene() is None or not self.scene().views():
            return None
        window = self.scene().views()[0].window()
        return window if isinstance(window, TuneWindow) else None

    def set_square(self, x: float, y: float, size: float) -> None:
        img_w, img_h = self.window()._image_size() if self.window() else (1024.0, 1024.0)
        size = min(max(size, 16.0), min(img_w, img_h))
        x = min(max(x, 0.0), max(0.0, img_w - size))
        y = min(max(y, 0.0), max(0.0, img_h - size))
        self.prepareGeometryChange()
        self.setPos(x, y)
        self.setRect(0, 0, size, size)

    def hoverMoveEvent(self, event) -> None:
        self.setCursor(Qt.SizeAllCursor)
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        self.setSelected(True)
        self._drag_origin = event.scenePos()
        self._drag_start = self.pos()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_origin is None or self._drag_start is None:
            super().mouseMoveEvent(event)
            return
        delta = event.scenePos() - self._drag_origin
        self.set_square(
            self._drag_start.x() + delta.x(),
            self._drag_start.y() + delta.y(),
            self.rect().width(),
        )
        window = self.window()
        if window is not None:
            window.refresh_previews()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_origin = None
        self._drag_start = None
        super().mouseReleaseEvent(event)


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
        self.setWindowTitle("加值图标裁切")
        self.resize(1280, 900)
        self.pixmap = QPixmap()
        self.boxes: dict[int, SquareBox] = {}
        self._bg = None
        self._syncing = False
        self._fitted = False
        self.image_path = DEFAULT_ATLAS

        self.scene = QGraphicsScene(self)
        self.view = ImageView(self.scene)
        self.view.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.view.setBackgroundBrush(QColor("#16181d"))

        self.size_spin = QSpinBox()
        self.size_spin.setRange(16, 256)
        self.size_spin.setPrefix("边长 ")
        self.size_spin.setSuffix(" px")
        self.size_spin.setValue(DEFAULT_SIZE)
        self.size_spin.setMinimumWidth(130)
        self.size_spin.valueChanged.connect(self._on_size_changed)

        self.step_spin = QSpinBox()
        self.step_spin.setRange(1, 32)
        self.step_spin.setPrefix("步进 ")
        self.step_spin.setValue(1)
        self.step_spin.setMinimumWidth(100)

        open_btn = QPushButton("打开图集")
        open_btn.clicked.connect(self.open_image)
        save_btn = QPushButton("保存并裁切")
        save_btn.clicked.connect(self.save)
        reset_btn = QPushButton("恢复默认位置")
        reset_btn.clicked.connect(self.reset_boxes)
        fit_btn = QPushButton("适应窗口")
        fit_btn.clicked.connect(self.fit_view)

        hint = QLabel("六个框一样大。拖框对齐字形，改边长一起变。方向键微移，Shift 十倍。Ctrl+滚轮缩放。")
        hint.setObjectName("hint")

        bar = QHBoxLayout()
        bar.addWidget(open_btn)
        bar.addWidget(self.size_spin)
        bar.addWidget(self.step_spin)
        bar.addWidget(save_btn)
        bar.addWidget(reset_btn)
        bar.addWidget(fit_btn)
        bar.addStretch()

        preview_row = QHBoxLayout()
        preview_row.addWidget(QLabel("预览"))
        self.previews: dict[int, QLabel] = {}
        for plus in range(6):
            label = QLabel()
            label.setObjectName("preview")
            label.setFixedSize(72, 72)
            label.setAlignment(Qt.AlignCenter)
            label.setToolTip(f"+{plus}")
            self.previews[plus] = label
            preview_row.addWidget(label)
        preview_row.addStretch()

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addLayout(bar)
        layout.addWidget(hint)
        layout.addLayout(preview_row)
        layout.addWidget(self.view, stretch=1)
        self.setCentralWidget(root)

        self._load_image()

    def _image_size(self) -> tuple[float, float]:
        if self.pixmap.isNull():
            return 1024.0, 1024.0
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
        step = float(self.step_spin.value())
        if event.modifiers() & Qt.ShiftModifier:
            step *= 10
        dx = dy = 0.0
        if event.key() == Qt.Key_Left:
            dx = -step
        elif event.key() == Qt.Key_Right:
            dx = step
        elif event.key() == Qt.Key_Up:
            dy = -step
        elif event.key() == Qt.Key_Down:
            dy = step
        else:
            event.ignore()
            return
        moved = False
        size = float(self.size_spin.value())
        for box in self.boxes.values():
            if not box.isSelected():
                continue
            box.set_square(box.pos().x() + dx, box.pos().y() + dy, size)
            moved = True
        if moved:
            self.refresh_previews()
            event.accept()
        else:
            event.ignore()

    def fit_view(self) -> None:
        if self.pixmap.isNull():
            return
        self.view.setTransform(QTransform())
        self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)

    def _load_image(self) -> None:
        path = DEFAULT_ATLAS
        saved = read_json(JSON_PATH, default={})
        if isinstance(saved, dict) and saved.get("image"):
            candidate = Path(str(saved["image"]))
            if candidate.exists():
                path = candidate
        if path.exists():
            self._set_pixmap(QPixmap(str(path)), path)
            return
        QMessageBox.information(self, "没有图集", "找不到默认图集，请点「打开图集」选那张 GUI1 页。")

    def open_image(self) -> None:
        start = str(self.image_path.parent if self.image_path.exists() else ROOT)
        path, _ok = QFileDialog.getOpenFileName(self, "打开图集", start, "图片 (*.png *.jpg *.jpeg *.bmp)")
        if not path:
            return
        pixmap = QPixmap(path)
        if pixmap.isNull():
            QMessageBox.warning(self, "打不开", "这张图读不出来。")
            return
        self._set_pixmap(pixmap, Path(path))

    def _set_pixmap(self, pixmap: QPixmap, path: Path) -> None:
        old = self._current_layout()
        self.pixmap = pixmap
        self.image_path = path
        if self._bg is not None:
            self.scene.removeItem(self._bg)
        self._bg = self.scene.addPixmap(pixmap)
        self._bg.setZValue(0)
        self.scene.setSceneRect(QRectF(pixmap.rect()))
        self._build_boxes(old)
        self.fit_view()
        self._fitted = True

    def _current_layout(self) -> dict:
        if not self.boxes:
            saved = read_json(JSON_PATH, default={})
            if isinstance(saved, dict) and saved.get("boxes"):
                return saved
            return {}
        return self._dump()

    def _build_boxes(self, layout: dict) -> None:
        for box in self.boxes.values():
            self.scene.removeItem(box)
        self.boxes = {}
        img_w, img_h = self._image_size()
        size = DEFAULT_SIZE
        positions: dict[int, tuple[float, float]] = {}
        if layout.get("size"):
            size = int(layout["size"])
        boxes = layout.get("boxes") if isinstance(layout.get("boxes"), dict) else {}
        for plus in range(6):
            raw = boxes.get(str(plus), boxes.get(plus))
            if isinstance(raw, (list, tuple)) and len(raw) >= 2:
                positions[plus] = (float(raw[0]), float(raw[1]))
            else:
                cx, cy = DEFAULT_CENTERS[plus]
                positions[plus] = _center_to_topleft(cx, cy, size, img_w, img_h)
        self._syncing = True
        self.size_spin.setValue(int(size))
        self._syncing = False
        for plus in range(6):
            x, y = positions[plus]
            box = SquareBox(plus, COLORS[plus], x, y, float(size))
            self.scene.addItem(box)
            self.boxes[plus] = box
        self.boxes[0].setSelected(True)
        self.refresh_previews()

    def reset_boxes(self) -> None:
        img_w, img_h = self._image_size()
        size = float(self.size_spin.value())
        for plus, box in self.boxes.items():
            cx, cy = DEFAULT_CENTERS[plus]
            x, y = _center_to_topleft(cx, cy, size, img_w, img_h)
            box.set_square(x, y, size)
        self.refresh_previews()

    def _on_size_changed(self, value: int) -> None:
        if self._syncing or not self.boxes:
            return
        size = float(value)
        for box in self.boxes.values():
            box.set_square(box.pos().x(), box.pos().y(), size)
        self.refresh_previews()

    def refresh_previews(self) -> None:
        if self.pixmap.isNull():
            return
        size = max(1, int(self.size_spin.value()))
        for plus, box in self.boxes.items():
            x = int(round(box.pos().x()))
            y = int(round(box.pos().y()))
            crop = self.pixmap.copy(x, y, size, size)
            self.previews[plus].setPixmap(
                crop.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )

    def _dump(self) -> dict:
        img_w, img_h = self._image_size()
        size = int(self.size_spin.value())
        boxes = {}
        for plus, box in self.boxes.items():
            boxes[str(plus)] = [round(box.pos().x(), 2), round(box.pos().y(), 2)]
        return {
            "image": str(self.image_path),
            "image_size": [int(img_w), int(img_h)],
            "size": size,
            "boxes": boxes,
        }

    def save(self) -> None:
        if self.pixmap.isNull() or not self.boxes:
            QMessageBox.warning(self, "还没打开图", "先打开图集再保存。")
            return
        data = self._dump()
        write_json(JSON_PATH, data)
        DEST_DIR.mkdir(parents=True, exist_ok=True)
        size = int(data["size"])
        image = self.pixmap.toImage()
        for plus, box in self.boxes.items():
            x = int(round(box.pos().x()))
            y = int(round(box.pos().y()))
            crop = QPixmap.fromImage(image.copy(x, y, size, size))
            path = DEST_DIR / f"+{plus}.png"
            crop.save(str(path), "PNG")
        QMessageBox.information(
            self,
            "已保存",
            f"坐标：{JSON_PATH}\n裁切：{DEST_DIR}",
        )


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(_STYLE)
    window = TuneWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
