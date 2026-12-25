from __future__ import annotations

import re
from typing import Any

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def clean_output(text: str) -> str:
    return _ANSI_RE.sub("", text or "").replace("\r\n", "\n").replace("\r", "\n")


def parse_devices(text: str) -> list[dict[str, Any]]:
    devices: list[dict[str, Any]] = []
    for raw in clean_output(text).splitlines():
        line = raw.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        if state not in {
            "device",
            "unauthorized",
            "offline",
            "recovery",
            "sideload",
            "bootloader",
            "authorizing",
            "connecting",
        }:
            continue
        extras: dict[str, str] = {}
        for token in parts[2:]:
            if ":" in token:
                key, value = token.split(":", 1)
                extras[key] = value
        wireless = ":" in serial or serial.startswith("adb-") or "._adb" in serial
        devices.append(
            {
                "serial": serial,
                "state": state,
                "model": extras.get("model", ""),
                "device": extras.get("device", ""),
                "product": extras.get("product", ""),
                "transport_id": extras.get("transport_id", ""),
                "is_wireless": wireless,
            }
        )
    return devices


def parse_props(text: str) -> dict[str, str]:
    props: dict[str, str] = {}
    for line in clean_output(text).splitlines():
        match = re.match(r"^\[([^\]]+)\]:\s*\[(.*)\]\s*$", line.strip())
        if match:
            props[match.group(1)] = match.group(2)
    return props


def parse_wm_size(text: str) -> str:
    text = clean_output(text)
    physical = re.search(r"Physical size:\s*(\d+x\d+)", text)
    override = re.search(r"Override size:\s*(\d+x\d+)", text)
    if physical and override and physical.group(1) != override.group(1):
        return f"{override.group(1)}（物理 {physical.group(1)}）"
    if physical:
        return physical.group(1)
    if override:
        return override.group(1)
    return ""


def parse_wm_density(text: str) -> str:
    match = re.search(r"(?:Physical density|Override density):\s*(\d+)", clean_output(text))
    return f"{match.group(1)} dpi" if match else ""


def parse_meminfo(text: str) -> str:
    match = re.search(r"MemTotal:\s+(\d+)\s+kB", text)
    if not match:
        return ""
    kb = int(match.group(1))
    return f"{kb / 1024 / 1024:.1f} GB（{kb / 1024:.0f} MB）"


def parse_df(text: str) -> dict[str, str]:
    lines = [line.strip() for line in clean_output(text).splitlines() if line.strip()]
    if len(lines) < 2:
        return {}
    row = lines[-1].split()
    if len(row) >= 6:
        return {"filesystem": row[0], "size": row[1], "used": row[2], "avail": row[3], "use": row[4], "mount": row[5]}
    return {}


def parse_ip_addresses(text: str) -> list[str]:
    text = clean_output(text)
    found: list[str] = []
    for match in re.finditer(r"inet\s+(?:addr:)?(\d+\.\d+\.\d+\.\d+)", text):
        ip = match.group(1)
        if ip.startswith("127.") or ip in found:
            continue
        found.append(ip)
    return found


def parse_package_list(text: str) -> list[str]:
    packages: list[str] = []
    for line in clean_output(text).splitlines():
        line = line.strip()
        if line.startswith("package:"):
            packages.append(line[len("package:") :].strip())
    return packages


def _split_package_blocks(text: str) -> list[tuple[str, str]]:
    parts = re.split(r"(?m)^\s*Package \[([^\]]+)\] \([^)]*\):\s*$", text)
    blocks: list[tuple[str, str]] = []
    for index in range(1, len(parts) - 1, 2):
        blocks.append((parts[index].strip(), parts[index + 1]))
    return blocks


def _parse_enabled(block: str) -> int:
    match = re.search(r"User 0:[^\n]*?\benabled=(\d+)", block)
    if match:
        return int(match.group(1))
    match = re.search(r"\benabled=(\d+)", block)
    return int(match.group(1)) if match else 0


def _parse_block(package: str, block: str) -> dict[str, Any]:
    version_code = 0
    min_sdk = 0
    target_sdk = 0
    match = re.search(r"versionCode=(\d+)\s+minSdk=(\d+)\s+targetSdk=(\d+)", block)
    if match:
        version_code, min_sdk, target_sdk = int(match.group(1)), int(match.group(2)), int(match.group(3))
    else:
        match = re.search(r"versionCode=(\d+)", block)
        if match:
            version_code = int(match.group(1))
        match = re.search(r"targetSdk(?:Version)?=(\d+)", block)
        if match:
            target_sdk = int(match.group(1))
        match = re.search(r"minSdk(?:Version)?=(\d+)", block)
        if match:
            min_sdk = int(match.group(1))

    version_name_match = re.search(r"versionName=(\S+)", block)
    first_install = re.search(r"firstInstallTime=(.+)", block)
    last_update = re.search(r"lastUpdateTime=(.+)", block)
    data_dir = re.search(r"dataDir=(\S+)", block)
    code_path = re.search(r"codePath=(\S+)", block)
    flags_match = re.search(r"flags=\[([^\]]*)\]", block)
    flags = [flag.strip() for flag in flags_match.group(1).split()] if flags_match else []
    enabled = _parse_enabled(block)
    system = "SYSTEM" in flags or bool(
        code_path and re.match(r"^/(system|vendor|product|system_ext|odm)/", code_path.group(1))
    )
    return {
        "package": package,
        "version_name": version_name_match.group(1).strip() if version_name_match else "",
        "version_code": version_code,
        "min_sdk": min_sdk,
        "target_sdk": target_sdk,
        "first_install_time": first_install.group(1).strip() if first_install else "",
        "last_update_time": last_update.group(1).strip() if last_update else "",
        "data_dir": data_dir.group(1).strip() if data_dir else "",
        "code_path": code_path.group(1).strip() if code_path else "",
        "flags": flags,
        "enabled": enabled,
        "is_system": system,
        "updated_system_app": "UPDATED_SYSTEM_APP" in flags,
    }


