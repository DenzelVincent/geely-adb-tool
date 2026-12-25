import unittest
from datetime import datetime

from app import commands, discovery, parsers


class EngineeringCodeTests(unittest.TestCase):
    def test_padded_formulas(self):
        codes = commands.engineering_codes(datetime(2026, 12, 25, 11, 30))
        self.assertEqual(codes["plus10"], "#*222511")
        self.assertEqual(codes["plus5"], "#*172511")

    def test_midnight_and_noon_hour(self):
        midnight = commands.engineering_codes(datetime(2026, 12, 25, 0, 5))
        noon = commands.engineering_codes(datetime(2026, 12, 25, 12, 5))
        self.assertEqual(midnight["plus10"], "#*222500")
        self.assertEqual(noon["plus10"], "#*222512")

    def test_afternoon_12h(self):
        codes = commands.engineering_codes(datetime(2026, 9, 4, 18, 0))
        self.assertEqual(codes["hour12"], 6)
        self.assertEqual(codes["plus10"], "#*190406")
        self.assertEqual(codes["plus5"], "#*140406")
        self.assertEqual(codes["plus5_raw"], "#*1446")

    def test_next_hour(self):
        nxt = commands.next_hour_codes(datetime(2026, 12, 25, 11, 59))
        self.assertEqual(nxt["plus10"], "#*222512")
        self.assertEqual(commands.seconds_to_next_hour(datetime(2026, 12, 25, 11, 59, 30)), 30)


class DeviceParsingTests(unittest.TestCase):
    def test_parse_devices(self):
        text = """List of devices attached
ABC12345               device usb:1-1 product:test model:车机设备 device:test transport_id:1
192.168.137.9:5555     device product:x model:Car transport_id:2
XYZ                    unauthorized usb:1-2 transport_id:3
"""
        devices = parsers.parse_devices(text)
        self.assertEqual(len(devices), 3)
        self.assertFalse(devices[0]["is_wireless"])
        self.assertEqual(devices[0]["model"], "车机设备")
        self.assertTrue(devices[1]["is_wireless"])
        self.assertEqual(devices[2]["state"], "unauthorized")

    def test_props_size_ip(self):
        props = parsers.parse_props("[ro.product.model]: [Binyue]\n[ro.build.version.release]: [9]\n")
        self.assertEqual(props["ro.product.model"], "Binyue")
        self.assertEqual(parsers.parse_wm_size("Physical size: 1920x1080\nOverride size: 1280x720"), "1280x720（物理 1920x1080）")
        self.assertEqual(parsers.parse_wm_density("Physical density: 240\n"), "240 dpi")
        self.assertEqual(parsers.parse_meminfo("MemTotal:        2048000 kB\n"), "2.0 GB（2000 MB）")
        self.assertEqual(parsers.parse_meminfo("MemTotal:        2048000 kB\n"), "2.0 GB（2000 MB）")
        self.assertEqual(parsers.parse_ip_addresses("inet 192.168.137.20/24 brd 192.168.137.255 scope global wlan0"), ["192.168.137.20"])


class PackageParsingTests(unittest.TestCase):
    SAMPLE = """Packages:
  Package [com.geely.toolbox] (1a2b3c):
    userId=10086
    codePath=/data/app/com.geely.toolbox-abc/base.apk
    resourcePath=/data/app/com.geely.toolbox-abc/base.apk
    versionCode=12 minSdk=24 targetSdk=28
    versionName=1.2.0
    flags=[ HAS_CODE ALLOW_CLEAR_USER_DATA UPDATED_SYSTEM_APP ]
    firstInstallTime=2026-12-01 10:00:00
    lastUpdateTime=2026-12-20 11:30:00
    dataDir=/data/user/0/com.geely.toolbox
    requested permissions:
      android.permission.INTERNET
      android.permission.ACCESS_FINE_LOCATION
    install permissions:
      android.permission.INTERNET: granted=true
    runtime permissions:
      android.permission.ACCESS_FINE_LOCATION: granted=false, flags=[ USER_SENSITIVE_WHILE_IN_USE ]
    User 0: ceDataInode=1 installed=true hidden=false suspended=false stopped=false notLaunched=false enabled=0
  Package [com.android.settings] (ffffff):
    codePath=/system/priv-app/Settings/Settings.apk
    versionCode=9 minSdk=28 targetSdk=28
    versionName=9
    flags=[ SYSTEM HAS_CODE ]
    User 0: ceDataInode=2 installed=true enabled=2
"""

    def test_packages_dump(self):
        parsed = parsers.parse_packages_dump(self.SAMPLE)
        self.assertEqual(parsed["com.geely.toolbox"]["version_name"], "1.2.0")
        self.assertEqual(parsed["com.geely.toolbox"]["version_code"], 12)
        self.assertFalse(parsed["com.geely.toolbox"]["is_system"])
        self.assertTrue(parsed["com.android.settings"]["is_system"])
        self.assertEqual(parsed["com.android.settings"]["enabled"], 2)

    def test_package_detail_permissions(self):
        detail = parsers.parse_package_detail(self.SAMPLE, "com.geely.toolbox")
        self.assertEqual(detail["version_name"], "1.2.0")
        self.assertEqual(detail["target_sdk"], 28)
        self.assertEqual(detail["data_dir"], "/data/user/0/com.geely.toolbox")
        perms = {item["name"]: item["granted"] for item in detail["permissions"]}
        self.assertIs(perms["android.permission.INTERNET"], True)
        self.assertIs(perms["android.permission.ACCESS_FINE_LOCATION"], False)

    def test_package_list(self):
        self.assertEqual(parsers.parse_package_list("package:a.b\npackage:c.d\n"), ["a.b", "c.d"])


