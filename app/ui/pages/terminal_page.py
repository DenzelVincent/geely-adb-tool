from __future__ import annotations

import shlex
from typing import Any

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..widgets import make_button

QUICK_COMMANDS = [
    "pm list packages -3",
    "dumpsys battery",
    "ip addr show wlan0",
    "getprop ro.product.model",
    "ls /sdcard/Download",
    "ps",
]


class TerminalPage(QWidget):
    def __init__(self, host: Any):
        super().__init__()
        self.host = host
        self.history: list[str] = []
        self._history_index = 0
        self._busy = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("命令行")
        title.setObjectName("PageTitle")
        self.direct_check = QCheckBox("直接执行 adb 命令（不加 shell）")
        self.direct_check.toggled.connect(self._update_prompt)
        clear_btn = make_button("清屏", "Secondary")
        clear_btn.clicked.connect(self._clear)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.direct_check)
        header.addWidget(clear_btn)
        layout.addLayout(header)

        self.output = QPlainTextEdit()
        self.output.setObjectName("Terminal")
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(3000)
        self.output.setPlainText(
            "车机 ADB 命令行\n默认执行 adb shell <命令>；勾选上方选项后直接执行 adb <参数>。\n"
            "支持上下键浏览历史命令，单条命令超时 30 秒。\n"
        )
        layout.addWidget(self.output, 1)

        chips_row = QHBoxLayout()
        chips_label = QLabel("快捷命令：")
        chips_label.setObjectName("Muted")
        chips_row.addWidget(chips_label)
        for command in QUICK_COMMANDS:
            chip = make_button(command, "QuickChip")
            chip.clicked.connect(lambda checked=False, cmd=command: self._fill_command(cmd))
            chips_row.addWidget(chip)
        chips_row.addStretch(1)
        layout.addLayout(chips_row)

        input_row = QHBoxLayout()
        self.prompt_label = QLabel("adb shell >")
        self.prompt_label.setObjectName("Muted")
        self.input_edit = QLineEdit()
        self.input_edit.setPlaceholderText("输入命令后按回车执行，例如 pm list packages -3")
        self.input_edit.returnPressed.connect(self._execute)
        self.input_edit.installEventFilter(self)
        self.run_btn = make_button("执行")
        self.run_btn.clicked.connect(self._execute)
        input_row.addWidget(self.prompt_label)
        input_row.addWidget(self.input_edit, 1)
        input_row.addWidget(self.run_btn)
        layout.addLayout(input_row)
        self._update_prompt()

    def _update_prompt(self) -> None:
        self.prompt_label.setText("adb >" if self.direct_check.isChecked() else "adb shell >")

    def _fill_command(self, command: str) -> None:
        self.input_edit.setText(command)
        self.input_edit.setFocus()
        self.input_edit.setCursorPosition(len(command))

    def _clear(self) -> None:
        self.output.clear()

    def eventFilter(self, obj, event) -> bool:
        if obj is self.input_edit and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Up:
                if self.history and self._history_index > 0:
                    self._history_index -= 1
                    self.input_edit.setText(self.history[self._history_index])
                    self.input_edit.setCursorPosition(len(self.input_edit.text()))
                return True
            if key == Qt.Key.Key_Down:
                if self.history:
                    if self._history_index < len(self.history) - 1:
                        self._history_index += 1
                        self.input_edit.setText(self.history[self._history_index])
                    else:
                        self._history_index = len(self.history)
                        self.input_edit.clear()
                    self.input_edit.setCursorPosition(len(self.input_edit.text()))
                return True
        return super().eventFilter(obj, event)

    def _append(self, text: str) -> None:
        self.output.appendPlainText(text)

    def _execute(self) -> None:
        if self._busy:
            return
        command = self.input_edit.text().strip()
        if not command:
            return
        serial = self.host.require_device()
        if not serial:
            return
        if not self.history or self.history[-1] != command:
            self.history.append(command)
        self._history_index = len(self.history)
        self.input_edit.clear()
        direct = self.direct_check.isChecked()
        prompt = "adb >" if direct else "adb shell >"
        self._append(f"{prompt} {command}")
        self._busy = True
        self.input_edit.setEnabled(False)
        self.run_btn.setEnabled(False)

        def work(progress):
            adb = self.host.adb
            if direct:
                try:
                    raw = shlex.split(command, posix=False)
                except ValueError as exc:
                    raise RuntimeError(f"命令解析失败：{exc}") from exc
                args = [
                    token[1:-1]
                    if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'"
                    else token
                    for token in raw
                ]
                return adb.run(args, serial=serial, timeout=30, log=True)
            return adb.run(["shell", command], serial=serial, timeout=30, log=True)

        def done(res) -> None:
            self._busy = False
            self.input_edit.setEnabled(True)
            self.run_btn.setEnabled(True)
            text = res.output.strip()
            if text:
                self._append(text)
            else:
                self._append("(无输出)")
            if res.timed_out:
                self._append("[命令超时（30 秒）]")
            elif res.returncode != 0:
                self._append(f"[退出码 {res.returncode}]")
            self.output.verticalScrollBar().setValue(self.output.verticalScrollBar().maximum())
            self.input_edit.setFocus()

        def failed(message: str) -> None:
            self._busy = False
            self.input_edit.setEnabled(True)
            self.run_btn.setEnabled(True)
            self._append(f"[执行异常] {message}")
            self.input_edit.setFocus()

        self.host.start_task(work, on_done=done, on_error=failed)

    def on_shown(self) -> None:
        self.input_edit.setFocus()

    def on_device_changed(self, device: dict[str, Any] | None) -> None:
        pass
