"""The operation log follows new lines only while the user is at its end, and never moves a view being read."""

from __future__ import annotations

import time
from typing import Any

from PySide6.QtCore import QPoint
import pytest
from PySide6.QtWidgets import QApplication

from contitool.gui import app as gui_app
from contitool.gui.widgets import execution_panel
from contitool.i18n import set_lang, tr


@pytest.fixture
def log():
    app, win = gui_app.create_window()
    win.resize(1180, 820)
    win.show()
    _show(win, True)
    yield app, win, win.console
    win.close()


def _pump() -> None:
    for _ in range(4):
        QApplication.processEvents()


def _show(win: Any, visible: bool) -> None:
    win._set_console_visible(visible)
    animation = win._journal_slide._animation  # every size in between counts: the log is resized all along
    end = time.monotonic() + 5
    while animation.state() == animation.State.Running and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.002)
    _pump()


def _view(panel: Any, detailed: bool) -> Any:
    (panel.btn_full if detailed else panel.btn_short).setChecked(True)
    _pump()
    return panel._active_log()


def _add(panel: Any, count: int, start: int = 0) -> None:
    for i in range(start, start + count):
        panel.note(f"line {i:05d}")
    _pump()


def _at_end(view: Any) -> bool:
    bar = view.verticalScrollBar()
    return bar.maximum() > 0 and bar.value() >= bar.maximum() - 2


def _top_line(view: Any) -> str:
    """The text really shown first, whatever the units of the scroll bar are."""
    cursor = view.cursorForPosition(QPoint(120, 8))
    cursor.select(cursor.SelectionType.LineUnderCursor)
    return cursor.selectedText()


@pytest.mark.parametrize("detailed", [False, True])
def test_follows_while_at_the_end(log: Any, detailed: bool) -> None:
    _app, _win, panel = log
    view = _view(panel, detailed)
    for start in range(0, 120, 20):
        _add(panel, 20, start)
        assert _at_end(view)
    assert not panel.btn_latest.isVisible()


@pytest.mark.parametrize("detailed", [False, True])
def test_does_not_move_what_is_being_read(log: Any, detailed: bool) -> None:
    _app, _win, panel = log
    view = _view(panel, detailed)
    _add(panel, 80)
    bar = view.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    _pump()
    value, line = bar.value(), _top_line(view)
    assert "line" in line and panel.btn_latest.isVisible()
    _add(panel, 40, 80)
    assert (bar.value(), _top_line(view)) == (value, line)

    panel.btn_latest.click()
    _pump()
    assert _at_end(view) and not panel.btn_latest.isVisible()
    _add(panel, 5, 120)
    assert _at_end(view)


@pytest.mark.parametrize("detailed", [False, True])
def test_scrolling_back_to_the_end_resumes_following(log: Any, detailed: bool) -> None:
    _app, _win, panel = log
    view = _view(panel, detailed)
    _add(panel, 80)
    bar = view.verticalScrollBar()
    bar.setValue(3)
    bar.setValue(bar.maximum())
    _add(panel, 20, 80)
    assert _at_end(view) and not panel.btn_latest.isVisible()


@pytest.mark.parametrize("detailed", [False, True])
@pytest.mark.parametrize("while_hidden", [0, 40])
def test_hidden_and_reopened_at_the_end(log: Any, detailed: bool, while_hidden: int) -> None:
    _app, win, panel = log
    view = _view(panel, detailed)
    _add(panel, 60)
    _show(win, False)
    assert not panel.isVisible()
    _add(panel, while_hidden, 60)
    _show(win, True)
    assert _at_end(view)
    _add(panel, 20, 200)
    assert _at_end(view) and not panel.btn_latest.isVisible()


@pytest.mark.parametrize("detailed", [False, True])
def test_hidden_and_reopened_while_reading(log: Any, detailed: bool) -> None:
    _app, win, panel = log
    view = _view(panel, detailed)
    _add(panel, 80)
    bar = view.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    _pump()
    value, line = bar.value(), _top_line(view)
    _show(win, False)
    _add(panel, 30, 80)
    _show(win, True)
    assert (bar.value(), _top_line(view)) == (value, line)
    assert panel.btn_latest.isVisible()


def test_the_other_view_follows_too(log: Any) -> None:
    _app, _win, panel = log
    _view(panel, False)
    _add(panel, 80)
    assert _at_end(_view(panel, True))
    _add(panel, 40, 80)
    assert _at_end(_view(panel, False))


@pytest.mark.parametrize("detailed", [False, True])
def test_dropping_the_oldest_lines_does_not_move_the_view(log: Any, detailed: bool, monkeypatch: Any) -> None:
    _app, _win, panel = log
    monkeypatch.setattr(execution_panel, "_MAX_ITEMS", 100)
    panel.txt_full.setMaximumBlockCount(100)
    view = _view(panel, detailed)
    _add(panel, 100)
    bar = view.verticalScrollBar()
    bar.setValue(bar.maximum() * 3 // 4)
    _pump()
    line = _top_line(view)
    _add(panel, 20, 100)
    assert _top_line(view) == line
    panel.btn_latest.click()
    _add(panel, 1, 120)
    assert _at_end(view) and len(panel._items) == 100


def test_clearing_starts_following_again(log: Any) -> None:
    _app, _win, panel = log
    view = _view(panel, False)
    _add(panel, 80)
    view.verticalScrollBar().setValue(0)
    panel.clear_logs()
    _pump()
    assert not panel.btn_latest.isVisible()
    _add(panel, 80)
    assert _at_end(view)


@pytest.mark.parametrize("lang", ["en", "it", "ru", "tr", "zh"])
def test_the_button_is_named_and_fits_the_smallest_window(log: Any, lang: str) -> None:
    _app, win, panel = log
    win.resize(940, 640)
    _add(panel, 80)
    panel.txt_short.verticalScrollBar().setValue(0)
    panel.btn_open_dir.setVisible(True)
    set_lang(lang)
    panel.txt_short.verticalScrollBar().setValue(0)
    _pump()
    button = panel.btn_latest
    assert button.text() == tr("ui.execution_panel.latest_line") and button.isVisible()
    row = [panel.lbl_title, panel.btn_short, panel.btn_full, button, panel.btn_open_dir, panel.btn_copy, panel.btn_clear]
    assert all(w.width() >= w.sizeHint().width() for w in row), [(w.text(), w.width(), w.sizeHint().width()) for w in row]
    assert panel.btn_hide.mapTo(panel, panel.btn_hide.rect().topRight()).x() < panel.width()
