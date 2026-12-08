"""主窗口：抽抽乐页 + 服装收集页。"""

from __future__ import annotations

from datetime import datetime
import math
import re
import time

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPalette, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import VERSION
from .collection import Costume, load_progress
from .collection_page import (
    CARD_ICON,
    CARD_SIZE,
    CollectionPage,
    CostumeCardFrame,
    FixedIcon,
    card_icon_fit,
)
from .config import (
    MAX_CYCLES_CEILING,
    MAX_CYCLES_FLOOR,
    clamp_max_cycles,
    load_config,
    save_config,
)
from .cycle import OneCycle
from .dialogs import show_alert
from .flow_dialog import FlowDialog
from .game_window import capture_window, find_game_window
from .icon_image import costume_pixmap
from .paths import SAMPLES_DIR
from .recognize import catalog_map, format_hits, short_name, unknown_slots
from .samples import SampleLibrary, save_last_round
from .slots import annotate_slots, crop_slots, resolve_slot_rects
from .sound import play_sound
from .spin_box import NumberEdit
from .stats import flush_if_due, flush_stats, record_pull
from .stats_page import StatsPage
from .wanted import (
    WANT_LABELS,
    count_wanted,
    format_wanted_counts,
    has_expected_rule,
    load_wanted,
    meets_expected,
    resolve_wanted,
)
from .wanted_dialog import WantedDialog


def _gear_icon(size: int = 32, color: str = "#eceef2") -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    path = QPainterPath()
    path.setFillRule(Qt.OddEvenFill)
    center = size / 2
    teeth = 8
    outer = size * 0.46
    root = size * 0.34
    hole = size * 0.15
    steps = teeth * 4
    for index in range(steps):
        radius = outer if index % 4 in (0, 1) else root
        angle = -math.pi / 2 + (index / steps) * math.tau
        point_x = center + math.cos(angle) * radius
        point_y = center + math.sin(angle) * radius
        if index == 0:
            path.moveTo(point_x, point_y)
        else:
            path.lineTo(point_x, point_y)
    path.closeSubpath()
    path.addEllipse(center - hole, center - hole, hole * 2, hole * 2)
    painter.drawPath(path)
    painter.end()
    return QIcon(pixmap)


_GITHUB_URL = "https://github.com/Dew4a1/BD2AutoIG"
# GitHub invertocat。原路径末尾的圆弧已换成一段三次曲线，避免依赖 SVG 模块。
_GITHUB_MARK = (
    "M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38"
    " 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13"
    "-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66"
    ".07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15"
    "-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0"
    " 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82"
    " 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01"
    " 1.93-.01 2.2 0 .21.15.46.55.38"
    "C13.798 14.493 15.999 11.428 16 8c0-4.42-3.58-8-8-8z"
)


def _github_icon(size: int = 32, color: str = "#eceef2") -> QIcon:
    source = QPainterPath()
    source.setFillRule(Qt.WindingFill)
    tokens = re.findall(r"[MmCcZz]|[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?", _GITHUB_MARK)
    index = 0
    command = ""
    cx = cy = 0.0
    while index < len(tokens):
        token = tokens[index]
        if token in "MmCcZz":
            command = token
            index += 1
            if command in "Zz":
                source.closeSubpath()
            continue
        if command == "M":
            cx, cy = float(tokens[index]), float(tokens[index + 1])
            source.moveTo(cx, cy)
            index += 2
        elif command == "C":
            numbers = [float(tokens[index + offset]) for offset in range(6)]
            source.cubicTo(*numbers)
            cx, cy = numbers[4], numbers[5]
            index += 6
        elif command == "c":
            numbers = [float(tokens[index + offset]) for offset in range(6)]
            source.cubicTo(cx + numbers[0], cy + numbers[1], cx + numbers[2], cy + numbers[3], cx + numbers[4], cy + numbers[5])
            cx += numbers[4]
            cy += numbers[5]
            index += 6
        else:
            break
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    painter.scale(size / 16, size / 16)
    painter.drawPath(source)
    painter.end()
    return QIcon(pixmap)


