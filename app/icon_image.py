"""从图标库加载服装图：只用底图，+1～+5 叠加值标；未持有时加灰色遮罩。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap, qGray

from .collection import icon_path
from .paths import ELEMENTS_DIR, PLUS_DIR

_CACHE: dict[tuple[str, str, int | None, int, int], QPixmap] = {}
_PLUS_CACHE: dict[int, QPixmap] = {}
_ELEMENT_CACHE: dict[str, QPixmap] = {}

# 相对 256 底图：游戏成品 +5 字大约在这块
PLUS_LEFT = 0.7305
PLUS_TOP = 0.0547
PLUS_SIZE = 0.25

# 相对 256 底图：旧成品图属性标在左下
ELEMENT_LEFT = 0.03125
ELEMENT_TOP = 0.71875
ELEMENT_SIZE = 0.25


def costume_pixmap(
    element: str,
    costume_id: str,
    plus: int | None,
    size: int = 148,
) -> QPixmap | None:
    key = (element, costume_id, plus, size, size)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    path = icon_path(element, costume_id, 0)
    if not path.exists():
        return None

    pixmap = QPixmap(str(path))
    if pixmap.isNull():
        return None
    if plus in (1, 2, 3, 4, 5):
        pixmap = _apply_plus(pixmap, plus)
    filled = _cover_crop(pixmap, size, size)
    if plus is None:
        filled = _gray_overlay(filled)
    filled = _apply_element(filled, element)
    _CACHE[key] = filled
    return filled


def _plus_badge(plus: int) -> QPixmap | None:
    cached = _PLUS_CACHE.get(plus)
    if cached is not None:
        return cached
    path = PLUS_DIR / f"+{plus}.png"
    if not path.exists():
        return None
    pixmap = QPixmap(str(path))
    if pixmap.isNull():
        return None
    _PLUS_CACHE[plus] = pixmap
    return pixmap


def _apply_plus(pixmap: QPixmap, plus: int) -> QPixmap:
    badge = _plus_badge(plus)
    if badge is None or badge.isNull():
        return pixmap
    return _paint_badge(pixmap, badge, PLUS_LEFT, PLUS_TOP, PLUS_SIZE)


def _element_badge(element: str) -> QPixmap | None:
    cached = _ELEMENT_CACHE.get(element)
    if cached is not None:
        return cached
    path = ELEMENTS_DIR / f"{element}.png"
    if not path.exists():
        return None
    pixmap = QPixmap(str(path))
    if pixmap.isNull():
        return None
    _ELEMENT_CACHE[element] = pixmap
    return pixmap


def _apply_element(pixmap: QPixmap, element: str) -> QPixmap:
    badge = _element_badge(element)
    if badge is None or badge.isNull():
        return pixmap
    return _paint_badge(pixmap, badge, ELEMENT_LEFT, ELEMENT_TOP, ELEMENT_SIZE)


def _paint_badge(
    pixmap: QPixmap,
    badge: QPixmap,
    left: float,
    top: float,
    size: float,
) -> QPixmap:
    width, height = pixmap.width(), pixmap.height()
    side = max(1, round(min(width, height) * size))
    x = round(width * left)
    y = round(height * top)
    result = QPixmap(pixmap)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.drawPixmap(x, y, side, side, badge)
    painter.end()
    return result


def _cover_crop(pixmap: QPixmap, width: int, height: int) -> QPixmap:
    scaled = pixmap.scaled(width, height, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x = max(0, (scaled.width() - width) // 2)
    y = max(0, (scaled.height() - height) // 2)
    return scaled.copy(x, y, width, height)


def _gray_overlay(pixmap: QPixmap) -> QPixmap:
    image = pixmap.toImage().convertToFormat(QImage.Format_ARGB32)
    for y in range(image.height()):
        for x in range(image.width()):
            color = image.pixelColor(x, y)
            alpha = color.alpha()
            if alpha == 0:
                continue
            lum = (qGray(color.rgba()) * 168) // 255
            # 半透明浅色光晕收一层，避免在深色卡片上糊成一块灰斑
            if alpha < 200:
                alpha = (alpha * 80) // 255
            image.setPixelColor(x, y, QColor(lum, lum, lum, alpha))
    return QPixmap.fromImage(image)
