"""普通数字输入框：只能输入整数，点击后光标落在数值末尾。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QTimer, Qt, Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import QLineEdit


class NumberEdit(QLineEdit):
    valueChanged = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._low = 0
        self._high = 99
        self._value = 0
        self.setValidator(QIntValidator(self._low, self._high, self))
        self.setAlignment(Qt.AlignCenter)
        self.setFixedSize(80, 28)
        self.textChanged.connect(self._on_text)
        self.editingFinished.connect(self._commit)

    def setRange(self, low: int, high: int) -> None:
        self._low = int(low)
        self._high = int(high)
        self.setValidator(QIntValidator(self._low, self._high, self))
        self.setValue(self._value)

    def setValue(self, value: int) -> None:
        value = min(max(int(value), self._low), self._high)
        self._value = value
        text = str(value)
        if self.text() != text:
            blocked = self.blockSignals(True)
            self.setText(text)
            self.blockSignals(blocked)

    def value(self) -> int:
        return self._value

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        QTimer.singleShot(0, self._place_cursor)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        self._place_cursor()

    def mouseDoubleClickEvent(self, event) -> None:
        super().mouseDoubleClickEvent(event)
        self._place_cursor()

    def event(self, event: QEvent):
        if event.type() == QEvent.Wheel:
            return True
        return super().event(event)

    def _on_text(self, text: str) -> None:
        if not text:
            return
        try:
            number = int(text)
        except ValueError:
            return
        if self._low <= number <= self._high and number != self._value:
            self._value = number
            self.valueChanged.emit(number)

    def _commit(self) -> None:
        text = self.text().strip()
        try:
            number = int(text)
        except ValueError:
            number = self._value
        number = min(max(number, self._low), self._high)
        changed = number != self._value
        self.setValue(number)
        if changed:
            self.valueChanged.emit(number)

    def _place_cursor(self) -> None:
        self.deselect()
        self.setCursorPosition(len(self.text()))
