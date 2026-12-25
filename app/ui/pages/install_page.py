from __future__ import annotations

import os
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..widgets import Card, FileDropList, make_button
from ... import commands, downloader, parsers, paths

GEELYTOOLBOX_URL = "https://dl.onepve.com/GeelyToolbox/GeelyToolbox.apk"
CARSETTINGS_URL = "https://dl.onepve.com/GeelyToolbox/CarSettings_Android9_Geely_E02.apk"
CARSETTINGS_NAME = "CarSettings_Android9_Geely_E02.apk"

INSTALL_GUIDE_TEXT = (
    "安装前准备：\n"
    "1. 车机【电话】拨号盘输入首页实时工程暗码 → 工程模式打开【WiFi ADB】开关\n"
    "2. 顶部切换到【WiFi ADB】，车机连接工具热点（或车机连手机热点后手动输入车机 IP）\n"
    "3. 首次连接若车机弹出“允许 USB 调试”，请在车机屏幕点允许\n"
    "4. 打开【应用管理】，搜索“商店”，停用吉利官方应用商店（建议先清除数据再停用）\n"
    "5. 打开【基础命令】重启车机，等待车机重新开机后重新连接\n"
    "6. 重新连接后执行白名单放行：setprop sys.jsbd.apk_verify 1（本页勾选可自动执行）\n"
    "7. 在下方选择 GeelyToolbox.apk 的在线下载或本地 APK 文件，点击【下载并推送到车机】推送到 /sdcard/Download，"
    "再到车机【原生文件管理器】进 Download 点击安装。"
    "严禁 ADB 静默安装，以免空调弹窗等原厂协议缺失。"
)

INIT_CONFIG_TEXT = (
    "初次运行与初始化配置（安装好助手后必看）：\n"
    "1. 首次打开缤越助手，按引导授予悬浮窗权限、开机自启与无障碍服务。\n"
    "2. 强烈建议第一个安装「原生系统设置」CarSettings_Android9_Geely_E02.apk（本页可勾选同时下载推送），"
    "装好后可在完整原生设置里管理后台、停用/冻结应用、开权限、进开发者选项、连原生蓝牙；"
    "其他车型不做兼容保证。\n"
    "3. 进入【系统与外观】→【桌面胶囊悬浮】，开启电压与车速监测胶囊，随时查看小电瓶健康度。"
)


