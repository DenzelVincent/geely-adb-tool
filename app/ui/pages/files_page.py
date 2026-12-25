from __future__ import annotations

import os
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..widgets import FileDropTable, make_button
from ... import parsers

PROTECTED_PATHS = {
    "/",
    "/sdcard",
    "/storage",
    "/storage/emulated",
    "/storage/emulated/0",
    "/data",
    "/system",
    "/vendor",
    "/product",
    "/system_ext",
}


class FilesPage(QWidget):
    def __init__(self, host: Any):
        super().__init__()
        self.host = host
        self.current_path = "/sdcard"
        self.entries: list[dict[str, Any]] = []
        self._loaded_serial: str | None = None
        self._busy = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("文件管理")
        title.setObjectName("PageTitle")
        self.status_label = QLabel("请先连接车机设备")
        self.status_label.setObjectName("Muted")
        header.addWidget(title)
        header.addWidget(self.status_label)
        header.addStretch(1)
        layout.addLayout(header)

        row1 = QHBoxLayout()
        self.up_btn = make_button("上级目录", "Secondary")
        self.up_btn.clicked.connect(self._go_up)
        self.path_edit = QLineEdit(self.current_path)
        self.path_edit.returnPressed.connect(self._go_path)
        self.go_btn = make_button("前往")
        self.go_btn.clicked.connect(self._go_path)
        self.refresh_btn = make_button("刷新", "Secondary")
        self.refresh_btn.clicked.connect(lambda: self.load_dir(self.current_path))
        row1.addWidget(self.up_btn)
        row1.addWidget(self.path_edit, 1)
        row1.addWidget(self.go_btn)
        row1.addWidget(self.refresh_btn)
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        self.upload_btn = make_button("上传文件")
        self.upload_btn.clicked.connect(self._choose_upload)
        self.download_btn = make_button("下载", "Secondary")
        self.download_btn.clicked.connect(self._download_selected)
        self.mkdir_btn = make_button("新建文件夹", "Secondary")
        self.mkdir_btn.clicked.connect(self._new_folder)
        self.rename_btn = make_button("重命名", "Secondary")
        self.rename_btn.clicked.connect(self._rename_selected)
        self.delete_btn = make_button("删除", "Danger")
        self.delete_btn.clicked.connect(self._delete_selected)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFixedWidth(160)
        self.hint_label = QLabel("支持从本地拖拽文件到列表上传到当前目录")
        self.hint_label.setObjectName("Muted")
        row2.addWidget(self.upload_btn)
        row2.addWidget(self.download_btn)
        row2.addWidget(self.mkdir_btn)
        row2.addWidget(self.rename_btn)
        row2.addWidget(self.delete_btn)
        row2.addStretch(1)
        row2.addWidget(self.hint_label)
        row2.addWidget(self.progress)
        layout.addLayout(row2)

        self.table = FileDropTable(0, 4)
        self.table.setHorizontalHeaderLabels(["名称", "类型", "大小", "修改时间"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.cellDoubleClicked.connect(self._on_double_click)
        self.table.filesDropped.connect(self._upload_files)
        layout.addWidget(self.table, 1)
        self._set_busy(False)

    # ---------- 状态 ----------
    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        for button in (
            self.up_btn,
            self.go_btn,
            self.refresh_btn,
            self.upload_btn,
            self.download_btn,
            self.mkdir_btn,
            self.rename_btn,
            self.delete_btn,
        ):
            button.setEnabled(not busy)
        self.table.setEnabled(not busy)
        if busy:
            self.progress.setVisible(True)
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 100)
            self.progress.setValue(0)
            self.progress.setVisible(False)

    def _clear(self, message: str) -> None:
        self.entries = []
        self.table.setRowCount(0)
        self.status_label.setText(message)

    # ---------- 目录加载 ----------
    def load_dir(self, path: str) -> None:
        serial = self.host.require_device()
        if not serial:
            return
        if self._busy:
            return
        remote = parsers.normalize_remote_path(path)
        self._set_busy(True)
        self.status_label.setText(f"正在读取 {remote} …")

        def work(progress):
            # 末尾加斜杠，让 /sdcard 这类符号链接目录列出目标目录内容而不是链接本身
            list_target = "/" if remote == "/" else remote.rstrip("/") + "/"
            res = self.host.adb.run(
                ["shell", f"ls -la {parsers.shell_quote(list_target)}"],
                serial=serial,
                timeout=20,
                log=False,
            )
            entries = parsers.parse_file_list(res.output)
            if not res.ok or (not entries and ("No such file" in res.output or "Permission denied" in res.output)):
                raise RuntimeError(res.output or "目录读取失败")
            return remote, entries

        def done(result) -> None:
            remote_path, entries = result
            self._set_busy(False)
            self._loaded_serial = serial
            self.current_path = remote_path
            self.entries = entries
            self.path_edit.setText(remote_path)
            self._populate()
            self.status_label.setText(f"当前位置：{remote_path} · 共 {len(entries)} 项")
            self.host.log("info", f"读取目录 {remote_path}：{len(entries)} 项")

        def failed(message: str) -> None:
            self._set_busy(False)
            self.status_label.setText(f"读取 {remote} 失败：{message}")
            self.host.log("err", f"读取目录 {remote} 失败：{message}")

        self.host.start_task(work, on_done=done, on_error=failed)

    def _populate(self) -> None:
        self.table.setRowCount(0)
        for entry in self.entries:
            row = self.table.rowCount()
            self.table.insertRow(row)
            name = entry["name"] + ("/" if entry["kind"] == "dir" else "")
            if entry["kind"] == "dir":
                type_text = "文件夹"
                size_text = "—"
            elif entry["kind"] == "link":
                type_text = "链接"
                size_text = "—"
            else:
                type_text = "文件"
                size_text = parsers.format_size(entry["size"])
            full_path = self.current_path.rstrip("/") + "/" + entry["name"]
            tooltip = full_path + (f"\n→ {entry['target']}" if entry.get("target") else "")
            for col, value in enumerate([name, type_text, size_text, f"{entry['date']} {entry['time']}"]):
                item = QTableWidgetItem(value)
                item.setToolTip(tooltip)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, entry)
                self.table.setItem(row, col, item)

    def _selected_entries(self) -> list[dict[str, Any]]:
        rows = sorted({index.row() for index in self.table.selectedIndexes()})
        result: list[dict[str, Any]] = []
        for row in rows:
            if 0 <= row < len(self.entries):
                result.append(self.entries[row])
        return result

    def _full_path(self, name: str) -> str:
        return self.current_path.rstrip("/") + "/" + name

    def _go_up(self) -> None:
        parent = parsers.parent_remote_path(self.current_path)
        if parent != self.current_path:
            self.load_dir(parent)

    def _go_path(self) -> None:
        text = self.path_edit.text().strip()
        if not text:
            return
        self.load_dir(text)

    def _on_double_click(self, row: int, _column: int) -> None:
        if row < 0 or row >= len(self.entries):
            return
        entry = self.entries[row]
        if entry["kind"] in ("dir", "link"):
            self.load_dir(self._full_path(entry["name"]))

    # ---------- 上传 ----------
    def _choose_upload(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "选择要上传到车机的文件", "")
        if paths:
            self._upload_files(paths)

    def _upload_files(self, paths: list[str]) -> None:
        if self._busy:
            return
        serial = self.host.require_device()
        if not serial:
            return
        files = [path for path in paths if path and os.path.isfile(path)]
        if not files:
            self.host.warn("没有可上传文件", "请选择本地文件。")
            return
        remote_dir = self.current_path
        self._set_busy(True)
        self.status_label.setText(f"正在上传 {len(files)} 个文件到 {remote_dir} …")

        def work(progress):
            adb = self.host.adb
            results: list[tuple[str, bool, str]] = []
            for index, local in enumerate(files, 1):
                name = os.path.basename(local)
                progress(f"正在上传 [{index}/{len(files)}] {name} …")
                res = adb.run_stream(
                    ["push", local, remote_dir.rstrip("/") + "/"],
                    serial=serial,
                    timeout=600,
                    on_line=lambda line: progress(f"上传 {name}：{line.strip()}" if line.strip() else ""),
                )
                ok = res.ok
                results.append((name, ok, "上传成功" if ok else (res.output or "上传失败")))
            return results

        def done(results: list[tuple[str, bool, str]]) -> None:
            self._set_busy(False)
            failed = [item for item in results if not item[1]]
            summary = f"上传完成：成功 {len(results) - len(failed)} 个，失败 {len(failed)} 个"
            self.status_label.setText(summary)
            if failed:
                details = "\n".join(f"{name}：{message}" for name, _, message in failed)
                self.host.warn("部分文件上传失败", details)
                self.host.log("warn", summary)
            else:
                self.host.log("ok", summary)
                self.host.info("上传完成", summary)
            self.load_dir(self.current_path)

        def failed(message: str) -> None:
            self._set_busy(False)
            self.status_label.setText(f"上传异常：{message}")
            self.host.log("err", f"上传异常：{message}")
            self.host.error("上传异常", message)

        self.host.start_task(work, on_done=done, on_error=failed, on_progress=self._on_progress)

    # ---------- 下载 ----------
    def _download_selected(self) -> None:
        if self._busy:
            return
        selected = self._selected_entries()
        if not selected:
            self.host.warn("未选择文件", "请先在列表中选择要下载的文件或目录。")
            return
        serial = self.host.require_device()
        if not serial:
            return
        local_dir = QFileDialog.getExistingDirectory(self, "选择保存到本地目录")
        if not local_dir:
            return
        items = [(self._full_path(entry["name"]), entry["name"], entry["kind"]) for entry in selected]
        self._set_busy(True)
        self.status_label.setText(f"正在下载 {len(items)} 项到 {local_dir} …")

        def work(progress):
            adb = self.host.adb
            results: list[tuple[str, bool, str]] = []
            for index, (remote, name, kind) in enumerate(items, 1):
                progress(f"正在下载 [{index}/{len(items)}] {name} …")
                args = ["pull", "-a", remote, local_dir] if kind == "dir" else ["pull", remote, local_dir]
                res = adb.run_stream(
                    args,
                    serial=serial,
                    timeout=600,
                    on_line=lambda line: progress(f"下载 {name}：{line.strip()}" if line.strip() else ""),
                )
                results.append((name, res.ok, "下载成功" if res.ok else (res.output or "下载失败")))
            return results

        def done(results: list[tuple[str, bool, str]]) -> None:
            self._set_busy(False)
            failed = [item for item in results if not item[1]]
            summary = f"下载完成：成功 {len(results) - len(failed)} 项，失败 {len(failed)} 项 → {local_dir}"
            self.status_label.setText(summary)
            if failed:
                details = "\n".join(f"{name}：{message}" for name, _, message in failed)
                self.host.warn("部分下载失败", details)
                self.host.log("warn", summary)
            else:
                self.host.log("ok", summary)
                self.host.info("下载完成", summary)

        def failed(message: str) -> None:
            self._set_busy(False)
            self.status_label.setText(f"下载异常：{message}")
            self.host.log("err", f"下载异常：{message}")
            self.host.error("下载异常", message)

        self.host.start_task(work, on_done=done, on_error=failed, on_progress=self._on_progress)

    # ---------- 新建 / 重命名 / 删除 ----------
    def _new_folder(self) -> None:
        if self._busy:
            return
        name, ok = QInputDialog.getText(self, "新建文件夹", "文件夹名称：")
        if not ok:
            return
        name = name.strip()
        if not name or "/" in name or "\\" in name or name in (".", ".."):
            self.host.warn("名称无效", "文件夹名称不能为空，且不能包含斜杠或为 . / ..")
            return
        serial = self.host.require_device()
        if not serial:
            return
        target = self._full_path(name)
        self._set_busy(True)

        def work(progress):
            res = self.host.adb.run(
                ["shell", f"mkdir -p {parsers.shell_quote(target)}"],
                serial=serial,
                timeout=15,
            )
            if res.returncode != 0 or "Permission denied" in res.output:
                raise RuntimeError(res.output or "创建失败")
            return target

        def done(path: str) -> None:
            self._set_busy(False)
            self.host.log("ok", f"已创建文件夹：{path}")
            self.load_dir(self.current_path)

        def failed(message: str) -> None:
            self._set_busy(False)
            self.status_label.setText(f"新建文件夹失败：{message}")
            self.host.warn("新建文件夹失败", message)

        self.host.start_task(work, on_done=done, on_error=failed)

    def _rename_selected(self) -> None:
        if self._busy:
            return
        selected = self._selected_entries()
        if len(selected) != 1:
            self.host.warn("重命名", "请只选择一个文件或文件夹进行重命名。")
            return
        entry = selected[0]
        new_name, ok = QInputDialog.getText(self, "重命名", "新名称：", text=entry["name"])
        if not ok:
            return
        new_name = new_name.strip()
        if not new_name or "/" in new_name or "\\" in new_name or new_name in (".", ".."):
            self.host.warn("名称无效", "名称不能为空，且不能包含斜杠或为 . / ..")
            return
        if new_name == entry["name"]:
            return
        serial = self.host.require_device()
        if not serial:
            return
        old_path = self._full_path(entry["name"])
        new_path = self._full_path(new_name)
        self._set_busy(True)

        def work(progress):
            res = self.host.adb.run(
                ["shell", f"mv {parsers.shell_quote(old_path)} {parsers.shell_quote(new_path)}"],
                serial=serial,
                timeout=20,
            )
            if res.returncode != 0 or "Permission denied" in res.output or "failed" in res.output.lower():
                raise RuntimeError(res.output or "重命名失败")
            return new_path

        def done(path: str) -> None:
            self._set_busy(False)
            self.host.log("ok", f"已重命名：{old_path} → {path}")
            self.load_dir(self.current_path)

        def failed(message: str) -> None:
            self._set_busy(False)
            self.status_label.setText(f"重命名失败：{message}")
            self.host.warn("重命名失败", message)

        self.host.start_task(work, on_done=done, on_error=failed)

    def _delete_selected(self) -> None:
        if self._busy:
            return
        selected = self._selected_entries()
        if not selected:
            self.host.warn("未选择文件", "请先在列表中选择要删除的文件或文件夹。")
            return
        targets: list[tuple[str, str]] = []
        skipped: list[str] = []
        for entry in selected:
            path = parsers.normalize_remote_path(self._full_path(entry["name"]))
            if path in PROTECTED_PATHS:
                skipped.append(path)
            else:
                targets.append((path, entry["name"]))
        if not targets:
            self.host.warn("无法删除", "选中的是受保护目录，本工具禁止删除：\n" + "\n".join(skipped))
            return
        names = "\n".join(f"· {name}" for _, name in targets[:10])
        if len(targets) > 10:
            names += f"\n… 以及另外 {len(targets) - 10} 项"
        answer = QMessageBox.question(
            self,
            "确认删除",
            f"确定永久删除以下 {len(targets)} 项吗？\n\n{names}\n\n删除后不可恢复。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        serial = self.host.require_device()
        if not serial:
            return
        self._set_busy(True)

        def work(progress):
            adb = self.host.adb
            errors: list[str] = []
            for path, name in targets:
                progress(f"正在删除 {name} …")
                res = adb.run(["shell", f"rm -rf {parsers.shell_quote(path)}"], serial=serial, timeout=30, log=False)
                if res.returncode != 0 or "Permission denied" in res.output or "Read-only" in res.output:
                    errors.append(f"{name}：{res.output or '删除失败'}")
            return errors

        def done(errors: list[str]) -> None:
            self._set_busy(False)
            if errors:
                self.status_label.setText(f"删除完成，但有 {len(errors)} 项失败")
                self.host.log("warn", "部分删除失败：" + "；".join(errors))
                self.host.warn("部分删除失败", "\n".join(errors))
            else:
                self.host.log("ok", f"已删除 {len(targets)} 项")
            self.load_dir(self.current_path)

        def failed(message: str) -> None:
            self._set_busy(False)
            self.status_label.setText(f"删除异常：{message}")
            self.host.log("err", f"删除异常：{message}")
            self.host.error("删除异常", message)

        self.host.start_task(work, on_done=done, on_error=failed, on_progress=self._on_progress)

    def _on_progress(self, text: str) -> None:
        if text:
            self.status_label.setText(text)

    # ---------- 生命周期 ----------
    def on_shown(self) -> None:
        serial = self.host.current_serial()
        if not serial:
            self._clear("请先连接车机设备")
            return
        if self._loaded_serial != serial:
            self.load_dir(self.current_path)

    def on_device_changed(self, device: dict[str, Any] | None) -> None:
        serial = device.get("serial") if device and device.get("state") == "device" else None
        if serial != self._loaded_serial:
            self._loaded_serial = None
            if not serial:
                self._clear("请先连接车机设备")
            else:
                self._clear(f"已切换设备 {serial}，正在准备文件列表…")
                if self.isVisible():
                    self.load_dir(self.current_path)
