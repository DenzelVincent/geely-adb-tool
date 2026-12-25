from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QGuiApplication
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

LEVEL_LABELS = {
    "cmd": "命令",
    "out": "输出",
    "ok": "完成",
    "err": "错误",
    "info": "信息",
    "warn": "提示",
}


class Card(QFrame):
    def __init__(self, title: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 14, 16, 14)
        self.body.setSpacing(10)
        if title:
            label = QLabel(title)
            label.setObjectName("CardTitle")
            self.body.addWidget(label)

    def add(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self.body.addWidget(widget, stretch)
        return widget

    def add_layout(self, layout, stretch: int = 0):
        self.body.addLayout(layout, stretch)
        return layout


class LogPanel(QFrame):
    LOG_VISIBLE_LINES = 15
    MIN_VISIBLE_LINES = 6

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("LogPanel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 6, 12, 8)
        outer.setSpacing(2)

        header = QHBoxLayout()
        title = QLabel("运行日志")
        title.setObjectName("CardTitle")
        header.addWidget(title)
        self.counter_label = QLabel("")
        self.counter_label.setObjectName("Muted")
        header.addWidget(self.counter_label)
        header.addStretch(1)
        self.copy_btn = QPushButton("复制")
        self.copy_btn.setObjectName("Small")
        self.copy_btn.clicked.connect(self._copy)
        self.export_btn = QPushButton("导出")
        self.export_btn.setObjectName("Small")
        self.export_btn.clicked.connect(self._export)
        self.clear_btn = QPushButton("清空")
        self.clear_btn.setObjectName("Small")
        self.clear_btn.clicked.connect(self.clear)
        self.toggle_btn = QPushButton("收起")
        self.toggle_btn.setObjectName("Small")
        self.toggle_btn.clicked.connect(self.toggle_collapsed)
        for btn in (self.copy_btn, self.export_btn, self.clear_btn, self.toggle_btn):
            header.addWidget(btn)
        outer.addLayout(header)

        self.text = QPlainTextEdit()
        self.text.setObjectName("LogText")
        self.text.setReadOnly(True)
        self.text.setMaximumBlockCount(4000)
        font = QFont("Consolas", 9)
        self.text.setFont(font)
        self.line_height = QFontMetrics(font).lineSpacing()
        self._visible_lines = self.LOG_VISIBLE_LINES
        self.text.setFixedHeight(self.line_height * self._visible_lines + 16)
        outer.addWidget(self.text)
        self._collapsed = False
        self._line_count = 0

    def set_visible_lines(self, lines: int) -> None:
        lines = max(self.MIN_VISIBLE_LINES, min(self.LOG_VISIBLE_LINES, int(lines)))
        if lines == self._visible_lines:
            return
        self._visible_lines = lines
        self.text.setFixedHeight(self.line_height * lines + 16)

    def append(self, level: str, message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        label = LEVEL_LABELS.get(level, level)
        for index, line in enumerate(str(message).splitlines() or [""]):
            if index == 0:
                self.text.appendPlainText(f"[{timestamp}] [{label}] {line}")
            else:
                self.text.appendPlainText(f"    {line}")
        self._line_count += 1
        self.counter_label.setText(f"{self._line_count} 条")

    def plain_text(self) -> str:
        return self.text.toPlainText()

    def clear(self) -> None:
        self.text.clear()
        self._line_count = 0
        self.counter_label.setText("")

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.plain_text())

    def _export(self) -> None:
        default = f"车机ADB日志_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        path, _ = QFileDialog.getSaveFileName(self, "导出运行日志", default, "文本文件 (*.txt)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.plain_text())
        except OSError as exc:
            QMessageBox.warning(self, "导出失败", str(exc))
            return
        QMessageBox.information(self, "导出成功", f"日志已导出到：\n{path}")

    def toggle_collapsed(self) -> None:
        self._collapsed = not self._collapsed
        self.text.setVisible(not self._collapsed)
        self.toggle_btn.setText("展开" if self._collapsed else "收起")


def _dropped_files(event) -> list[str]:
    if not event.mimeData().hasUrls():
        return []
    return [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]


class FileDropList(QListWidget):
    filesDropped = Signal(list)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        files = _dropped_files(event)
        if files:
            event.acceptProposedAction()
            self.filesDropped.emit(files)
        else:
            super().dropEvent(event)


class FileDropTable(QTableWidget):
    filesDropped = Signal(list)

    def __init__(self, rows: int = 0, columns: int = 0, parent: QWidget | None = None):
        super().__init__(rows, columns, parent)
        self.setAcceptDrops(True)
        self.setDragDropMode(QTableWidget.DragDropMode.DropOnly)
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(False)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(30)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        files = _dropped_files(event)
        if files:
            event.acceptProposedAction()
            self.filesDropped.emit(files)
        else:
            super().dropEvent(event)


def make_button(text: str, style: str = "", tooltip: str = "") -> QPushButton:
    button = QPushButton(text)
    if style:
        button.setObjectName(style)
    if tooltip:
        button.setToolTip(tooltip)
    return button


def horizontal(*widgets) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    for widget in widgets:
        if widget is None:
            layout.addStretch(1)
        elif isinstance(widget, int):
            layout.addSpacing(widget)
        else:
            layout.addWidget(widget)
    return layout