class FileParsingTests(unittest.TestCase):
    def test_file_list(self):
        text = """total 64
drwxrwx--x 2 root sdcard_rw 4096 2026-12-20 11:30 Download
-rw-rw---- 1 u0_a10 u0_a10 1234567 2026-12-21 09:05 GeelyToolbox.apk
lrwxrwxrwx 1 root root 12 2026-12-01 00:00 sdcard -> /storage/self/primary
"""
        entries = parsers.parse_file_list(text)
        self.assertEqual([e["name"] for e in entries], ["Download", "GeelyToolbox.apk", "sdcard"])
        self.assertEqual(entries[0]["kind"], "dir")
        self.assertEqual(entries[1]["size"], 1234567)
        self.assertEqual(entries[2]["target"], "/storage/self/primary")

    def test_paths(self):
        self.assertEqual(parsers.normalize_remote_path("/sdcard/Download/../Documents/"), "/sdcard/Documents")
        self.assertEqual(parsers.parent_remote_path("/sdcard/Download"), "/sdcard")
        self.assertEqual(parsers.parent_remote_path("/"), "/")
        self.assertEqual(parsers.format_size(1536), "1.5 KB")


class DiscoveryFilterTests(unittest.TestCase):
    def test_hotspot_host_range(self):
        self.assertTrue(discovery.is_valid_hotspot_host("192.168.137.2"))
        self.assertTrue(discovery.is_valid_hotspot_host("192.168.137.254"))
        self.assertFalse(discovery.is_valid_hotspot_host("192.168.137.0"))
        self.assertFalse(discovery.is_valid_hotspot_host("192.168.137.1"))
        self.assertFalse(discovery.is_valid_hotspot_host("192.168.137.255"))
        self.assertFalse(discovery.is_valid_hotspot_host("10.0.0.5"))

    def test_arp_filters_broadcast(self):
        text = """Interface: 192.168.137.1 --- 0x9
  Internet Address      Physical Address      Type
  192.168.137.1         00-11-22-33-44-55     dynamic
  192.168.137.20        11-22-33-44-55-66     dynamic
  192.168.137.255       ff-ff-ff-ff-ff-ff     static
  192.168.137.0         00-00-00-00-00-00     static
  192.168.137.10        66-55-44-33-22-11     dynamic
"""
        self.assertEqual(discovery.parse_arp_hotspot_ips(text), ["192.168.137.20", "192.168.137.10"])

    def test_scan_open_ports(self):
        import socket

        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        try:
            found = discovery.scan_open_ports(
                "127.0.0.1", port_start=port - 1, port_end=port + 1, workers=2, timeout=0.1
            )
            self.assertEqual(found, [port])
        finally:
            server.close()


class _FakeAdb:
    def __init__(self, devices, connect_output="", timed_out=False):
        self._devices = devices
        self.connect_output = connect_output
        self.timed_out = timed_out
        self.disconnected = []

    def connect(self, address, log=True, timeout=15):
        from app.adb import AdbResult

        return AdbResult(["connect", address], 0, self.connect_output, "", 0.01, timed_out=self.timed_out)

    def devices(self):
        return list(self._devices)

    def disconnect(self, address=None, log=True):
        from app.adb import AdbResult

        self.disconnected.append(address)
        return AdbResult(["disconnect"], 0, "", "", 0.01)


