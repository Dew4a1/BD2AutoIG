"""抽取结果页十连服装格子：优先从当前截图检测，失败则按 16:9 居中回退。"""

from __future__ import annotations

from statistics import median

from .config import load_calibration
from .samples import load_sample_crop
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap

DEFAULT_SLOTS = {
    "count": 10,
    "centers_x": [
        0.216496,
        0.279263,
        0.34103,
        0.403837,
        0.466564,
        0.533536,
        0.596303,
        0.65867,
        0.720837,
        0.783604,
    ],
    "center_y": 0.489885,
    "size": [0.05606, 0.458588],
}

# 校准得到的卡面像素高宽比；尖角接近大理石色，不能靠颜色找上下边。
_BANNER_ASPECT = 4.6
_WIDTH_PAD = 1.12
_REF_ASPECT = 16 / 9


def slot_layout(cfg: dict | None = None) -> dict:
    layout = dict(DEFAULT_SLOTS)
    calib = load_calibration().get("result_slots")
    if isinstance(calib, dict):
        layout.update(calib)
    if cfg:
        raw = cfg.get("result_slots")
        if isinstance(raw, dict):
            layout.update(raw)
    return layout


def slot_rects(cfg: dict | None = None) -> list[tuple[float, float, float, float]]:
    layout = slot_layout(cfg)
    count = int(layout.get("count", 10))
    width, height = layout.get("size") or DEFAULT_SLOTS["size"]
    cy = float(layout.get("center_y", DEFAULT_SLOTS["center_y"]))
    centers = layout.get("centers_x") or DEFAULT_SLOTS["centers_x"]
    rects: list[tuple[float, float, float, float]] = []
    for index in range(count):
        cx = float(centers[index]) if index < len(centers) else float(centers[-1])
        rects.append((cx - width / 2, cy - height / 2, float(width), float(height)))
    return rects


def slot_rects_letterboxed(
    pixmap: QPixmap,
    cfg: dict | None = None,
) -> list[tuple[float, float, float, float]]:
    """按高度适配 16:9 画布并居中，窗口比例变化时左右留白不吃进格子。"""
    width = max(1, pixmap.width())
    height = max(1, pixmap.height())
    aspect = width / height
    if aspect >= _REF_ASPECT:
        canvas_w = height * _REF_ASPECT
        canvas_h = float(height)
        offset_x = (width - canvas_w) / 2.0
        offset_y = 0.0
    else:
        canvas_w = float(width)
        canvas_h = width / _REF_ASPECT
        offset_x = 0.0
        offset_y = (height - canvas_h) / 2.0
    rects: list[tuple[float, float, float, float]] = []
    for x, y, box_w, box_h in slot_rects(cfg):
        rects.append(
            (
                (offset_x + x * canvas_w) / width,
                (offset_y + y * canvas_h) / height,
                (box_w * canvas_w) / width,
                (box_h * canvas_h) / height,
            )
        )
    return rects


def detect_slot_rects(pixmap: QPixmap) -> list[tuple[float, float, float, float]] | None:
    if pixmap.isNull() or pixmap.width() < 120 or pixmap.height() < 80:
        return None
    image = pixmap.toImage().convertToFormat(QImage.Format.Format_RGB32)
    if image.isNull():
        return None
    data, width, height, stride = _image_bytes(image)
    columns = _column_hits(data, width, height, stride)
    runs = _pick_ten_runs(columns, width, height)
    if runs is None:
        return None
    body_spans = [
        _body_y(width, height, left, right, data, stride) for left, right in runs
    ]
    valid = [span for span in body_spans if span is not None]
    if len(valid) < 8:
        return None
    center_y = median((top + bottom) / 2 for top, bottom in valid)
    box_w = median(right - left + 1 for left, right in runs) * _WIDTH_PAD
    box_h = box_w * _BANNER_ASPECT
    top = center_y - box_h / 2
    rects: list[tuple[float, float, float, float]] = []
    for left, right in runs:
        cx = (left + right) / 2
        rects.append(
            (
                (cx - box_w / 2) / width,
                top / height,
                box_w / width,
                box_h / height,
            )
        )
    return rects


def resolve_slot_rects(
    pixmap: QPixmap,
    cfg: dict | None = None,
) -> tuple[list[tuple[float, float, float, float]], str]:
    detected = detect_slot_rects(pixmap)
    if detected is not None and len(detected) == 10:
        return detected, "detect"
    return slot_rects_letterboxed(pixmap, cfg), "fallback"


def sample_crop_rects(
    rects: list[tuple[float, float, float, float]],
    crop: dict[str, float] | None = None,
) -> list[tuple[float, float, float, float]]:
    """整卡格子的中心 + 识别框比例，得到截图上直接裁的那一块。"""
    if crop is None:
        crop = load_sample_crop()
    boxes: list[tuple[float, float, float, float]] = []
    for x, y, width, height in rects:
        cx = x + width / 2.0
        cy = y + height / 2.0
        x0 = cx - crop["left"] * width
        x1 = cx + crop["right"] * width
        y0 = cy - crop["up"] * height
        y1 = cy + crop["down"] * height
        boxes.append((x0, y0, x1 - x0, y1 - y0))
    return boxes


def crop_slots(
    pixmap: QPixmap,
    cfg: dict | None = None,
    rects: list[tuple[float, float, float, float]] | None = None,
) -> list[QPixmap]:
    if rects is None:
        rects, _source = resolve_slot_rects(pixmap, cfg)
    crops: list[QPixmap] = []
    for rect in sample_crop_rects(rects):
        box = _pixel_rect(rect, pixmap.width(), pixmap.height())
        if box.width() < 2 or box.height() < 2:
            crops.append(QPixmap())
            continue
        crops.append(pixmap.copy(box))
    return crops


