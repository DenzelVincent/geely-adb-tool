from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_DIR_NAME = "GeelyAdbGui"

ADB_FILES = (
    "adb.exe",
    "AdbWinApi.dll",
    "AdbWinUsbApi.dll",
    "NOTICE.txt",
)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Local"
    path = root / APP_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def logs_dir() -> Path:
    path = app_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _copy_missing(src_dir: Path, dst_dir: Path) -> None:
    dst_dir.mkdir(parents=True, exist_ok=True)
    for name in ADB_FILES:
        src = src_dir / name
        if not src.exists():
            continue
        dst = dst_dir / name
        try:
            if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                shutil.copy2(src, dst)
        except OSError:
            pass


def ensure_platform_tools() -> Path:
    """返回可用的 platform-tools 目录，打包运行时首次解压到本地数据目录。"""
    bundled = resource_root() / "vendor" / "platform-tools"
    if is_frozen():
        target = app_data_dir() / "platform-tools"
        _copy_missing(bundled, target)
        if (target / "adb.exe").exists():
            return target
    elif (bundled / "adb.exe").exists():
        return bundled

    exe_dir = Path(sys.executable).resolve().parent
    for candidate in (exe_dir / "vendor" / "platform-tools", exe_dir / "platform-tools", exe_dir):
        if (candidate / "adb.exe").exists():
            return candidate
    return bundled


def adb_path() -> Path:
    return ensure_platform_tools() / "adb.exe"
