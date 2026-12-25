from __future__ import annotations

import os
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidgetItem,
    QPlainTextEdit,
    QProgressBar,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..widgets import Card, FileDropList, make_button
from ... import commands, parsers

GUIDE_TEXT = (
    "1. 车机【电话】拨号盘输入首页实时工程暗码 → 工程模式打开【WiFi ADB】开关\n"
    "2. 顶部切换到【WiFi ADB】，车机连接工具热点（或车机连手机热点后手动输入车机 IP）\n"
    "3. 首次连接若车机弹出“允许 USB 调试”，请在车机屏幕点允许\n"
    "4. 打开【应用管理】，搜索“商店”，停用吉利官方应用商店（建议先清除数据再停用）\n"
    "5. 打开【基础命令】重启车机，等待车机重新开机后重新连接\n"
    "6. 重新连接后执行白名单放行：setprop sys.jsbd.apk_verify 1（本页勾选可自动执行）\n"
    "7. 本页选择 GeelyToolbox.apk → 推送到 /sdcard/Download → 在车机【原生文件管理器】进 Download 点击安装\n"
    "注意：GeelyToolbox 必须通过车机原生安装器点击安装，不要在 ADB 中静默安装，以免空调弹窗等原厂协议缺失。"
)


class InstallPage(QWidget):
    def __init__(self, host: Any):
        super().__init__()
        self.host = host
        self.files: list[str] = []
        self._busy = False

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

        title = QLabel("安装应用")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        # GeelyToolbox 引导
        guide_card = Card("GeelyToolbox 安装引导（官方推荐流程）")
        guide = QLabel(GUIDE_TEXT)
        guide.setWordWrap(True)
        guide.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        guide.setStyleSheet("line-height: 150%;")
        guide_card.add(guide)
        layout.addWidget(guide_card)

        # 安装包选择
        files_card = Card("选择安装包")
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
        self.result_text.setMinimumHeight(90)
        self.result_text.setMaximumHeight(140)
        result_card.add(self.result_text)
        layout.addWidget(result_card)
        layout.addStretch(1)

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

    def _update_mode_hint(self) -> None:
        pushing = self.push_radio.isChecked()
        self.push_hint.setVisible(pushing)
        self.silent_hint.setVisible(not pushing)
        self.start_btn.setText("开始推送到车机" if pushing else "开始静默安装")

    # ---------- 执行 ----------
    def _start(self) -> None:
        if self._busy:
            return
        if not self.files:
            self.host.warn("未选择安装包", "请先添加至少一个 APK 文件。")
            return
        serial = self.host.require_device()
        if not serial:
            return
        files = list(self.files)
        push_mode = self.push_radio.isChecked()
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
                progress.emit("执行白名单放行：setprop sys.jsbd.apk_verify 1")
                wl = adb.run(["shell", commands.WHITELIST_COMMAND], serial=serial, timeout=10, log=True)
                if wl.returncode != 0:
                    results.append(("白名单放行", False, wl.output or "命令执行失败"))
                else:
                    results.append(("白名单放行", True, "已执行 setprop sys.jsbd.apk_verify 1"))
            if push_mode:
                progress.emit("确保 /sdcard/Download 目录存在…")
                adb.run(["shell", "mkdir -p /sdcard/Download"], serial=serial, timeout=10, log=True)
            for index, local in enumerate(files, 1):
                name = os.path.basename(local)
                prefix = f"[{index}/{len(files)}] "
                if push_mode:
                    progress.emit(f"{prefix}正在推送 {name} 到 {commands.DOWNLOAD_DIR}/ …")
                    res = adb.run_stream(
                        ["push", local, commands.DOWNLOAD_DIR + "/"],
                        serial=serial,
                        timeout=300,
                        on_line=lambda line: progress.emit(f"{prefix}推送 {name}：{line.strip()}" if line.strip() else ""),
                    )
                    text = res.output.lower()
                    ok = res.ok and ("1 file pushed" in text or "skipped" in text or "file pushed" in text or "bytes" in text)
                    if ok:
                        message = f"已推送到 {commands.DOWNLOAD_DIR}/{name}，请到车机原生文件管理器点击安装"
                    else:
                        message = res.output or "推送失败"
                    results.append((name, ok, message))
                else:
                    progress.emit(f"{prefix}正在静默安装 {name} …")
                    res = adb.run_stream(
                        ["install", "-r", "-d", "-g", local],
                        serial=serial,
                        timeout=600,
                        on_line=lambda line: progress.emit(f"{prefix}安装 {name}：{line.strip()}" if line.strip() else ""),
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
