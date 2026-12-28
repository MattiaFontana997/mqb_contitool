"""The safety nets of the GUI tests themselves: a hang has to end, and has to be reported."""

from __future__ import annotations

import time

import pytest
import qt_wait
from PySide6.QtCore import QEventLoop
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from contitool.gui.worker import OperationRunner


@pytest.fixture
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _take_problems() -> str:
    text = "; ".join(qt_wait.problems)
    qt_wait.problems.clear()  # expected here, so the clean-up must not fail this test for them
    return text


def test_an_unanswered_question_is_declined_and_reported(app: QApplication, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(qt_wait, "MODAL_SECONDS", 0.5)
    yes_no = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    answer = QMessageBox.warning(None, "Write", "Erase everything?", yes_no, QMessageBox.StandardButton.No)
    assert answer == QMessageBox.StandardButton.No
    assert "Erase everything?" in _take_problems()
    assert QDialog().exec() == QDialog.DialogCode.Rejected
    assert "QDialog" in _take_problems()


def test_a_missing_event_ends_the_wait_and_is_reported(app: QApplication) -> None:
    loop = QEventLoop()
    qt_wait.fail_after(loop, 0.05)
    loop.exec()
    assert "did not arrive" in _take_problems()


def test_wait_covers_slow_operations_and_those_started_by_their_result(app: QApplication) -> None:
    runner, done = OperationRunner(), []

    def second(value: str) -> None:
        done.append(value)
        runner.run_task("second", lambda _r: time.sleep(0.2) or "two", on_success=done.append)

    qt_wait.wait_until_idle(
        runner, lambda: runner.run_task("first", lambda _r: time.sleep(0.2) or "one", on_success=second)
    )
    assert done == ["one", "two"] and not qt_wait.problems
