from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QThread, Signal


class TaskThread(QThread):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, fn: Callable[[Callable[[str], None]], Any], parent: Any = None):
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            result = self._fn(self.progress.emit)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
        else:
            self.done.emit(result)


def start_task(
    owner: Any,
    fn: Callable[[Callable[[str], None]], Any],
    on_done: Callable[[Any], None] | None = None,
    on_error: Callable[[str], None] | None = None,
    on_progress: Callable[[str], None] | None = None,
) -> TaskThread:
    thread = TaskThread(fn, owner)
    tasks = getattr(owner, "_tasks", None)
    if tasks is None:
        tasks = set()
        setattr(owner, "_tasks", tasks)
    tasks.add(thread)

    def _cleanup() -> None:
        tasks.discard(thread)

    thread.finished.connect(_cleanup)
    if on_done is not None:
        thread.done.connect(on_done)
    if on_error is not None:
        thread.failed.connect(on_error)
    if on_progress is not None:
        thread.progress.connect(on_progress)
    thread.start()
    return thread
