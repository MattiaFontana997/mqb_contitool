"""Waiting in GUI tests without fixed time limits, and without hanging on a dialog nobody answers.

A slow computer must not turn into a failed test, so the limits here are only a safety net: reaching one is always
reported as a failure of the running test, never passed over in silence."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from PySide6.QtCore import QEventLoop, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox, QWidget
from shiboken6 import getCppPointer

HANG_SECONDS = 120.0  # an operation on a simulated bus takes a few seconds at most
MODAL_SECONDS = 30.0  # tests answer their dialogs at once, or replace them

problems: list[str] = []  # reported and cleared by the clean-up fixture in conftest


def fail_after(loop: QEventLoop, seconds: float | None = None) -> None:
    """Leave `loop` if the event it waits for never comes, and fail the test."""
    limit = HANG_SECONDS if seconds is None else seconds

    def expired() -> None:
        if loop.isRunning():
            problems.append(f"the awaited event did not arrive within {limit:g} s")
            loop.quit()

    timer = QTimer(loop)
    timer.setSingleShot(True)
    timer.setTimerType(Qt.TimerType.PreciseTimer)
    timer.timeout.connect(expired)
    timer.start(int(limit * 1000))


def wait_until_idle(runner, start: Callable[[], object] | None = None) -> None:
    """Call `start`, then process events until the operation and those it starts in turn have been handled."""
    if start is not None:
        start()
    app = QApplication.instance()
    reported = len(problems)
    while runner.is_busy and len(problems) == reported:
        loop = QEventLoop()
        runner.busy_changed.connect(loop.quit)
        fail_after(loop)
        loop.exec()  # the result is handled in the slot that ends the operation, so before this returns
        runner.busy_changed.disconnect(loop.quit)
        for _ in range(10):
            app.processEvents()
    assert not runner.is_busy, "the operation is still running"


def _describe(dialog: QWidget) -> str:
    if isinstance(dialog, QMessageBox):
        text = dialog.text()
    else:
        text = " ".join(label.text() for label in dialog.findChildren(QLabel))
    return f"{type(dialog).__name__} “{dialog.windowTitle()}”: {text[:300]}"


def _decline(dialog: QWidget) -> None:
    """No, Cancel, or what Esc does: nothing is ever confirmed."""
    if isinstance(dialog, QMessageBox):
        buttons = QMessageBox.StandardButton
        button = dialog.button(buttons.No) or dialog.button(buttons.Cancel) or dialog.escapeButton()
        if button is not None:
            button.click()
            return
    dialog.reject() if isinstance(dialog, QDialog) else dialog.close()


class ModalWatchdog(QObject):
    """Dismisses a modal dialog left open without an answer. Its own thread only wakes the GUI thread, whose
    nested dialog loop still delivers the signal; no widget is touched from outside the GUI thread."""

    _wake = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._seen: tuple[int, float] | None = None
        self._stop = threading.Event()
        self._pending = threading.Event()
        self._wake.connect(self._check, Qt.ConnectionType.QueuedConnection)
        self._thread = threading.Thread(target=self._run, name="modal-watchdog", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(5)

    def _run(self) -> None:
        while not self._stop.wait(0.5):
            if not self._pending.is_set():  # one wake-up at a time: most tests never run an event loop
                self._pending.set()
                self._wake.emit()

    def _check(self) -> None:
        self._pending.clear()
        app = QApplication.instance()
        dialog = app.activeModalWidget() if isinstance(app, QApplication) else None
        if dialog is None:
            self._seen = None
            return
        address, now = getCppPointer(dialog)[0], time.monotonic()
        if self._seen is None or self._seen[0] != address:
            self._seen = (address, now)
        elif now - self._seen[1] >= MODAL_SECONDS:
            self._seen = None
            problems.append(f"nobody answered {_describe(dialog)}")
            _decline(dialog)
