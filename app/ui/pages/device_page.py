from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from ..widgets import Card, make_button
from ..theme import state_color
from ... import parsers

FIELDS = [
    ("设备序列号", "serial"),
    ("ADB 状态", "state"),
    ("连接方式", "transport"),
    ("厂商", "manufacturer"),
    ("品牌", "brand"),
    ("型号", "model"),
    ("Android 版本", "android_version"),
    ("SDK 版本", "sdk"),
    ("系统版本", "build_display"),
    ("编译时间", "build_date"),
    ("CPU 架构", "abi"),
    ("屏幕分辨率", "screen_size"),
    ("屏幕密度", "density"),
    ("内存总量", "memory"),
    ("存储（/data）", "storage"),
    ("当前 IP", "ip"),
    ("Root 状态", "root"),
]


class DevicePage(QWidget):
    def __init__(self, host: Any):
        super().__init__()
        self.host = host
        self._loaded_serial: str | None = None
        self._loading = False
        self._info: dict[str, str] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(14)

        header = QHBoxLayout()
        title = QLabel("设备信息")
        title.setObjectName("PageTitle")
        self.status_label = QLabel("请先连接车机设备")
        self.status_label.setObjectName("Muted")
        self.refresh_btn = make_button("刷新信息")
        self.refresh_btn.clicked.connect(lambda: self.refresh(force=True))
        self.copy_btn = make_button("复制信息", "Secondary")
        self.copy_btn.clicked.connect(self._copy_info)
        header.addWidget(title)
        header.addWidget(self.status_label)
        header.addStretch(1)
        header.addWidget(self.refresh_btn)
        header.addWidget(self.copy_btn)
        layout.addLayout(header)

        card = Card("车机基础信息")
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)
        self.value_labels: dict[str, QLabel] = {}
        for index, (label_text, key) in enumerate(FIELDS):
            row, col = divmod(index, 2)
            name_label = QLabel(label_text + "：")
            name_label.setObjectName("Muted")
            value_label = QLabel("—")
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            value_label.setWordWrap(True)
            self.value_labels[key] = value_label
            grid.addWidget(name_label, row, col * 2)
            grid.addWidget(value_label, row, col * 2 + 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        card.add_layout(grid)
        layout.addWidget(card)
        layout.addStretch(1)

    def _set_values(self, values: dict[str, str]) -> None:
        self._info = values
        for key, label in self.value_labels.items():
            label.setText(values.get(key, "—") or "—")
        state = values.get("_state", "")
        self.value_labels["state"].setStyleSheet(f"color: {state_color(state)};" if state else "")

    def _clear(self) -> None:
        self._loaded_serial = None
        self._set_values({})
        self.status_label.setText("请先连接车机设备")

    def refresh(self, force: bool = False) -> None:
        serial = self.host.require_device()
        if not serial:
            self._clear()
            return
        if self._loading:
            return
        if not force and self._loaded_serial == serial and self._info:
            return
        device = self.host.selected_device() or {}
        self._loading = True
        self.refresh_btn.setEnabled(False)
        self.status_label.setText("正在读取设备信息…")
        self._set_values({"serial": serial})

        def work(progress):
            adb = self.host.adb
            props_res = adb.run(["shell", "getprop"], serial=serial, timeout=15, log=False)
            props = parsers.parse_props(props_res.output)

            size_res = adb.run(["shell", "wm size"], serial=serial, timeout=10, log=False)
            density_res = adb.run(["shell", "wm density"], serial=serial, timeout=10, log=False)
            mem_res = adb.run(["shell", "cat /proc/meminfo"], serial=serial, timeout=10, log=False)
            df_res = adb.run(["shell", "df -h /data"], serial=serial, timeout=10, log=False)
            df_info = parsers.parse_df(df_res.output)
            if not df_info:
                df_res = adb.run(["shell", "df /data"], serial=serial, timeout=10, log=False)
                df_info = parsers.parse_df(df_res.output)

            ip_res = adb.run(["shell", "ip addr show wlan0"], serial=serial, timeout=10, log=False)
            ips = parsers.parse_ip_addresses(ip_res.output)
            if not ips:
                ip_res = adb.run(["shell", "ip addr"], serial=serial, timeout=10, log=False)
                ips = parsers.parse_ip_addresses(ip_res.output)

            su_res = adb.run(["shell", "su -c id"], serial=serial, timeout=6, log=False)
            su_ok = "uid=0" in su_res.output
            debuggable = props.get("ro.debuggable", "")
            secure = props.get("ro.secure", "")
            if su_ok:
                root_text = "已 root（su 可用）"
            elif debuggable == "1":
                root_text = "userdebug 系统（可尝试 adb root，su 不可用）"
            else:
                root_text = f"未 root（su 不可用，ro.debuggable={debuggable or '?'}，ro.secure={secure or '?'}）"

            storage = "—"
            if df_info:
                storage = f"{df_info.get('used', '?')} / {df_info.get('size', '?')}（可用 {df_info.get('avail', '?')}，占用 {df_info.get('use', '?')}）"

            state_map = {
                "device": "已连接（已授权）",
                "unauthorized": "未授权（请在车机屏幕点“允许 USB 调试”）",
                "offline": "离线",
            }
            info = {
                "serial": serial,
                "_state": device.get("state", ""),
                "state": state_map.get(device.get("state", ""), device.get("state", "")),
                "transport": "WiFi（网络 ADB）" if device.get("is_wireless") else "USB 数据线",
                "manufacturer": props.get("ro.product.manufacturer", "—"),
                "brand": props.get("ro.product.brand", "—"),
                "model": props.get("ro.product.model", "—"),
                "android_version": props.get("ro.build.version.release", "—"),
                "sdk": props.get("ro.build.version.sdk", "—"),
                "build_display": props.get("ro.build.display.id", "—"),
                "build_date": props.get("ro.build.date", "—"),
                "abi": props.get("ro.product.cpu.abi", "—"),
                "screen_size": parsers.parse_wm_size(size_res.output) or "—",
                "density": parsers.parse_wm_density(density_res.output) or "—",
                "memory": parsers.parse_meminfo(mem_res.output) or "—",
                "storage": storage,
                "ip": "、".join(ips) if ips else "—",
                "root": root_text,
            }
            return info

        def done(info: dict[str, str]) -> None:
            self._loading = False
            self.refresh_btn.setEnabled(True)
            self._loaded_serial = serial
            self._set_values(info)
            self.status_label.setText(f"已刷新：{info.get('model', '')}（{serial}）")
            self.host.log("info", f"已刷新设备信息：{info.get('model', '')}（{serial}）")

        def failed(message: str) -> None:
            self._loading = False
            self.refresh_btn.setEnabled(True)
            self.status_label.setText(f"读取失败：{message}")
            self.host.log("err", f"读取设备信息失败：{message}")

        self.host.start_task(work, on_done=done, on_error=failed)

    def _copy_info(self) -> None:
        if not self._info:
            self.host.warn("复制信息", "暂无设备信息，请先连接车机并刷新。")
            return
        lines = [f"{label}：{self._info.get(key, '—')}" for label, key in FIELDS]
        QGuiApplication.clipboard().setText("\n".join(lines))
        self.host.info("复制成功", "设备信息已复制到剪贴板。")

    def on_shown(self) -> None:
        serial = self.host.current_serial()
        if not serial:
            if self._info:
                self._clear()
            return
        if self._loaded_serial != serial:
            self.refresh(force=False)

    def on_device_changed(self, device: dict[str, Any] | None) -> None:
        serial = device.get("serial") if device and device.get("state") == "device" else None
        if serial != self._loaded_serial:
            self._clear()
            if serial and self.isVisible():
                self.refresh(force=False)
