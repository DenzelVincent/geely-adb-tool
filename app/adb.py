from __future__ import annotations

import os
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from . import parsers, paths

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

LogFn = Callable[[str, str], None]


def _decode(data: bytes | str | None) -> str:
    if data is None:
        return ""
    if isinstance(data, str):
        return data
    return data.decode("utf-8", errors="replace")


def _display_cmd(cmd: list[str]) -> str:
    parts: list[str] = []
    for index, arg in enumerate(cmd):
        if index == 0:
            parts.append("adb")
            continue
        if arg and (" " in arg or "\t" in arg or '"' in arg):
            parts.append('"' + arg.replace('"', '\\"') + '"')
        else:
            parts.append(arg)
    return " ".join(parts)


@dataclass
class AdbResult:
    args: list[str]
    returncode: int
    stdout: str
    stderr: str
    duration: float
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    @property
    def output(self) -> str:
        out = parsers.clean_output(self.stdout).strip()
        err = parsers.clean_output(self.stderr).strip()
        if out and err:
            return out + "\n" + err
        return out or err


class AdbClient:
    def __init__(self, log: LogFn | None = None):
        self._log: LogFn = log or (lambda level, message: None)
        try:
            self._adb = str(paths.adb_path())
        except Exception:
            self._adb = "adb"
        self._env = self._build_env()

    @staticmethod
    def _build_env() -> dict[str, str]:
        env = os.environ.copy()
        try:
            data_dir = paths.app_data_dir()
            android_home = data_dir / ".android"
            android_home.mkdir(parents=True, exist_ok=True)
            tmp_dir = data_dir / "tmp"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            env["ANDROID_USER_HOME"] = str(android_home)
            env["TMP"] = str(tmp_dir)
            env["TEMP"] = str(tmp_dir)
        except OSError:
            pass
        return env

    @property
    def adb_path(self) -> str:
        return self._adb

    def available(self) -> bool:
        return os.path.isfile(self._adb)

    def _base(self, serial: str | None) -> list[str]:
        return [self._adb] + (["-s", serial] if serial else [])

    def _log_result(self, res: AdbResult, log_cmd: bool) -> None:
        if not log_cmd:
            return
        text = res.output
        if text:
            for line in text.splitlines():
                self._log("out", line)
        if res.timed_out:
            self._log("err", "命令执行超时")
        elif res.returncode != 0:
            self._log("err", f"命令失败，退出码 {res.returncode}（耗时 {res.duration:.2f}s）")
        else:
            self._log("ok", f"完成（耗时 {res.duration:.2f}s）")

    def run(
        self,
        args: list[str],
        serial: str | None = None,
        timeout: float = 20,
        log: bool = True,
    ) -> AdbResult:
        cmd = self._base(serial) + list(args)
        if log:
            self._log("cmd", _display_cmd(cmd))
        start = time.perf_counter()
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                creationflags=CREATE_NO_WINDOW,
                env=self._env,
            )
            duration = time.perf_counter() - start
            res = AdbResult(
                args=list(args),
                returncode=proc.returncode,
                stdout=_decode(proc.stdout),
                stderr=_decode(proc.stderr),
                duration=duration,
            )
        except subprocess.TimeoutExpired as exc:
            duration = time.perf_counter() - start
            res = AdbResult(
                args=list(args),
                returncode=-1,
                stdout=_decode(exc.stdout),
                stderr=_decode(exc.stderr),
                duration=duration,
                timed_out=True,
            )
        except OSError as exc:
            duration = time.perf_counter() - start
            res = AdbResult(
                args=list(args),
                returncode=127,
                stdout="",
                stderr=f"无法启动 adb：{exc}",
                duration=duration,
            )
        self._log_result(res, log)
        return res

    def run_stream(
        self,
        args: list[str],
        serial: str | None = None,
        timeout: float | None = 300,
        on_line: Callable[[str], None] | None = None,
        log: bool = True,
    ) -> AdbResult:
        cmd = self._base(serial) + list(args)
        if log:
            self._log("cmd", _display_cmd(cmd))
        start = time.perf_counter()
        lines: list[str] = []
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
                env=self._env,
            )
        except OSError as exc:
            duration = time.perf_counter() - start
            res = AdbResult(list(args), 127, "", f"无法启动 adb：{exc}", duration)
            self._log_result(res, log)
            return res

        timed_out = {"value": False}

        def _kill() -> None:
            timed_out["value"] = True
            try:
                proc.kill()
            except OSError:
                pass

        timer = threading.Timer(timeout, _kill) if timeout else None
        if timer:
            timer.daemon = True
            timer.start()
        try:
            assert proc.stdout is not None
            while True:
                raw = proc.stdout.readline()
                if not raw:
                    break
                line = parsers.clean_output(_decode(raw)).rstrip("\n")
                lines.append(line)
                if log and line.strip():
                    self._log("out", line)
                if on_line:
                    on_line(line)
            proc.wait()
        finally:
            if timer:
                timer.cancel()
            if proc.stdout:
                proc.stdout.close()
        duration = time.perf_counter() - start
        res = AdbResult(
            args=list(args),
            returncode=proc.returncode if proc.returncode is not None else -1,
            stdout="\n".join(lines),
            stderr="",
            duration=duration,
            timed_out=timed_out["value"],
        )
        if log:
            if res.timed_out:
                self._log("err", "命令执行超时")
            elif res.returncode != 0:
                self._log("err", f"命令失败，退出码 {res.returncode}（耗时 {res.duration:.2f}s）")
            else:
                self._log("ok", f"完成（耗时 {res.duration:.2f}s）")
        return res

    def exec_out_bytes(
        self,
        args: list[str],
        serial: str | None = None,
        timeout: float = 30,
        log: bool = True,
    ) -> tuple[int, bytes, str, float]:
        cmd = self._base(serial) + ["exec-out"] + list(args)
        if log:
            self._log("cmd", _display_cmd(cmd))
        start = time.perf_counter()
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                creationflags=CREATE_NO_WINDOW,
                env=self._env,
            )
            duration = time.perf_counter() - start
            err = _decode(proc.stderr)
            if log:
                if proc.returncode == 0:
                    self._log("ok", f"完成（耗时 {duration:.2f}s，输出 {len(proc.stdout)} 字节）")
                else:
                    if err:
                        self._log("err", err.strip())
                    self._log("err", f"命令失败，退出码 {proc.returncode}")
            return proc.returncode, proc.stdout, err, duration
        except subprocess.TimeoutExpired:
            duration = time.perf_counter() - start
            if log:
                self._log("err", "命令执行超时")
            return -1, b"", "命令执行超时", duration
        except OSError as exc:
            duration = time.perf_counter() - start
            if log:
                self._log("err", f"无法启动 adb：{exc}")
            return 127, b"", str(exc), duration

    def devices(self) -> list[dict[str, Any]]:
        res = self.run(["devices", "-l"], timeout=8, log=False)
        if not res.ok:
            return []
        return parsers.parse_devices(res.stdout)

    def connect(self, address: str, log: bool = True, timeout: float = 15) -> AdbResult:
        return self.run(["connect", address], timeout=timeout, log=log)

    def disconnect(self, address: str | None = None, log: bool = True) -> AdbResult:
        args = ["disconnect"] + ([address] if address else [])
        return self.run(args, timeout=10, log=log)

    def kill_server(self, log: bool = False) -> AdbResult:
        return self.run(["kill-server"], timeout=10, log=log)

    def start_server(self, log: bool = False) -> AdbResult:
        return self.run(["start-server"], timeout=15, log=log)
