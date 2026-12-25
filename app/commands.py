from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

DOWNLOAD_DIR = "/sdcard/Download"
WHITELIST_COMMAND = "setprop sys.jsbd.apk_verify 1"

INSTALL_FAILURE_REASONS: dict[str, str] = {
    "INSTALL_FAILED_ALREADY_EXISTS": "应用已存在，请先卸载旧版",
    "INSTALL_FAILED_INVALID_APK": "APK 文件无效或已损坏",
    "INSTALL_FAILED_INVALID_URI": "APK 文件路径无效",
    "INSTALL_FAILED_INSUFFICIENT_STORAGE": "车机存储空间不足",
    "INSTALL_FAILED_DUPLICATE_PACKAGE": "已存在同包名应用",
    "INSTALL_FAILED_UPDATE_INCOMPATIBLE": "车机上已有同包名但签名不同的版本，请先卸载旧版后再安装",
    "INSTALL_FAILED_SHARED_USER_INCOMPATIBLE": "共享用户签名不匹配，请先卸载旧版",
    "INSTALL_FAILED_MISSING_SHARED_LIBRARY": "缺少应用依赖的系统共享库",
    "INSTALL_FAILED_REPLACE_COULDNT_DELETE": "无法替换旧版本应用，请先手动卸载",
    "INSTALL_FAILED_DEXOPT": "APK 优化（dexopt）失败",
    "INSTALL_FAILED_OLDER_SDK": "应用要求的 Android 版本高于车机系统",
    "INSTALL_FAILED_NEWER_SDK": "应用要求的 Android 版本低于车机系统",
    "INSTALL_FAILED_CONFLICTING_PROVIDER": "应用的内容提供者与已有应用冲突",
    "INSTALL_FAILED_TEST_ONLY": "这是 testOnly 测试包，不能直接安装",
    "INSTALL_FAILED_CPU_ABI_INCOMPATIBLE": "APK 的 CPU 架构与车机不兼容",
    "INSTALL_FAILED_MISSING_FEATURE": "应用依赖车机不支持的硬件特性",
    "INSTALL_FAILED_CONTAINER_ERROR": "安装容器错误，请检查存储状态",
    "INSTALL_FAILED_INVALID_INSTALL_LOCATION": "安装位置无效",
    "INSTALL_FAILED_MEDIA_UNAVAILABLE": "存储介质不可用",
    "INSTALL_FAILED_VERIFICATION_TIMEOUT": "安装校验超时",
    "INSTALL_FAILED_VERIFICATION_FAILURE": "安装校验失败，可能被车机安全策略拦截",
    "INSTALL_FAILED_PACKAGE_CHANGED": "安装过程中包信息发生变化，请重试",
    "INSTALL_FAILED_UID_CHANGED": "包 UID 冲突，请先彻底卸载旧版",
    "INSTALL_FAILED_VERSION_DOWNGRADE": "版本降级被拒绝，请先卸载旧版",
    "INSTALL_FAILED_PERMISSION_MODEL_DOWNGRADE": "权限模型降级不被允许",
    "INSTALL_FAILED_SANDBOX_VERSION_DOWNGRADE": "沙箱版本降级不被允许",
    "INSTALL_FAILED_MISSING_SPLIT": "缺少 APK 分包（split APK）",
    "INSTALL_FAILED_INTERNAL_ERROR": "安装内部错误",
    "INSTALL_FAILED_USER_RESTRICTED": "车机禁止通过 USB/ADB 安装应用，请在工程模式放开“允许安装未知来源应用 / USB 安装”",
    "INSTALL_FAILED_ABORTED": "安装被中止",
    "INSTALL_PARSE_FAILED_NOT_APK": "选择的文件不是有效的 APK",
    "INSTALL_PARSE_FAILED_BAD_MANIFEST": "APK 清单文件损坏",
    "INSTALL_PARSE_FAILED_UNEXPECTED_EXCEPTION": "解析 APK 时出现异常",
    "INSTALL_PARSE_FAILED_NO_CERTIFICATES": "APK 未签名，无法安装",
    "INSTALL_PARSE_FAILED_INCONSISTENT_CERTIFICATES": "APK 内证书不一致",
    "INSTALL_PARSE_FAILED_CERTIFICATE_ENCODING": "APK 证书编码错误",
    "INSTALL_PARSE_FAILED_BAD_PACKAGE_NAME": "APK 包名不合法",
    "INSTALL_PARSE_FAILED_BAD_SHARED_USER_ID": "APK 共享用户 ID 不合法",
    "INSTALL_PARSE_FAILED_MANIFEST_MALFORMED": "APK 清单格式错误",
    "INSTALL_PARSE_FAILED_MANIFEST_EMPTY": "APK 清单为空",
    "INSTALL_FAILED_DUPLICATE_PERMISSION": "应用声明了重复权限",
    "DELETE_FAILED_INTERNAL_ERROR": "卸载内部错误",
    "DELETE_FAILED_DEVICE_POLICY_MANAGER": "该应用由设备策略管理器管理，无法卸载",
    "DELETE_FAILED_USER_RESTRICTED": "当前用户被限制卸载该应用",
    "DELETE_FAILED_OWNER_BLOCKED": "设备所有者阻止了卸载",
}


