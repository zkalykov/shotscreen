"""Run a job off the UI thread and report progress back to it."""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal


class Worker(QThread):
    progress = Signal(int, int, str)   # done, total, current name
    finished_ok = Signal(object)       # the function's return value
    failed = Signal(str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs

    def run(self):
        try:
            result = self.fn(*self.args, progress=self._emit, **self.kwargs)
        except Exception as exc:  # the UI shows it; nothing to crash over
            self.failed.emit(str(exc))
            return
        self.finished_ok.emit(result)

    def _emit(self, done, total, item):
        self.progress.emit(int(done), int(total), str(getattr(item, "name", item)))