STYLE = """
QMainWindow, QDialog {
    background-color: #16181d;
    color: #eceef2;
}
QWidget {
    color: #eceef2;
    background: transparent;
}
QTabWidget::pane {
    border: 1px solid #2e323c;
    border-radius: 12px;
    border-top-left-radius: 0;
    top: -1px;
    background: #16181d;
}
QTabBar {
    background: transparent;
}
QTabWidget QTabBar::tab {
    background-color: #1e2128;
    color: #b4b8c2;
    padding: 8px 20px;
    margin-right: 4px;
    border: 1px solid #2e323c;
    border-bottom: none;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
}
QTabWidget QTabBar::tab:selected {
    background-color: #16181d;
    color: #2ee6d6;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 4px 2px;
}
QScrollBar::handle:vertical {
    background: #3a3f4a;
    border-radius: 4px;
    min-height: 32px;
}
QScrollBar::handle:vertical:hover { background: #4b5160; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QSplitter::handle:vertical {
    height: 8px;
    background: #3a3f4a;
    margin: 3px 0;
    border-radius: 3px;
}
QSplitter::handle:vertical:hover {
    background: #2ee6d6;
}
QFrame#PlusPicker {
    background: transparent;
    border: none;
}
QFrame#Card, QFrame#Slot, QFrame#SettingsCard {
    background: #1e2128;
    border: 1px solid #2e323c;
    border-radius: 12px;
}
QFrame#SettingsCard {
    font-size: 12px;
}
QFrame#SettingsDivider {
    background: #3d434e;
    border: none;
    min-height: 1px;
    max-height: 1px;
}
QFrame#HintBox {
    background: #191c22;
    border: 1px solid #353a45;
    border-radius: 8px;
}
QScrollArea#HintScroll,
QScrollArea#HintScroll > QWidget {
    background: transparent;
    border: none;
}
QFrame#SettingsCard QLabel#Heading {
    font-size: 17px;
}
QFrame#SettingsCard QLabel#FilterLabel {
    font-size: 14px;
}
QFrame#SettingsCard QLabel#Muted,
QFrame#SettingsCard QLabel#Hint,
QFrame#SettingsCard QCheckBox,
QFrame#SettingsCard QLineEdit,
QFrame#SettingsCard QPushButton {
    font-size: 12px;
}
QFrame#CostumeCard {
    background: #1e2128;
    border: 2px solid #5a6270;
    border-radius: 12px;
    padding: 0;
}
QFrame#CostumeCard:hover {
    border: 2px solid #2ee6d6;
}
QLabel#CostumeIcon {
    padding: 0;
    margin: 0;
    background: transparent;
}
QLabel#CostumeCharacter {
    color: #eceef2;
    font-size: 14px;
    font-weight: 700;
}
QLabel#CostumeName {
    color: #eceef2;
    font-size: 14px;
}
QLabel#WantedMask {
    background: rgba(16, 20, 28, 0.46);
    border: 2px solid #2ee6d6;
}
QLabel#WantedBadge {
    background: rgba(16, 20, 28, 0.78);
    color: #eceef2;
    border-radius: 10px;
    font-size: 14px;
}
QLabel#SlotIcon {
    background: #12141a;
    border: 1px solid #2e323c;
    border-radius: 8px;
    color: #eceef2;
    font-size: 12px;
}
QPushButton {
    background: #2ee6d6;
    color: #102022;
    border: none;
    border-radius: 8px;
    padding: 8px 14px;
    min-height: 32px;
    font-weight: 700;
}
QPushButton:hover { background: #5ff0e3; }
QPushButton:disabled { background: #2e323c; color: #eceef2; font-weight: 500; }
QPushButton#Action {
    min-height: 28px;
    padding: 4px 12px;
}
QPushButton#Danger {
    background: #e24b4b;
    color: #fff7f7;
    min-height: 28px;
    padding: 4px 12px;
}
QPushButton#Danger:hover { background: #ff6b6b; }
QPushButton#Secondary {
    background: #353a45;
    color: #eceef2;
    font-weight: 500;
    border: 1px solid #4d5362;
    min-height: 28px;
    padding: 4px 12px;
}
QPushButton#Secondary:hover { background: #404652; }
QPushButton#Chip {
    background: #353a45;
    color: #eceef2;
    border: 1px solid #4d5362;
    border-radius: 14px;
    padding: 4px 12px;
    min-height: 28px;
    font-weight: 500;
}
QPushButton#Chip:hover {
    border: 1px solid #2ee6d6;
    color: #eceef2;
}
QPushButton#Chip:checked {
    background: rgba(46, 230, 214, 0.16);
    border: 1px solid #2ee6d6;
    color: #2ee6d6;
    font-weight: 700;
}
QPushButton#Compact {
    background: #353a45;
    color: #eceef2;
    font-weight: 500;
    border: 1px solid #4d5362;
    border-radius: 8px;
    padding: 2px 8px;
    min-height: 22px;
}
QPushButton#Compact:hover {
    background: #404652;
    color: #eceef2;
}
QPushButton#Compact:checked {
    background: rgba(46, 230, 214, 0.16);
    border: 1px solid #2ee6d6;
    color: #2ee6d6;
}
QLineEdit, QPlainTextEdit {
    background: #16181d;
    color: #eceef2;
    border: 1px solid #5a6270;
    border-radius: 8px;
    padding: 4px 8px;
    selection-background-color: #2ee6d6;
    selection-color: #102022;
}
QLineEdit:focus, QPlainTextEdit:focus {
    border: 1px solid #2ee6d6;
}
QLabel {
    background: transparent;
}
QCheckBox {
    color: #eceef2;
    spacing: 8px;
    background: transparent;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid #5a6270;
    border-radius: 4px;
    background: #16181d;
}
QCheckBox::indicator:checked {
    background: #2ee6d6;
    border: 1px solid #2ee6d6;
}
QStatusBar {
    color: #eceef2;
    background: #16181d;
}
QLabel#Hint { color: #eceef2; }
QLabel#Title { font-size: 20px; font-weight: 700; color: #eceef2; }
QLabel#Muted { color: #eceef2; }
QLabel#Heading { font-size: 17px; font-weight: 700; color: #eceef2; }
QLabel#FilterLabel {
    color: #eceef2;
    font-size: 12px;
    min-width: 40px;
}
QCheckBox#ExpectedCheck {
    color: #eceef2;
    font-size: 15px;
    spacing: 8px;
}
QLabel#ExpectedHint {
    color: #eceef2;
    font-size: 18px;
    font-weight: 700;
}
QLabel#ExpectedFormula {
    color: #eceef2;
    font-size: 15px;
}
QLineEdit#ExpectedSpin {
    font-size: 15px;
}
QLabel#StatsCycles {
    color: #eceef2;
    font-size: 16px;
    font-weight: 700;
}
QLabel#StatsHist {
    color: #eceef2;
    font-size: 14px;
}
QTableWidget {
    background: #16181d;
    color: #eceef2;
    border: 1px solid #2e323c;
    border-radius: 8px;
    gridline-color: #2e323c;
    font-size: 14px;
}
QTableWidget::item {
    padding: 4px 8px;
}
QTableCornerButton::section {
    background: #252830;
    color: #eceef2;
    border: none;
    border-right: 1px solid #2e323c;
    border-bottom: 1px solid #2e323c;
    font-size: 14px;
    font-weight: 700;
}
QHeaderView::section {
    background: #252830;
    color: #eceef2;
    border: none;
    border-right: 1px solid #2e323c;
    border-bottom: 1px solid #2e323c;
    padding: 6px 8px;
    font-size: 14px;
    font-weight: 700;
}
QLabel#SummaryChip {
    background: #252830;
    color: #2ee6d6;
    border: 1px solid #2e323c;
    border-radius: 12px;
    padding: 4px 10px;
}
QDialog#ThemedDialog {
    background: transparent;
}
QLabel#DialogTitle {
    font-size: 17px;
    font-weight: 700;
    color: #eceef2;
}
QLabel#DialogBody {
    font-size: 14px;
    color: #eceef2;
}
"""


def apply_dark_theme(app: QApplication) -> None:
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor("#16181d"))
    palette.setColor(QPalette.WindowText, QColor("#eceef2"))
    palette.setColor(QPalette.Base, QColor("#16181d"))
    palette.setColor(QPalette.AlternateBase, QColor("#1e2128"))
    palette.setColor(QPalette.Text, QColor("#eceef2"))
    palette.setColor(QPalette.Button, QColor("#252830"))
    palette.setColor(QPalette.ButtonText, QColor("#eceef2"))
    palette.setColor(QPalette.Highlight, QColor("#2ee6d6"))
    palette.setColor(QPalette.HighlightedText, QColor("#102022"))
    app.setPalette(palette)
    app.setStyleSheet(STYLE)


