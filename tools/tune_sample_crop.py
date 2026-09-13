"""在一张已有样本上标定识别裁切框。

运行：
  .venv\\Scripts\\python.exe tools\\tune_sample_crop.py

框相对图片中心：向左/右占宽度的比例，向上/下占高度的比例。
操作：
  拖框内部移动；拖边或角改大小
  方向键微移（Shift 十倍）
  Ctrl+滚轮缩放
  保存写入 tools/crop_tune.json
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
    QFileDialog,
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsRectItem,
    QGraphicsScene,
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
from app.paths import SAMPLES_DIR
from app.samples import CROP_PATH, _DEFAULT_CROP

ROOT = _ROOT
TOOL_DIR = Path(__file__).resolve().parent
JSON_PATH = TOOL_DIR / "crop_tune.json"
RAW_DIR = SAMPLES_DIR / "raw"
DEFAULT_SAMPLE = RAW_DIR / "Gray_B-Rank_Manager_1.png"
HANDLE = 10.0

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
QDoubleSpinBox, QSpinBox {
    background: #1e2128;
    color: #eceef2;
    border: 1px solid #5a6270;
    border-radius: 4px;
    min-height: 28px;
    padding: 0 6px;
    min-width: 96px;
}
"""


def _default_sample() -> Path:
    if DEFAULT_SAMPLE.exists():
        return DEFAULT_SAMPLE
    found = sorted(RAW_DIR.glob("*.png"))
    return found[0] if found else DEFAULT_SAMPLE


def _live_offsets() -> dict[str, float]:
    crop = dict(_DEFAULT_CROP)
    raw = read_json(CROP_PATH, default={})
    if isinstance(raw, dict):
        for key in ("left", "right", "up", "down"):
            try:
                crop[key] = float(raw[key])
            except (KeyError, TypeError, ValueError):
                pass
    return crop


def _rect_from_offsets(
    width: float,
    height: float,
    left: float,
    right: float,
    up: float,
    down: float,
) -> QRectF:
    cx, cy = width / 2.0, height / 2.0
    x0 = min(max(cx - left * width, 0.0), width - 1.0)
    y0 = min(max(cy - up * height, 0.0), height - 1.0)
    x1 = min(max(cx + right * width, x0 + 1.0), width)
    y1 = min(max(cy + down * height, y0 + 1.0), height)
    return QRectF(x0, y0, x1 - x0, y1 - y0)


def _offsets_from_rect(rect: QRectF, width: float, height: float) -> dict[str, float]:
    cx, cy = width / 2.0, height / 2.0
    return {
        "left": (cx - rect.left()) / width,
        "right": (rect.right() - cx) / width,
        "up": (cy - rect.top()) / height,
        "down": (rect.bottom() - cy) / height,
    }


def _hit_edges(rect: QRectF, pos: QPointF, pad: float) -> str:
    left = abs(pos.x() - rect.left()) <= pad
    right = abs(pos.x() - rect.right()) <= pad
    top = abs(pos.y() - rect.top()) <= pad
    bottom = abs(pos.y() - rect.bottom()) <= pad
    if top and left:
        return "tl"
    if top and right:
        return "tr"
    if bottom and left:
        return "bl"
    if bottom and right:
        return "br"
    if left:
        return "l"
    if right:
        return "r"
    if top:
        return "t"
    if bottom:
        return "b"
    if rect.contains(pos):
        return "move"
    return ""


_CURSORS = {
    "tl": Qt.SizeFDiagCursor,
    "br": Qt.SizeFDiagCursor,
    "tr": Qt.SizeBDiagCursor,
    "bl": Qt.SizeBDiagCursor,
    "l": Qt.SizeHorCursor,
    "r": Qt.SizeHorCursor,
    "t": Qt.SizeVerCursor,
    "b": Qt.SizeVerCursor,
    "move": Qt.SizeAllCursor,
}


