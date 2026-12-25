# 车机 ADB 工具（GeelyAdbTool）

面向吉利车机（基准：缤越 COOL / 亿咖通 E02 / Android 9）的 Windows 桌面 ADB 工具。基于 Python + PySide6 开发，可打包为单个 `GeelyAdbTool.exe`，内置 platform-tools，无需额外安装 adb。

## 功能

- **两种连接模式**：WiFi ADB（自动开启移动热点、扫描 `192.168.137.0/24` 并自动连接车机，也支持手动输入 `IP:端口`）与有线 ADB（USB 轮询）。
- **首页**：连接状态概览，动态工程暗码实时生成（标准加 10 公式与备用加 5 公式，显示当前小时、下一小时暗码及整点倒计时，一键复制）。
- **设备信息**：厂商、型号、Android 版本、系统版本、编译号、CPU 架构、分辨率、存储、IP、Root 状态、ADB 授权状态等。
- **安装应用**：内置 GeelyToolbox 安装引导；支持多 APK 批量处理，可推送到 `/sdcard/Download` 或通过 `adb install -r -d -g` 静默安装；可选执行前白名单放行。
- **应用管理**：按全部 / 第三方 / 系统 / 已停用筛选，本地解析 APK 显示中文应用名；支持启动、强行停止、停用/启用、清除数据、卸载、导出 APK，危险操作二次确认。
- **文件管理**：浏览车机目录，上传、下载、删除、新建文件夹、重命名，支持拖入本地文件上传。
- **命令行**：默认 `adb shell <命令>`，可切换为直接执行 `adb <参数>`，支持历史记录与流式输出。
- **基础命令**：白名单放行、检查 Root、重启车机、重启 ADB 服务、截图保存 PNG、查看第三方应用、导出诊断日志。
- **日志抽屉**：展示带时间戳、耗时、退出码的命令记录，支持清空、复制、导出；日志同时写入 `%LOCALAPPDATA%\GeelyAdbGui\logs\`。

## 界面截图

### 首页

![首页](docs/screenshoot/首页.png)

### 设备信息

![设备信息](docs/screenshoot/设备信息.png)

### 安装应用

![安装应用](docs/screenshoot/安装应用.png)

### 应用管理

![应用管理](docs/screenshoot/应用管理.png)

### 文件管理

![文件管理](docs/screenshoot/文件管理.png)

### 命令行

![命令行](docs/screenshoot/命令行.png)

### 基础命令

![基础命令](docs/screenshoot/基础命令.png)

## 开发与运行

要求 Windows 10/11、Python 3.10+。

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

依赖中的 winrt 系列包用于控制 Windows 移动热点，需 Windows 10/11 环境。

## 测试

```bat
.venv\Scripts\python.exe -m unittest discover -s tests
```

离屏自检（不启动完整窗口）：

```bat
.venv\Scripts\python.exe main.py --smoke-test
```

加 `--smoke-toggle-hotspot` 会额外测试热点的开启与恢复。

## 打包

`vendor\platform-tools\` 中需包含 `adb.exe`、`AdbWinApi.dll`、`AdbWinUsbApi.dll`、`NOTICE.txt`。执行：

```bat
build.bat
```

产物为 `dist\GeelyAdbTool.exe`。GitHub Actions（`.github/workflows/build.yml`）仅在推送 `v` 开头的标签（如 `v1.0.0`）时触发，自动跑测试、构建并创建对应的 GitHub Release，上传 `GeelyAdbTool.exe`；普通提交不会触发编译。

发布新版本示例：

```bat
git tag v1.0.0
git push origin v1.0.0
```

## 目录结构

```
main.py                 入口、启动解压 adb、--smoke-test 自检
app/
  adb.py                adb 路径解析、命令执行、流式输出、设备列表与连接
  hotspot.py            WinRT 移动热点开关与状态读取
  discovery.py          连接模式后台线程、WiFi 扫描与 USB 轮询
  parsers.py            设备信息、应用列表与详情、文件列表解析
  commands.py           暗码计算、安装/卸载封装、失败原因中文映射
  apk_label.py          APK 应用名本地解析
  paths.py              内置 platform-tools 与数据目录路径
  ui/                   主窗口、各页面、通用组件与异步工具
tests/                  单元测试
vendor/platform-tools/  内置 adb 工具
docs/                   设计文档与界面截图
resources/              图标等资源
```

## 注意

- 便携模式：打包运行的数据统一放在 exe 同级的 `adb_tool\` 目录（platform-tools、logs、downloads、exports、app_labels.json、.android、tmp 等）；该目录不可写时回退到 `%LOCALAPPDATA%\GeelyAdbGui\`。也可通过环境变量 `GEELY_ADB_DATA_DIR` 指定数据目录；源码运行默认使用仓库根目录 `adb_tool\`。
- Windows 移动热点接口不支持无密码，工具开启热点前会把热点名称设为 `Geely-ADB-Tool`、密码设为 `12345678`，关闭热点时恢复原热点配置。
- 有线 ADB 模式下，车机屏幕需点击允许 USB 调试授权，否则设备会显示 `unauthorized`。
- 项目验证覆盖本机逻辑、离屏界面与 adb 无设备错误处理，真实车机行为需实车验证。