def hour12_value(dt: datetime) -> int:
    """12 小时制取值：0 点取 0、12 点取 12、13~23 点减 12（与 geely-adb 示例一致）。"""
    return dt.hour - 12 if dt.hour > 12 else dt.hour


def engineering_codes(dt: datetime) -> dict[str, Any]:
    """按缤越助手页面的两种动态工程暗码公式计算。"""
    hour12 = hour12_value(dt)
    month, day = dt.month, dt.day
    return {
        "time": dt,
        "hour12": hour12,
        "plus10": f"#*{month + 10:02d}{day:02d}{hour12:02d}",
        "plus5": f"#*{month + 5:02d}{day:02d}{hour12:02d}",
        "plus10_raw": f"#*{month + 10}{day}{hour12}",
        "plus5_raw": f"#*{month + 5}{day}{hour12}",
    }


def next_hour_codes(dt: datetime) -> dict[str, Any]:
    return engineering_codes(dt.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))


def seconds_to_next_hour(dt: datetime) -> int:
    next_hour = (dt.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
    return max(0, int((next_hour - dt).total_seconds()))


def explain_install_failure(output: str) -> str:
    text = output or ""
    match = re.search(r"Failure\s*\[([A-Z0-9_]+)\]", text)
    if match:
        code = match.group(1)
        reason = INSTALL_FAILURE_REASONS.get(code, "未知安装错误")
        return f"{reason}（{code}）"
    for code, reason in INSTALL_FAILURE_REASONS.items():
        if code in text:
            return f"{reason}（{code}）"
    stripped = text.strip()
    if stripped:
        first_line = stripped.splitlines()[-1].strip()
        return f"安装失败：{first_line}"
    return "安装失败，未返回具体原因"


def parse_install_result(output: str) -> tuple[bool, str]:
    text = output or ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if any(line == "Success" for line in lines):
        return True, "安装成功"
    if "Failure" in text or "failed" in text.lower() or "error" in text.lower():
        return False, explain_install_failure(text)
    return True, "安装成功"


def parse_uninstall_result(output: str) -> tuple[bool, str]:
    text = (output or "").strip()
    if re.search(r"(?m)^\s*Success\s*$", text):
        return True, "卸载成功"
    if "Failure" in text:
        return False, explain_install_failure(text)
    return False, f"卸载失败：{text.splitlines()[-1] if text else '无输出'}"


def parse_clear_result(output: str) -> tuple[bool, str]:
    text = (output or "").strip()
    if "Success" in text:
        return True, "数据已清除"
    return False, f"清除数据失败：{text.splitlines()[-1] if text else '无输出'}"
