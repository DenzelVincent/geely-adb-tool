from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Callable

from PySide6.QtCore import Qt, QStandardPaths
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..widgets import Card, make_button
from ... import commands, parsers

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class BasicCommandsPage(QWidget):
    def __init__(self, host: Any):
        super().__init__()
        self.host = host
        self._busy = False
        self._buttons: list = []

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
        title = QLabel("基础命令")
        title.setObjectName("PageTitle")
        self.status_label = QLabel("就绪")
        self.status_label.setObjectName("Muted")
        header.addWidget(title)
        header.addWidget(self.status_label)
        header.addStretch(1)
        layout.addLayout(header)

        actions_card = Card("常用操作")
        grid = QGridLayout()
        grid.setSpacing(10)
        actions: list[tuple[str, str, Callable[[], None], str]] = [
            ("白名单放行", "执行 setprop sys.jsbd.apk_verify 1 并回读确认", self._whitelist, ""),
            ("检查 Root", "读取 ro.debuggable / ro.secure 并实测 su", self._check_root, "Secondary"),
            ("重启车机", "执行 reboot（会断开 ADB，请谨慎）", self._reboot, "Danger"),
            ("重启 ADB 服务", "kill-server / start-server 并刷新设备", self._restart_adb, "Secondary"),
            ("截图保存 PNG", "抓取车机当前屏幕保存到本地", self._screenshot, "Secondary"),
            ("查看第三方应用", "执行 pm list packages -3", self._third_party_apps, "Secondary"),
            ("查看系统属性", "执行 getprop", self._getprop, "Secondary"),
            ("ADB 版本与设备", "查看 adb version 与 devices -l（无需连接）", self._adb_info, "Secondary"),
            ("导出诊断日志", "汇总设备信息、应用清单和当前日志", self._export_diag, "Secondary"),
        ]
        for index, (text, tooltip, callback, style) in enumerate(actions):
            button = make_button(text, style, tooltip)
            button.setMinimumHeight(42)
            button.clicked.connect(callback)
            self._buttons.append(button)
            grid.addWidget(button, index // 3, index % 3)
        actions_card.add_layout(grid)
        layout.addWidget(actions_card)

        result_card = Card("执行结果")
        result_header = QHBoxLayout()
        result_title = QLabel("输出")
        result_title.setObjectName("Muted")
        copy_btn = make_button("复制结果", "Secondary")
        copy_btn.clicked.connect(self._copy_output)
        clear_btn = make_button("清空", "Secondary")
        clear_btn.clicked.connect(lambda: self.output.clear())
        result_header.addWidget(result_title)
        result_header.addStretch(1)
        result_header.addWidget(copy_btn)
        result_header.addWidget(clear_btn)
        result_card.add_layout(result_header)
        self.output = QPlainTextEdit()
        self.output.setObjectName("MonoOutput")
        self.output.setReadOnly(True)
        self.output.setMinimumHeight(240)
        result_card.add(self.output)
        layout.addWidget(result_card)
        layout.addStretch(1)

    # ---------- 公共 ----------
    def _copy_output(self) -> None:
        text = self.output.toPlainText()
        if not text:
            return
        QGuiApplication.clipboard().setText(text)
        self.status_label.setText("结果已复制到剪贴板")

    def _set_busy(self, busy: bool, status: str = "") -> None:
        self._busy = busy
        for button in self._buttons:
            button.setEnabled(not busy)
        if status:
            self.status_label.setText(status)

    def _run(
        self,
        title: str,
        work: Callable[[Callable[[str], None]], str],
        require_device: bool = True,
        on_done_extra: Callable[[], None] | None = None,
    ) -> None:
        if self._busy:
            return
        serial = None
        if require_device:
            serial = self.host.require_device()
            if not serial:
                return
        self._set_busy(True, f"正在{title}…")
        self.output.setPlainText(f"正在{title}…")

        def runner(progress):
            return work(progress)

        def done(text: str) -> None:
            self._set_busy(False, f"{title}完成")
            self.output.setPlainText(text)
            self.host.log("info", f"基础命令「{title}」执行完成")
            if on_done_extra:
                on_done_extra()

        def failed(message: str) -> None:
            self._set_busy(False, f"{title}失败")
            self.output.setPlainText(f"执行失败：{message}")
            self.host.log("err", f"基础命令「{title}」失败：{message}")
            self.host.error(f"{title}失败", message)

        self.host.start_task(runner, on_done=done, on_error=failed)

    # ---------- 各项命令 ----------
    def _whitelist(self) -> None:
        serial = self.host.require_device()
        if not serial:
            return

        def work(progress):
            adb = self.host.adb
            res = adb.run(["shell", commands.WHITELIST_COMMAND], serial=serial, timeout=10)
            verify = adb.run(["shell", "getprop sys.jsbd.apk_verify"], serial=serial, timeout=10)
            value = verify.output.strip() or "(空)"
            if res.returncode != 0:
                return f"白名单放行命令执行失败：\n{res.output}"
            return (
                f"已执行：{commands.WHITELIST_COMMAND}\n"
                f"当前值：sys.jsbd.apk_verify = {value}\n\n"
                "提示：按 GeelyToolbox 流程，重启车机后需要重新连接并再次执行一次白名单放行。"
            )

        self._run("白名单放行", work)

    def _check_root(self) -> None:
        serial = self.host.require_device()
        if not serial:
            return

        def work(progress):
            adb = self.host.adb
            props = parsers.parse_props(adb.run(["shell", "getprop"], serial=serial, timeout=15, log=False).output)
            id_res = adb.run(["shell", "id"], serial=serial, timeout=10)
            su_res = adb.run(["shell", "su -c id"], serial=serial, timeout=8)
            su_ok = "uid=0" in su_res.output
            lines = [
                f"ro.debuggable = {props.get('ro.debuggable', '?')}",
                f"ro.secure     = {props.get('ro.secure', '?')}",
                f"当前 shell：{id_res.output.strip() or '无输出'}",
                f"su -c id：{su_res.output.strip() or '无输出'}",
                "",
                "结论：" + ("已 root（su 可用）" if su_ok else "未 root（su 不可用；user 版本系统属正常现象）"),
            ]
            return "\n".join(lines)

        self._run("检查 Root", work)

    def _reboot(self) -> None:
        serial = self.host.require_device()
        if not serial:
            return
        answer = QMessageBox.question(
            self,
            "确认重启车机",
            "将向车机发送 reboot 命令，车机重启期间 ADB 会断开。\n\n确定继续吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        def work(progress):
            res = self.host.adb.run(["shell", "reboot"], serial=serial, timeout=10)
            if res.returncode != 0 and res.output:
                return f"重启命令返回：{res.output}"
            return "已发送重启命令，等待车机重新开机并重新建立 ADB 连接。"

        self._run("重启车机", work)

    def _restart_adb(self) -> None:
        def work(progress):
            adb = self.host.adb
            adb.kill_server(log=False)
            start = adb.start_server(log=False)
            devices = adb.devices()
            lines = ["ADB 服务已重启"]
            if not start.ok:
                lines.append(f"start-server 输出：{start.output}")
            lines.append("")
            lines.append("当前设备：")
            if devices:
                for dev in devices:
                    label = "无线" if dev["is_wireless"] else "USB"
                    lines.append(f"· {dev['serial']}  {dev['state']}  {dev.get('model', '')}  [{label}]")
            else:
                lines.append("（暂无设备）")
            lines.append("")
            lines.append("WiFi ADB 模式重启服务后，工具会自动重新探测并连接车机。")
            return "\n".join(lines)

        self._run("重启 ADB 服务", work, require_device=False, on_done_extra=self.host.refresh_devices)

    def _screenshot(self) -> None:
        serial = self.host.require_device()
        if not serial:
            return
        pictures = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation) or os.path.expanduser("~")
        default_path = os.path.join(pictures, f"车机截图_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
        local_path, _ = QFileDialog.getSaveFileName(self, "保存车机截图", default_path, "PNG 图片 (*.png)")
        if not local_path:
            return

        def work(progress):
            adb = self.host.adb
            progress.emit("正在抓取屏幕…")
            code, data, err, _dur = adb.exec_out_bytes(["screencap", "-p"], serial=serial, timeout=30, log=True)
            if code != 0 or not data.startswith(PNG_SIGNATURE):
                progress.emit("直出截图失败，尝试写入 /data/local/tmp 后再拉取…")
                adb.run(
                    ["shell", "screencap -p /data/local/tmp/geely_screen.png"],
                    serial=serial,
                    timeout=30,
                )
                pull = adb.run_stream(["pull", "/data/local/tmp/geely_screen.png", local_path], serial=serial, timeout=60)
                if pull.returncode != 0 or not os.path.isfile(local_path):
                    raise RuntimeError(pull.output or err or "截图失败")
                adb.run(["shell", "rm -f /data/local/tmp/geely_screen.png"], serial=serial, timeout=10, log=False)
            else:
                folder = os.path.dirname(local_path)
                if folder:
                    os.makedirs(folder, exist_ok=True)
                with open(local_path, "wb") as handle:
                    handle.write(data)
            if not os.path.isfile(local_path):
                raise RuntimeError("截图文件未生成")
            with open(local_path, "rb") as handle:
                if not handle.read(8).startswith(PNG_SIGNATURE):
                    raise RuntimeError("生成的截图不是有效 PNG 文件")
            size = os.path.getsize(local_path)
            return f"截图已保存：{local_path}\n文件大小：{parsers.format_size(size)}"

        def done(text: str) -> None:
            self._set_busy(False, "截图完成")
            self.output.setPlainText(text)
            self.host.log("ok", text.replace("\n", " ｜ "))
            self.host.info("截图完成", text)

        def failed(message: str) -> None:
            self._set_busy(False, "截图失败")
            self.output.setPlainText(f"截图失败：{message}")
            self.host.log("err", f"截图失败：{message}")
            self.host.error("截图失败", message)

        self._set_busy(True, "正在截图…")
        self.output.setPlainText("正在抓取屏幕…")
        self.host.start_task(work, on_done=done, on_error=failed, on_progress=lambda t: self.status_label.setText(t))

    def _third_party_apps(self) -> None:
        serial = self.host.require_device()
        if not serial:
            return

        def work(progress):
            res = self.host.adb.run(["shell", "pm list packages -3"], serial=serial, timeout=25)
            packages = sorted(parsers.parse_package_list(res.output))
            if not packages:
                return f"第三方应用（0 个）\n{res.output.strip() if not res.ok else ''}"
            lines = [f"第三方应用（{len(packages)} 个）："] + [f"· {pkg}" for pkg in packages]
            return "\n".join(lines)

        self._run("查看第三方应用", work)

    def _getprop(self) -> None:
        serial = self.host.require_device()
        if not serial:
            return

        def work(progress):
            res = self.host.adb.run(["shell", "getprop"], serial=serial, timeout=15, log=False)
            return res.output or "(无输出)"

        self._run("查看系统属性", work)

    def _adb_info(self) -> None:
        def work(progress):
            adb = self.host.adb
            version = adb.run(["version"], timeout=10, log=False)
            devices = adb.run(["devices", "-l"], timeout=10, log=False)
            return f"== adb version ==\n{version.output}\n\n== adb devices -l ==\n{devices.output}"

        self._run("查看 ADB 版本与设备", work, require_device=False)

    def _export_diag(self) -> None:
        default_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) or os.path.expanduser("~")
        default_path = os.path.join(default_dir, f"车机诊断_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt")
        save_path, _ = QFileDialog.getSaveFileName(self, "导出诊断日志", default_path, "文本文件 (*.txt)")
        if not save_path:
            return
        serial = self.host.current_serial()
        log_text = self.host.log_panel.plain_text()
        devices = list(self.host.devices)
        mode = self.host.mode
        hotspot = dict(self.host.hotspot_status)

        def work(progress):
            adb = self.host.adb
            sections: list[str] = []
            sections.append("车机诊断日志")
            sections.append(f"导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            sections.append(f"连接模式：{'WiFi ADB' if mode == 'wifi' else '有线 ADB'}")
            sections.append(f"热点状态：{hotspot}")
            sections.append("")
            sections.append("== 设备列表 ==")
            if devices:
                for dev in devices:
                    sections.append(f"{dev['serial']}\t{dev['state']}\t{dev.get('model', '')}")
            else:
                sections.append("（无设备）")
            sections.append("")
            if serial:
                progress.emit("正在采集设备信息…")
                for title, command in [
                    ("设备属性", "getprop"),
                    ("屏幕尺寸", "wm size"),
                    ("存储（/data）", "df -h /data"),
                    ("电池信息", "dumpsys battery"),
                    ("第三方应用", "pm list packages -3"),
                ]:
                    res = adb.run(["shell", command], serial=serial, timeout=25, log=False)
                    sections.append(f"== {title}（{command}）==")
                    sections.append(res.output or "(无输出)")
                    sections.append("")
            else:
                sections.append("（当前未连接设备，跳过设备信息采集）")
                sections.append("")
            sections.append("== 运行日志 ==")
            sections.append(log_text)
            folder = os.path.dirname(save_path)
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(save_path, "w", encoding="utf-8") as handle:
                handle.write("\n".join(sections))
            return save_path

        def done(path: str) -> None:
            self._set_busy(False, "诊断日志已导出")
            self.output.setPlainText(f"诊断日志已导出：{path}")
            self.host.log("ok", f"诊断日志已导出：{path}")
            self.host.info("导出成功", f"诊断日志已保存到：\n{path}")

        def failed(message: str) -> None:
            self._set_busy(False, "导出诊断日志失败")
            self.output.setPlainText(f"导出失败：{message}")
            self.host.log("err", f"导出诊断日志失败：{message}")
            self.host.error("导出失败", message)

        self._set_busy(True, "正在导出诊断日志…")
        self.host.start_task(work, on_done=done, on_error=failed, on_progress=lambda t: self.status_label.setText(t))

    def on_shown(self) -> None:
        pass

    def on_device_changed(self, device: dict[str, Any] | None) -> None:
        pass