class HintScroll(QScrollArea):
    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        return QSize(hint.width(), 100)

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        return QSize(hint.width(), 72)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.cfg = load_config()
        self.setWindowTitle(f"无限泡影 v{VERSION}")
        self.resize(1080, 720)
        self.setMinimumSize(960, 640)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 14, 16, 8)
        layout.setSpacing(10)

        tabs = QTabWidget()
        self.gacha_page = GachaPage(self.cfg)
        self.collection_page = CollectionPage()
        tabs.addTab(self.gacha_page, "抽抽乐")
        tabs.addTab(self.collection_page, "服装收集")
        tabs.currentChanged.connect(self._on_tab_changed)
        github = QPushButton()
        github.setIcon(_github_icon())
        github.setIconSize(QSize(16, 16))
        github.setFixedSize(28, 28)
        github.setCursor(Qt.PointingHandCursor)
        github.setToolTip("GitHub")
        github.setStyleSheet(
            "QPushButton { background: transparent; border: none; border-radius: 6px; padding: 0;"
            " min-width: 28px; max-width: 28px; min-height: 28px; max-height: 28px; }"
            "QPushButton:hover { background: #2a2e38; }"
            "QPushButton:pressed { background: #353a45; }"
        )
        github.clicked.connect(self._on_open_github)
        corner = QWidget()
        corner_row = QHBoxLayout(corner)
        corner_row.setContentsMargins(0, 0, 8, 6)
        corner_row.setSpacing(0)
        corner_row.addWidget(github)
        tabs.setCornerWidget(corner, Qt.TopRightCorner)
        layout.addWidget(tabs)
        self._tabs = tabs

        self.setCentralWidget(root)

    def _on_open_github(self) -> None:
        QDesktopServices.openUrl(QUrl(_GITHUB_URL))

    def _on_tab_changed(self, index: int) -> None:
        tab = self._tabs.tabText(index)
        if tab == "服装收集":
            self.collection_page.reload()
        elif tab == "抽抽乐":
            self.gacha_page._refresh_eval_inputs()

    def closeEvent(self, event) -> None:
        flush_stats()
        super().closeEvent(event)


