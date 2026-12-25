from __future__ import annotations

import os
from typing import Any, Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..widgets import Card, make_button
from ... import commands, parsers


class AppsPage(QWidget):
    def __init__(self, host: Any):
        super().__init__()
        self.host = host
        self.apps: list[dict[str, Any]] = []
        self.disabled_set: set[str] = set()
        self._loaded_serial: str | None = None
        self._row_data: list[dict[str, Any]] = []
        self._loading_list = False
        self._loading_detail = False
        self._detail_req = 0
        self.detail_pkg: str | None = None
        self.detail: dict[str, Any] | None = None
        self._detail_enabled = False
        self._detail_is_system = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)

        # 工具栏
        toolbar = QHBoxLayout()
        title = QLabel("应用管理")
        title.setObjectName("PageTitle")
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索应用包名…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_filter)
        self.filter_combo = QComboBox()
        self.filter_combo.addItem("全部应用", "all")
        self.filter_combo.addItem("第三方应用", "third")
        self.filter_combo.addItem("系统应用", "system")
        self.filter_combo.addItem("已停用", "disabled")
        self.filter_combo.currentIndexChanged.connect(self._apply_filter)
        self.refresh_btn = make_button("刷新列表")
        self.refresh_btn.clicked.connect(lambda: self.refresh_list())
        self.count_label = QLabel("未加载")
        self.count_label.setObjectName("Muted")
        toolbar.addWidget(title)
        toolbar.addSpacing(10)
        toolbar.addWidget(self.search_edit, 1)
        toolbar.addWidget(self.filter_combo)
        toolbar.addWidget(self.refresh_btn)
        toolbar.addWidget(self.count_label)
        layout.addLayout(toolbar)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(splitter, 1)

        # 左侧列表
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["包名", "版本", "类型", "状态"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(48)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 126)
        self.table.setColumnWidth(2, 62)
        self.table.setColumnWidth(3, 68)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        splitter.addWidget(self.table)

        # 右侧详情
        detail_scroll = QScrollArea()
        detail_scroll.setWidgetResizable(True)
        detail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        detail_scroll.setMinimumWidth(360)
        self.detail_scroll = detail_scroll
        splitter.addWidget(detail_scroll)
        detail_widget = QWidget()
        detail_scroll.setWidget(detail_widget)
        detail_layout = QVBoxLayout(detail_widget)
        detail_layout.setContentsMargins(4, 0, 4, 4)
        detail_layout.setSpacing(10)

        detail_card = Card()
        header_row = QHBoxLayout()
        self.pkg_label = QLabel("选择左侧应用查看详情")
        self.pkg_label.setObjectName("CardTitle")
        self.pkg_label.setWordWrap(True)
        self.badge_label = QLabel("")
        self.badge_label.setObjectName("Muted")
        header_row.addWidget(self.pkg_label, 1)
        header_row.addWidget(self.badge_label)
        detail_card.add_layout(header_row)
        self.detail_status = QLabel("")
        self.detail_status.setObjectName("Muted")
        self.detail_status.setWordWrap(True)
        detail_card.add(self.detail_status)

        self.detail_grid = QGridLayout()
        self.detail_grid.setHorizontalSpacing(14)
        self.detail_grid.setVerticalSpacing(7)
        self.detail_fields: dict[str, QLabel] = {}
        fields = [
            ("version", "版本"),
            ("target_sdk", "targetSdk"),
            ("size", "占用空间"),
            ("installed", "安装时间"),
            ("updated", "更新时间"),
            ("code_path", "APK 路径"),
            ("data_dir", "数据目录"),
            ("enabled", "启用状态"),
        ]
        for row, (key, label_text) in enumerate(fields):
            name_label = QLabel(label_text + "：")
            name_label.setObjectName("Muted")
            value_label = QLabel("—")
            value_label.setWordWrap(True)
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.detail_fields[key] = value_label
            self.detail_grid.addWidget(name_label, row, 0, Qt.AlignmentFlag.AlignTop)
            self.detail_grid.addWidget(value_label, row, 1)
        self.detail_grid.setColumnStretch(1, 1)
        detail_card.add_layout(self.detail_grid)
        detail_layout.addWidget(detail_card)

        # 操作按钮
        actions_card = Card("应用操作")
        actions_grid = QGridLayout()
        actions_grid.setSpacing(8)
        self.launch_btn = make_button("启动应用")
        self.stop_btn = make_button("强行停止", "Secondary")
        self.toggle_btn = make_button("停用应用", "Secondary")
        self.clear_btn = make_button("清除数据", "Danger")
        self.uninstall_btn = make_button("卸载", "Danger")
        self.export_btn = make_button("导出 APK", "Secondary")
        self.action_buttons = [
            self.launch_btn,
            self.stop_btn,
            self.toggle_btn,
            self.clear_btn,
            self.uninstall_btn,
            self.export_btn,
        ]
        actions_grid.addWidget(self.launch_btn, 0, 0)
        actions_grid.addWidget(self.stop_btn, 0, 1)
        actions_grid.addWidget(self.toggle_btn, 0, 2)
        actions_grid.addWidget(self.clear_btn, 1, 0)
        actions_grid.addWidget(self.uninstall_btn, 1, 1)
        actions_grid.addWidget(self.export_btn, 1, 2)
        actions_card.add_layout(actions_grid)
        self.launch_btn.clicked.connect(self._action_launch)
        self.stop_btn.clicked.connect(self._action_force_stop)
        self.toggle_btn.clicked.connect(self._action_toggle)
        self.clear_btn.clicked.connect(self._action_clear)
        self.uninstall_btn.clicked.connect(self._action_uninstall)
        self.export_btn.clicked.connect(self._action_export)
        detail_layout.addWidget(actions_card)

        # 权限
        perm_card = Card("权限")
        self.perm_count_label = QLabel("—")
        self.perm_count_label.setObjectName("Muted")
        perm_card.add(self.perm_count_label)
        self.perm_list = QListWidget()
        self.perm_list.setMinimumHeight(140)
        self.perm_list.setMaximumHeight(220)
        perm_card.add(self.perm_list)
        detail_layout.addWidget(perm_card)
        detail_layout.addStretch(1)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([620, 420])
        self._set_actions_enabled(False)

    # ---------- 列表加载 ----------
    def refresh_list(self, preserve_pkg: str | None = None) -> None:
        serial = self.host.require_device()
        if not serial:
            return
        if self._loading_list:
            return
        if preserve_pkg is None and self.detail_pkg:
            preserve_pkg = self.detail_pkg
        self._loading_list = True
        self.refresh_btn.setEnabled(False)
        self.count_label.setText("正在加载应用列表…")

        def work(progress):
            adb = self.host.adb
            sys_res = adb.run(["shell", "pm list packages -s"], serial=serial, timeout=25, log=False)
            third_res = adb.run(["shell", "pm list packages -3"], serial=serial, timeout=25, log=False)
            dis_res = adb.run(["shell", "pm list packages -d"], serial=serial, timeout=25, log=False)
            dump_res = adb.run(["shell", "dumpsys package"], serial=serial, timeout=60, log=False)
            if not sys_res.ok and not third_res.ok and not dump_res.ok:
                raise RuntimeError(sys_res.output or third_res.output or "读取应用列表失败")
            system_pkgs = set(parsers.parse_package_list(sys_res.output)) if sys_res.ok else set()
            third_pkgs = set(parsers.parse_package_list(third_res.output)) if third_res.ok else set()
            disabled = set(parsers.parse_package_list(dis_res.output)) if dis_res.ok else set()
            dump = parsers.parse_packages_dump(dump_res.output) if dump_res.ok else {}
            names = system_pkgs | third_pkgs
            if not names:
                names = set(dump.keys())
            apps: list[dict[str, Any]] = []
            for pkg in sorted(names):
                meta = dump.get(pkg, {})
                is_system = pkg in system_pkgs or bool(meta.get("is_system"))
                enabled_code = meta.get("enabled", 2 if pkg in disabled else 0)
                enabled = pkg not in disabled and enabled_code not in (2, 3, 4)
                apps.append(
                    {
                        "package": pkg,
                        "version_name": meta.get("version_name", ""),
                        "version_code": meta.get("version_code", 0),
                        "target_sdk": meta.get("target_sdk", 0),
                        "is_system": is_system,
                        "enabled": enabled,
                        "enabled_code": enabled_code,
                    }
                )
            return apps, disabled

        def done(result) -> None:
            self._loading_list = False
            self.refresh_btn.setEnabled(True)
            self._loaded_serial = serial
            apps, disabled = result
            self.apps = apps
            self.disabled_set = disabled
            self._populate_table()
            self.count_label.setText(f"共 {len(apps)} 个应用")
            self.host.log("info", f"已加载应用列表：{len(apps)} 个（已停用 {len(disabled)} 个）")
            if preserve_pkg:
                self._select_package(preserve_pkg)
            elif self.table.rowCount() == 0:
                self._clear_detail("未找到应用")

        def failed(message: str) -> None:
            self._loading_list = False
            self.refresh_btn.setEnabled(True)
            self.count_label.setText("加载失败")
            self.host.log("err", f"加载应用列表失败：{message}")
            self.host.error("加载失败", message)

        self.host.start_task(work, on_done=done, on_error=failed)

    def _populate_table(self) -> None:
        self.table.setRowCount(0)
        self._row_data = []
        self.table.setUpdatesEnabled(False)
        for app in self.apps:
            row = self.table.rowCount()
            self.table.insertRow(row)
            version_text = app["version_name"] or ""
            if app["version_code"]:
                version_text = f"{version_text}（{app['version_code']}）" if version_text else str(app["version_code"])
            type_text = "系统" if app["is_system"] else "第三方"
            state_text = "已启用" if app["enabled"] else "已停用"
            values = [app["package"], version_text, type_text, state_text]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(app["package"] if col == 0 else value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, app["package"])
                self.table.setItem(row, col, item)
            self._row_data.append(app)
        self.table.setUpdatesEnabled(True)
        self._apply_filter()

    def _apply_filter(self) -> None:
        text = self.search_edit.text().strip().lower()
        mode = self.filter_combo.currentData()
        visible = 0
        for row, app in enumerate(self._row_data):
            match = not text or text in app["package"].lower() or text in (app["version_name"] or "").lower()
            if mode == "third":
                match = match and not app["is_system"]
            elif mode == "system":
                match = match and app["is_system"]
            elif mode == "disabled":
                match = match and not app["enabled"]
            self.table.setRowHidden(row, not match)
            if match:
                visible += 1
        if self.apps:
            self.count_label.setText(f"显示 {visible} / 共 {len(self.apps)} 个")

    def _select_package(self, package: str) -> bool:
        for row, app in enumerate(self._row_data):
            if app["package"] == package and not self.table.isRowHidden(row):
                self.table.selectRow(row)
                self.table.scrollToItem(self.table.item(row, 0))
                return True
        return False

    def _on_selection_changed(self) -> None:
        rows = {index.row() for index in self.table.selectedIndexes()}
        if not rows:
            return
        row = sorted(rows)[0]
        if row >= len(self._row_data):
            return
        package = self._row_data[row]["package"]
        if package != self.detail_pkg or self.detail is None:
            self._load_detail(package)

    # ---------- 详情加载 ----------
    def _load_detail(self, package: str) -> None:
        serial = self.host.current_serial()
        if not serial:
            return
        self._detail_req += 1
        request_id = self._detail_req
        self.detail_scroll.verticalScrollBar().setValue(0)
        self.detail_pkg = package
        self.detail = None
        self.pkg_label.setText(package)
        self.badge_label.setText("")
        self.detail_status.setText("正在读取应用详情…")
        self._set_actions_enabled(False)
        for label in self.detail_fields.values():
            label.setText("—")
        self.perm_list.clear()
        self.perm_count_label.setText("—")
        self._loading_detail = True

        def work(progress):
            adb = self.host.adb
            res = adb.run(["shell", f"dumpsys package {parsers.shell_quote(package)}"], serial=serial, timeout=25, log=False)
            detail = parsers.parse_package_detail(res.output, package)
            size_text = ""
            code_path = detail.get("code_path") or ""
            if code_path:
                du = adb.run(["shell", f"du -sh {parsers.shell_quote(code_path)}"], serial=serial, timeout=15, log=False)
                size_text = parsers.parse_du_size(du.output)
            detail["size_text"] = size_text
            return detail

        def done(detail: dict[str, Any]) -> None:
            if request_id != self._detail_req:
                return
            self._loading_detail = False
            self.detail = detail
            self._update_detail_ui()

        def failed(message: str) -> None:
            if request_id != self._detail_req:
                return
            self._loading_detail = False
            self.detail_status.setText(f"读取详情失败：{message}")
            self.host.log("err", f"读取 {package} 详情失败：{message}")

        self.host.start_task(work, on_done=done, on_error=failed)

    def _is_enabled(self, detail: dict[str, Any]) -> bool:
        package = detail.get("package") or self.detail_pkg or ""
        code = detail.get("enabled", 0)
        return package not in self.disabled_set and code not in (2, 3, 4)

    def _update_detail_ui(self) -> None:
        detail = self.detail
        if not detail:
            return
        package = detail.get("package") or self.detail_pkg or ""
        enabled = self._is_enabled(detail)
        is_system = bool(detail.get("is_system"))
        self._detail_enabled = enabled
        self._detail_is_system = is_system
        self.pkg_label.setText(package)
        badges = ["系统应用" if is_system else "第三方应用", "已启用" if enabled else "已停用"]
        self.badge_label.setText(" · ".join(badges))

        version_name = detail.get("version_name") or "—"
        version_code = detail.get("version_code") or 0
        self.detail_fields["version"].setText(f"{version_name}（versionCode {version_code}）")
        self.detail_fields["target_sdk"].setText(str(detail.get("target_sdk") or "—"))
        self.detail_fields["size"].setText(detail.get("size_text") or "—")
        self.detail_fields["installed"].setText(detail.get("first_install_time") or "—")
        self.detail_fields["updated"].setText(detail.get("last_update_time") or "—")
        self.detail_fields["code_path"].setText(detail.get("code_path") or "—")
        self.detail_fields["data_dir"].setText(detail.get("data_dir") or "—")
        self.detail_fields["enabled"].setText(parsers.parse_enabled_label(detail.get("enabled", 0)))

        perms = detail.get("permissions", [])
        self.perm_list.clear()
        granted_count = 0
        for item in perms:
            granted = item.get("granted")
            if granted is True:
                granted_count += 1
                state = "已授予"
            elif granted is False:
                state = "未授予"
            else:
                state = "已声明（未返回授权状态）"
            self.perm_list.addItem(f"{item['name']}  ·  {state}")
        self.perm_count_label.setText(f"共 {len(perms)} 项权限，已授予 {granted_count} 项")

        self.toggle_btn.setText("停用应用" if enabled else "启用应用")
        self.uninstall_btn.setEnabled(not is_system)
        self.uninstall_btn.setToolTip(
            "系统应用不可直接卸载，请使用“停用应用”" if is_system else "优先使用 pm uninstall --user 0，再尝试 adb uninstall"
        )
        self._set_actions_enabled(True)
        self.uninstall_btn.setEnabled(not is_system)
        self.detail_status.setText("就绪")

    def _set_actions_enabled(self, enabled: bool) -> None:
        for button in self.action_buttons:
            button.setEnabled(enabled)
        if enabled:
            self.uninstall_btn.setEnabled(not self._detail_is_system)

    def _clear_detail(self, message: str = "选择左侧应用查看详情") -> None:
        self._detail_req += 1
        self.detail_pkg = None
        self.detail = None
        self.pkg_label.setText(message)
        self.badge_label.setText("")
        self.detail_status.setText("")
        for label in self.detail_fields.values():
            label.setText("—")
        self.perm_list.clear()
        self.perm_count_label.setText("—")
        self._set_actions_enabled(False)

    # ---------- 操作 ----------
    def _require_detail(self) -> tuple[str, str, dict[str, Any]] | None:
        serial = self.host.require_device()
        if not serial:
            return None
        if not self.detail_pkg or not self.detail:
            self.host.warn("未选择应用", "请先在左侧列表选择一个应用。")
            return None
        return serial, self.detail_pkg, self.detail

    def _run_action(
        self,
        label: str,
        func: Callable[[Any, str, str], tuple[bool, str]],
        on_success: Callable[[], None] | None = None,
        confirm: str | None = None,
    ) -> None:
        context = self._require_detail()
        if not context:
            return
        serial, package, _ = context
        if confirm:
            answer = QMessageBox.question(
                self,
                "请确认",
                confirm,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._set_actions_enabled(False)
        self.detail_status.setText(f"正在{label}…")

        def work(progress):
            return func(self.host.adb, serial, package)

        def done(result) -> None:
            ok, message = result
            self.detail_status.setText(f"{label}{'成功' if ok else '失败'}：{message}")
            self.host.log("ok" if ok else "err", f"{label} {package}：{message}")
            if not ok:
                self.host.warn(f"{label}失败", message)
                self._set_actions_enabled(True)
                return
            if on_success:
                on_success()
            else:
                self._refresh_after_action(package)

        def failed(message: str) -> None:
            self.detail_status.setText(f"{label}异常：{message}")
            self.host.log("err", f"{label} {package} 异常：{message}")
            self.host.error(f"{label}异常", message)
            self._set_actions_enabled(True)

        self.host.start_task(work, on_done=done, on_error=failed)

    def _refresh_after_action(self, package: str) -> None:
        self._loading_list = False
        self.refresh_list(preserve_pkg=package)
        self._load_detail(package)

    def _action_launch(self) -> None:
        def func(adb, serial, package):
            res = adb.run(
                ["shell", f"monkey -p {parsers.shell_quote(package)} -c android.intent.category.LAUNCHER 1"],
                serial=serial,
                timeout=15,
            )
            ok = res.returncode == 0 and "No activities found" not in res.output
            return ok, "已发送启动命令" if ok else (res.output or "启动失败")

        self._run_action("启动应用", func)

    def _action_force_stop(self) -> None:
        def func(adb, serial, package):
            res = adb.run(["shell", f"am force-stop {parsers.shell_quote(package)}"], serial=serial, timeout=15)
            return res.ok, "已强行停止"

        self._run_action("强行停止", func)

    def _action_toggle(self) -> None:
        if not self.detail_pkg:
            return
        enabled = self._detail_enabled
        if enabled:
            confirm = f"停用后应用将从桌面隐藏并停止运行，系统应用也可恢复启用。\n\n确定停用 {self.detail_pkg} 吗？"
        else:
            confirm = None

        def func(adb, serial, package):
            if enabled:
                res = adb.run(["shell", f"pm disable-user --user 0 {parsers.shell_quote(package)}"], serial=serial, timeout=20)
                ok = res.ok and "Failure" not in res.output and "Exception" not in res.output
                return ok, "已停用" if ok else (res.output or "停用失败")
            res = adb.run(["shell", f"pm enable --user 0 {parsers.shell_quote(package)}"], serial=serial, timeout=20)
            ok = res.ok and "Failure" not in res.output and "Exception" not in res.output
            if not ok:
                res = adb.run(["shell", f"pm enable {parsers.shell_quote(package)}"], serial=serial, timeout=20)
                ok = res.ok and "Failure" not in res.output and "Exception" not in res.output
            return ok, "已启用" if ok else (res.output or "启用失败")

        self._run_action("停用应用" if enabled else "启用应用", func, confirm=confirm)

    def _action_clear(self) -> None:
        package = self.detail_pkg or ""
        confirm = f"将清除 {package} 的全部应用数据与缓存，且不可恢复。\n\n确定继续吗？"

        def func(adb, serial, package):
            res = adb.run(["shell", f"pm clear {parsers.shell_quote(package)}"], serial=serial, timeout=30)
            return commands.parse_clear_result(res.output)

        self._run_action("清除数据", func, confirm=confirm)

    def _action_uninstall(self) -> None:
        package = self.detail_pkg or ""
        if self._detail_is_system:
            self.host.warn("无法卸载", "系统应用不可直接卸载，请使用“停用应用”。")
            return
        confirm = f"确定卸载 {package} 吗？\n\n将先尝试 pm uninstall --user 0，失败后再尝试 adb uninstall。此操作不可撤销。"

        def func(adb, serial, package):
            res = adb.run(["shell", f"pm uninstall --user 0 {parsers.shell_quote(package)}"], serial=serial, timeout=60)
            ok, message = commands.parse_uninstall_result(res.output)
            if ok:
                return True, "已卸载（当前用户）"
            res2 = adb.run(["uninstall", package], serial=serial, timeout=120)
            ok2, message2 = commands.parse_uninstall_result(res2.output)
            if ok2:
                return True, "已彻底卸载"
            return False, f"{message}；adb uninstall：{message2}"

        def on_success() -> None:
            self._clear_detail("应用已卸载，请选择其他应用")
            self.refresh_list()

        self._run_action("卸载", func, on_success=on_success, confirm=confirm)

    def _action_export(self) -> None:
        package = self.detail_pkg
        if not package:
            self.host.warn("未选择应用", "请先在左侧列表选择一个应用。")
            return
        default_dir = os.path.join(os.path.expanduser("~"), "Downloads")
        if not os.path.isdir(default_dir):
            default_dir = os.path.expanduser("~")
        default_path = os.path.join(default_dir, f"{package}.apk")
        local_path, _ = QFileDialog.getSaveFileName(self, "导出 APK 到本地", default_path, "APK 文件 (*.apk)")
        if not local_path:
            return
        serial = self.host.require_device()
        if not serial:
            return
        self._set_actions_enabled(False)
        self.detail_status.setText("正在导出 APK…")

        def work(progress):
            adb = self.host.adb
            res = adb.run(["shell", f"pm path {parsers.shell_quote(package)}"], serial=serial, timeout=15, log=False)
            remote = ""
            for line in res.output.splitlines():
                line = line.strip()
                if line.startswith("package:"):
                    remote = line[len("package:") :]
                    if remote.endswith("/base.apk") or not remote:
                        break
            if not remote:
                raise RuntimeError(f"无法获取 APK 路径：{res.output or '无输出'}")
            progress.emit(f"正在拉取 {remote} …")
            pull = adb.run_stream(["pull", remote, local_path], serial=serial, timeout=300)
            if pull.returncode != 0 or not os.path.isfile(local_path):
                raise RuntimeError(pull.output or "adb pull 失败")
            return local_path

        def done(path: str) -> None:
            self._set_actions_enabled(True)
            self.detail_status.setText(f"APK 已导出到：{path}")
            self.host.log("ok", f"已导出 {package} → {path}")
            self.host.info("导出成功", f"APK 已保存到：\n{path}")

        def failed(message: str) -> None:
            self._set_actions_enabled(True)
            self.detail_status.setText(f"导出失败：{message}")
            self.host.log("err", f"导出 {package} 失败：{message}")
            self.host.error("导出失败", message)

        self.host.start_task(work, on_done=done, on_error=failed, on_progress=lambda text: self.detail_status.setText(text))

    # ---------- 页面生命周期 ----------
    def on_shown(self) -> None:
        serial = self.host.current_serial()
        if serial and self._loaded_serial != serial:
            self.refresh_list()
        elif not serial:
            self._clear_detail("请先连接车机设备")

    def on_device_changed(self, device: dict[str, Any] | None) -> None:
        serial = device.get("serial") if device and device.get("state") == "device" else None
        if serial != self._loaded_serial:
            self._loaded_serial = None if serial is None else self._loaded_serial
            self.apps = []
            self._row_data = []
            self.table.setRowCount(0)
            self._clear_detail("请先连接车机设备" if not serial else "选择左侧应用查看详情")
            self.count_label.setText("未加载")
            if serial and self.isVisible():
                self.refresh_list()