class ConnectResultTests(unittest.TestCase):
    ENDPOINT = "192.168.137.60:33151"

    def test_classify_output(self):
        self.assertEqual(discovery.classify_connect_result("connected to 192.168.137.60:34639"), "connected")
        self.assertEqual(discovery.classify_connect_result("already connected to 192.168.137.60:33151"), "already_connected")
        self.assertEqual(discovery.classify_connect_result("failed to connect to '192.168.137.60:33151': Connection refused"), "failed")
        self.assertEqual(discovery.classify_connect_result("", timed_out=True), "failed")

    def test_stale_already_connected_is_not_success(self):
        adb = _FakeAdb([{"serial": self.ENDPOINT, "state": "offline"}], connect_output=f"already connected to {self.ENDPOINT}")
        worker = discovery.ConnectionWorker(adb)
        generation = worker._scan_generation
        self.assertFalse(worker._connect_candidates([self.ENDPOINT], 100.0))
        self.assertEqual(adb.disconnected, [self.ENDPOINT])
        self.assertEqual(worker._scan_generation, generation)

    def test_online_already_connected_is_success(self):
        adb = _FakeAdb([{"serial": self.ENDPOINT, "state": "device"}], connect_output=f"already connected to {self.ENDPOINT}")
        worker = discovery.ConnectionWorker(adb)
        self.assertTrue(worker._connect_candidates([self.ENDPOINT], 100.0))
        self.assertEqual(adb.disconnected, [])

    def test_timeout_clears_stale_record(self):
        adb = _FakeAdb([], connect_output="", timed_out=True)
        worker = discovery.ConnectionWorker(adb)
        kind, _ = worker._connect_endpoint(self.ENDPOINT)
        self.assertEqual(kind, "failed")
        self.assertEqual(adb.disconnected, [self.ENDPOINT])

    def test_failed_connect_clears_stale_record(self):
        adb = _FakeAdb([], connect_output="failed to connect to '192.168.137.60:33151': Connection refused")
        worker = discovery.ConnectionWorker(adb)
        kind, _ = worker._connect_endpoint(self.ENDPOINT)
        self.assertEqual(kind, "failed")
        self.assertEqual(adb.disconnected, [self.ENDPOINT])

    def test_poll_cleans_offline_wireless_records(self):
        adb = _FakeAdb([{"serial": self.ENDPOINT, "state": "offline", "is_wireless": True}])
        worker = discovery.ConnectionWorker(adb, mode="wifi")
        worker._poll_devices()
        self.assertEqual(worker._last_devices, [])
        self.assertEqual(adb.disconnected, [self.ENDPOINT])

    def test_poll_keeps_online_wireless_records(self):
        device = {"serial": self.ENDPOINT, "state": "device", "is_wireless": True}
        adb = _FakeAdb([device])
        worker = discovery.ConnectionWorker(adb, mode="wifi")
        worker._poll_devices()
        self.assertEqual(worker._last_devices, [device])
        self.assertEqual(adb.disconnected, [])


class DeviceSelectionTests(unittest.TestCase):
    def test_connected_preferred_over_previous_offline(self):
        from app.ui.main_window import choose_selected_serial

        devices = [
            {"serial": "192.168.137.60:33151", "state": "offline"},
            {"serial": "192.168.137.60:34639", "state": "device"},
        ]
        self.assertEqual(choose_selected_serial(devices, "192.168.137.60:33151"), "192.168.137.60:34639")

    def test_keeps_previous_when_connected(self):
        from app.ui.main_window import choose_selected_serial

        devices = [{"serial": "a", "state": "device"}, {"serial": "b", "state": "device"}]
        self.assertEqual(choose_selected_serial(devices, "b"), "b")

    def test_keeps_previous_unauthorized_without_connected(self):
        from app.ui.main_window import choose_selected_serial

        devices = [{"serial": "a", "state": "unauthorized"}, {"serial": "b", "state": "offline"}]
        self.assertEqual(choose_selected_serial(devices, "b"), "b")

    def test_empty_devices(self):
        from app.ui.main_window import choose_selected_serial

        self.assertIsNone(choose_selected_serial([], "a"))


