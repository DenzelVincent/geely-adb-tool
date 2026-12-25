from __future__ import annotations

import json
import os
import queue
import re
import socket
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from PySide6.QtCore import QThread, Signal

from . import hotspot, paths
from .adb import CREATE_NO_WINDOW, AdbClient

HOTSPOT_SUBNET_PREFIX = "192.168.137."
ADB_PORT = 5555
WIRELESS_DEBUG_PORT_START = 32768
WIRELESS_DEBUG_PORT_END = 60999
PORT_SCAN_TTL = 30.0
REMEMBERED_ENDPOINTS_FILE = "wifi_endpoints.json"


def load_remembered_endpoints() -> dict[str, str]:
    try:
        data = json.loads(
            (paths.app_data_dir() / REMEMBERED_ENDPOINTS_FILE).read_text(encoding="utf-8")
        )
        if isinstance(data, dict):
            return {str(key): str(value) for key, value in data.items() if key and value}
    except Exception:
        pass
    return {}


def save_remembered_endpoint(host: str, endpoint: str) -> None:
    if not host or not endpoint:
        return
    data = load_remembered_endpoints()
    if data.get(host) == endpoint:
        return
    data[host] = endpoint
    try:
        path = paths.app_data_dir() / REMEMBERED_ENDPOINTS_FILE
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def scan_adb_hosts(
    prefix: str = HOTSPOT_SUBNET_PREFIX,
    port: int = ADB_PORT,
    workers: int = 64,
    timeout: float = 0.25,
) -> list[str]:
    def probe(ip: str) -> str | None:
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                return ip
        except OSError:
            return None

    hosts = [f"{prefix}{index}" for index in range(2, 255)]
    found: list[str] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for ip in pool.map(probe, hosts):
            if ip:
                found.append(ip)
    return found


def is_valid_hotspot_host(ip: str, prefix: str = HOTSPOT_SUBNET_PREFIX) -> bool:
    if not ip.startswith(prefix):
        return False
    tail = ip[len(prefix):]
    if not tail.isdigit() or len(tail) > 3:
        return False
    return 2 <= int(tail) <= 254


def parse_arp_hotspot_ips(text: str, prefix: str = HOTSPOT_SUBNET_PREFIX) -> list[str]:
    ips: list[str] = []
    for match in re.finditer(rf"({re.escape(prefix)}\d{{1,3}})\b", text or ""):
        ip = match.group(1)
        if is_valid_hotspot_host(ip, prefix) and ip not in ips:
            ips.append(ip)
    return ips


def arp_hotspot_ips(prefix: str = HOTSPOT_SUBNET_PREFIX) -> list[str]:
    try:
        proc = subprocess.run(
            ["arp", "-a"],
            capture_output=True,
            timeout=5,
            creationflags=CREATE_NO_WINDOW,
        )
        text = proc.stdout.decode("gbk", errors="ignore") + proc.stderr.decode("gbk", errors="ignore")
    except Exception:
        return []
    return parse_arp_hotspot_ips(text, prefix)


def scan_open_ports(
    host: str,
    port_start: int = WIRELESS_DEBUG_PORT_START,
    port_end: int = WIRELESS_DEBUG_PORT_END,
    workers: int = 256,
    timeout: float = 0.35,
    stop_event: threading.Event | None = None,
) -> list[int]:
    def probe(port: int) -> int | None:
        if stop_event is not None and stop_event.is_set():
            return None
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(timeout)
            if sock.connect_ex((host, port)) == 0:
                return port
        except OSError:
            return None
        finally:
            sock.close()
        return None

    found: list[int] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for port in pool.map(probe, range(port_start, port_end + 1)):
            if port:
                found.append(port)
    return found


def parse_mdns_services(text: str) -> list[str]:
    endpoints: list[str] = []
    for line in (text or "").splitlines():
        if "_adb" not in line:
            continue
        tokens = line.split()
        if not tokens:
            continue
        endpoint = tokens[-1]
        if re.match(r"^\d+\.\d+\.\d+\.\d+:\d+$", endpoint) and endpoint not in endpoints:
            endpoints.append(endpoint)
    return endpoints


def normalize_endpoint(address: str, default_port: int = ADB_PORT) -> str:
    address = (address or "").strip()
    if not address:
        return ""
    if ":" not in address:
        return f"{address}:{default_port}"
    return address