class ScreenshotView(QLabel):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ScreenshotView")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumHeight(48)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setText("先停在抽取结果页，再点「开始」")
        self._source: QPixmap | None = None

    def set_shot(self, pixmap: QPixmap) -> None:
        self._source = pixmap
        self._rescale()

    def clear_shot(self) -> None:
        self._source = None
        self.setPixmap(QPixmap())
        self.setText("先停在抽取结果页，再点「开始」")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._rescale()

    def _rescale(self) -> None:
        if self._source is None or self._source.isNull():
            return
        self.setText("")
        fitted = self._source.scaled(
            self.size(),
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
        self.setPixmap(fitted)


class ResultSlotCard(CostumeCardFrame):
    def __init__(self, placeholder: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._box = QVBoxLayout(self)
        self._box.setContentsMargins(0, 4, 0, 8)
        self._box.setSpacing(4)
        self.character = QLabel()
        self.character.setObjectName("CostumeCharacter")
        self.character.setAlignment(Qt.AlignCenter)
        self.character.setWordWrap(True)
        self.character.setContentsMargins(4, 0, 4, 0)
        self._box.addWidget(self.character)
        self.wrap = QWidget()
        self.icon = FixedIcon(self.wrap)
        self.badge = QLabel(self.wrap)
        self.badge.setObjectName("WantedBadge")
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.hide()
        self._box.addWidget(self.wrap, alignment=Qt.AlignHCenter)
        self.name = QLabel()
        self.name.setObjectName("CostumeName")
        self.name.setAlignment(Qt.AlignCenter)
        self.name.setWordWrap(True)
        self.name.setContentsMargins(4, 0, 4, 0)
        self._box.addWidget(self.name)
        self.apply_metrics(*CARD_SIZE, card_icon_fit(CARD_SIZE[0]))
        self.set_empty(placeholder)

    def apply_metrics(self, width: int, height: int, icon: int) -> None:
        self.setFixedSize(width, height)
        scale = icon / CARD_ICON
        self._box.setContentsMargins(0, max(2, int(4 * scale)), 0, max(3, int(8 * scale)))
        self._box.setSpacing(max(2, int(4 * scale)))
        self.wrap.setFixedSize(icon, icon)
        self.icon.setFixedSize(icon, icon)
        self.icon.setGeometry(0, 0, icon, icon)
        badge = max(14, int(22 * scale))
        inset = max(2, int(4 * scale))
        self.badge.setGeometry(icon - badge - inset, icon - badge - inset, badge, badge)
        font = QFont(self.character.font())
        font.setPixelSize(max(9, int(14 * scale)))
        self.character.setFont(font)
        self.name.setFont(font)

    def set_empty(self, placeholder: str) -> None:
        self.character.setText("")
        self.icon.setPixmap(QPixmap())
        self.icon.setText(placeholder)
        self.icon.setTextColor("#eceef2")
        self.name.setText("")
        self.badge.hide()

    def set_unknown(self) -> None:
        self.character.setText("")
        self.icon.setPixmap(QPixmap())
        self.icon.setText("?")
        self.icon.setTextColor("#ffb020")
        self.name.setText("未识别")
        self.badge.hide()

    def set_costume(self, costume: Costume, status: str) -> None:
        self.character.setText(costume.character_label())
        pixmap = costume_pixmap(costume.element, costume.id, costume.plus, size=111)
        if pixmap is None:
            self.icon.setPixmap(QPixmap())
            self.icon.setText("无图")
            self.icon.setTextColor("#eceef2")
        else:
            self.icon.setText("")
            self.icon.setPixmap(pixmap)
        self.name.setText(costume.costume_label())
        self.badge.setText(WANT_LABELS.get(status, ""))
        self.badge.setVisible(status in WANT_LABELS)


class SlotStrip(QWidget):
    fitted = Signal()
    _COUNT = 10
    _GAP = 6
    _EDGE = 2

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(self._EDGE, 4, self._EDGE, 0)
        layout.setSpacing(self._GAP)
        layout.addStretch(1)
        self._cards: list[ResultSlotCard] = []
        for index in range(self._COUNT):
            card = ResultSlotCard(str(index + 1))
            layout.addWidget(card)
            self._cards.append(card)
        layout.addStretch(1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_cards()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit_cards()

    def _gaps(self) -> int:
        return self._GAP * (self._COUNT - 1)

    def _fit_cards(self) -> None:
        width = self.contentsRect().width()
        if width <= 0:
            return
        each = min(CARD_SIZE[0], max(1, (width - self._gaps()) // self._COUNT))
        scale = each / CARD_SIZE[0]
        height = max(1, int(CARD_SIZE[1] * scale))
        icon = card_icon_fit(each, max(1, int(CARD_ICON * scale)))
        for card in self._cards:
            card.apply_metrics(each, height, icon)
        self.setFixedHeight(height + 4)
        self.updateGeometry()
        self.fitted.emit()

    def sizeHint(self) -> QSize:
        return QSize(
            CARD_SIZE[0] * self._COUNT + self._gaps() + self._EDGE * 2,
            max(self.minimumHeight(), CARD_SIZE[1] + 4),
        )

    def minimumSizeHint(self) -> QSize:
        return QSize(self._COUNT + self._gaps() + self._EDGE * 2, max(self.minimumHeight(), 64))

    def set_results(
        self,
        costume_ids: list[str | None],
        catalog: dict[str, Costume] | None = None,
    ) -> None:
        catalog = catalog or {}
        progress = load_progress()
        mapping = load_wanted()
        for index, card in enumerate(self._cards):
            costume_id = costume_ids[index] if index < len(costume_ids) else None
            if not costume_id:
                card.set_unknown()
                continue
            costume = catalog.get(costume_id)
            if costume is None:
                card.set_empty("无图")
                card.name.setText(costume_id.split(":")[-1])
                continue
            costume.plus = progress.get(costume.key)
            card.set_costume(costume, resolve_wanted(costume, mapping))
        self._fit_cards()

    def clear_results(self) -> None:
        for index, card in enumerate(self._cards):
            card.set_empty(str(index + 1))
        self._fit_cards()


class GachaPage(QWidget):
    stats_changed = Signal()

    def __init__(self, cfg: dict) -> None:
        super().__init__()
        self.cfg = cfg
        self.running = False
        self._loop_mode: str | None = None
        self._hwnd = 0
        self._collect_remaining = 0
        self._collect_round = 0
        self._settle_tries = 0
        self._unknown_tries = 0
        self._page_after_reroll = False
        self._skip_hunt_tries = 0
        self._awaiting_skip = False
        self._session_unlabeled = 0
        self._round_started_at = None
        self._catalog = catalog_map()
        self._wanted = load_wanted()
        self._progress = load_progress()
        self.library = SampleLibrary()
        self.preview = ScreenshotView()
        self.stats_page = StatsPage()
        self.stats_changed.connect(self._on_stats_changed)
        self.cycle = OneCycle(self)
        self.cycle.logged.connect(self.log)
        self.cycle.finished.connect(self._on_cycle_finished)
        self._round_started_at: float | None = None
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.timeout.connect(self._on_settle)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)
        layout.addWidget(self._build_controls())
        layout.addWidget(self._build_right(), stretch=1)
        self.log(
            "请先手动抽一次，停在十连结果页，再点「开始」。"
            "每轮都会识别；勾选的终止条件满足任一就会停下。不会点击金色「确定结果」。"
        )
        if self.library.removed_on_load:
            self.log(
                f"已按新去重合并光效重复样本 {self.library.removed_on_load} 张，"
                f"现有独特样本 {self.library.count}。"
            )

    def _build_controls(self) -> QFrame:
        card = QFrame()
        card.setObjectName("SettingsCard")
        card.setFixedWidth(280)
        box = QVBoxLayout(card)
        box.setContentsMargins(16, 10, 16, 16)
        box.setSpacing(10)

        heading = QLabel("设置")
        heading.setObjectName("Heading")
        heading.setFixedHeight(28)
        heading.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        box.addWidget(heading)

        flow_row = QHBoxLayout()
        flow_row.setSpacing(8)
        flow_row.addWidget(self._field_label("操作参数"))
        self.flow_btn = QPushButton()
        self.flow_btn.setIcon(_gear_icon())
        self.flow_btn.setIconSize(QSize(14, 14))
        self.flow_btn.setFixedSize(22, 22)
        self.flow_btn.setStyleSheet(
            "QPushButton { background: #353a45; border: 1px solid #4d5362; border-radius: 6px;"
            " padding: 0; min-width: 22px; max-width: 22px; min-height: 22px; max-height: 22px; }"
            "QPushButton:hover { background: #404652; }"
            "QPushButton:disabled { background: #2e323c; border-color: #2e323c; }"
        )
        self.flow_btn.setToolTip("参数设置")
        self.flow_btn.setCursor(Qt.PointingHandCursor)
        self.flow_btn.clicked.connect(self._on_open_flow)
        flow_row.addWidget(self.flow_btn)
        flow_row.addStretch()
        box.addLayout(flow_row)
        box.addWidget(self._settings_divider())

        stop_heading = self._field_label("终止条件")
        box.addWidget(stop_heading)

        cycles_wrap = QWidget()
        cycles_wrap.setFixedHeight(28)
        cycles_row = QHBoxLayout(cycles_wrap)
        cycles_row.setContentsMargins(0, 0, 0, 0)
        cycles_row.setSpacing(8)
        self.stop_cycles_box = QCheckBox("达到循环次数")
        self.stop_cycles_box.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.stop_cycles_box.setChecked(bool(self.cfg.get("stop_on_cycles", False)))
        self.stop_cycles_box.toggled.connect(self._on_stop_cycles_toggled)
        self.max_cycles = NumberEdit()
        self.max_cycles.setFixedSize(80, 28)
        self.max_cycles.setRange(MAX_CYCLES_FLOOR, MAX_CYCLES_CEILING)
        self.max_cycles.setValue(clamp_max_cycles(self.cfg.get("max_cycles", 30)))
        self.max_cycles.valueChanged.connect(self._on_max_cycles_changed)
        self.max_cycles.installEventFilter(self)
        cycles_row.addWidget(self.stop_cycles_box, alignment=Qt.AlignVCenter)
        cycles_row.addWidget(self.max_cycles, alignment=Qt.AlignVCenter)
        cycles_row.addStretch()
        box.addWidget(cycles_wrap)

        expected_wrap = QWidget()
        expected_wrap.setFixedHeight(28)
        expected_row = QHBoxLayout(expected_wrap)
        expected_row.setContentsMargins(0, 0, 0, 0)
        expected_row.setSpacing(8)
        self.stop_expected_box = QCheckBox("达到预期结果")
        self.stop_expected_box.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.stop_expected_box.setChecked(bool(self.cfg.get("stop_on_expected", False)))
        self.stop_expected_box.toggled.connect(self._on_stop_expected_toggled)
        self.wanted_btn = QPushButton("预期结果设置")
        self.wanted_btn.setObjectName("Compact")
        self.wanted_btn.setFixedHeight(28)
        self.wanted_btn.clicked.connect(self._on_open_wanted)
        expected_row.addWidget(self.stop_expected_box, alignment=Qt.AlignVCenter)
        expected_row.addWidget(self.wanted_btn, alignment=Qt.AlignVCenter)
        expected_row.addStretch()
        box.addWidget(expected_wrap)
        self._sync_stop_widgets()
        box.addWidget(self._settings_divider())

        toggle_row = QHBoxLayout()
        self.sound_box = QCheckBox("声音提醒")
        self.sound_box.setChecked(bool(self.cfg.get("sound_enabled", True)))
        self.sound_box.toggled.connect(lambda on: self._save_cfg({"sound_enabled": on}))
        self.collect_box = QCheckBox("采集模式")
        self.collect_box.setChecked(bool(self.cfg.get("collect_mode", False)))
        self.collect_box.toggled.connect(lambda on: self._save_cfg({"collect_mode": on}))
        toggle_row.addWidget(self.sound_box)
        toggle_row.addWidget(self.collect_box)
        toggle_row.addStretch()
        box.addLayout(toggle_row)

        self.save_last_round_box = QCheckBox("保存上一轮截图")
        self.save_last_round_box.setToolTip(
            "勾选后，每一轮识别完都会把这一轮的十连截图写入磁盘，方便回头核对。不勾选则不写这些截图。"
        )
        self.save_last_round_box.setChecked(bool(self.cfg.get("save_last_round", False)))
        self.save_last_round_box.toggled.connect(self._on_save_last_round_toggled)
        box.addWidget(self.save_last_round_box)

        flush_wrap = QWidget()
        flush_wrap.setFixedHeight(28)
        flush_row = QHBoxLayout(flush_wrap)
        flush_row.setContentsMargins(0, 0, 0, 0)
        flush_row.setSpacing(8)
        flush_label = QLabel("统计保存间隔")
        flush_label.setObjectName("Muted")
        flush_label.setToolTip(self._stats_flush_tip())
        self.stats_flush_interval = NumberEdit()
        self.stats_flush_interval.setFixedSize(64, 28)
        self.stats_flush_interval.setRange(0, 10000)
        self.stats_flush_interval.setValue(int(self.cfg.get("stats_flush_interval", 100)))
        self.stats_flush_interval.setToolTip(self._stats_flush_tip())
        self.stats_flush_interval.valueChanged.connect(self._on_stats_flush_interval_changed)
        flush_unit = QLabel("轮")
        flush_unit.setObjectName("Muted")
        flush_unit.setToolTip(self._stats_flush_tip())
        flush_row.addWidget(flush_label, alignment=Qt.AlignVCenter)
        flush_row.addWidget(self.stats_flush_interval, alignment=Qt.AlignVCenter)
        flush_row.addWidget(flush_unit, alignment=Qt.AlignVCenter)
        flush_row.addStretch()
        box.addWidget(flush_wrap)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.start_btn = QPushButton("开始")
        self.start_btn.setObjectName("Action")
        self.start_btn.setFixedHeight(28)
        self.start_btn.clicked.connect(self._on_start_or_stop)
        self.locate_btn = QPushButton("测试")
        self.locate_btn.setObjectName("Secondary")
        self.locate_btn.setFixedHeight(28)
        self.locate_btn.clicked.connect(self._on_locate)
        actions.addWidget(self.start_btn, stretch=3)
        actions.addWidget(self.locate_btn, stretch=2)
        box.addLayout(actions)

        self.window_state = QLabel()
        self.window_state.setObjectName("Muted")
        self.window_state.setTextFormat(Qt.RichText)
        self.window_state.setContentsMargins(0, 8, 0, 0)
        box.addWidget(self.window_state)
        self._set_window_state(False)
        box.addWidget(self._settings_divider())

        hint_heading = QLabel("说明")
        hint_heading.setObjectName("Heading")
        box.addWidget(hint_heading)

        hint_box = QFrame()
        hint_box.setObjectName("HintBox")
        hint_box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        hint_inner = QVBoxLayout(hint_box)
        hint_inner.setContentsMargins(10, 8, 6, 8)
        hint_inner.setSpacing(6)

        hint_lines = [
            f"1. 立即停止快捷键：{self.cfg.get('stop_hotkey', 'F8')}",
            "2. 请手动进入到游戏的无限抽抽乐的抽取结果页面再点击“开始”或“测试”",
            "3. 至少设置一种终止条件才能开始循环抽取。如果两项都设置，满足任意一个条件便会停止；",
            "4. 建议正式开启循环抽取前先进行“测试”，应用会尝试定位游戏窗口、截图并识别服装，确认应用能正确工作后再开始；",
            "5. 采集模式下碰到了无法识别的服装，不会中断循环抽取。",
        ]
        hint = QLabel(
            "".join(
                f'<p style="margin:0 0 8px 0; line-height:150%;">{line}</p>'
                for line in hint_lines
            )
        )
        hint.setObjectName("Hint")
        hint.setTextFormat(Qt.RichText)
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        scroll = HintScroll()
        scroll.setObjectName("HintScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.viewport().setAutoFillBackground(False)
        scroll.setWidget(hint)
        hint_inner.addWidget(scroll, stretch=1)
        box.addWidget(hint_box, stretch=1)
        self.sample_label = QLabel(self._sample_summary())
        self.sample_label.setObjectName("Muted")
        box.addWidget(self.sample_label)
        self.open_samples_btn = QPushButton("打开样本文件夹")
        self.open_samples_btn.setObjectName("Secondary")
        self.open_samples_btn.setFixedHeight(28)
        self.open_samples_btn.clicked.connect(self._on_open_samples)
        box.addWidget(self.open_samples_btn)
        return card

    def _settings_divider(self) -> QFrame:
        line = QFrame()
        line.setObjectName("SettingsDivider")
        line.setFixedHeight(1)
        return line

    def _field_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("FilterLabel")
        return label

    def _build_right(self) -> QWidget:
        right = QWidget()
        col = QVBoxLayout(right)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(12)

        preview_card = QFrame()
        preview_card.setObjectName("Card")
        preview_box = QVBoxLayout(preview_card)
        preview_box.setContentsMargins(16, 10, 16, 16)
        preview_box.setSpacing(8)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        self.preview_title = QLabel("抽取结果")
        self.preview_title.setObjectName("Heading")
        self.preview_title.setFixedHeight(28)
        self.preview_title.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        header.addWidget(self.preview_title)
        self.reset_stats_btn = QPushButton("重置")
        self.reset_stats_btn.setObjectName("Secondary")
        self.reset_stats_btn.setFixedHeight(28)
        self.reset_stats_btn.clicked.connect(self.stats_page.reset)
        self.reset_stats_btn.hide()
        header.addWidget(self.reset_stats_btn)
        header.addStretch()
        self.shot_btn = QPushButton("截图")
        self.shot_btn.setObjectName("Chip")
        self.shot_btn.setCheckable(True)
        self.shot_btn.setChecked(True)
        self.shot_btn.setFixedHeight(28)
        self.stats_btn = QPushButton("统计")
        self.stats_btn.setObjectName("Chip")
        self.stats_btn.setCheckable(True)
        self.stats_btn.setFixedHeight(28)
        self.shot_btn.clicked.connect(lambda: self._show_right_pane(0))
        self.stats_btn.clicked.connect(lambda: self._show_right_pane(1))
        header.addWidget(self.shot_btn, alignment=Qt.AlignVCenter)
        header.addWidget(self.stats_btn, alignment=Qt.AlignVCenter)
        preview_box.addLayout(header)

        self.right_stack = QStackedWidget()
        shot_page = QWidget()
        shot_box = QVBoxLayout(shot_page)
        shot_box.setContentsMargins(0, 0, 0, 0)
        shot_box.setSpacing(8)
        shot_box.addWidget(self.preview, stretch=1)
        self.slot_strip = SlotStrip()
        self.slot_strip.fitted.connect(self._sync_result_min_height)
        shot_box.addWidget(self.slot_strip, stretch=0)
        self.right_stack.addWidget(shot_page)
        self.right_stack.addWidget(self.stats_page)
        preview_box.addWidget(self.right_stack, stretch=1)
        self.preview_card = preview_card
        self._sync_result_min_height()

        log_card = QFrame()
        log_card.setObjectName("Card")
        log_card.setMinimumHeight(120)
        log_box = QVBoxLayout(log_card)
        log_box.setContentsMargins(16, 16, 16, 16)
        log_title = QLabel("日志")
        log_title.setObjectName("Heading")
        log_box.addWidget(log_title)
        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        log_box.addWidget(self.log_box)

        splitter = QSplitter(Qt.Vertical)
        splitter.setObjectName("RightSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(10)
        splitter.addWidget(preview_card)
        splitter.addWidget(log_card)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([720, 240])
        col.addWidget(splitter)
        return right

    def _sync_result_min_height(self) -> None:
        if not hasattr(self, "preview_card"):
            return
        header = 28
        margins = 10 + 16
        gaps = 8 + 8
        shot_min = 48
        strip = max(self.slot_strip.height(), self.slot_strip.sizeHint().height())
        self.preview_card.setMinimumHeight(margins + header + gaps + shot_min + strip)

    def _show_right_pane(self, index: int) -> None:
        self.right_stack.setCurrentIndex(index)
        self.shot_btn.setChecked(index == 0)
        self.stats_btn.setChecked(index == 1)
        self.preview_title.setText("抽取结果" if index == 0 else "数据统计")
        self.reset_stats_btn.setVisible(index == 1)
        if index == 1:
            self.stats_page.refresh()

    def log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log_box.appendPlainText(f"[{stamp}] {message}")

    def _set_window_state(self, connected: bool) -> None:
        color = "#3ecf7a" if connected else "#e24b4b"
        label = "已连接" if connected else "未连接"
        self.window_state.setText(
            f'<span style="color:#eceef2;">游戏窗口：</span>'
            f'<span style="color:{color};">●</span>'
            f'<span style="color:#eceef2;"> {label}</span>'
        )

    def _find_game(self):
        keywords = self.cfg.get("window_title_keywords") or ["BrownDust", "棕色尘埃"]
        game = find_game_window(keywords)
        if game is None:
            self._set_window_state(False)
            self.preview.clear_shot()
            self.slot_strip.clear_results()
            self.log(
                "未找到游戏窗口。请先打开《棕色尘埃2》，保持窗口化且不要最小化。"
                "不要把本助手窗口当成游戏；标题需类似 BrownDust II。"
                f"关键词：{' / '.join(keywords)}"
            )
            return None
        shot = capture_window(game.hwnd)
        if shot is None or shot.isNull():
            self._set_window_state(False)
            self.preview.clear_shot()
            self.slot_strip.clear_results()
            self.log(f"已找到窗口「{game.title}」，但截图失败。")
            return None
        self._set_window_state(True)
        return game, shot

    def _sample_summary(self) -> str:
        return f"已存独特样本：{self.library.count}（已标注 {self.library.labeled_count}）"

    def _refresh_sample_label(self) -> None:
        self.sample_label.setText(self._sample_summary())

    def _save_cfg(self, updates: dict) -> None:
        self.cfg = save_config(updates)

    def _refresh_eval_inputs(self) -> None:
        self._wanted = load_wanted()
        self._progress = load_progress()

    def _on_stats_changed(self) -> None:
        if self.right_stack.currentIndex() == 1:
            self.stats_page.refresh()

    def _on_open_flow(self) -> None:
        FlowDialog(self).exec()

    def _on_open_wanted(self) -> None:
        self._ensure_stop_expected()
        WantedDialog(self).exec()
        self.cfg = load_config()
        self._refresh_eval_inputs()

    def eventFilter(self, watched, event: QEvent):
        if event.type() in (QEvent.MouseButtonPress, QEvent.Wheel, QEvent.FocusIn):
            if watched is self.max_cycles:
                self._ensure_stop_cycles()
        return super().eventFilter(watched, event)

    def _stop_on_cycles(self) -> bool:
        return bool(self.stop_cycles_box.isChecked())

    def _stop_on_expected(self) -> bool:
        return bool(self.stop_expected_box.isChecked())

    def _on_max_cycles_changed(self, value: int) -> None:
        self._ensure_stop_cycles()
        cycles = clamp_max_cycles(value)
        if cycles != value:
            self.max_cycles.blockSignals(True)
            self.max_cycles.setValue(cycles)
            self.max_cycles.blockSignals(False)
        self._save_cfg({"max_cycles": cycles})

    def _ensure_stop_cycles(self) -> None:
        if not self.stop_cycles_box.isChecked():
            self.stop_cycles_box.setChecked(True)

    def _ensure_stop_expected(self) -> None:
        if not self.stop_expected_box.isChecked():
            self.stop_expected_box.setChecked(True)

    def _stats_flush_tip(self) -> str:
        return (
            "每累计这么多轮，就把统计写入磁盘。填 0 时，循环过程中不写，只在停止或退出时写入。"
            "程序被强制结束时来不及保存，间隔越大，可能丢掉的轮数越多。"
        )

    def _on_save_last_round_toggled(self, on: bool) -> None:
        self._save_cfg({"save_last_round": on})

    def _on_stats_flush_interval_changed(self, value: int) -> None:
        self._save_cfg({"stats_flush_interval": value})
        flush_if_due(value)

    def _on_stop_cycles_toggled(self, on: bool) -> None:
        self._save_cfg({"stop_on_cycles": on})
        self._sync_stop_widgets()

    def _on_stop_expected_toggled(self, on: bool) -> None:
        self._save_cfg({"stop_on_expected": on})
        self._sync_stop_widgets()

    def _sync_stop_widgets(self) -> None:
        idle = not self.running
        self.stop_cycles_box.setEnabled(idle)
        self.stop_expected_box.setEnabled(idle)
        self.max_cycles.setEnabled(idle)
        self.wanted_btn.setEnabled(idle)

    def _sound_on(self) -> bool:
        return bool(self.sound_box.isChecked())

    def _collect_on(self) -> bool:
        return bool(self.collect_box.isChecked())

    def _alert(self, title: str, message: str, kind: str = "error") -> None:
        play_sound(kind, self._sound_on())
        show_alert(self, title, message)

    def _show_slots(self, shot: QPixmap) -> tuple[str, list[QPixmap], list[str | None]]:
        rects, source = resolve_slot_rects(shot, self.cfg)
        self.preview.set_shot(annotate_slots(shot, self.cfg, rects))
        crops = crop_slots(shot, self.cfg, rects)
        if source != "detect":
            self.slot_strip.clear_results()
            return source, crops, [None] * len(crops)
        costume_ids, debug = self.library.identify_crops_debug(crops)
        if self.cfg.get("save_last_round"):
            save_last_round(crops, costume_ids, debug, shot)
        self.slot_strip.set_results(costume_ids, self._catalog)
        star, accept, reject = count_wanted(costume_ids, self._catalog, self._wanted, self._progress)
        self.log(format_hits(costume_ids, self._catalog))
        self.log(
            f"本轮抽中 {star + accept + reject} 个5星服装，其中 {format_wanted_counts(star, accept, reject)}"
        )
        return source, crops, costume_ids

    def _on_locate(self) -> None:
        self.cfg = load_config()
        self._refresh_eval_inputs()
        self.library.reload_labels()
        found = self._find_game()
        if found is None:
            return
        game, shot = found
        source, _crops, costume_ids = self._show_slots(shot)
        method = "已按当前画面检测" if source == "detect" else "未稳定检测到十连，已用 16:9 居中校准"
        unknown = unknown_slots(costume_ids) if source == "detect" else []
        extra = f" 未识别格子：{self._join_slots(unknown)}。" if unknown else ""
        self.log(
            f"测试：{method}，在「{game.title}」标出 10 个格子"
            f"（{shot.width()}×{shot.height()}）。不会点击「再抽一次」。"
            f"请确认 1–10 是否套住每张卡。{extra}"
        )

    def _set_busy(self, busy: bool) -> None:
        self.running = busy
        enabled = not busy
        self.locate_btn.setEnabled(enabled)
        self.collect_box.setEnabled(enabled)
        self.flow_btn.setEnabled(enabled)
        self.sound_box.setEnabled(enabled)
        self._sync_stop_widgets()
        if busy:
            self.start_btn.setText("停止")
            self.start_btn.setObjectName("Danger")
        else:
            self.start_btn.setText("开始")
            self.start_btn.setObjectName("Action")
        self.start_btn.style().unpolish(self.start_btn)
        self.start_btn.style().polish(self.start_btn)
        self.start_btn.update()

    def _on_open_samples(self) -> None:
        SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(SAMPLES_DIR.resolve())))

    def _join_slots(self, slots: list[int]) -> str:
        return "、".join(str(item) for item in slots)

    def _ensure_labels(self) -> bool:
        self.library.reload_labels()
        self._refresh_sample_label()
        if self.library.labeled_count:
            return True
        self._alert(
            "无法识别",
            "还没有已标注的样本，无法对照识别。请先在 data/samples/labels.json 补上服装 id。",
        )
        return False

    def _ingest_unknowns(self, shot: QPixmap, crops: list[QPixmap], slots: list[int]) -> int:
        unknown_crops = [crops[slot - 1] for slot in slots if 0 < slot <= len(crops)]
        added, archived = self.library.ingest(
            unknown_crops,
            self._collect_round,
            (shot.width(), shot.height()),
            slots=slots,
        )
        self._collect_round += 1
        self._refresh_sample_label()
        parts = []
        if added:
            parts.append(f"已新存 {added} 张到 data/samples/raw/，请补 labels.json")
        if archived:
            parts.append(f"另有 {archived} 张与已有样本过近，未重复保存")
        if parts:
            self.log("；".join(parts) + "。")
        else:
            self.log("未识别卡面未能保存，请确认格子套准后再试。")
        return added

    def _start_reroll(self) -> None:
        if self._stop_on_cycles():
            self.log(f"还剩 {self._collect_remaining} 轮重抽。不会点「确定结果」。")
        else:
            self.log("继续重抽。不会点「确定结果」。")
        self._round_started_at = time.monotonic()
        self.cycle.start(self._hwnd, self.cfg)

    def _on_start_or_stop(self) -> None:
        if self.running or self.cycle.running or self._loop_mode:
            self._on_stop()
            return
        self._on_start()

    def _on_start(self) -> None:
        if self.cycle.running or self._loop_mode:
            return
        if not self._stop_on_cycles() and not self._stop_on_expected():
            show_alert(self, "无法开始", "至少设置一项终止条件才能开始")
            return
        self.cfg = load_config()
        if self._stop_on_expected() and not has_expected_rule(self.cfg):
            show_alert(
                self,
                "无法开始",
                "已勾选「达到预期结果」，但三项预期条件都未勾选。请至少勾选一项后再开始。",
            )
            return
        if not self._ensure_labels():
            return
        self._refresh_eval_inputs()
        found = self._find_game()
        if found is None:
            return
        game, shot = found
        self._loop_mode = "start"
        self._hwnd = game.hwnd
        self._collect_remaining = clamp_max_cycles(self.max_cycles.value()) if self._stop_on_cycles() else 0
        self._collect_round = 0
        self._settle_tries = 0
        self._unknown_tries = 0
        self._page_after_reroll = False
        self._skip_hunt_tries = 0
        self._awaiting_skip = False
        self._session_unlabeled = 0
        self._round_started_at = None
        self._set_busy(True)
        mode = "采集开启" if self._collect_on() else "采集关闭"
        stops = []
        if self._stop_on_cycles():
            stops.append(f"达到循环次数（最多 {self._collect_remaining} 轮）")
        if self._stop_on_expected():
            stops.append("达到预期结果")
        self.log(f"开始（{mode}）：{' 或 '.join(stops)}。不会点击金色「确定结果」。")
        self._evaluate_page(shot, after_reroll=False)

    def _on_stop(self) -> None:
        self._settle.stop()
        if self.cycle.running:
            self.cycle.stop("已停止。")
            return
        if self._loop_mode:
            self._finish_loop("已停止。")
            return
        self._set_busy(False)

    def _unlabeled_note(self) -> str:
        if self._session_unlabeled <= 0:
            return ""
        return f"本次有 {self._session_unlabeled} 件未标注服装已存到 data/samples/raw/。"

    def _finish_loop(self, reason: str | None = None) -> None:
        self._settle.stop()
        self._unknown_tries = 0
        self._awaiting_skip = False
        self._loop_mode = None
        self._round_started_at = None
        flush_stats()
        self._set_busy(False)
        self._refresh_sample_label()
        note = self._unlabeled_note()
        if reason:
            self.log(reason)
        if note and (not reason or "未标注" not in reason):
            self.log(note)

    def _on_settle(self) -> None:
        if not self._loop_mode:
            return
        found = self._find_game()
        if found is None:
            self._finish_loop("已中断：找不到游戏窗口。")
            return
        game, shot = found
        self._hwnd = game.hwnd
        self._evaluate_page(shot, after_reroll=self._page_after_reroll)

    def _cfg_int(self, key: str) -> int:
        return int(self.cfg[key])

    def _evaluate_page(self, shot: QPixmap, after_reroll: bool) -> None:
        source, crops, costume_ids = self._show_slots(shot)
        if source != "detect":
            if after_reroll:
                self._retry_skip_or_stop()
                return
            if self._settle_tries < self._cfg_int("locate_retry_max"):
                self._settle_tries += 1
                self._page_after_reroll = after_reroll
                wait = self._cfg_int("locate_retry_ms")
                self.log(f"结果页还没稳定，{wait}ms 后再识别。")
                self._settle.start(wait)
                return
            self._finish_loop("格子未稳定套住十连，已停止重抽。请停在结果页后重试。")
            self._alert("无法识别", "格子未稳定套住十连，已停止重抽。请确认停在抽取结果页后再试。")
            return
        self._skip_hunt_tries = 0
        unknown = unknown_slots(costume_ids)
        identify_max = self._cfg_int("identify_retry_max")
        if unknown and self._unknown_tries < identify_max:
            self._unknown_tries += 1
            self._page_after_reroll = after_reroll
            slots_text = self._join_slots(unknown)
            wait = self._cfg_int("identify_retry_ms")
            self.log(f"格子 {slots_text} 未识别，{wait}ms 后重试（{self._unknown_tries}/{identify_max}）。")
            self._settle.start(wait)
            return
        self._unknown_tries = 0
        elapsed_sec: float | None = None
        if after_reroll and self._round_started_at is not None:
            elapsed_sec = max(0.0, time.monotonic() - self._round_started_at)
        self._round_started_at = None
        record_pull(
            costume_ids,
            self._catalog,
            duration_sec=elapsed_sec,
            flush_interval=self._cfg_int("stats_flush_interval"),
        )
        self.stats_changed.emit()
        if unknown:
            added = self._ingest_unknowns(shot, crops, unknown)
            self._session_unlabeled += added
            slots_text = self._join_slots(unknown)
            if not self._collect_on():
                self._finish_loop(f"格子 {slots_text} 未能识别，已停止重抽。")
                if added:
                    detail = "未识别卡面已存到 data/samples/raw/，请补上服装 id 后再继续。"
                else:
                    detail = "这些卡面与尚未标注的样本相似，请先补标注后再继续。"
                self._alert(
                    "有服装未能识别",
                    f"格子 {slots_text} 未能对照已有样本识别，已停止重抽。\n{detail}",
                    "error",
                )
                return
            self.log(f"采集模式：格子 {slots_text} 未识别已保存，本轮继续。")
        star, accept, reject = count_wanted(
            costume_ids,
            self._catalog,
            self._wanted,
            self._progress,
        )
        counts = format_wanted_counts(star, accept, reject)
        elapsed_note = f"（耗时 {elapsed_sec:.2f}s）" if elapsed_sec is not None else ""
        if self._stop_on_expected() and meets_expected(star, accept, reject, self.cfg):
            self._finish_loop(f"本轮 {counts}{elapsed_note}，已符合预期。请手动点金色「确定结果」。")
            extra = self._unlabeled_note()
            self._alert(
                "已达到条件",
                f"本轮 {counts}，已符合预期。\n请手动点金色「确定结果」。本助手不会代点。"
                + (f"\n{extra}" if extra else ""),
                "success",
            )
            return
        if after_reroll and self._stop_on_cycles() and self._collect_remaining <= 0:
            note = self._unlabeled_note()
            self._finish_loop("已跑完设定循环次数。不会点击「确定结果」。")
            if note:
                self._alert("循环结束", note, "error")
            return
        if self._stop_on_expected():
            self.log(f"本轮 {counts}{elapsed_note}，未达标，继续重抽。")
        else:
            self.log(f"本轮 {counts}{elapsed_note}，继续重抽。")
        self._start_reroll()

    def _retry_skip_or_stop(self) -> None:
        limit = self._cfg_int("skip_hunt_max")
        if self._skip_hunt_tries >= limit:
            self._finish_loop(f"点了 {limit} 次跳过仍未看到十连结果，已停止重抽。")
            self._alert(
                "未回到结果页",
                f"已在「跳过」处点了 {limit} 次，画面上仍找不到十连。已停止重抽。\n请确认动画是否卡住，或停在抽取结果页后再试。",
            )
            return
        self._skip_hunt_tries += 1
        clicks = self._cfg_int("extra_skip_clicks")
        self.log(f"还没看到十连，再点 {clicks} 次跳过（{self._skip_hunt_tries}/{limit}）。")
        self._awaiting_skip = True
        self.cycle.skip_once(self._hwnd, self.cfg)

    def _on_cycle_finished(self, reason: str) -> None:
        self.cfg = load_config()
        if self._awaiting_skip:
            self._awaiting_skip = False
            if reason:
                self.log(reason)
            if not self._loop_mode:
                self._set_busy(False)
                return
            if reason.startswith("已再点跳过"):
                self._page_after_reroll = True
                self._settle.start(self._cfg_int("extra_skip_after_ms"))
                return
            self._finish_loop(reason)
            return
        completed = "完成" in reason
        if reason:
            self.log(reason)
        if not self._loop_mode:
            self._set_busy(False)
            return
        if not completed:
            self._finish_loop()
            return
        self._collect_remaining -= 1
        self._settle_tries = 0
        self._unknown_tries = 0
        self._page_after_reroll = True
        self._skip_hunt_tries = 1
        self._settle.start(self._cfg_int("after_skip_ms"))
