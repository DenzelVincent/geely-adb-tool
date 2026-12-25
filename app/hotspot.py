from __future__ import annotations

import asyncio
from typing import Any

_IMPORT_ERROR = ""

try:
    from winrt.windows.networking.connectivity import NetworkInformation
    from winrt.windows.networking.networkoperators import (
        NetworkOperatorTetheringManager,
        TetheringOperationStatus,
        TetheringWiFiAuthenticationKind,
    )
except Exception as exc:  # pragma: no cover - 取决于运行环境
    NetworkInformation = None  # type: ignore[assignment]
    NetworkOperatorTetheringManager = None  # type: ignore[assignment]
    TetheringOperationStatus = None  # type: ignore[assignment]
    TetheringWiFiAuthenticationKind = None  # type: ignore[assignment]
    _IMPORT_ERROR = str(exc)

# Windows 移动热点 WinRT 接口只支持 WPA2 / WPA3，不支持无密码热点；
# 因此统一设置热点名称和 8 位简单密码，关闭热点时再恢复原配置。
HOTSPOT_SSID = "Geely-ADB-Tool"
SIMPLE_PASSPHRASE = "12345678"
_saved_config: dict[str, Any] | None = None


_OPERATION_STATUS_TEXT = {
    "SUCCESS": "成功",
    "UNKNOWN": "未知错误",
    "MOBILE_BROADBAND_DEVICE_OFF": "移动宽带设备未开启",
    "WI_FI_DEVICE_OFF": "无线网卡已关闭，请在 Windows 中打开 WLAN",
    "ENTITLEMENT_CHECK_TIMEOUT": "权限检查超时",
    "ENTITLEMENT_CHECK_FAILURE": "权限检查失败",
    "OPERATION_IN_PROGRESS": "操作正在进行中",
    "BLUETOOTH_DEVICE_OFF": "蓝牙设备未开启",
    "NETWORK_LIMITED_CONNECTIVITY": "当前网络连接受限",
    "ALREADY_ON": "热点已开启",
    "RADIO_RESTRICTION": "无线功能受限",
    "BAND_INTERFERENCE": "频段干扰",
}


class HotspotUnavailable(RuntimeError):
    pass


def _manager() -> Any:
    if _IMPORT_ERROR or NetworkInformation is None or NetworkOperatorTetheringManager is None:
        raise HotspotUnavailable(f"Windows 移动热点接口不可用：{_IMPORT_ERROR or 'WinRT 未安装'}")
    profile = NetworkInformation.get_internet_connection_profile()
    if profile is None:
        profiles = list(NetworkInformation.get_connection_profiles())
        profile = profiles[0] if profiles else None
    if profile is None:
        raise HotspotUnavailable("未找到可用的网络连接配置，无法创建移动热点")
    return NetworkOperatorTetheringManager.create_from_connection_profile(profile)


def _run(coro: Any, timeout: float = 20) -> Any:
    async def _wrapper() -> Any:
        return await asyncio.wait_for(coro, timeout=timeout)

    return asyncio.run(_wrapper())


def _state_name(value: Any) -> str:
    name = str(value).split(".")[-1].upper()
    return {"ON": "on", "OFF": "off", "IN_TRANSITION": "transition"}.get(name, "unknown")


def _status_text(status: Any) -> str:
    name = str(status).split(".")[-1].upper()
    return _OPERATION_STATUS_TEXT.get(name, name)


def _read_config(manager: Any) -> tuple[str, str]:
    try:
        config = manager.get_current_access_point_configuration()
        ssid = str(config.ssid or "")
        try:
            password = str(config.passphrase or "")
        except Exception:
            password = ""
        return ssid, password
    except Exception:
        return "", ""


def _read_clients(manager: Any) -> list[dict[str, str]]:
    clients: list[dict[str, str]] = []
    try:
        for client in manager.get_tethering_clients():
            host_names: list[str] = []
            try:
                host_names = [str(name) for name in client.host_names]
            except Exception:
                pass
            mac = ""
            try:
                mac = str(client.mac_address or "")
            except Exception:
                pass
            clients.append({"name": host_names[0] if host_names else "", "mac": mac})
    except Exception:
        pass
    return clients


def _apply_hotspot_config(manager: Any) -> str:
    """把热点名称和密码设为工具专用配置，并记录原配置以便关闭热点时恢复。"""
    global _saved_config

    async def _apply() -> str:
        global _saved_config
        config = manager.get_current_access_point_configuration()
        current_ssid = str(config.ssid or "")
        current_pass = str(config.passphrase or "")
        if current_ssid == HOTSPOT_SSID and current_pass == SIMPLE_PASSPHRASE:
            return f"SSID {HOTSPOT_SSID}，密码 {SIMPLE_PASSPHRASE}"
        if _saved_config is None:
            _saved_config = {
                "ssid": current_ssid,
                "passphrase": current_pass,
                "band": config.band,
                "authentication_kind": config.authentication_kind,
            }
        if TetheringWiFiAuthenticationKind is not None:
            try:
                config.authentication_kind = TetheringWiFiAuthenticationKind.WPA2
            except Exception:
                pass
        config.ssid = HOTSPOT_SSID
        config.passphrase = SIMPLE_PASSPHRASE
        await manager.configure_access_point_async(config)
        check = manager.get_current_access_point_configuration()
        ssid = str(check.ssid or "")
        password = str(check.passphrase or "")
        if ssid == HOTSPOT_SSID and password == SIMPLE_PASSPHRASE:
            return f"SSID {HOTSPOT_SSID}，密码 {password}"
        return f"SSID {ssid}，密码 {password}"

    try:
        return _run(_apply(), timeout=20)
    except Exception as exc:
        return f"设置热点配置失败，沿用当前热点配置（{exc}）"