class ApkSourceSelector(QWidget):
    def __init__(self, title: str, url: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.local_path: str | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        top = QHBoxLayout()
        name_label = QLabel(title)
        name_label.setStyleSheet("font-weight: 600;")
        name_label.setWordWrap(True)
        self.online_radio = QRadioButton("在线下载")
        self.online_radio.setChecked(True)
        self.online_radio.setToolTip(url)
        self.local_radio = QRadioButton("本地文件")
        top.addWidget(name_label, 1)
        top.addWidget(self.online_radio)
        top.addWidget(self.local_radio)
        layout.addLayout(top)

        self.url_label = QLabel(f"下载地址：{url}")
        self.url_label.setObjectName("Muted")
        self.url_label.setWordWrap(True)
        self.url_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.url_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.url_label)

        self.local_row = QWidget()
        local_layout = QHBoxLayout(self.local_row)
        local_layout.setContentsMargins(0, 0, 0, 0)
        local_layout.setSpacing(8)
        self.local_label = QLabel("未选择本地 APK")
        self.local_label.setObjectName("Muted")
        self.local_label.setWordWrap(True)
        choose_btn = make_button("选择本地 APK", "Secondary")
        choose_btn.clicked.connect(self._choose_local)
        local_layout.addStretch(1)
        local_layout.addWidget(self.local_label)
        local_layout.addWidget(choose_btn)
        layout.addWidget(self.local_row)

        self.online_radio.toggled.connect(self._update_visibility)
        self._update_visibility()

    def source(self) -> str:
        return "local" if self.local_radio.isChecked() else "online"

    def _update_visibility(self) -> None:
        local = self.local_radio.isChecked()
        self.url_label.setVisible(not local)
        self.local_row.setVisible(local)

    def _choose_local(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择本地 APK", "", "Android 安装包 (*.apk);;所有文件 (*.*)")
        if not path:
            return
        if not os.path.isfile(path):
            QMessageBox.warning(self, "文件不存在", path)
            return
        self.local_path = os.path.normpath(path)
        self.local_label.setText(os.path.basename(self.local_path))
        self.local_label.setToolTip(self.local_path)


class InstallPage(QWidget):
    def __init__(self, host: Any):
        super().__init__()
        self.host = host
        self.files: list[str] = []
        self._busy = False
        self.mode = "normal"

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
        title = QLabel("安装应用")
        title.setObjectName("PageTitle")
        self.normal_mode_btn = make_button("安装普通应用", "ModeButton")
        self.normal_mode_btn.setCheckable(True)
        self.normal_mode_btn.setChecked(True)
        self.toolbox_mode_btn = make_button("安装 GeelyToolbox", "ModeButton")
        self.toolbox_mode_btn.setCheckable(True)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_group.addButton(self.normal_mode_btn)
        self.mode_group.addButton(self.toolbox_mode_btn)
        self.normal_mode_btn.clicked.connect(lambda: self._switch_mode("normal"))
        self.toolbox_mode_btn.clicked.connect(lambda: self._switch_mode("toolbox"))
        header.addWidget(title)
        header.addSpacing(12)
        header.addWidget(self.normal_mode_btn)
        header.addWidget(self.toolbox_mode_btn)
        header.addStretch(1)
        layout.addLayout(header)

        # GeelyToolbox 引导
        self.guide_card = Card("GeelyToolbox 安装引导（官方推荐流程）")
        guide_row = QHBoxLayout()
        guide_row.setSpacing(16)
        left_guide = QLabel(INSTALL_GUIDE_TEXT)
        right_guide = QLabel(INIT_CONFIG_TEXT)
        for label in (left_guide, right_guide):
            label.setWordWrap(True)
            label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setStyleSheet("line-height: 150%;")
        divider = QFrame()
        divider.setFixedWidth(1)
        divider.setStyleSheet("background: #e5e7eb;")
        guide_row.addWidget(left_guide, 1)
        guide_row.addWidget(divider)
        guide_row.addWidget(right_guide, 1)
        self.guide_card.add_layout(guide_row)
        layout.addWidget(self.guide_card)

        # 安装包选择
        self.files_card = Card("选择安装包")
        files_card = self.files_card
        self.drop_list = FileDropList()
        self.drop_list.setMinimumHeight(110)
        self.drop_list.setToolTip("可拖拽 .apk 文件到此处，或点击“添加 APK”")
        self.drop_list.filesDropped.connect(self._add_files)
        files_card.add(self.drop_list)
        file_buttons = QHBoxLayout()
        add_btn = make_button("添加 APK")
        add_btn.clicked.connect(self._choose_files)
        remove_btn = make_button("移除选中", "Secondary")
        remove_btn.clicked.connect(self._remove_selected)
        clear_btn = make_button("清空列表", "Secondary")
        clear_btn.clicked.connect(self._clear_files)
        self.file_count_label = QLabel("未选择安装包")
        self.file_count_label.setObjectName("Muted")
        file_buttons.addWidget(add_btn)
        file_buttons.addWidget(remove_btn)
        file_buttons.addWidget(clear_btn)
        file_buttons.addWidget(self.file_count_label)
        file_buttons.addStretch(1)
        files_card.add_layout(file_buttons)
        layout.addWidget(files_card)

        # 安装选项
        options_card = Card("安装方式")
        self.push_radio = QRadioButton("推送到 /sdcard/Download（GeelyToolbox 官方推荐）")
        self.push_radio.setChecked(True)
        self.push_hint = QLabel(
            "仅把 APK 推送到车机 Download 目录，不执行静默安装；推送完成后请在车机【原生文件管理器】的 Download 目录点击安装。"
        )
        self.push_hint.setObjectName("Muted")
        self.push_hint.setWordWrap(True)
        self.silent_radio = QRadioButton("ADB 静默安装（adb install -r -d -g，用于普通应用）")
        self.silent_hint = QLabel(
            "覆盖安装、允许降级并自动授予运行时权限；安装结果显示在下方。GeelyToolbox 不建议使用此方式。"
        )
        self.silent_hint.setObjectName("Muted")
        self.silent_hint.setWordWrap(True)
        self.push_radio.toggled.connect(self._update_mode_hint)
        options_card.add(self.push_radio)
        options_card.add(self.push_hint)
        options_card.add(self.silent_radio)
        options_card.add(self.silent_hint)

        self.toolbox_info = QWidget()
        toolbox_layout = QVBoxLayout(self.toolbox_info)
        toolbox_layout.setContentsMargins(0, 0, 0, 0)
        toolbox_layout.setSpacing(8)
        toolbox_hint = QLabel(
            "默认在线下载最新 APK 并推送到 /sdcard/Download，也可切换为本地 APK 文件；"
            "推送后在车机【原生文件管理器】的 Download 目录点击安装（不会静默安装）。"
        )
        toolbox_hint.setObjectName("Muted")
        toolbox_hint.setWordWrap(True)
        toolbox_layout.addWidget(toolbox_hint)

        columns = QHBoxLayout()
        columns.setSpacing(20)

        self.carsettings_check = QCheckBox("同时下载并推送原生系统设置（推荐）")
        header_height = self.carsettings_check.sizeHint().height()

        left_col = QWidget()
        left_col.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        left_layout = QVBoxLayout(left_col)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(6)
        left_layout.addSpacing(header_height + 2)
        self.toolbox_selector = ApkSourceSelector("GeelyToolbox.apk", GEELYTOOLBOX_URL)
        left_layout.addWidget(self.toolbox_selector)
        left_layout.addStretch(1)

        divider = QFrame()
        divider.setFixedWidth(1)
        divider.setStyleSheet("background: #e5e7eb;")

        right_col = QWidget()
        right_col.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        right_layout = QVBoxLayout(right_col)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)
        right_layout.addWidget(self.carsettings_check)
        self.carsettings_selector = ApkSourceSelector(CARSETTINGS_NAME, CARSETTINGS_URL)
        self.carsettings_selector.setVisible(False)
        right_layout.addWidget(self.carsettings_selector)
        right_layout.addStretch(1)

        columns.addWidget(left_col, 1)
        columns.addWidget(divider)
        columns.addWidget(right_col, 1)
        toolbox_layout.addLayout(columns)

        self.carsettings_check.toggled.connect(self.carsettings_selector.setVisible)
        self.toolbox_selector.online_radio.toggled.connect(self._update_mode_hint)
        options_card.add(self.toolbox_info)

        self.whitelist_check = QCheckBox("执行前先运行白名单放行：setprop sys.jsbd.apk_verify 1")
        self.whitelist_check.setChecked(True)
        options_card.add(self.whitelist_check)

        action_row = QHBoxLayout()
        self.start_btn = make_button("开始推送 / 安装")
        self.start_btn.clicked.connect(self._start)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.status_label = QLabel("就绪")
        self.status_label.setObjectName("Muted")
        action_row.addWidget(self.start_btn)
        action_row.addWidget(self.progress, 1)
        options_card.add_layout(action_row)
        options_card.add(self.status_label)
        layout.addWidget(options_card)

        # 结果
        result_card = Card("执行结果")
        self.result_text = QPlainTextEdit()
        self.result_text.setReadOnly(True)
        self.result_text.setMinimumHeight(120)
        result_card.add(self.result_text)
        layout.addWidget(result_card, 1)

        self._update_mode_hint()

    # ---------- 文件列表 ----------
    def _choose_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "选择 APK 安装包", "", "Android 安装包 (*.apk);;所有文件 (*.*)")
        if paths:
            self._add_files(paths)

    def _add_files(self, paths: list[str]) -> None:
        added = 0
        for path in paths:
            if not path:
                continue
            if not path.lower().endswith(".apk"):
                self.host.warn("文件格式", f"已忽略非 APK 文件：\n{path}")
                continue
            normalized = os.path.normpath(path)
            if normalized in self.files:
                continue
            if not os.path.isfile(normalized):
                self.host.warn("文件不存在", normalized)
                continue
            self.files.append(normalized)
            item = QListWidgetItem(os.path.basename(normalized))
            item.setData(Qt.ItemDataRole.UserRole, normalized)
            item.setToolTip(f"{normalized}\n大小：{self._file_size_text(normalized)}")
            self.drop_list.addItem(item)
            added += 1
        self._update_file_count()
        if added:
            self.host.log("info", f"已添加 {added} 个安装包")

    @staticmethod
    def _file_size_text(path: str) -> str:
        try:
            return parsers.format_size(os.path.getsize(path))
        except OSError:
            return "未知大小"

    def _remove_selected(self) -> None:
        rows = sorted({index.row() for index in self.drop_list.selectedIndexes()}, reverse=True)
        for row in rows:
            item = self.drop_list.takeItem(row)
            path = item.data(Qt.ItemDataRole.UserRole)
            if path in self.files:
                self.files.remove(path)
        self._update_file_count()

    def _clear_files(self) -> None:
        self.drop_list.clear()
        self.files.clear()
        self._update_file_count()

    def _update_file_count(self) -> None:
        if self.files:
            self.file_count_label.setText(f"已选择 {len(self.files)} 个安装包")
        else:
            self.file_count_label.setText("未选择安装包")

    def _switch_mode(self, mode: str) -> None:
        if mode == self.mode:
            return
        self.mode = mode
        self.normal_mode_btn.setChecked(mode == "normal")
        self.toolbox_mode_btn.setChecked(mode == "toolbox")
        self.result_text.clear()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.status_label.setText("就绪")
        self._update_mode_hint()
        self.host.log("info", f"安装模式切换为：{'GeelyToolbox' if mode == 'toolbox' else '普通应用'}")

    def _update_mode_hint(self) -> None:
        toolbox = self.mode == "toolbox"
        self.guide_card.setVisible(toolbox)
        self.files_card.setVisible(not toolbox)
        self.toolbox_info.setVisible(toolbox)
        self.push_radio.setVisible(not toolbox)
        self.silent_radio.setVisible(not toolbox)
        if toolbox:
            self.push_hint.setVisible(False)
            self.silent_hint.setVisible(False)
            local = self.toolbox_selector.source() == "local"
            self.start_btn.setText("推送到车机" if local else "下载并推送到车机")
            return
        pushing = self.push_radio.isChecked()
        self.push_hint.setVisible(pushing)
        self.silent_hint.setVisible(not pushing)
        self.start_btn.setText("开始推送到车机" if pushing else "开始静默安装")

    # ---------- 执行 ----------
    def _start(self) -> None:
        if self._busy:
            return
        toolbox_mode = self.mode == "toolbox"
        if not toolbox_mode and not self.files:
            self.host.warn("未选择安装包", "请先添加至少一个 APK 文件。")
            return
        include_carsettings = toolbox_mode and self.carsettings_check.isChecked()
        toolbox_source = "online"
        toolbox_local = ""
        carsource = "online"
        cars_local = ""
        if toolbox_mode:
            toolbox_source = self.toolbox_selector.source()
            toolbox_local = self.toolbox_selector.local_path or ""
            if toolbox_source == "local" and not (toolbox_local and os.path.isfile(toolbox_local)):
                self.host.warn("未选择本地 APK", "请选择 GeelyToolbox.apk 的本地文件，或切换为在线下载。")
                return
            if include_carsettings:
                carsource = self.carsettings_selector.source()
                cars_local = self.carsettings_selector.local_path or ""
                if carsource == "local" and not (cars_local and os.path.isfile(cars_local)):
                    self.host.warn("未选择本地 APK", f"请选择 {CARSETTINGS_NAME} 的本地文件，或切换为在线下载。")
                    return
        serial = self.host.require_device()
        if not serial:
            return
        files = list(self.files)
        push_mode = True if toolbox_mode else self.push_radio.isChecked()
        whitelist = self.whitelist_check.isChecked()

        self._busy = True
        self.start_btn.setEnabled(False)
        self.progress.setRange(0, 0)
        self.result_text.clear()
        self.status_label.setText("正在准备…")

        def work(progress):
            adb = self.host.adb
            results: list[tuple[str, bool, str]] = []
            if whitelist:
                progress("执行白名单放行：setprop sys.jsbd.apk_verify 1")
                wl = adb.run(["shell", commands.WHITELIST_COMMAND], serial=serial, timeout=10, log=True)
                if wl.returncode != 0:
                    results.append(("白名单放行", False, wl.output or "命令执行失败"))
                else:
                    results.append(("白名单放行", True, "已执行 setprop sys.jsbd.apk_verify 1"))
            if push_mode:
                progress("确保 /sdcard/Download 目录存在…")
                adb.run(["shell", "mkdir -p /sdcard/Download"], serial=serial, timeout=10, log=True)

            if toolbox_mode:
                download_dir = paths.app_data_dir() / "downloads"
                specs = [
                    (
                        "GeelyToolbox.apk",
                        toolbox_source,
                        toolbox_local if toolbox_source == "local" else GEELYTOOLBOX_URL,
                        download_dir / "GeelyToolbox.apk",
                    )
                ]
                if include_carsettings:
                    specs.append(
                        (
                            CARSETTINGS_NAME,
                            carsource,
                            cars_local if carsource == "local" else CARSETTINGS_URL,
                            download_dir / CARSETTINGS_NAME,
                        )
                    )
                for name, source, source_value, dest in specs:
                    if source == "local":
                        local = str(source_value)
                        progress(f"使用本地文件 {name}（{self._file_size_text(local)}），正在推送…")
                    else:
                        progress(f"正在下载 {name} …")
                        state = {"pct": -1, "mb": -1}

                        def on_download(done: int, total: int, name=name, state=state) -> None:
                            if total:
                                pct = min(100, done * 100 // total)
                                if pct != state["pct"]:
                                    state["pct"] = pct
                                    progress(
                                        f"正在下载 {name}：{pct}%（{done / 1048576:.1f} / {total / 1048576:.1f} MB）"
                                    )
                            else:
                                mb = done // 1048576
                                if mb != state["mb"]:
                                    state["mb"] = mb
                                    progress(f"正在下载 {name}：已下载 {mb} MB")

                        try:
                            local = str(downloader.download_file(source_value, dest, progress=on_download))
                        except Exception as exc:
                            message = f"下载失败：{exc}"
                            progress(f"{name} {message}")
                            results.append((name, False, message))
                            continue
                        progress(f"已下载 {name}（{self._file_size_text(local)}），正在推送…")
                    res = adb.run_stream(
                        ["push", local, f"{commands.DOWNLOAD_DIR}/{name}"],
                        serial=serial,
                        timeout=300,
                        on_line=lambda line, name=name: progress(f"推送 {name}：{line.strip()}" if line.strip() else ""),
                    )
                    text = res.output.lower()
                    ok = res.ok and ("1 file pushed" in text or "skipped" in text or "file pushed" in text or "bytes" in text)
                    if ok:
                        message = f"已推送到 {commands.DOWNLOAD_DIR}/{name}，请在车机原生文件管理器点击安装"
                    else:
                        message = res.output or "推送失败"
                    results.append((name, ok, message))
                return results

            for index, local in enumerate(files, 1):
                name = os.path.basename(local)
                prefix = f"[{index}/{len(files)}] "
                if push_mode:
                    progress(f"{prefix}正在推送 {name} 到 {commands.DOWNLOAD_DIR}/ …")
                    res = adb.run_stream(
                        ["push", local, commands.DOWNLOAD_DIR + "/"],
                        serial=serial,
                        timeout=300,
                        on_line=lambda line: progress(f"{prefix}推送 {name}：{line.strip()}" if line.strip() else ""),
                    )
                    text = res.output.lower()
                    ok = res.ok and ("1 file pushed" in text or "skipped" in text or "file pushed" in text or "bytes" in text)
                    if ok:
                        message = f"已推送到 {commands.DOWNLOAD_DIR}/{name}，请到车机原生文件管理器点击安装"
                    else:
                        message = res.output or "推送失败"
                    results.append((name, ok, message))
                else:
                    progress(f"{prefix}正在静默安装 {name} …")
                    res = adb.run_stream(
                        ["install", "-r", "-d", "-g", local],
                        serial=serial,
                        timeout=600,
                        on_line=lambda line: progress(f"{prefix}安装 {name}：{line.strip()}" if line.strip() else ""),
                    )
                    ok, message = commands.parse_install_result(res.output)
                    if ok and res.returncode != 0:
                        ok, message = False, commands.explain_install_failure(res.output)
                    if ok:
                        message = "静默安装成功"
                    results.append((name, ok, message))
            return results

        def done(results: list[tuple[str, bool, str]]) -> None:
            self._busy = False
            self.start_btn.setEnabled(True)
            self.progress.setRange(0, 100)
            self.progress.setValue(100)
            lines: list[str] = []
            success = 0
            failed = 0
            for name, ok, message in results:
                if ok:
                    success += 1
                    lines.append(f"成功  {name}：{message}")
                else:
                    failed += 1
                    lines.append(f"失败  {name}：{message}")
            self.result_text.setPlainText("\n".join(lines))
            summary = f"处理完成：成功 {success} 项，失败 {failed} 项"
            self.status_label.setText(summary)
            self.host.log("ok" if failed == 0 else "warn", summary)
            if failed:
                self.host.warn("执行完成（有失败）", "\n".join(lines))
            else:
                self.host.info("执行完成", "\n".join(lines))

        def failed(message: str) -> None:
            self._busy = False
            self.start_btn.setEnabled(True)
            self.progress.setRange(0, 100)
            self.progress.setValue(0)
            self.status_label.setText(f"执行异常：{message}")
            self.host.log("err", f"安装任务异常：{message}")
            self.host.error("执行异常", message)

        def on_progress(text: str) -> None:
            if text:
                self.status_label.setText(text)

        self.host.start_task(work, on_done=done, on_error=failed, on_progress=on_progress)

    def on_shown(self) -> None:
        pass

    def on_device_changed(self, device: dict[str, Any] | None) -> None:
        pass
