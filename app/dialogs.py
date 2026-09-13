"""和主界面统一的提醒、确认弹窗。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class ThemedDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        message: str,
        confirm: str = "确定",
        cancel: str | None = None,
        danger: bool = False,
    ) -> None:
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.setObjectName("ThemedDialog")
        self.setModal(True)
        self.setWindowTitle(title)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMinimumWidth(400)
        self.setMaximumWidth(480)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        heading = QLabel(title)
        heading.setObjectName("DialogTitle")
        heading.setWordWrap(True)
        root.addWidget(heading)

        body = QLabel(message)
        body.setObjectName("DialogBody")
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        root.addWidget(body)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 6, 0, 0)
        buttons.setSpacing(8)
        buttons.addStretch()
        if cancel:
            cancel_btn = QPushButton(cancel)
            cancel_btn.setObjectName("Secondary")
            cancel_btn.setCursor(Qt.PointingHandCursor)
            cancel_btn.setFixedHeight(28)
            cancel_btn.setMinimumWidth(72)
            cancel_btn.clicked.connect(self.reject)
            buttons.addWidget(cancel_btn)
        ok_btn = QPushButton(confirm)
        ok_btn.setObjectName("Danger" if danger else "Action")
        ok_btn.setCursor(Qt.PointingHandCursor)
        ok_btn.setFixedHeight(28)
        ok_btn.setMinimumWidth(72)
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self.accept)
        buttons.addWidget(ok_btn)
        root.addLayout(buttons)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 12, 12)
        painter.fillPath(path, QColor("#1e2128"))
        painter.setPen(QPen(QColor("#2e323c"), 1))
        painter.drawPath(path)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.adjustSize()
        parent = self.parentWidget()
        if parent is None:
            return
        frame = parent.window().frameGeometry()
        geo = self.frameGeometry()
        geo.moveCenter(frame.center())
        self.move(geo.topLeft())


def show_alert(parent: QWidget | None, title: str, message: str) -> None:
    ThemedDialog(parent, title, message).exec()


def ask_confirm(
    parent: QWidget | None,
    title: str,
    message: str,
    *,
    danger: bool = False,
) -> bool:
    dialog = ThemedDialog(parent, title, message, cancel="取消", danger=danger)
    return dialog.exec() == QDialog.Accepted
