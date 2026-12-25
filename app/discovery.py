from __future__ import annotations

import queue
import re
import socket
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal

from . import hotspot
from .adb import CREATE_NO_WINDOW, AdbClient

HOTSPOT_SUBNET_PREFIX = "192.168.137."
ADB_PORT = 5555
WIRELESS_DEBUG_PORT_START = 32768
WIRELESS_DEBUG_PORT_END = 60999
PORT_SCAN_TTL = 10.0
SCAN_ROUND_TIMEOUT = 60.0
SCAN_LOG_INTERVAL = 3.0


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


def probe_port(host: str, port: int, timeout: float = 0.35) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        return sock.connect_ex((host, port)) == 0
    except OSError:
        return False
    finally:
        sock.close()


def scan_open_ports(
    host: str,
    port_start: int = WIRELESS_DEBUG_PORT_START,
    port_end: int = WIRELESS_DEBUG_PORT_END,
    workers: int = 256,
    timeout: float = 0.35,
    stop_event: threading.Event | None = None,
    on_found: Callable[[int], None] | None = None,
) -> list[int]:
    lock = threading.Lock()
    found: list[int] = []

    def probe(port: int) -> None:
        if stop_event is not None and stop_event.is_set():
            return
        if not probe_port(host, port, timeout):
            return
        with lock:
            found.append(port)
        if on_found is not None:
            on_found(port)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(probe, range(port_start, port_end + 1)))
    return sorted(found)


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


def classify_connect_result(output: str, timed_out: bool = False) -> str:
    text = (output or "").lower()
    if timed_out:
        return "failed"
    if "already connected" in text:
        return "already_connected"
    if "connected to" in text:
        return "connected"
    return "failed"


def endpoint_devices_state(devices: list[dict[str, Any]], endpoint: str) -> str:
    for device in devices:
        if device.get("serial") == endpoint:
            return str(device.get("state") or "")
    return ""


