"""Async execution helpers: a QThread worker and a Qt log handler.

LLM calls must never run on the GUI thread (the "비동기 실행" / GUI-freeze-ban
requirement).  :class:`PipelineWorker` runs an arbitrary callable on a worker
thread and reports progress/results back via Qt signals.  :class:`QtLogHandler`
bridges the stdlib logger into the GUI log windows.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Signal


class QtLogHandler(logging.Handler):
    """A ``logging.Handler`` that emits each record through a Qt signal."""

    class _Emitter(QObject):
        message = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.emitter = self._Emitter()
        self.setFormatter(logging.Formatter("%(levelname)s | %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:  # noqa: D401
        """Emit the formatted record as a Qt signal (thread-safe/queued)."""
        try:
            self.emitter.message.emit(self.format(record))
        except Exception:  # noqa: BLE001 - never let logging crash the app
            self.handleError(record)


class PipelineWorker(QObject):
    """Run a callable on a worker thread, streaming progress via signals.

    Signals:
        progress: Emitted with human-readable progress strings.
        finished: Emitted with the callable's return value on success.
        failed: Emitted with an error message string on exception.
    """

    progress = Signal(str)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, func: Callable[..., Any]) -> None:
        """Create a worker for ``func`` (which may accept a ``progress`` cb)."""
        super().__init__()
        self._func = func

    def run(self) -> None:
        """Execute the callable; emit ``finished`` or ``failed``."""
        try:
            result = self._func(progress=self.progress.emit)
            self.finished.emit(result)
        except TypeError:
            # Callable does not accept a progress kwarg; call plainly.
            try:
                result = self._func()
                self.finished.emit(result)
            except Exception as exc:  # noqa: BLE001
                self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 - surface to the GUI
            self.failed.emit(str(exc))