def annotate_slots(
    pixmap: QPixmap,
    cfg: dict | None = None,
    rects: list[tuple[float, float, float, float]] | None = None,
) -> QPixmap:
    if rects is None:
        rects, _source = resolve_slot_rects(pixmap, cfg)
    marked = QPixmap(pixmap)
    painter = QPainter(marked)
    painter.setRenderHint(QPainter.Antialiasing)
    line = max(2, pixmap.width() // 480)
    crop_pen = QPen(QColor("#2ee6d6"))
    crop_pen.setWidth(line)
    painter.setPen(crop_pen)
    font = QFont("Microsoft YaHei UI", max(9, pixmap.width() // 90))
    font.setBold(True)
    painter.setFont(font)
    for index, rect in enumerate(sample_crop_rects(rects), start=1):
        box = _pixel_rect(rect, pixmap.width(), pixmap.height())
        painter.drawRect(box.adjusted(1, 1, -1, -1))
        painter.fillRect(box.x() + 2, box.y() + 2, 18, 16, QColor(16, 20, 24, 180))
        painter.drawText(
            box.x() + 2,
            box.y() + 2,
            18,
            16,
            Qt.AlignCenter,
            str(index),
        )
    painter.end()
    return marked


def _pixel_rect(rect: tuple[float, float, float, float], width: int, height: int) -> QRect:
    x, y, w, h = rect
    px = int(round(x * width))
    py = int(round(y * height))
    pw = max(1, int(round(w * width)))
    ph = max(1, int(round(h * height)))
    px = min(max(px, 0), max(0, width - 1))
    py = min(max(py, 0), max(0, height - 1))
    pw = min(pw, width - px)
    ph = min(ph, height - py)
    return QRect(px, py, pw, ph)


def _is_marble(red: int, green: int, blue: int) -> bool:
    return red >= 214 and green >= 214 and blue >= 214


def _image_bytes(image: QImage) -> tuple[bytes, int, int, int]:
    converted = image.convertToFormat(QImage.Format.Format_RGB32)
    width, height = converted.width(), converted.height()
    stride = converted.bytesPerLine()
    needed = stride * height
    pointer = converted.constBits()
    data = bytes(pointer)
    if len(data) < needed:
        raise RuntimeError(f"截图像素缓冲区过短：{len(data)} < {needed}")
    if len(data) > needed:
        data = data[:needed]
    return data, width, height, stride


def _column_hits(data: bytes, width: int, height: int, stride: int) -> list[int]:
    y0 = int(height * 0.18)
    y1 = int(height * 0.78)
    x0 = int(width * 0.08)
    x1 = int(width * 0.92)
    hits = [0] * width
    for y in range(y0, y1):
        row = y * stride
        for x in range(x0, x1):
            index = row + x * 4
            blue, green, red = data[index], data[index + 1], data[index + 2]
            if not _is_marble(red, green, blue):
                hits[x] += 1
    return hits


def _body_y(
    width: int,
    height: int,
    left: int,
    right: int,
    data: bytes,
    stride: int,
) -> tuple[int, int] | None:
    y0 = int(height * 0.14)
    y1 = int(height * 0.78)
    span = max(1, right - left + 1)
    need = max(3, int(span * 0.18))
    hits: list[int] = []
    for y in range(y0, y1):
        row = y * stride
        count = 0
        for x in range(left, right + 1):
            index = row + x * 4
            blue, green, red = data[index], data[index + 1], data[index + 2]
            if not _is_marble(red, green, blue):
                count += 1
        if count >= need:
            hits.append(y)
    if len(hits) < 8:
        return None
    return hits[0], hits[-1]


def _runs_at_threshold(hits: list[int], threshold: int) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    inside = False
    start = 0
    width = len(hits)
    for x, count in enumerate(hits):
        if count >= threshold and not inside:
            inside = True
            start = x
        elif count < threshold and inside:
            inside = False
            if x - start >= 8:
                runs.append((start, x - 1))
    if inside and width - start >= 8:
        runs.append((start, width - 1))
    return runs


def _pick_ten_runs(
    hits: list[int],
    width: int,
    height: int,
) -> list[tuple[int, int]] | None:
    band = max(1, int(height * 0.60))
    min_w = int(width * 0.028)
    max_w = int(width * 0.085)
    best: list[tuple[int, int]] | None = None
    for fraction in (0.12, 0.14, 0.16, 0.18, 0.20, 0.22):
        runs = [
            (left, right)
            for left, right in _runs_at_threshold(hits, int(band * fraction))
            if min_w <= (right - left + 1) <= max_w
        ]
        chosen = _best_ten(runs, width)
        if chosen is not None:
            best = chosen
            if len(runs) == 10:
                return chosen
    return best


def _best_ten(
    runs: list[tuple[int, int]],
    width: int,
) -> list[tuple[int, int]] | None:
    if len(runs) == 10:
        return runs
    if len(runs) < 10:
        return None
    best = None
    best_score = 1e18
    for start in range(len(runs) - 9):
        group = runs[start : start + 10]
        centers = [(left + right) / 2 for left, right in group]
        mid = (centers[0] + centers[-1]) / 2
        score = abs(mid - width / 2) + (centers[-1] - centers[0]) * 0.01
        if score < best_score:
            best = group
            best_score = score
    return best