def _restore_original_config(manager: Any) -> str:
    global _saved_config
    if not _saved_config:
        return ""
    saved = _saved_config

    async def _apply() -> None:
        config = manager.get_current_access_point_configuration()
        if saved.get("ssid"):
            config.ssid = saved["ssid"]
        config.authentication_kind = saved["authentication_kind"]
        if saved.get("passphrase") is not None:
            config.passphrase = saved["passphrase"]
        config.band = saved["band"]
        await manager.configure_access_point_async(config)

    try:
        _run(_apply(), timeout=20)
        _saved_config = None
        return "已恢复原热点设置"
    except Exception as exc:
        return f"恢复原热点设置失败：{exc}"


def get_status() -> dict[str, Any]:
    """读取 Windows 移动热点状态；失败时返回 available=False 与错误信息。"""
    if _IMPORT_ERROR:
        return {"available": False, "state": "unknown", "ssid": "", "password": "", "simple_password": False, "clients": [], "error": _IMPORT_ERROR}
    try:
        manager = _manager()
        state = _state_name(manager.tethering_operational_state)
        ssid, password = _read_config(manager)
        clients = _read_clients(manager)
        try:
            client_count = int(manager.client_count)
        except Exception:
            client_count = len(clients)
        return {
            "available": True,
            "state": state,
            "ssid": ssid,
            "password": password,
            "simple_password": bool(password) and password == SIMPLE_PASSPHRASE,
            "clients": clients,
            "client_count": client_count,
            "error": "",
        }
    except HotspotUnavailable as exc:
        return {"available": False, "state": "unknown", "ssid": "", "password": "", "simple_password": False, "clients": [], "error": str(exc)}
    except Exception as exc:
        return {"available": False, "state": "unknown", "ssid": "", "password": "", "simple_password": False, "clients": [], "error": f"读取热点状态失败：{exc}"}


def start_hotspot() -> tuple[bool, str, dict[str, Any]]:
    """开启 Windows 移动热点，开启前设置专用热点名称与简单密码，返回 (是否成功, 提示, 状态)。"""
    if _IMPORT_ERROR:
        return False, f"Windows 移动热点接口不可用：{_IMPORT_ERROR}", get_status()
    try:
        manager = _manager()
        state = _state_name(manager.tethering_operational_state)
        if state == "on":
            config_note = _apply_hotspot_config(manager)
            return True, f"热点已处于开启状态（{config_note}）", get_status()
        config_note = _apply_hotspot_config(manager)
        result = _run(manager.start_tethering_async(), timeout=25)
        status_name = str(result.status).split(".")[-1].upper()
        if status_name in ("SUCCESS", "ALREADY_ON"):
            status = get_status()
            return True, f"热点已开启（{config_note}）", status
        message = _status_text(result.status)
        extra = str(getattr(result, "additional_error_message", "") or "").strip()
        if extra:
            message = f"{message}（{extra}）"
        restore_note = _restore_original_config(manager)
        if restore_note:
            message = f"{message}；{restore_note}"
        return False, f"开启热点失败：{message}", get_status()
    except HotspotUnavailable as exc:
        return False, str(exc), get_status()
    except Exception as exc:
        return False, f"开启热点失败：{exc}", get_status()


def stop_hotspot() -> tuple[bool, str, dict[str, Any]]:
    """关闭 Windows 移动热点并恢复原热点配置，返回 (是否成功, 提示, 状态)。"""
    if _IMPORT_ERROR:
        return False, f"Windows 移动热点接口不可用：{_IMPORT_ERROR}", get_status()
    try:
        manager = _manager()
        state = _state_name(manager.tethering_operational_state)
        if state == "off":
            restore_note = _restore_original_config(manager)
            message = "热点已关闭" + (f"（{restore_note}）" if restore_note else "")
            return True, message, get_status()
        result = _run(manager.stop_tethering_async(), timeout=25)
        status_name = str(result.status).split(".")[-1].upper()
        if status_name in ("SUCCESS", "ALREADY_OFF"):
            restore_note = _restore_original_config(manager)
            message = "热点已关闭" + (f"（{restore_note}）" if restore_note else "")
            return True, message, get_status()
        message = _status_text(result.status)
        extra = str(getattr(result, "additional_error_message", "") or "").strip()
        if extra:
            message = f"{message}（{extra}）"
        return False, f"关闭热点失败：{message}", get_status()
    except HotspotUnavailable as exc:
        return False, str(exc), get_status()
    except Exception as exc:
        return False, f"关闭热点失败：{exc}", get_status()