class ConnectionWorker(QThread):
    devices_changed = Signal(list)
    status_changed = Signal(str, str)
    hotspot_changed = Signal(dict)
    rescan_required = Signal(bool)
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
        self._port_scan_running: set[str] = set()
        self._cleaned_offline: set[str] = set()
        self._scan_generation = 0
        self._scan_cancel = threading.Event()
        self._last_devices: list[dict[str, Any]] = []
        self._last_status: tuple[str, str] = ("", "")
        self._next_poll = 0.0
        self._next_scan = 0.0
        self._next_hotspot = 0.0
        self._scan_deadline = 0.0
        self._scan_timed_out = False
        self._scan_had_devices = False
        self._next_scan_log = 0.0
        self._next_hotspot_restart = 0.0
        self._hotspot_restart_logged = False

    # ---------- 外部调用（线程安全） ----------
    def request_wired(self) -> None:
        self._queue.put(("mode", "wired"))

    def request_wifi(self) -> None:
        self._queue.put(("mode", "wifi"))

    def manual_connect(self, address: str) -> None:
        self._queue.put(("connect", address))

    def refresh(self) -> None:
        self._queue.put(("refresh",))

    def rescan(self) -> None:
        self._queue.put(("rescan",))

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
        self._port_scan_running.clear()
        self._port_scan_times.clear()

    def _start_scan_round(self, now: float) -> None:
        self._scan_deadline = now + SCAN_ROUND_TIMEOUT
        self._scan_timed_out = False
        self._scan_had_devices = False
        self._next_scan_log = now + SCAN_LOG_INTERVAL
        self._attempted.clear()
        self._cancel_port_scans()
        self.rescan_required.emit(False)

    def _maybe_log_scan_heartbeat(self, now: float) -> None:
        if self._scan_timed_out or self._scan_had_devices:
            return
        if now < self._next_scan_log or now >= self._scan_deadline:
            return
        self._next_scan_log = now + SCAN_LOG_INTERVAL
        elapsed = max(0, int(now - (self._scan_deadline - SCAN_ROUND_TIMEOUT)))
        remaining = max(0, int(self._scan_deadline - now))
        if self._mode == "wifi":
            text = f"ADB 扫描中（WiFi 端口）… 已用时 {elapsed} 秒，剩余 {remaining} 秒"
        else:
            text = f"ADB 扫描中（USB 设备）… 已用时 {elapsed} 秒，剩余 {remaining} 秒"
        self._log("info", text)

    def _mark_scan_found(self) -> None:
        self._scan_had_devices = True
        if self._scan_timed_out:
            self._scan_timed_out = False
            self._scan_deadline = time.monotonic() + SCAN_ROUND_TIMEOUT
        self.rescan_required.emit(False)

    def _check_scan_timeout(self, now: float) -> None:
        if self._scan_timed_out or self._scan_had_devices or now < self._scan_deadline:
            return
        self._scan_timed_out = True
        self._cancel_port_scans()
        if self._mode == "wifi":
            text = "1 分钟内未扫描到设备，请确认车机已开启 WiFi ADB 并连接本工具热点"
        else:
            text = "1 分钟内未发现设备，请检查车机 USB 连接后点击重新扫描"
        self._set_status("error", text)
        self._log("warn", text)
        self.rescan_required.emit(True)

    # ---------- 主循环 ----------
    def run(self) -> None:
        try:
            self._apply_mode(self._mode, initial=True)
            while not self._stop.is_set():
                self._process_queue()
                if self._stop.is_set():
                    break
                now = time.monotonic()
                if not self._scan_timed_out:
                    self._maybe_log_scan_heartbeat(now)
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
                    self._check_scan_timeout(time.monotonic())
                elif self._mode == "wifi" and now >= self._next_hotspot:
                    self._refresh_hotspot_status()
                    self._next_hotspot = now + 3.0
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
                generation, endpoint = command[1], command[2]
                if self._mode == "wifi" and generation == self._scan_generation:
                    self._attempted.pop(endpoint, None)
                    self._connect_candidates([endpoint], time.monotonic())
            elif action in ("refresh", "rescan"):
                self._start_scan_round(time.monotonic())
                self._last_status = ("", "")
                self._set_status(
                    "info",
                    "正在重新扫描，等待车机连接…" if self._mode == "wired" else "正在重新扫描车机 ADB 端口…",
                )
                self._next_poll = 0.0
                self._next_scan = 0.0
                self._next_hotspot = 0.0
                self._next_hotspot_restart = 0.0

    def _apply_mode(self, mode: str, initial: bool = False) -> None:
        previous = self._mode
        self._mode = mode
        self._attempted.clear()
        self._cleaned_offline.clear()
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
            self._start_scan_round(time.monotonic())
            return

        if mode == "wifi":
            if not initial:
                self._set_status("info", "正在切换到 WiFi ADB 模式…")
            self._start_hotspot_for_wifi()
            self._next_poll = 0.0
            self._next_hotspot = 0.0
            self._next_scan = time.monotonic() + 0.5
            self._start_scan_round(time.monotonic())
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
        now = time.monotonic()
        if status.get("state") != "on" and self._mode == "wifi" and now >= self._next_hotspot_restart:
            ok, message, restarted = hotspot.start_hotspot()
            if ok:
                status = restarted
                self._hotspot_restart_logged = False
                self._log("ok", f"热点已关闭，已自动重新开启：{message}")
            else:
                self._next_hotspot_restart = now + 10.0
                if not self._hotspot_restart_logged:
                    self._hotspot_restart_logged = True
                    self._log("err", f"重新开启热点失败：{message}")
                if restarted:
                    status = restarted
        if status != self._hotspot_status:
            self._emit_hotspot(status)
        if status.get("state") != "on" and not self._scan_timed_out:
            error = status.get("error") or "热点未开启"
            self._set_status("error", f"热点未开启：{error}（可手动输入车机 IP 连接）")

    def _connect_endpoint(self, endpoint: str, timeout: float = 5) -> tuple[str, str]:
        res = self.adb.connect(endpoint, log=True, timeout=timeout)
        out = res.output
        kind = classify_connect_result(out, res.timed_out)
        if kind == "already_connected":
            state = endpoint_devices_state(self.adb.devices(), endpoint)
            if state in ("device", "unauthorized"):
                return "connected", out
            self.adb.disconnect(endpoint, log=False)
            self._log("info", f"{endpoint} 的旧连接已失效（状态：{state or '未知'}），已清理")
            return "stale", out
        if kind == "connected":
            return "connected", out
        # 连接失败或超时后，adb 服务端可能残留该端点的离线记录，主动清理
        self.adb.disconnect(endpoint, log=False)
        return "failed", out

    def _manual_connect(self, address: str) -> None:
        had_port = ":" in (address or "")
        endpoint = normalize_endpoint(address)
        if not endpoint:
            self._set_status("error", "请输入车机 IP 地址，例如 192.168.137.10:5555")
            return
        self._set_status("info", f"正在连接 {endpoint}…")
        kind, out = self._connect_endpoint(endpoint, timeout=15)
        self._attempted[endpoint] = time.monotonic()
        if kind == "connected":
            self._log("ok", f"已连接 {endpoint}")
            self._cancel_port_scans()
            self._poll_devices(force_status=True)
        else:
            if kind == "stale":
                detail = "adb 中残留的离线连接，已清理；请确认车机屏幕显示的 IP 和端口"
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
            devices = []
            for device in all_devices:
                if not device["is_wireless"]:
                    continue
                if device["state"] == "offline":
                    serial = device["serial"]
                    if serial not in self._cleaned_offline:
                        self._cleaned_offline.add(serial)
                        self._log("info", f"清理离线设备记录：{serial}")
                    self.adb.disconnect(serial, log=False)
                    continue
                devices.append(device)
        if devices:
            self._mark_scan_found()
        elif self._scan_had_devices:
            # 已连接设备断开后开启新一轮 1 分钟扫描
            self._start_scan_round(time.monotonic())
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
                    f"热点已开启（SSID: {ssid}），已接入 {client_count} 台设备，正在扫描可用 ADB 端口…",
                )
            else:
                self._set_status("info", f"热点已开启（SSID: {ssid}），等待车机连接热点…")
        elif status.get("available") is False:
            error = status.get("error") or "不可用"
            self._set_status("error", f"热点未开启：{error}（可手动输入车机 IP 连接）")

    def _maybe_start_port_scan(self, ip: str, now: float) -> None:
        if ip in self._port_scan_running:
            return
        if now - self._port_scan_times.get(ip, 0.0) < PORT_SCAN_TTL:
            return
        self._port_scan_running.add(ip)
        generation = self._scan_generation
        cancel = threading.Event()
        self._scan_cancel = cancel
        self._log("info", f"开始后台扫描 {ip} 的可用 ADB 端口…")

        def report(port: int) -> None:
            if cancel.is_set() or generation != self._scan_generation:
                return
            self._log("info", f"在 {ip} 发现开放端口：{port}")
            self._queue.put(("endpoint", generation, f"{ip}:{port}"))

        def work() -> None:
            try:
                if not cancel.is_set() and probe_port(ip, ADB_PORT):
                    report(ADB_PORT)
                scan_open_ports(ip, stop_event=cancel, on_found=report)
            finally:
                if generation == self._scan_generation:
                    self._port_scan_running.discard(ip)
                    self._port_scan_times[ip] = time.monotonic()

        threading.Thread(target=work, daemon=True).start()

    def _scan_and_connect(self) -> None:
        if any(device.get("state") in ("device", "unauthorized") for device in self._last_devices):
            return
        hotspot_ips = [ip for ip in arp_hotspot_ips() if not ip.endswith(".1")]
        candidates: list[str] = []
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
        # 没有已知端口时，先在后台扫描可用 ADB 端口再连接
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
            kind, _ = self._connect_endpoint(endpoint)
            if kind == "connected":
                self._log("ok", f"已自动连接车机：{endpoint}")
                self._cancel_port_scans()
                self._next_poll = 0.0
                connected_any = True
                break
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
