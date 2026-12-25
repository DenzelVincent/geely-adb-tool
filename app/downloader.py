from __future__ import annotations

import os
import urllib.request
from pathlib import Path
from typing import Callable

CHUNK_SIZE = 64 * 1024
USER_AGENT = "GeelyAdbTool/1.0"


def download_file(
    url: str,
    dest: str | os.PathLike[str],
    timeout: float = 30.0,
    progress: Callable[[int, int], None] | None = None,
) -> Path:
    target = Path(dest)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, open(tmp, "wb") as handle:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = response.read(CHUNK_SIZE)
                if not chunk:
                    break
                handle.write(chunk)
                done += len(chunk)
                if progress is not None:
                    progress(done, total)
        if tmp.stat().st_size == 0:
            raise RuntimeError("下载内容为空")
        with open(tmp, "rb") as handle:
            head = handle.read(4)
        if head[:2] != b"PK":
            raise RuntimeError("下载的文件不是有效的 APK（非 ZIP 格式）")
        os.replace(tmp, target)
        return target
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
