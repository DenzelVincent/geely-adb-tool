from __future__ import annotations

import struct
from typing import Any

from . import parsers

CHUNK_STRING_POOL = 0x0001
CHUNK_TABLE = 0x0002
CHUNK_XML = 0x0003
CHUNK_XML_RESOURCE_MAP = 0x0180
CHUNK_XML_START_ELEMENT = 0x0102
CHUNK_TABLE_PACKAGE = 0x0200
CHUNK_TABLE_TYPE = 0x0201

TYPE_REFERENCE = 0x01
TYPE_STRING = 0x03
TYPE_DYNAMIC_REFERENCE = 0x07

ANDROID_ATTR_LABEL = 0x01010001


def _decode_len8(data: bytes, pos: int) -> tuple[int, int]:
    first = data[pos]
    if first & 0x80:
        return ((first & 0x7F) << 8) | data[pos + 1], pos + 2
    return first, pos + 1


def parse_string_pool(data: bytes, offset: int) -> tuple[list[str], int]:
    ctype, header_size, chunk_size = struct.unpack_from("<HHI", data, offset)
    if ctype != CHUNK_STRING_POOL:
        raise ValueError("not a string pool")
    string_count, _style_count, flags, strings_start, _styles_start = struct.unpack_from("<IIIII", data, offset + 8)
    offsets = struct.unpack_from(f"<{string_count}I", data, offset + header_size)
    utf8 = bool(flags & 0x100)
    base = offset + strings_start
    strings: list[str] = []
    for rel in offsets:
        pos = base + rel
        try:
            if utf8:
                _, pos = _decode_len8(data, pos)
                byte_len, pos = _decode_len8(data, pos)
                strings.append(data[pos : pos + byte_len].decode("utf-8", errors="replace"))
            else:
                length = struct.unpack_from("<H", data, pos)[0]
                pos += 2
                if length & 0x8000:
                    low = struct.unpack_from("<H", data, pos)[0]
                    pos += 2
                    length = ((length & 0x7FFF) << 16) | low
                strings.append(data[pos : pos + length * 2].decode("utf-16-le", errors="replace"))
        except Exception:
            strings.append("")
    return strings, chunk_size


def parse_manifest_labels(data: bytes) -> tuple[str | None, int | None, str | None, int | None]:
    """返回 (application 字面量, application 资源 ID, activity 字面量, activity 资源 ID)。"""
    ctype, header_size, _size = struct.unpack_from("<HHI", data, 0)
    if ctype != CHUNK_XML:
        raise ValueError("invalid AndroidManifest.xml")
    strings: list[str] = []
    res_ids: list[int] = []
    app_literal: str | None = None
    app_ref: int | None = None
    act_literal: str | None = None
    act_ref: int | None = None
    pos = header_size
    while pos + 8 <= len(data):
        ctype, ch_size, ch_size_total = struct.unpack_from("<HHI", data, pos)
        if ch_size_total < 8:
            break
        try:
            if ctype == CHUNK_STRING_POOL:
                strings, _ = parse_string_pool(data, pos)
            elif ctype == CHUNK_XML_RESOURCE_MAP:
                count = (ch_size_total - ch_size) // 4
                res_ids = list(struct.unpack_from(f"<{count}I", data, pos + ch_size))
            elif ctype == CHUNK_XML_START_ELEMENT:
                ext = pos + ch_size
                _ns, name_idx = struct.unpack_from("<II", data, ext)
                name = strings[name_idx] if name_idx < len(strings) else ""
                if name in ("application", "activity", "activity-alias"):
                    attr_start, attr_size, attr_count = struct.unpack_from("<HHH", data, ext + 8)
                    attr_base = ext + attr_start
                    literal: str | None = None
                    ref: int | None = None
                    for index in range(attr_count):
                        apos = attr_base + index * attr_size
                        _a_ns, a_name, a_raw = struct.unpack_from("<III", data, apos)
                        _v_size, _v_res0, v_type, v_data = struct.unpack_from("<HBBI", data, apos + 12)
                        aname = strings[a_name] if a_name < len(strings) else ""
                        is_label = (a_name < len(res_ids) and res_ids[a_name] == ANDROID_ATTR_LABEL) or aname == "label"
                        if not is_label:
                            continue
                        if a_raw != 0xFFFFFFFF and a_raw < len(strings):
                            literal = strings[a_raw]
                        elif v_type == TYPE_STRING and v_data < len(strings):
                            literal = strings[v_data]
                        elif v_type == TYPE_REFERENCE:
                            ref = v_data
                    if name == "application" and app_literal is None and app_ref is None:
                        app_literal, app_ref = literal, ref
                    elif name in ("activity", "activity-alias") and act_literal is None and act_ref is None:
                        act_literal, act_ref = literal, ref
        except Exception:
            pass
        pos += ch_size_total
    return app_literal, app_ref, act_literal, act_ref