def parse_packages_dump(text: str) -> dict[str, dict[str, Any]]:
    text = clean_output(text)
    result: dict[str, dict[str, Any]] = {}
    for package, block in _split_package_blocks(text):
        parsed = _parse_block(package, block)
        previous = result.get(package)
        if previous is None or parsed["version_code"] or len(parsed["flags"]) > len(previous["flags"]):
            result[package] = parsed
    return result


def parse_enabled_label(enabled: int) -> str:
    return {0: "默认启用", 1: "已启用", 2: "已停用", 3: "已停用（用户）", 4: "已停用（未使用）"}.get(
        enabled, "未知"
    )


def parse_package_detail(text: str, package: str) -> dict[str, Any]:
    text = clean_output(text)
    block = ""
    for pkg, content in _split_package_blocks(text):
        if pkg == package:
            block = content
            break
    if not block:
        block = text

    info = _parse_block(package, block)
    info["permissions"] = _parse_permissions(block)
    return info


def _parse_permissions(block: str) -> list[dict[str, Any]]:
    requested: list[str] = []
    granted_map: dict[str, bool] = {}
    kind_map: dict[str, str] = {}

    section = ""
    for raw in block.splitlines():
        stripped = raw.strip()
        lowered = stripped.lower()
        if lowered.startswith("requested permissions:"):
            section = "requested"
            continue
        if lowered.startswith("install permissions:"):
            section = "install"
            continue
        if lowered.startswith("runtime permissions:"):
            section = "runtime"
            continue
        if not stripped:
            section = ""
            continue
        if section and stripped.endswith(":") and not stripped.startswith("android."):
            section = ""
            continue
        if section == "requested":
            match = re.match(r"^([A-Za-z][\w.]*)$", stripped)
            if match:
                requested.append(match.group(1))
        elif section in ("install", "runtime"):
            match = re.match(r"^([A-Za-z][\w.]*):\s*granted=(true|false)", stripped)
            if match:
                name = match.group(1)
                granted_map[name] = match.group(2) == "true"
                kind_map[name] = section

    names: list[str] = []
    for name in requested + list(granted_map.keys()):
        if name not in names:
            names.append(name)
    permissions: list[dict[str, Any]] = []
    for name in names:
        granted = granted_map.get(name)
        permissions.append(
            {
                "name": name,
                "granted": granted,
                "kind": kind_map.get(name, "requested"),
            }
        )
    return permissions


_LS_RE = re.compile(
    r"^(?P<perm>[dl\-][rwxsStT\-]{9}[.+@]?)\s+\d+\s+\S+\s+\S+\s+(?P<size>\d+)\s+"
    r"(?P<date>\d{4}-\d{2}-\d{2})\s+(?P<time>\d{2}:\d{2})\s+(?P<name>.+)$"
)


def parse_file_list(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for raw in clean_output(text).splitlines():
        line = raw.rstrip()
        match = _LS_RE.match(line)
        if not match:
            continue
        name = match.group("name")
        target = ""
        if " -> " in name:
            name, target = name.split(" -> ", 1)
        if name in (".", ".."):
            continue
        perm = match.group("perm")
        if perm.startswith("d"):
            kind = "dir"
        elif perm.startswith("l"):
            kind = "link"
        else:
            kind = "file"
        entries.append(
            {
                "name": name,
                "kind": kind,
                "size": int(match.group("size")),
                "date": match.group("date"),
                "time": match.group("time"),
                "perm": perm,
                "target": target,
            }
        )
    entries.sort(key=lambda item: (0 if item["kind"] == "dir" else 1, item["name"].lower()))
    return entries


def parse_du_size(text: str) -> str:
    line = clean_output(text).strip().splitlines()
    if not line:
        return ""
    parts = line[0].split()
    return parts[0] if parts else ""


def format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def shell_quote(value: str) -> str:
    return "'" + str(value).replace("'", "'\\''") + "'"


def normalize_remote_path(path: str) -> str:
    path = (path or "/sdcard").strip()
    if not path.startswith("/"):
        path = "/" + path
    parts: list[str] = []
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
            continue
        parts.append(part)
    return "/" + "/".join(parts)


def parent_remote_path(path: str) -> str:
    normalized = normalize_remote_path(path)
    if normalized == "/":
        return "/"
    parent = "/".join(normalized.split("/")[:-1])
    return parent or "/"
