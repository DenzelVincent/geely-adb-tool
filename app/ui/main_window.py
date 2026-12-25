from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Callable

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, paths
from ..adb import AdbClient
from ..discovery import ConnectionWorker
from .async_utils import start_task
from .pages.apps_page import AppsPage
from .pages.basic_page import BasicCommandsPage
from .pages.device_page import DevicePage
from .pages.files_page import FilesPage
from .pages.home_page import HomePage
from .pages.install_page import InstallPage
from .pages.terminal_page import TerminalPage
from .theme import COLORS, QSS, state_color
from .widgets import LogPanel, make_button

PAGE_DEFS = [
    ("home", "首页"),
    ("device", "设备信息"),
    ("install", "安装应用"),
    ("apps", "应用管理"),
    ("files", "文件管理"),
    ("terminal", "命令行"),
    ("basic", "基础命令"),
]

STATE_TEXT = {
    "device": "已连接",
    "unauthorized": "未授权",
    "offline": "离线",
    "recovery": "recovery",
    "authorizing": "授权中",
}


def choose_selected_serial(devices: list[dict[str, Any]], previous: str | None) -> str | None:
    serials = [device["serial"] for device in devices]
    connected = [device for device in devices if device.get("state") == "device"]
    if previous in serials and (not connected or any(device["serial"] == previous for device in connected)):
        return previous
    if connected:
        return connected[0]["serial"]
    if devices:
        return devices[0]["serial"]
    return None