class ConnectionWorker(QThread):
    devices_changed = Signal(list)
    status_changed = Signal(str, str)
    hotspot_changed = Signal(dict)
    log_message = Signal(str, str)

    def __init__(self, adb: AdbClient, mode: str = "wired", parent: Any = None):
        super().__init__(parent)
        self.adb = adb
        self._mode = mode if mode in ("wired", "wifi") else "wired"
        self._queue: "queue.Queue[tuple[Any, ...]]" = queue.Queue()
        self._stop = threading.Event()
        self._hotspot_started_by_tool = False
        self._hotspot_status: dict[str, Any] = {}
        self._attempted: dict[str, float] = {}
        self._port_scan_times: dict[str, float] = {}
        self._scan_generation = 0
        self._scan_cancel = threading.Event()
        self._remembered = load_remembered_endpoints()
        self._last_devices: list[dict[str, Any]] = []
        self._last_status: tuple[str, str] = ("", "")
        self._next_poll = 0.0
        self._next_scan = 0.0
        self._next_hotspot = 0.0

    # ---------- 外部调用（线程安全） ----------
    def request_wired(self) -> None:
        self._queue.put(("mode", "wired"))

    def request_wifi(self) -> None:
        self._queue.put(("mode", "wifi"))

    def manual_connect(self, address: str) -> None:
        self._queue.put(("connect", address))

    def refresh(self) -> None:
        self._queue.put(("refresh",))

    def shutdown(self) -> None:
        self._stop.set()
        self._cancel_port_scans()
        self._queue.put(("stop",))

    # ---------- 内部辅助 ----------
    def _log(self, level: str, message: str) -> None:
        self.log_message.emit(level, message)

    def _set_status(self, level: str, text: str) -> None:
        if (level, text) != self._last_status:
            self._last_status = (level, text)
            self.status_changed.emit(level, text)

    def _emit_devices(self, devices: list[dict[str, Any]]) -> None:
        if devices != self._last_devices:
            self._last_devices = devices
            self.devices_changed.emit(devices)

    def _emit_hotspot(self, status: dict[str, Any]) -> None:
        self._hotspot_status = status
        self.hotspot_changed.emit(status)

    def _cancel_port_scans(self) -> None:
        self._scan_generation += 1
        self._scan_cancel.set()

    def _remember_endpoint(self, endpoint: str) -> None:
        host = endpoint.rsplit(":", 1)[0]
        if self._remembered.get(host) == endpoint:
            return
        self._remembered[host] = endpoint
        save_remembered_endpoint(host, endpoint)

    # ---------- 主循环 ----------
    def run(self) -> None:
        try:
            self._apply_mode(self._mode, initial=True)
            while not self._stop.is_set():
                self._process_queue()
                if self._stop.is_set():
                    break
                now = time.monotonic()
                if now >= self._next_poll:
                    self._poll_devices()
                    self._next_poll = now + 1.5
                if self._mode == "wifi":
                    if now >= self._next_hotspot:
                        self._refresh_hotspot_status()
                        self._next_hotspot = now + 3.0
                    if now >= self._next_scan and self._hotspot_status.get("state") == "on":
                        self._scan_and_connect()
                        self._next_scan = time.monotonic() + 2.5
                # 小步睡眠，保证停止/切换命令及时响应
                self._wait(0.12)
        finally:
            self._cleanup()

    def _wait(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while not self._stop.is_set() and time.monotonic() < end:
            time.sleep(0.02)

    def _process_queue(self) -> None:
        while True:
            try:
                command = self._queue.get_nowait()
            except queue.Empty:
                return
            action = command[0]
            if action == "stop":
                self._stop.set()
                return
            if action == "mode":
                new_mode = command[1]
                if new_mode != self._mode:
                    self._apply_mode(new_mode)
            elif action == "connect":
                self._manual_connect(command[1])
            elif action == "endpoint":
                if self._mode == "wifi":
                    endpoint = command[1]
                    self._attempted.pop(endpoint, None)
                    self._connect_candidates([endpoint], time.monotonic())
            elif action == "refresh":
                self._next_poll = 0.0
                self._next_scan = 0.0
                self._next_hotspot = 0.0

    def _apply_mode(self, mode: str, initial: bool = False) -> None:
        previous = self._mode
        self._mode = mode
        self._attempted.clear()
        self._port_scan_times.clear()
        self._cancel_port_scans()
        self._emit_devices([])
        self._last_status = ("", "")

        if mode == "wired":
            if not initial:
                self._set_status("info", "正在切换到有线 ADB 模式…")
            self._stop_hotspot_for_wired()
            self.adb.disconnect(log=False)
            self._set_status("info", "正在监控 USB 端口，等待车机连接…")
            self._next_poll = 0.0
            return

        if mode == "wifi":
            if not initial:
                self._set_status("info", "正在切换到 WiFi ADB 模式…")
            self._start_hotspot_for_wifi()
            self._next_poll = 0.0
            self._next_hotspot = 0.0
            self._next_scan = time.monotonic() + 0.5
            return

    def _start_hotspot_for_wifi(self) -> None:
        self._set_status("info", "正在打开 Windows 移动热点…")
        before = hotspot.get_status()
        was_on = before.get("state") == "on"
        self._emit_hotspot(before)
        ok, message, status = hotspot.start_hotspot()
        self._emit_hotspot(status)
        self._hotspot_started_by_tool = bool(ok and not was_on)
        if ok:
            ssid = status.get("ssid") or "未知"
            password = status.get("password") or "（未设置）"
            simple_tag = "（简单密码）" if status.get("simple_password") else ""
            self._log("ok", f"移动热点已开启：{message}，SSID {ssid}，密码 {password}{simple_tag}")
            self._set_status("info", f"热点已开启（SSID: {ssid}），等待车机连接热点…")
        else:
            self._log("err", message)
            self._set_status("error", f"热点开启失败：{message}（可手动输入车机 IP 连接）")

    def _stop_hotspot_for_wired(self) -> None:
        status = hotspot.get_status()
        should_stop = status.get("state") == "on"
        if should_stop:
            self._log("info", "有线 ADB 模式：正在关闭热点…")
            ok, message, status = hotspot.stop_hotspot()
            self._log("ok" if ok else "err", message)
        self._hotspot_started_by_tool = False
        self._emit_hotspot(status)

    def _refresh_hotspot_status(self) -> None:
        status = hotspot.get_status()
        if status != self._hotspot_status:
            self._emit_hotspot(status)
        if status.get("state") != "on":
            error = status.get("error") or "热点未开启"
            self._set_status("error", f"热点未开启：{error}（可手动输入车机 IP 连接）")

    def _manual_connect(self, address: str) -> None:
        had_port = ":" in (address or "")
        endpoint = normalize_endpoint(address)
        if not endpoint:
            self._set_status("error", "请输入车机 IP 地址，例如 192.168.137.10:5555")
            return
        self._set_status("info", f"正在连接 {endpoint}…")
        res = self.adb.connect(endpoint, log=True)
        out = res.output
        self._attempted[endpoint] = time.monotonic()
        if "connected to" in out.lower():
            self._log("ok", f"已连接 {endpoint}")
            self._remember_endpoint(endpoint)
            self._cancel_port_scans()
            self._poll_devices(force_status=True)
        elif "already connected" in out.lower():
            self._remember_endpoint(endpoint)
            self._cancel_port_scans()
            self._poll_devices(force_status=True)
        else:
            detail = out or "无响应"
            if not had_port:
                detail += "（手机无线调试使用随机端口，请按设备屏幕显示的 IP:端口 填写）"
            self._set_status("error", f"连接 {endpoint} 失败：{detail}")
        self._next_poll = 0.0

    def _poll_devices(self, force_status: bool = False) -> None:
        all_devices = self.adb.devices()
        if self._mode == "wired":
            devices = [device for device in all_devices if not device["is_wireless"]]
        else:
            devices = [device for device in all_devices if device["is_wireless"]]
        self._emit_devices(devices)
        self._update_status_from_devices(devices, force_status)

    def _update_status_from_devices(self, devices: list[dict[str, Any]], force: bool = False) -> None:
        connected = [device for device in devices if device["state"] == "device"]
        if connected:
            device = connected[0]
            label = device.get("model") or device["serial"]
            if self._mode == "wired":
                self._set_status("ok", f"已连接（USB）：{label} · {device['serial']}")
            else:
                self._set_status("ok", f"已连接（WiFi）：{label} · {device['serial']}")
            return
        unauthorized = [device for device in devices if device["state"] == "unauthorized"]
        if unauthorized:
            self._set_status("warn", "发现车机但未授权：请在车机屏幕点击“允许 USB 调试”")
            return
        offline = [device for device in devices if device["state"] == "offline"]
        if offline:
            self._set_status("error", "设备处于离线（offline）状态，请重新插拔数据线或在基础命令中重启 ADB 服务")
            return

        if self._mode == "wired":
            if force or self._last_status[0] != "info":
                self._set_status("info", "正在监控 USB 端口，等待车机连接…")
            return

        status = self._hotspot_status
        if status.get("state") == "on":
            ssid = status.get("ssid") or "未知"
            client_count = int(status.get("client_count") or 0)
            if client_count > 0:
                self._set_status(
                    "info",
                    f"热点已开启（SSID: {ssid}），已接入 {client_count} 台设备，正在探测 ADB 端口 5555…",
                )
            else:
                self._set_status("info", f"热点已开启（SSID: {ssid}），等待车机连接热点…")
        elif status.get("available") is False:
            error = status.get("error") or "不可用"
            self._set_status("error", f"热点未开启：{error}（可手动输入车机 IP 连接）")

    def _maybe_start_port_scan(self, ip: str, now: float) -> None:
        if now - self._port_scan_times.get(ip, 0.0) < PORT_SCAN_TTL:
            return
        self._port_scan_times[ip] = now
        generation = self._scan_generation
        cancel = threading.Event()
        self._scan_cancel = cancel
        self._log("info", f"开始后台探测 {ip} 的无线调试端口（32768-60999）…")

        def work() -> None:
            ports = scan_open_ports(ip, stop_event=cancel)
            if cancel.is_set() or generation != self._scan_generation:
                return
            if ports:
                joined = "、".join(str(port) for port in ports)
                self._log("info", f"在 {ip} 发现开放端口：{joined}")
                for port in ports:
                    self._queue.put(("endpoint", f"{ip}:{port}"))

        threading.Thread(target=work, daemon=True).start()

    def _scan_and_connect(self) -> None:
        if any(device.get("state") == "device" for device in self._last_devices):
            return
        hotspot_ips = [ip for ip in arp_hotspot_ips() if not ip.endswith(".1")]
        candidates: list[str] = []
        for ip in hotspot_ips:
            remembered = self._remembered.get(ip)
            if remembered and remembered not in candidates:
                candidates.append(remembered)
        for ip in hotspot_ips:
            endpoint = f"{ip}:{ADB_PORT}"
            if endpoint not in candidates:
                candidates.append(endpoint)
        for ip in scan_adb_hosts():
            endpoint = f"{ip}:{ADB_PORT}"
            if endpoint not in candidates:
                candidates.append(endpoint)
        mdns = self.adb.run(["mdns", "services"], timeout=5, log=False)
        if mdns.ok:
            for endpoint in parse_mdns_services(mdns.output):
                host = endpoint.rsplit(":", 1)[0]
                # 仅接受热点网段设备，忽略同一路由器下其他局域网设备的无线调试
                if not is_valid_hotspot_host(host):
                    continue
                if endpoint not in candidates:
                    candidates.append(endpoint)

        now = time.monotonic()
        if self._connect_candidates(candidates, now):
            return
        # 5555 不通时，后台探测无线调试的随机端口
        for ip in hotspot_ips:
            self._maybe_start_port_scan(ip, now)

    def _connect_candidates(self, candidates: list[str], now: float) -> bool:
        connected_any = False
        for endpoint in candidates:
            last = self._attempted.get(endpoint, 0.0)
            if now - last < 8.0:
                continue
            self._attempted[endpoint] = now
            self._log("info", f"发现潜在车机 ADB 端口：{endpoint}，尝试连接…")
            res = self.adb.connect(endpoint, log=True)
            text = res.output.lower()
            if "connected to" in text or "already connected" in text:
                self._log("ok", f"已自动连接车机：{endpoint}")
                self._remember_endpoint(endpoint)
                self._cancel_port_scans()
                self._next_poll = 0.0
                connected_any = True
                break
            else:
                self._log("out", f"{endpoint} 连接未成功，稍后重试")
        return connected_any

    def _cleanup(self) -> None:
        self._cancel_port_scans()
        try:
            if self._hotspot_started_by_tool:
                hotspot.stop_hotspot()
        except Exception:
            pass
        try:
            self.adb.kill_server(log=False)
        except Exception:
            pass