class CropBox(QGraphicsRectItem):
    def __init__(self, rect: QRectF) -> None:
        super().__init__(0, 0, rect.width(), rect.height())
        self.setPos(rect.topLeft())
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setAcceptHoverEvents(True)
        self.setZValue(2)
        self.setPen(QPen(QColor("#2ee6d6"), 2))
        self.setBrush(QColor(46, 230, 214, 36))
        self._mode = ""
        self._origin = QPointF()
        self._start = QRectF()

    def scene_rect(self) -> QRectF:
        return QRectF(self.pos(), self.rect().size())

    def set_scene_rect(self, rect: QRectF) -> None:
        self.setPos(rect.topLeft())
        self.setRect(0, 0, rect.width(), rect.height())

    def hoverMoveEvent(self, event) -> None:
        mode = _hit_edges(self.rect(), event.pos(), HANDLE)
        self.setCursor(_CURSORS.get(mode, Qt.ArrowCursor))
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        self._mode = _hit_edges(self.rect(), event.pos(), HANDLE)
        self._origin = event.scenePos()
        self._start = self.scene_rect()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if not self._mode:
            super().mouseMoveEvent(event)
            return
        delta = event.scenePos() - self._origin
        rect = QRectF(self._start)
        if self._mode == "move":
            rect.translate(delta)
        else:
            if "l" in self._mode:
                rect.setLeft(rect.left() + delta.x())
            if "r" in self._mode:
                rect.setRight(rect.right() + delta.x())
            if "t" in self._mode:
                rect.setTop(rect.top() + delta.y())
            if "b" in self._mode:
                rect.setBottom(rect.bottom() + delta.y())
        scene = self.scene()
        views = scene.views() if scene is not None else []
        window = views[0].window() if views else None
        if isinstance(window, TuneWindow):
            window.apply_rect(rect, from_box=True)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._mode = ""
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
            window.nudge(event)
            if event.isAccepted():
                return
        super().keyPressEvent(event)


class TuneWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("样本裁切框")
        self.resize(1100, 820)
        self.pixmap = QPixmap()
        self.image_path = _default_sample()
        self._bg = None
        self.box: CropBox | None = None
        self._live = None
        self._cross: list[QGraphicsLineItem] = []
        self._syncing = False
        self._fitted = False

        self.scene = QGraphicsScene(self)
        self.view = ImageView(self.scene)
        self.view.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.view.setBackgroundBrush(QColor("#16181d"))

        self.spins: dict[str, QDoubleSpinBox] = {}
        for key, label in (("left", "左"), ("right", "右"), ("up", "上"), ("down", "下")):
            spin = QDoubleSpinBox()
            spin.setDecimals(4)
            spin.setRange(-0.49, 0.5)
            spin.setSingleStep(0.005)
            spin.setPrefix(f"{label} ")
            spin.setSuffix(" 宽" if key in ("left", "right") else " 高")
            spin.valueChanged.connect(self._on_spin)
            self.spins[key] = spin

        self.step_spin = QSpinBox()
        self.step_spin.setRange(1, 32)
        self.step_spin.setPrefix("步进 ")
        self.step_spin.setValue(1)

        self.readout = QLabel("")
        self.readout.setObjectName("hint")
        self.preview = QLabel()
        self.preview.setObjectName("preview")
        self.preview.setFixedSize(160, 220)
        self.preview.setAlignment(Qt.AlignCenter)

        open_btn = QPushButton("换一张样本")
        open_btn.clicked.connect(self.open_image)
        live_btn = QPushButton("恢复当前识别框")
        live_btn.clicked.connect(self.reset_live)
        save_btn = QPushButton("保存坐标")
        save_btn.clicked.connect(self.save)
        fit_btn = QPushButton("适应窗口")
        fit_btn.clicked.connect(self.fit_view)

        hint = QLabel(
            "青色框是本次编辑。虚线是 data/sample_crop.json 里当前识别正在用的框。"
            "十字是图片中心。数字是相对中心向四边各占宽/高的比例。方向键微移，Ctrl+滚轮缩放。"
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)

        bar = QHBoxLayout()
        bar.addWidget(open_btn)
        for spin in self.spins.values():
            bar.addWidget(spin)
        bar.addWidget(self.step_spin)
        bar.addWidget(save_btn)
        bar.addWidget(live_btn)
        bar.addWidget(fit_btn)
        bar.addStretch()

        side = QVBoxLayout()
        side.addWidget(QLabel("裁切预览"))
        side.addWidget(self.preview)
        side.addWidget(self.readout)
        side.addStretch()

        body = QHBoxLayout()
        body.addWidget(self.view, stretch=1)
        body.addLayout(side)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addLayout(bar)
        layout.addWidget(hint)
        layout.addLayout(body, stretch=1)
        self.setCentralWidget(root)

        self._load_image()

    def _image_size(self) -> tuple[float, float]:
        if self.pixmap.isNull():
            return 1.0, 1.0
        return float(self.pixmap.width()), float(self.pixmap.height())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._fitted and not self.pixmap.isNull():
            self.fit_view()
            self._fitted = True

    def keyPressEvent(self, event) -> None:
        self.nudge(event)
        if not event.isAccepted():
            super().keyPressEvent(event)

    def nudge(self, event) -> None:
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
        if self.box is None:
            event.ignore()
            return
        rect = self.box.scene_rect().translated(dx, dy)
        self.apply_rect(rect, from_box=True)
        event.accept()

    def fit_view(self) -> None:
        if self.pixmap.isNull():
            return
        self.view.setTransform(QTransform())
        self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)

    def _load_image(self) -> None:
        saved = read_json(JSON_PATH, default={})
        path = _default_sample()
        if isinstance(saved, dict) and saved.get("source"):
            candidate = Path(str(saved["source"]))
            if not candidate.is_absolute():
                candidate = ROOT / candidate
            if candidate.exists():
                path = candidate
        if path.exists():
            self._set_pixmap(QPixmap(str(path)), path)
            if isinstance(saved, dict) and all(key in saved for key in ("left", "right", "up", "down")):
                self._set_offsets(
                    {
                        "left": float(saved["left"]),
                        "right": float(saved["right"]),
                        "up": float(saved["up"]),
                        "down": float(saved["down"]),
                    }
                )
            return
        QMessageBox.information(self, "没有样本", "找不到默认样本，请点「换一张样本」。")

    def open_image(self) -> None:
        start = str(self.image_path.parent if self.image_path.exists() else RAW_DIR)
        path, _ok = QFileDialog.getOpenFileName(self, "打开样本", start, "图片 (*.png *.jpg *.jpeg)")
        if not path:
            return
        pixmap = QPixmap(path)
        if pixmap.isNull():
            QMessageBox.warning(self, "打不开", "这张图读不出来。")
            return
        self._set_pixmap(pixmap, Path(path))

    def reset_live(self) -> None:
        self._set_offsets(_live_offsets())

    def _set_pixmap(self, pixmap: QPixmap, path: Path) -> None:
        offsets = self._current_offsets() if self.box is not None else _live_offsets()
        self.pixmap = pixmap
        self.image_path = path
        self.scene.clear()
        self.box = None
        self._live = None
        self._cross = []
        self._bg = self.scene.addPixmap(pixmap)
        self._bg.setZValue(0)
        self.scene.setSceneRect(QRectF(pixmap.rect()))
        width, height = self._image_size()
        cx, cy = width / 2.0, height / 2.0
        pen = QPen(QColor("#8b909c"), 1, Qt.DashLine)
        hline = self.scene.addLine(0, cy, width, cy, pen)
        vline = self.scene.addLine(cx, 0, cx, height, pen)
        hline.setZValue(1)
        vline.setZValue(1)
        self._cross = [hline, vline]
        self._draw_live_box(width, height)
        self.box = CropBox(_rect_from_offsets(width, height, **offsets))
        self.scene.addItem(self.box)
        self._set_offsets(offsets)
        self.fit_view()
        self._fitted = True

    def _draw_live_box(self, width: float, height: float) -> None:
        if self._live is not None:
            self.scene.removeItem(self._live)
            self._live = None
        live = _rect_from_offsets(width, height, **_live_offsets())
        self._live = self.scene.addRect(live, QPen(QColor("#c8ccd4"), 1, Qt.DashLine))
        self._live.setZValue(1)

    def _current_offsets(self) -> dict[str, float]:
        if self.box is None:
            return _live_offsets()
        width, height = self._image_size()
        return _offsets_from_rect(self.box.scene_rect(), width, height)

    def _set_offsets(self, offsets: dict[str, float]) -> None:
        self._syncing = True
        for key, spin in self.spins.items():
            spin.setValue(max(-0.49, min(0.5, float(offsets[key]))))
        self._syncing = False
        self._apply_spins()

    def _on_spin(self) -> None:
        if self._syncing:
            return
        self._apply_spins()

    def _apply_spins(self) -> None:
        width, height = self._image_size()
        if width <= 1 or height <= 1 or self.box is None:
            return
        rect = _rect_from_offsets(
            width,
            height,
            self.spins["left"].value(),
            self.spins["right"].value(),
            self.spins["up"].value(),
            self.spins["down"].value(),
        )
        self.apply_rect(rect, from_box=False)

    def apply_rect(self, rect: QRectF, *, from_box: bool) -> None:
        width, height = self._image_size()
        if self.box is None or width <= 1 or height <= 1:
            return
        clamped = rect.intersected(QRectF(0, 0, width, height))
        if clamped.width() < 4 or clamped.height() < 8:
            return
        self.box.set_scene_rect(clamped)
        if from_box:
            offsets = _offsets_from_rect(clamped, width, height)
            self._syncing = True
            for key, spin in self.spins.items():
                spin.setValue(max(-0.49, min(0.5, offsets[key])))
            self._syncing = False
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        if self.box is None or self.pixmap.isNull():
            return
        rect = self.box.scene_rect().toRect()
        crop = self.pixmap.copy(rect)
        if crop.isNull():
            return
        self.preview.setPixmap(
            crop.scaled(self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
        width, height = self._image_size()
        offsets = _offsets_from_rect(self.box.scene_rect(), width, height)
        self.readout.setText(
            "\n".join(
                [
                    self.image_path.name,
                    f"{width:.0f}×{height:.0f}",
                    f"左 {offsets['left']:.4f}  ({rect.left()} px)",
                    f"右 {offsets['right']:.4f}  ({width - rect.right():.0f} px 到右边)",
                    f"上 {offsets['up']:.4f}  ({rect.top()} px)",
                    f"下 {offsets['down']:.4f}  ({height - rect.bottom():.0f} px 到下边)",
                    f"框 {rect.width()}×{rect.height()}",
                ]
            )
        )

    def save(self) -> None:
        if self.box is None or self.pixmap.isNull():
            return
        width, height = self._image_size()
        offsets = _offsets_from_rect(self.box.scene_rect(), width, height)
        try:
            source = str(self.image_path.relative_to(ROOT)).replace("\\", "/")
        except ValueError:
            source = str(self.image_path)
        payload = {
            "source": source,
            "image_width": int(width),
            "image_height": int(height),
            "center": [0.5, 0.5],
            "left": round(offsets["left"], 6),
            "right": round(offsets["right"], 6),
            "up": round(offsets["up"], 6),
            "down": round(offsets["down"], 6),
            "note": "相对图片中心：left/right 占宽，up/down 占高",
        }
        write_json(JSON_PATH, payload)
        write_json(
            CROP_PATH,
            {
                "left": payload["left"],
                "right": payload["right"],
                "up": payload["up"],
                "down": payload["down"],
                "note": payload["note"],
            },
        )
        self._draw_live_box(width, height)
        QMessageBox.information(self, "已保存", f"已写入 {JSON_PATH.name} 和 data/sample_crop.json")


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(_STYLE)
    window = TuneWindow()
    window.show()
    raise SystemExit(app.exec())


if __name__ == "__main__":
    main()
