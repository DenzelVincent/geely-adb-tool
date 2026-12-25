from __future__ import annotations

import os
import sys

if "--smoke-test" in sys.argv:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QT_LOGGING_RULES", "*.debug=false")


def run_smoke_checks(window, toggle_hotspot: bool = False) -> bool:
    from app import hotspot, paths

    lines: list[str] = []
    ok = True
    try:
        adb_ok = window.adb.available()
        ver = window.adb.run(["version"], timeout=10, log=False)
        lines.append(f"adb_path={window.adb.adb_path}")
        lines.append(f"adb_available={adb_ok}")
        lines.append(f"adb_version_ok={ver.ok}")
        ok = ok and adb_ok and ver.ok
    except Exception as exc:
        lines.append(f"adb_error={exc}")
        ok = False
    try:
        status = hotspot.get_status()
        lines.append(f"hotspot_available={status.get('available')}")
        lines.append(f"hotspot_state={status.get('state')}")
        lines.append(f"hotspot_ssid={status.get('ssid')}")
        if status.get("error"):
            lines.append(f"hotspot_error={status.get('error')}")
        ok = ok and bool(status.get("available"))
        if toggle_hotspot:
            was_on = status.get("state") == "on"
            start_ok, start_msg, start_status = hotspot.start_hotspot()
            lines.append(
                f"hotspot_start_ok={start_ok} msg={start_msg} state={start_status.get('state')} "
                f"password={start_status.get('password')} simple={start_status.get('simple_password')}"
            )
            stop_ok, stop_msg, stop_status = hotspot.stop_hotspot()
            lines.append(
                f"hotspot_stop_ok={stop_ok} msg={stop_msg} state={stop_status.get('state')} "
                f"password={stop_status.get('password')}"
            )
            ok = (
                ok
                and start_ok
                and stop_ok
                and start_status.get("state") == "on"
                and stop_status.get("state") == "off"
                and bool(start_status.get("simple_password"))
            )
            if was_on:
                hotspot.start_hotspot()
    except Exception as exc:
        lines.append(f"hotspot_error={exc}")
        ok = False
    lines.append(f"result={'OK' if ok else 'FAILED'}")
    text = "\n".join(lines)
    print(text)
    try:
        log_path = paths.app_data_dir() / "smoke.log"
        log_path.write_text(text, encoding="utf-8")
    except OSError:
        pass
    return ok


def main() -> int:
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    from app import APP_NAME, paths
    from app.ui.main_window import MainWindow

    smoke = "--smoke-test" in sys.argv
    try:
        paths.ensure_platform_tools()
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 9))
    app.setQuitOnLastWindowClosed(True)

    window = MainWindow(start_worker=not smoke)
    window.show()
    if smoke:
        ok = run_smoke_checks(window, toggle_hotspot="--smoke-toggle-hotspot" in sys.argv)
        window.close()
        app.processEvents()
        return 0 if ok else 1
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
