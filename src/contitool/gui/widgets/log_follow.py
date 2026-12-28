"""Keep a log view at its last line, or exactly where the user is reading."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from PySide6.QtCore import QEvent, QObject, Signal
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit


class LogFollower(QObject):
    """Remembers the intent instead of deriving it from the scroll bar on every new line.

    A hidden or resized view reports a range that does not match its text yet, so "is it at the end?" asked at that
    moment gives a wrong answer. Only a move of the view itself (wheel, keys, handle, search) changes the intent.
    """

    changed = Signal()

    def __init__(self, view: QPlainTextEdit | QTextEdit) -> None:
        super().__init__(view)
        self._view = view
        self._bar = view.verticalScrollBar()
        self._placing = False
        self._position = 0  # what the user is reading, while not following
        self.following = True
        self._bar.valueChanged.connect(self._moved)
        self._bar.rangeChanged.connect(lambda *_range: self._place())
        view.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """A text view jumps to its cursor when it is shown again; nobody asked for that move."""
        if watched is not self._view or event.type() != QEvent.Type.Show or self._placing:
            return False
        self._placing = True
        try:
            self._view.event(event)
        finally:
            self._placing = False
        self._place()
        return True

    def _at_end(self) -> bool:
        return self._bar.value() >= self._bar.maximum() - 2

    def _moved(self, value: int) -> None:
        if self._placing:
            return
        self._position = value
        self._set_following(self._at_end())

    def _set_following(self, following: bool) -> None:
        if following != self.following:
            self.following = following
            self.changed.emit()

    def _place(self) -> None:
        """The range changed (new text, another size): go to the end, or back to what was being read."""
        placing, self._placing = self._placing, True
        try:
            self._bar.setValue(self._bar.maximum() if self.following else min(self._position, self._bar.maximum()))
        finally:
            self._placing = placing

    @contextmanager
    def updating(self) -> Iterator[None]:
        """Change the text inside this block; the view then stays at the end or does not move."""
        if self._view.isVisible() and self._at_end():
            self._set_following(True)  # everything fitted, or the view grew down to the end
        placing, self._placing = self._placing, True
        try:
            yield
        finally:
            self._placing = placing
            self._place()

    def lines_dropped(self, count: int) -> None:
        """The oldest lines are gone: the text being read moved up by as many."""
        self._position = max(0, self._position - count)

    def to_end(self) -> None:
        self._set_following(True)
        self._place()