def _config_score(lang: bytes, country: bytes) -> int:
    lang_s = lang.rstrip(b"\x00").decode("ascii", errors="ignore").lower()
    country_s = country.rstrip(b"\x00").decode("ascii", errors="ignore").lower()
    if not lang_s:
        return 100
    if lang_s == "zh":
        return 350 if country_s in ("", "cn", "hans") else 320
    if lang_s.startswith("zh"):
        return 300
    return 10


class ArscTable:
    def __init__(self, data: bytes):
        self.data = data
        self.global_strings: list[str] = []
        self.packages: list[dict[str, Any]] = []
        self._parse()

    def _parse(self) -> None:
        ctype, header_size, table_size = struct.unpack_from("<HHI", self.data, 0)
        if ctype != CHUNK_TABLE:
            raise ValueError("invalid resources.arsc")
        pos = header_size
        end = min(table_size, len(self.data))
        while pos + 8 <= end:
            ctype, ch_size, ch_total = struct.unpack_from("<HHI", self.data, pos)
            if ch_total < 8:
                break
            if ctype == CHUNK_STRING_POOL and not self.global_strings:
                self.global_strings, _ = parse_string_pool(self.data, pos)
            elif ctype == CHUNK_TABLE_PACKAGE:
                self.packages.append(self._parse_package(pos, ch_size, ch_total))
            pos += ch_total

    def _parse_package(self, offset: int, header_size: int, size: int) -> dict[str, Any]:
        pkg_id = struct.unpack_from("<I", self.data, offset + 8)[0]
        chunks: list[dict[str, Any]] = []
        pos = offset + header_size
        end = offset + size
        while pos + 8 <= end:
            ctype, ch_size, ch_total = struct.unpack_from("<HHI", self.data, pos)
            if ch_total < 8:
                break
            if ctype == CHUNK_TABLE_TYPE:
                try:
                    type_id = self.data[pos + 8]
                    entry_count = struct.unpack_from("<I", self.data, pos + 12)[0]
                    entries_start = struct.unpack_from("<I", self.data, pos + 16)[0]
                    config_size = struct.unpack_from("<I", self.data, pos + 20)[0]
                    lang = self.data[pos + 28 : pos + 30] if config_size >= 12 else b""
                    country = self.data[pos + 30 : pos + 32] if config_size >= 12 else b""
                    chunks.append(
                        {
                            "type_id": type_id,
                            "offset": pos,
                            "header_size": ch_size,
                            "entry_count": entry_count,
                            "entries_start": entries_start,
                            "score": _config_score(lang, country),
                        }
                    )
                except Exception:
                    pass
            pos += ch_total
        return {"id": pkg_id, "chunks": chunks}

    def _value_to_string(self, value_type: int, value_data: int, state: dict[str, Any], depth: int) -> str | None:
        if value_type == TYPE_STRING:
            if 0 <= value_data < len(self.global_strings):
                return self.global_strings[value_data]
            return None
        if value_type in (TYPE_REFERENCE, TYPE_DYNAMIC_REFERENCE) and depth < 6:
            return self.resolve(value_data, state, depth + 1)
        return None

    def resolve(self, res_id: int, state: dict[str, Any] | None = None, depth: int = 0) -> str | None:
        if state is None:
            state = {"visited": set()}
        if res_id in state["visited"] or depth > 6:
            return None
        state["visited"].add(res_id)
        pkg_id = (res_id >> 24) & 0xFF
        type_id = (res_id >> 16) & 0xFF
        entry_index = res_id & 0xFFFF
        package = next((p for p in self.packages if p["id"] == pkg_id), None)
        if package is None and self.packages:
            package = self.packages[0]
        if package is None:
            return None
        candidates: list[tuple[int, str]] = []
        for chunk in package["chunks"]:
            if chunk["type_id"] != type_id or entry_index >= chunk["entry_count"]:
                continue
            try:
                offsets_pos = chunk["offset"] + chunk["header_size"]
                entry_rel = struct.unpack_from("<I", self.data, offsets_pos + entry_index * 4)[0]
                if entry_rel == 0xFFFFFFFF:
                    continue
                entry_pos = chunk["offset"] + chunk["entries_start"] + entry_rel
                value = self._read_entry_value(entry_pos)
                if value is None:
                    continue
                value_type, value_data = value
                text = self._value_to_string(value_type, value_data, state, depth)
                if text:
                    candidates.append((chunk["score"], text))
            except Exception:
                continue
        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]

    def _read_entry_value(self, entry_pos: int) -> tuple[int, int] | None:
        size, flags, _key = struct.unpack_from("<HHI", self.data, entry_pos)
        if flags & 0x0008:  # 紧凑条目：key(2) + type(1) + data(1)
            value_type = self.data[entry_pos + 6]
            value_data = self.data[entry_pos + 7]
            return value_type, value_data
        if flags & 0x0001:  # 复杂条目（bag）
            return None
        if size < 8:
            return None
        value_pos = entry_pos + size
        _v_size, _v_res0, value_type, value_data = struct.unpack_from("<HBBI", self.data, value_pos)
        return value_type, value_data

    def resolve_any(self, res_id: int) -> str | None:
        return self.resolve(res_id)