class ScanRoundTests(unittest.TestCase):
    def test_scan_round_times_out_after_one_minute(self):
        adb = _FakeAdb([])
        worker = discovery.ConnectionWorker(adb, mode="wired")
        events = []
        worker.rescan_required.connect(events.append)
        now = 100.0
        worker._start_scan_round(now)
        worker._check_scan_timeout(now + 59.0)
        self.assertFalse(worker._scan_timed_out)
        worker._check_scan_timeout(now + 61.0)
        self.assertTrue(worker._scan_timed_out)
        self.assertTrue(events[-1])
        worker._start_scan_round(now + 70.0)
        self.assertFalse(worker._scan_timed_out)
        self.assertFalse(events[-1])

    def test_scan_heartbeat_logs_every_three_seconds(self):
        worker = discovery.ConnectionWorker(_FakeAdb([]), mode="wired")
        logs = []
        worker.log_message.connect(lambda level, message: logs.append((level, message)))
        worker._start_scan_round(100.0)
        worker._maybe_log_scan_heartbeat(102.0)
        self.assertEqual(logs, [])
        worker._maybe_log_scan_heartbeat(103.0)
        self.assertEqual(len(logs), 1)
        self.assertIn("已用时 3 秒，剩余 57 秒", logs[0][1])
        worker._maybe_log_scan_heartbeat(104.0)
        self.assertEqual(len(logs), 1)
        worker._maybe_log_scan_heartbeat(106.0)
        self.assertEqual(len(logs), 2)
        worker._scan_had_devices = True
        worker._maybe_log_scan_heartbeat(109.0)
        self.assertEqual(len(logs), 2)

    def test_found_device_prevents_timeout_and_disconnect_restarts_round(self):
        import time

        device = {"serial": "USB123", "state": "device", "is_wireless": False}
        adb = _FakeAdb([device])
        worker = discovery.ConnectionWorker(adb, mode="wired")
        now = time.monotonic()
        worker._start_scan_round(now)
        worker._poll_devices()
        worker._check_scan_timeout(now + 120.0)
        self.assertFalse(worker._scan_timed_out)
        adb._devices = []
        worker._poll_devices()
        worker._check_scan_timeout(time.monotonic() + 59.0)
        self.assertFalse(worker._scan_timed_out)
        worker._check_scan_timeout(time.monotonic() + 61.0)
        self.assertTrue(worker._scan_timed_out)


class HotspotRecoveryTests(unittest.TestCase):
    OFF = {"available": True, "state": "off", "ssid": "", "password": "", "client_count": 0, "error": ""}
    ON = {
        "available": True,
        "state": "on",
        "ssid": "Geely-ADB-Tool",
        "password": "12345678",
        "client_count": 0,
        "error": "",
    }

    def test_refresh_restarts_turned_off_hotspot(self):
        from unittest import mock

        worker = discovery.ConnectionWorker(_FakeAdb([]), mode="wifi")
        worker._hotspot_status = self.ON
        with mock.patch.object(discovery.hotspot, "get_status", return_value=self.OFF), mock.patch.object(
            discovery.hotspot, "start_hotspot", return_value=(True, "热点已开启", self.ON)
        ) as start:
            worker._refresh_hotspot_status()
        start.assert_called_once()
        self.assertEqual(worker._hotspot_status.get("state"), "on")
        self.assertNotEqual(worker._last_status[0], "error")

    def test_timeout_status_preserved_after_hotspot_restart(self):
        from unittest import mock

        worker = discovery.ConnectionWorker(_FakeAdb([]), mode="wifi")
        worker._scan_timed_out = True
        worker._last_status = ("error", "1 分钟内未扫描到设备")
        with mock.patch.object(discovery.hotspot, "get_status", return_value=self.OFF), mock.patch.object(
            discovery.hotspot, "start_hotspot", return_value=(True, "热点已开启", self.ON)
        ):
            worker._refresh_hotspot_status()
        self.assertEqual(worker._last_status, ("error", "1 分钟内未扫描到设备"))
        self.assertEqual(worker._hotspot_status.get("state"), "on")


class DownloaderTests(unittest.TestCase):
    def _serve(self, body: bytes, status: int = 200) -> str:
        import http.server
        import threading

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if status == 200:
                    self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_address[1]}/GeelyToolbox.apk"

    def test_download_apk(self):
        import pathlib
        import tempfile

        from app import downloader

        body = b"PK\x03\x04" + b"x" * 1000
        url = self._serve(body)
        seen = []
        with tempfile.TemporaryDirectory() as tmp:
            dest = pathlib.Path(tmp) / "GeelyToolbox.apk"
            path = downloader.download_file(url, dest, progress=lambda done, total: seen.append((done, total)))
            self.assertEqual(path, dest)
            self.assertEqual(dest.read_bytes(), body)
            self.assertTrue(seen and seen[-1][0] == len(body) and seen[-1][1] == len(body))
            self.assertFalse(dest.with_name(dest.name + ".part").exists())

    def test_reject_non_apk(self):
        import pathlib
        import tempfile

        from app import downloader

        url = self._serve(b"<html>not apk</html>")
        with tempfile.TemporaryDirectory() as tmp:
            dest = pathlib.Path(tmp) / "bad.apk"
            with self.assertRaises(RuntimeError):
                downloader.download_file(url, dest)
            self.assertFalse(dest.exists())
            self.assertFalse(dest.with_name(dest.name + ".part").exists())

    def test_http_error_cleanup(self):
        import pathlib
        import tempfile

        from app import downloader

        url = self._serve(b"not found", status=404)
        with tempfile.TemporaryDirectory() as tmp:
            dest = pathlib.Path(tmp) / "missing.apk"
            with self.assertRaises(Exception):
                downloader.download_file(url, dest)
            self.assertFalse(dest.exists())
            self.assertFalse(dest.with_name(dest.name + ".part").exists())