class MainWindow(QMainWindow):
    log_signal = Signal(str, str)
    MIN_MIDDLE_HEIGHT = 400
    LOG_PANEL_OVERHEAD = 44

    def __init__(self, start_worker: bool = True):
        super().__init__()
        self.setWindowTitle("车机 ADB 工具")
        self.resize(1300, 1000)
        self.setMinimumSize(1080, 760)

        icon_path = paths.resource_root() / "resources" / "app.ico"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self.mode = "wired"
        self.devices: list[dict[str, Any]] = []
        self.selected_serial: str | None = None
        self.hotspot_status: dict[str, Any] = {}
        self._tasks: set = set()
        self._closing = False
        self._log_file = None
        self._log_session_path = ""

        self.log_signal.connect(self._append_log_ui)
        self._open_log_file()

        self.adb = AdbClient(log=self._on_adb_log)

        self.setStyleSheet(QSS)
        self._build_ui()
        self._build_pages()
        self.log("info", f"adb 路径：{self.adb.adb_path}")
        if not self.adb.available():
            self.log("err", "未找到 adb.exe，请确认 platform-tools 已随程序打包或放在程序目录")

        self.worker: ConnectionWorker | None = None
        if start_worker:
            self.worker = ConnectionWorker(self.adb, mode=self.mode, parent=self)
            self.worker.devices_changed.connect(self._on_devices_changed)
            self.worker.status_changed.connect(self._on_status_changed)
            self.worker.hotspot_changed.connect(self._on_hotspot_changed)
            self.worker.rescan_required.connect(self._on_rescan_required)
            self.worker.log_message.connect(self.log_signal.emit)
            self.worker.start()
            self._set_status("info", "正在监控 USB 端口，等待车机连接…")

        self._update_mode_ui()
        self._on_devices_changed([])
        self._sync_log_height()

    # ---------- 日志 ----------
    def _open_log_file(self) -> None:
        try:
            name = f"session-{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
            self._log_session_path = str(paths.logs_dir() / name)
            self._log_file = open(self._log_session_path, "a", encoding="utf-8")
        except OSError:
            self._log_file = None

    def _on_adb_log(self, level: str, message: str) -> None:
        self.log_signal.emit(level, message)

    def log(self, level: str, message: str) -> None:
        self.log_signal.emit(level, message)

    def _append_log_ui(self, level: str, message: str) -> None:
        if self._log_file:
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            try:
                self._log_file.write(f"[{timestamp}] [{level}] {message}\n")
                self._log_file.flush()
            except OSError:
                pass
        if hasattr(self, "log_panel"):
            self.log_panel.append(level, message)

    def get_log_text(self) -> str:
        return self.log_panel.plain_text()

    # ---------- 界面搭建 ----------
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 顶部栏
        top = QFrame()
        top.setObjectName("TopBar")
        self.top_bar = top
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(16, 9, 16, 9)
        top_layout.setSpacing(10)

        title = QLabel("车机 ADB 工具")
        title.setObjectName("AppTitle")
        top_layout.addWidget(title)
        top_layout.addSpacing(14)

        mode_label = QLabel("连接模式：")
        mode_label.setObjectName("Muted")
        top_layout.addWidget(mode_label)

        self.wired_btn = QPushButton("有线 ADB")
        self.wired_btn.setObjectName("ModeButton")
        self.wired_btn.setCheckable(True)
        self.wired_btn.setToolTip("关闭热点，监控 USB 端口等待车机连接")
        self.wifi_btn = QPushButton("WiFi ADB")
        self.wifi_btn.setObjectName("ModeButton")
        self.wifi_btn.setCheckable(True)
        self.wifi_btn.setToolTip("打开 Windows 移动热点（自动设为简单密码 12345678），等待车机连接并自动发现 ADB")
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_group.addButton(self.wired_btn)
        self.mode_group.addButton(self.wifi_btn)
        self.wired_btn.setChecked(True)
        self.wired_btn.clicked.connect(lambda: self._switch_mode("wired"))
        self.wifi_btn.clicked.connect(lambda: self._switch_mode("wifi"))
        top_layout.addWidget(self.wired_btn)
        top_layout.addWidget(self.wifi_btn)
        top_layout.addStretch(1)

        device_label = QLabel("设备：")
        device_label.setObjectName("Muted")
        top_layout.addWidget(device_label)
        self.device_combo = QComboBox()
        self.device_combo.setMinimumWidth(300)
        self.device_combo.currentIndexChanged.connect(self._on_device_selected)
        top_layout.addWidget(self.device_combo)
        self.refresh_btn = make_button("刷新", "Secondary", "立即刷新设备状态")
        self.refresh_btn.clicked.connect(self.refresh_devices)
        top_layout.addWidget(self.refresh_btn)
        root.addWidget(top)

        # 状态横幅
        banner = QFrame()
        banner.setObjectName("Banner")
        self.banner = banner
        banner_layout = QVBoxLayout(banner)
        banner_layout.setContentsMargins(16, 6, 16, 6)
        banner_layout.setSpacing(4)
        row1 = QHBoxLayout()
        row1.setSpacing(6)
        self.status_dot = QLabel("●")
        self.status_dot.setObjectName("StatusDot")
        self.status_text = QLabel("")
        self.status_text.setObjectName("StatusText")
        self.status_text.setWordWrap(True)
        self.rescan_btn = make_button("重新扫描", "Small", "重新开始 1 分钟的设备扫描")
        self.rescan_btn.setVisible(False)
        self.rescan_btn.clicked.connect(self._rescan_devices)
        row1.addWidget(self.status_dot)
        row1.addWidget(self.status_text, 1)
        row1.addWidget(self.rescan_btn)
        banner_layout.addLayout(row1)

        self.wifi_row = QWidget()
        wifi_layout = QHBoxLayout(self.wifi_row)
        wifi_layout.setContentsMargins(0, 0, 0, 0)
        wifi_layout.setSpacing(8)
        self.hotspot_label = QLabel("")
        self.hotspot_label.setObjectName("Muted")
        self.hotspot_label.setWordWrap(True)
        manual_label = QLabel("手动连接 IP:端口：")
        manual_label.setObjectName("Muted")
        self.ip_edit = QLineEdit()
        self.ip_edit.setPlaceholderText("例如 192.168.137.10 或 192.168.137.10:40771（默认端口 5555）")
        self.ip_edit.setFixedWidth(230)
        self.ip_edit.returnPressed.connect(self._manual_connect)
        self.connect_btn = make_button("连接")
        self.connect_btn.clicked.connect(self._manual_connect)
        wifi_layout.addWidget(self.hotspot_label, 1)
        wifi_layout.addWidget(manual_label)
        wifi_layout.addWidget(self.ip_edit)
        wifi_layout.addWidget(self.connect_btn)
        banner_layout.addWidget(self.wifi_row)
        root.addWidget(banner)

        # 中间区域
        middle = QWidget()
        middle_layout = QHBoxLayout(middle)
        middle_layout.setContentsMargins(14, 14, 14, 12)
        middle_layout.setSpacing(12)
        root.addWidget(middle, 1)

        sidebar = QFrame()
        sidebar.setObjectName("SideBar")
        sidebar.setFixedWidth(196)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(8, 10, 8, 10)
        sidebar_layout.setSpacing(0)
        self.nav_list = QListWidget()
        self.nav_list.setObjectName("NavList")
        self.nav_list.setIconSize(QSize(18, 18))
        self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for key, label in PAGE_DEFS:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setSizeHint(QSize(160, 42))
            self.nav_list.addItem(item)
        self.nav_list.currentRowChanged.connect(self._on_nav_changed)
        sidebar_layout.addWidget(self.nav_list, 1)
        version = QLabel(f"v{__version__}")
        version.setObjectName("Muted")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sidebar_layout.addWidget(version)
        middle_layout.addWidget(sidebar)

        self.content_panel = QFrame()
        self.content_panel.setObjectName("ContentPanel")
        content_layout = QVBoxLayout(self.content_panel)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        self.stack = QStackedWidget()
        content_layout.addWidget(self.stack)
        middle_layout.addWidget(self.content_panel, 1)

        # 日志面板
        self.log_panel = LogPanel()
        log_wrap = QWidget()
        log_wrap_layout = QVBoxLayout(log_wrap)
        log_wrap_layout.setContentsMargins(14, 0, 14, 14)
        log_wrap_layout.setSpacing(0)
        log_wrap_layout.addWidget(self.log_panel)
        root.addWidget(log_wrap)

    def _build_pages(self) -> None:
        self.pages: dict[str, Any] = {
            "home": HomePage(self),
            "device": DevicePage(self),
            "install": InstallPage(self),
            "apps": AppsPage(self),
            "files": FilesPage(self),
            "terminal": TerminalPage(self),
            "basic": BasicCommandsPage(self),
        }
        self.page_keys = [key for key, _ in PAGE_DEFS]
        for key in self.page_keys:
            self.stack.addWidget(self.pages[key])
        self.nav_list.setCurrentRow(0)

    def _on_nav_changed(self, row: int) -> None:
        if row < 0 or row >= len(self.page_keys):
            return
        self.stack.setCurrentIndex(row)
        page = self.pages[self.page_keys[row]]
        if hasattr(page, "on_shown"):
            page.on_shown()

    # ---------- 模式控制 ----------
    def _switch_mode(self, mode: str) -> None:
        if mode == self.mode:
            return
        self.mode = mode
        self.log("info", f"切换连接模式：{'WiFi ADB' if mode == 'wifi' else '有线 ADB'}")
        self._update_mode_ui()
        if self.worker:
            if mode == "wifi":
                self.worker.request_wifi()
            else:
                self.worker.request_wired()
        self._update_home_state()
        QTimer.singleShot(0, self._sync_log_height)

    def _update_mode_ui(self) -> None:
        wifi = self.mode == "wifi"
        self.wired_btn.setChecked(not wifi)
        self.wifi_btn.setChecked(wifi)
        self.wifi_row.setVisible(wifi)
        if wifi:
            self.ip_edit.setFocus()
        if not wifi:
            self.hotspot_status = {}
        self._update_banner_hotspot()

    def _update_banner_hotspot(self) -> None:
        if self.mode != "wifi":
            return
        status = self.hotspot_status
        if status.get("state") == "on":
            ssid = status.get("ssid") or "未知"
            password = status.get("password") or "（系统未返回）"
            simple_tag = "（简单密码）" if status.get("simple_password") else ""
            clients = int(status.get("client_count") or 0)
            self.hotspot_label.setText(f"热点：{ssid} ｜ 密码：{password}{simple_tag} ｜ 已接入 {clients} 台设备")
        elif status:
            error = status.get("error") or "尚未开启"
            self.hotspot_label.setText(f"热点状态：{error}")
        else:
            self.hotspot_label.setText("热点：正在准备…")

    def _manual_connect(self) -> None:
        address = self.ip_edit.text().strip()
        if not address:
            self.warn("请输入 IP", "请输入车机 IP 地址，例如 192.168.137.10 或 192.168.137.10:5555")
            return
        if self.mode != "wifi":
            self._switch_mode("wifi")
        self.log("info", f"手动连接车机：{address}")
        if self.worker:
            self.worker.manual_connect(address)
        else:
            res = self.adb.connect(address, log=True)
            self.log("info" if res.returncode == 0 else "err", res.output or "连接命令已执行")
        self.ip_edit.clear()

    def refresh_devices(self) -> None:
        if self.worker:
            self.worker.refresh()
        self.log("info", "已请求刷新设备列表")

    def _rescan_devices(self) -> None:
        self.rescan_btn.setVisible(False)
        if self.worker:
            self.worker.rescan()
        self.log("info", "重新开始扫描设备（1 分钟）")

    def _on_rescan_required(self, visible: bool) -> None:
        self.rescan_btn.setVisible(visible)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_log_height()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_log_height()

    def _sync_log_height(self) -> None:
        if not hasattr(self, "log_panel") or not hasattr(self, "top_bar"):
            return
        margins = 14 + 12 + 14
        chrome = self.top_bar.height() + self.banner.height() + margins + self.LOG_PANEL_OVERHEAD
        budget = self.height() - chrome - self.MIN_MIDDLE_HEIGHT
        lines = (budget - 16) // self.log_panel.line_height
        self.log_panel.set_visible_lines(lines)

    # ---------- 信号处理 ----------
    def _on_status_changed(self, level: str, text: str) -> None:
        self._set_status(level, text)

    def _set_status(self, level: str, text: str) -> None:
        colors = {
            "info": COLORS["accent"],
            "ok": COLORS["ok"],
            "warn": COLORS["warn"],
            "error": COLORS["error"],
        }
        color = colors.get(level, COLORS["muted"])
        self.status_dot.setStyleSheet(f"color: {color};")
        self.status_text.setStyleSheet(f"color: {color};")
        self.status_text.setText(text)

    def _on_hotspot_changed(self, status: dict[str, Any]) -> None:
        self.hotspot_status = status
        self._update_banner_hotspot()
        self._update_home_state()

    def _on_devices_changed(self, devices: list[dict[str, Any]]) -> None:
        self.devices = list(devices)
        previous = self.selected_serial
        selected = choose_selected_serial(devices, previous)
        self.selected_serial = selected

        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        if not devices:
            self.device_combo.addItem("未发现设备", None)
            self.device_combo.setItemData(0, QColor(state_color(None)), Qt.ItemDataRole.ForegroundRole)
            self.device_combo.setEnabled(False)
        else:
            self.device_combo.setEnabled(True)
            selected_index = 0
            for index, device in enumerate(devices):
                model = device.get("model") or device.get("device") or "车机设备"
                state = STATE_TEXT.get(device.get("state", ""), device.get("state", ""))
                self.device_combo.addItem(f"{model} · {device['serial']} [{state}]", device["serial"])
                self.device_combo.setItemData(
                    index, QColor(state_color(device.get("state"))), Qt.ItemDataRole.ForegroundRole
                )
                if device["serial"] == selected:
                    selected_index = index
            self.device_combo.setCurrentIndex(selected_index)
        self.device_combo.blockSignals(False)

        self._notify_pages_device_changed()
        self._update_home_state()

    def _on_device_selected(self, index: int) -> None:
        serial = self.device_combo.itemData(index)
        if serial is None or serial == self.selected_serial:
            return
        self.selected_serial = serial
        self._notify_pages_device_changed()
        self._update_home_state()

    def _notify_pages_device_changed(self) -> None:
        device = self.selected_device()
        for page in self.pages.values():
            if hasattr(page, "on_device_changed"):
                page.on_device_changed(device)

    def _update_home_state(self) -> None:
        if hasattr(self, "pages"):
            self.pages["home"].update_state(self.mode, self.devices, self.hotspot_status)

    # ---------- 设备访问 ----------
    def selected_device(self) -> dict[str, Any] | None:
        if not self.selected_serial:
            return None
        for device in self.devices:
            if device["serial"] == self.selected_serial:
                return device
        return None

    def current_serial(self) -> str | None:
        device = self.selected_device()
        if device and device.get("state") == "device":
            return device["serial"]
        return None

    def require_device(self) -> str | None:
        if not self.devices:
            if self.mode == "wifi":
                message = (
                    "未发现车机设备。\n\n请确认：\n"
                    "1. 车机已连接本工具热点（顶部可查看 SSID 和密码）\n"
                    "2. 车机工程模式已打开【WiFi ADB】开关\n"
                    "3. 如仍无法自动发现，可在顶部手动输入车机 IP:端口（如 192.168.137.10:40771）后点击【连接】"
                )
            else:
                message = (
                    "未发现车机设备。\n\n请确认：\n"
                    "1. 数据线已接到车机数据口（建议 A 口对 A 口数据线）\n"
                    "2. 车机工程模式已开启 ADB\n"
                    "3. 车机屏幕如弹出“允许 USB 调试”，请点击允许"
                )
            self.warn("未连接设备", message)
            return None
        device = self.selected_device()
        if not device:
            self.warn("未选择设备", "请先在顶部设备下拉框中选择车机设备。")
            return None
        state = device.get("state", "")
        if state != "device":
            hints = {
                "unauthorized": "请在车机屏幕点击“允许 USB 调试”（可勾选始终允许），然后稍等片刻。",
                "offline": "设备处于离线状态，请重新插拔数据线，或在【基础命令】中重启 ADB 服务。",
                "recovery": "设备处于 recovery 模式，无法执行常规命令。",
                "authorizing": "设备正在授权中，请稍候并查看车机屏幕。",
            }
            self.warn(
                "设备不可用",
                f"当前设备状态：{STATE_TEXT.get(state, state)}\n{device['serial']}\n\n{hints.get(state, '请等待设备就绪。')}",
            )
            return None
        return device["serial"]

    # ---------- 通用工具 ----------
    def start_task(
        self,
        fn: Callable[[Callable[[str], None]], Any],
        on_done: Callable[[Any], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_progress: Callable[[str], None] | None = None,
    ):
        return start_task(self, fn, on_done=on_done, on_error=on_error, on_progress=on_progress)

    def info(self, title: str, message: str) -> None:
        QMessageBox.information(self, title, message)

    def warn(self, title: str, message: str) -> None:
        QMessageBox.warning(self, title, message)

    def error(self, title: str, message: str) -> None:
        QMessageBox.critical(self, title, message)

    # ---------- 关闭 ----------
    def closeEvent(self, event) -> None:
        if self._closing:
            event.accept()
            return
        self._closing = True
        self.log("info", "正在退出，清理连接与热点…")
        if self.worker is not None:
            try:
                self.worker.shutdown()
                self.worker.wait(9000)
            except Exception:
                pass
        if self._log_file:
            try:
                self._log_file.close()
            except OSError:
                pass
            self._log_file = None
        event.accept()