def resolve_label_bytes(manifest: bytes, arsc: bytes) -> str | None:
    app_literal, app_ref, act_literal, act_ref = parse_manifest_labels(manifest)
    if app_literal:
        return app_literal.strip() or None
    table = ArscTable(arsc) if arsc else None
    if table is not None:
        for ref in (app_ref, act_ref):
            if ref:
                text = table.resolve_any(ref)
                if text and text.strip():
                    return text.strip()
    if act_literal:
        return act_literal.strip() or None
    return None


def apk_path_from_code_path(code_path: str) -> str:
    code_path = (code_path or "").strip()
    if not code_path:
        return ""
    if code_path.lower().endswith(".apk"):
        return code_path
    return code_path.rstrip("/") + "/base.apk"


def resolve_label(adb: Any, serial: str, apk_path: str, timeout: float = 25) -> str | None:
    if not apk_path:
        return None
    quote = parsers.shell_quote(apk_path)
    code, manifest, _err, _dur = adb.exec_out_bytes(
        ["sh", "-c", f"unzip -p {quote} AndroidManifest.xml"],
        serial=serial,
        timeout=timeout,
        log=False,
    )
    if code != 0 or not manifest:
        return None
    code, arsc, _err, _dur = adb.exec_out_bytes(
        ["sh", "-c", f"unzip -p {quote} resources.arsc"],
        serial=serial,
        timeout=timeout,
        log=False,
    )
    if code != 0:
        arsc = b""
    try:
        return resolve_label_bytes(manifest, arsc)
    except Exception:
        return None