class PortablePathsTests(unittest.TestCase):
    def test_env_override(self):
        import os
        import pathlib
        import tempfile
        from unittest import mock

        from app import paths

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"GEELY_ADB_DATA_DIR": tmp}):
                self.assertEqual(paths.app_data_dir().resolve(), pathlib.Path(tmp).resolve())
                self.assertEqual(paths.exports_dir("apk").resolve(), (pathlib.Path(tmp) / "exports" / "apk").resolve())

    def test_frozen_uses_sibling_adb_tool(self):
        import os
        import pathlib
        import tempfile
        from unittest import mock

        from app import paths

        with tempfile.TemporaryDirectory() as tmp:
            exe = pathlib.Path(tmp) / "GeelyAdbTool.exe"
            exe.write_bytes(b"")
            env = {key: value for key, value in os.environ.items() if key != "GEELY_ADB_DATA_DIR"}
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(
                paths, "is_frozen", return_value=True
            ), mock.patch.object(paths.sys, "executable", str(exe)):
                self.assertEqual(paths.app_data_dir().resolve(), (pathlib.Path(tmp) / "adb_tool").resolve())

    def test_unwritable_portable_falls_back_to_new_name(self):
        import os
        import pathlib
        import tempfile
        from unittest import mock

        from app import paths

        with tempfile.TemporaryDirectory() as tmp:
            exe = pathlib.Path(tmp) / "GeelyAdbTool.exe"
            exe.write_bytes(b"")
            fallback = pathlib.Path(tmp) / "localappdata"
            env = {
                key: value
                for key, value in os.environ.items()
                if key not in ("GEELY_ADB_DATA_DIR", "LOCALAPPDATA")
            }
            env["LOCALAPPDATA"] = str(fallback)
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(
                paths, "is_frozen", return_value=True
            ), mock.patch.object(paths.sys, "executable", str(exe)), mock.patch.object(
                paths, "_ensure_writable_dir", return_value=False
            ):
                self.assertEqual(paths.app_data_dir().resolve(), (fallback / "GeelyAdbTool").resolve())

    def test_adb_env_uses_portable_dirs(self):
        import pathlib
        import tempfile
        from unittest import mock

        from app import adb, paths

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            paths, "app_data_dir", return_value=pathlib.Path(tmp)
        ):
            env = adb.AdbClient._build_env()
            self.assertEqual(env["ANDROID_USER_HOME"], str(pathlib.Path(tmp) / ".android"))
            self.assertEqual(env["TMP"], str(pathlib.Path(tmp) / "tmp"))
            self.assertEqual(env["TEMP"], str(pathlib.Path(tmp) / "tmp"))


class AppSortTests(unittest.TestCase):
    def test_third_party_first_then_system(self):
        from app.ui.pages.apps_page import sort_apps

        apps = [
            {"package": "com.a.system", "is_system": True, "label": "系统A"},
            {"package": "com.z.third", "is_system": False, "label": "Zeta"},
            {"package": "com.b.third", "is_system": False, "label": ""},
            {"package": "com.c.system", "is_system": True, "label": ""},
            {"package": "com.a.third", "is_system": False, "label": "alpha"},
        ]
        ordered = [app["package"] for app in sort_apps(apps)]
        self.assertEqual(
            ordered,
            ["com.a.third", "com.b.third", "com.z.third", "com.a.system", "com.c.system"],
        )


class InstallResultTests(unittest.TestCase):
    def test_success(self):
        self.assertEqual(commands.parse_install_result("Performing Streamed Install\nSuccess\n"), (True, "安装成功"))

    def test_failure(self):
        ok, message = commands.parse_install_result("Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE]")
        self.assertFalse(ok)
        self.assertIn("签名不同", message)

    def test_missing_split(self):
        ok, message = commands.parse_install_result("Failure [INSTALL_FAILED_MISSING_SPLIT]")
        self.assertFalse(ok)
        self.assertIn("split", message.lower())


if __name__ == "__main__":
    unittest.main()
