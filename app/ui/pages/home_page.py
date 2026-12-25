from __future__ import annotations

from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from ..widgets import Card, make_button
from ..theme import state_color
from ... import commands


class HomePage(QWidget):
    def __init__(self, host: Any):
        super().__init__()
        self.host = host
        self._current: dict[str, Any] = {}
        self._next: dict[str, Any] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(22, 10, 22, 10)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("首页")
        title.setObjectName("PageTitle")
        subtitle = QLabel("连接车机 · 实时工程暗码 · 快速开始")
        subtitle.setObjectName("Muted")
        header.addWidget(title)
        header.addWidget(subtitle)
        header.addStretch(1)
        layout.addLayout(header)

        # 状态概览
        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)
        self.mode_card, self.mode_value, self.mode_sub = self._status_card("连接模式", "有线 ADB", "正在监控 USB 端口")
        self.device_card, self.device_value, self.device_sub = self._status_card("当前设备", "未连接", "等待车机接入")
        self.hotspot_card, self.hotspot_value, self.hotspot_sub = self._status_card("移动热点", "未开启", "仅 WiFi ADB 模式使用")
        for card in (self.mode_card, self.device_card, self.hotspot_card):
            cards_row.addWidget(card, 1)
        layout.addLayout(cards_row)

        # 动态工程暗码 · 实时生成器
        code_card = Card("动态工程暗码 · 实时生成器")
        code_card.body.setContentsMargins(16, 12, 16, 12)
        code_card.body.setSpacing(8)
        top = QHBoxLayout()
        self.time_label = QLabel("当前时间：--")
        self.time_label.setObjectName("Muted")
        self.countdown_label = QLabel("距整点刷新 --:--")
        self.countdown_label.setObjectName("Muted")
        top.addWidget(self.time_label)
        top.addStretch(1)
        top.addWidget(self.countdown_label)
        code_card.add_layout(top)

        formula_row = QHBoxLayout()
        formula_row.setSpacing(12)

        plus10_frame, self.plus10_code, self.plus10_next, self.plus10_raw, self.copy10_btn = self._formula_card(
            "主流标准模式（加10公式 · 缤越COOL推荐）",
            "公式：#* + (月份+10) + 2位日期 + 2位12H小时",
        )
        self.copy10_btn.clicked.connect(lambda: self._copy_code("plus10", "加10公式"))
        plus5_frame, self.plus5_code, self.plus5_next, self.plus5_raw, self.copy5_btn = self._formula_card(
            "部分固件变体（加5公式 · 备用）",
            "公式：#* + (月份+5) + 2位日期 + 2位12H小时",
        )
        self.copy5_btn.clicked.connect(lambda: self._copy_code("plus5", "加5公式"))
        formula_row.addWidget(plus10_frame, 1)
        formula_row.addWidget(plus5_frame, 1)
        code_card.add_layout(formula_row)

        self.copy_hint = QLabel("")
        self.copy_hint.setObjectName("Muted")
        code_card.add(self.copy_hint)

        tip = QLabel(
            "使用说明：车机拨号盘输入暗码调出工程模式并打开【WiFi ADB】，车机连接本工具热点后自动发现设备。\n"
            "暗码每整点更新；加10公式不识别时请尝试加5公式。"
        )
        tip.setWordWrap(True)
        tip.setObjectName("Muted")
        code_card.add(tip)
        layout.addWidget(code_card)
        layout.addStretch(1)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)
        self._tick()

    def _status_card(self, title: str, value: str, sub: str) -> tuple[QFrame, QLabel, QLabel]:
        card = QFrame()
        card.setObjectName("Card")
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 10, 14, 10)
        box.setSpacing(2)
        title_label = QLabel(title)
        title_label.setObjectName("Muted")
        value_label = QLabel(value)
        value_label.setObjectName("BigValue")
        value_label.setWordWrap(True)
        sub_label = QLabel(sub)
        sub_label.setObjectName("Muted")
        sub_label.setWordWrap(True)
        box.addWidget(title_label)
        box.addWidget(value_label)
        box.addWidget(sub_label)
        return card, value_label, sub_label

    def _formula_card(self, title: str, formula: str):
        frame = QFrame()
        frame.setObjectName("Card")
        box = QVBoxLayout(frame)
        box.setContentsMargins(12, 10, 12, 10)
        box.setSpacing(4)

        title_label = QLabel(title)
        title_label.setObjectName("CardTitle")
        box.addWidget(title_label)

        formula_label = QLabel(formula)
        formula_label.setObjectName("Muted")
        formula_label.setWordWrap(True)
        box.addWidget(formula_label)

        row = QHBoxLayout()
        code_label = QLabel("--")
        code_label.setObjectName("CodeBig")
        code_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(code_label)
        row.addStretch(1)
        copy_btn = make_button("复制暗码", "Secondary")
        row.addWidget(copy_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        box.addLayout(row)

        next_label = QLabel("下一小时：--")
        next_label.setObjectName("CodeNext")
        box.addWidget(next_label)

        raw_label = QLabel("不补零备用写法：--")
        raw_label.setObjectName("Muted")
        raw_label.setWordWrap(True)
        box.addWidget(raw_label)
        return frame, code_label, next_label, raw_label, copy_btn

    def _tick(self) -> None:
        now = datetime.now()
        self._current = commands.engineering_codes(now)
        self._next = commands.next_hour_codes(now)
        self.time_label.setText(f"当前时间：{now.strftime('%Y-%m-%d %H:%M:%S')}")
        remaining = commands.seconds_to_next_hour(now)
        self.countdown_label.setText(f"本小时暗码有效 · 距整点刷新 {remaining // 60:02d}:{remaining % 60:02d}")
        self.plus10_code.setText(self._current["plus10"])
        self.plus5_code.setText(self._current["plus5"])
        self.plus10_next.setText(f"下一小时：{self._next['plus10']}")
        self.plus5_next.setText(f"下一小时：{self._next['plus5']}")
        self.plus10_raw.setText(f"不补零备用写法：{self._current['plus10_raw']}")
        self.plus5_raw.setText(f"不补零备用写法：{self._current['plus5_raw']}")

    def _copy_code(self, key: str, label: str) -> None:
        code = self._current.get(key, "")
        if not code:
            return
        QGuiApplication.clipboard().setText(code)
        self.copy_hint.setText(f"已复制{label}：{code}（打开车机拨号盘粘贴或手动输入）")
        self.host.log("info", f"已复制{label}：{code}")

    def update_state(self, mode: str, devices: list[dict[str, Any]], hotspot: dict[str, Any]) -> None:
        if mode == "wifi":
            self.mode_value.setText("WiFi ADB")
            self.mode_sub.setText("自动开启热点并扫描车机 ADB")
        else:
            self.mode_value.setText("有线 ADB")
            self.mode_sub.setText("关闭热点，监控 USB 端口")

        connected = [d for d in devices if d.get("state") == "device"]
        if connected:
            dev = connected[0]
            self.device_value.setText(dev.get("model") or dev["serial"])
            self.device_sub.setText(f"{dev['serial']} · 已连接")
            device_state = "device"
        elif devices:
            dev = devices[0]
            state_text = {"unauthorized": "未授权，请在车机屏幕点允许", "offline": "离线，请重新插拔"}.get(
                dev.get("state", ""), dev.get("state", "")
            )
            self.device_value.setText(dev.get("model") or dev["serial"])
            self.device_sub.setText(state_text)
            device_state = dev.get("state", "")
        else:
            self.device_value.setText("未连接")
            self.device_sub.setText("等待车机接入")
            device_state = ""
        device_color = state_color(device_state)
        self.device_value.setStyleSheet(f"color: {device_color};")
        self.device_sub.setStyleSheet(f"color: {device_color};")

        if mode != "wifi":
            self.hotspot_value.setText("未使用")
            self.hotspot_sub.setText("切换 WiFi ADB 时自动关闭热点")
        elif hotspot.get("state") == "on":
            ssid = hotspot.get("ssid") or "未知"
            password = hotspot.get("password") or "（系统未返回）"
            simple_tag = "（简单密码）" if hotspot.get("simple_password") else ""
            clients = int(hotspot.get("client_count") or 0)
            self.hotspot_value.setText(f"已开启 · {ssid}")
            self.hotspot_sub.setText(f"密码：{password}{simple_tag} · 已接入 {clients} 台设备")
        else:
            error = hotspot.get("error") or "等待开启"
            self.hotspot_value.setText("未开启")
            self.hotspot_sub.setText(error)

    def on_shown(self) -> None:
        self._tick()

    def on_device_changed(self, device: dict[str, Any] | None) -> None:
        pass
