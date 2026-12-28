"""What the window shows of the demo mode, and what keeps its files out of the real program."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QProcess, Signal
from PySide6.QtWidgets import QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox, QWidget

from contitool import demo
from contitool.demo import samples
from contitool.demo.engine import PORT
from contitool.demo.scenario import KINDS, SCENARIO
from contitool.gui.connection import CanConnection
from contitool.gui.theme import set_tone
from contitool.gui.widgets.header import UNIT_LABELS
from contitool.gui.widgets.page import button, pill
from contitool.i18n import get_lang, tr


class DemoBar(QFrame):
    """Always in view while the demo runs: what it is, how the next operation ends, and the sample units."""

    sample_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Callout")
        set_tone(self, "warn")
        row = QHBoxLayout(self)
        row.setContentsMargins(22, 4, 22, 4)
        row.setSpacing(10)
        self.badge = pill(tr("demo.badge"), "warn")
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.caption = QLabel()
        self.scenario = QComboBox()
        for kind in KINDS:
            self.scenario.addItem("", kind)
        self.scenario.currentIndexChanged.connect(lambda _i: SCENARIO.choose(self.scenario.currentData()))
        self.samples = button("", "GhostBtn")
        menu = QMenu(self.samples)
        for kind in samples.KINDS:
            menu.addAction(UNIT_LABELS[kind], lambda k=kind: self.sample_requested.emit(k))
        self.samples.setMenu(menu)
        row.addWidget(self.badge)
        row.addWidget(self.text, 1)
        row.addWidget(self.caption)
        row.addWidget(self.scenario)
        row.addWidget(self.samples)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.badge.setText(tr("demo.badge"))
        self.text.setText(tr("demo.bar.text"))
        self.caption.setText(tr("demo.bar.outcome"))
        self.samples.setText(tr("demo.bar.samples"))
        for index, text in enumerate((
            tr("demo.outcome.normal"), tr("demo.outcome.error"), tr("demo.outcome.timeout"), tr("demo.outcome.lost"),
        )):
            self.scenario.setItemText(index, text)


class _TitleMark(QObject):
    """Every window of a demo says so in its title, dialogs and message boxes included."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Show, QEvent.Type.WindowTitleChange) and isinstance(watched, QWidget):
            title, mark = watched.windowTitle(), f"[{tr('demo.badge')}] "
            if watched.isWindow() and title and not title.startswith(mark):
                watched.setWindowTitle(mark + title)
        return super().eventFilter(watched, event)


def connect_demo_adapter(conn: CanConnection) -> None:
    conn.update("slcan", PORT, conn.out_dir, wiring_confirmed=True, title=tr("demo.adapter.title"))


def open_unit(window: Any, kind: str) -> None:
    """Show one made-up unit: from its dump files, or as if just read over CAN for those the program only reads live."""
    window.set_mode("ecu")
    if kind in ("j533", "fpke", "kombi"):
        window.open_folder(str(demo.folder() / "examples" / kind))
    else:
        getattr(window, f"_read_{kind}_over_can")(samples.found_unit(kind).to_ident_dict())


def mark_windows(app: QApplication) -> None:
    if not hasattr(app, "_demo_title_mark"):
        app._demo_title_mark = _TitleMark(app)  # type: ignore[attr-defined]
        app.installEventFilter(app._demo_title_mark)  # type: ignore[attr-defined]


def start_separate_demo(parent: QWidget) -> None:
    """The demo is a program of its own: this one keeps its adapter, its settings and its files."""
    if getattr(sys, "frozen", False):
        program, args = sys.executable, []
    else:
        program, args = sys.executable, ["-m", "contitool"]
        source = Path(__file__).resolve().parents[2]
        launcher = source.parent / "conti_cp_tool.py"
        if launcher.is_file():
            args = [str(launcher)]
    started = QProcess.startDetached(program, [*args, "demo", "--lang", get_lang()])
    if not (started[0] if isinstance(started, tuple) else started):
        QMessageBox.warning(parent, tr("demo.menu.start"), tr("demo.menu.start_failed"))


def refused(parent: QWidget | None, *paths: Path | str) -> bool:
    """True, after telling why, when the real program was given a file of the demo."""
    try:
        samples.refuse_outside_demo(*[p for p in paths if p])
    except samples.DemoSampleRefused as exc:
        QMessageBox.warning(parent, tr("demo.samples.title"), str(exc))
        return True
    return False


def guard_file_pickers() -> None:
    """Files of the demo picked in any "Open" window of the real program count as not picked.

    There are some thirty such windows, several of which feed a write to a control unit. One check around the picker
    covers them all, also those added later."""
    if getattr(QFileDialog, "_demo_guarded", False):
        return
    pick_one, pick_many = QFileDialog.getOpenFileName, QFileDialog.getOpenFileNames

    def one(*args: Any, **kwargs: Any) -> tuple[str, str]:
        path, chosen = pick_one(*args, **kwargs)
        return ("", "") if path and refused(QCoreApplication.instance().activeWindow(), path) else (path, chosen)

    def many(*args: Any, **kwargs: Any) -> tuple[list[str], str]:
        paths, chosen = pick_many(*args, **kwargs)
        return ([], "") if paths and refused(QCoreApplication.instance().activeWindow(), *paths) else (paths, chosen)

    QFileDialog.getOpenFileName, QFileDialog.getOpenFileNames = staticmethod(one), staticmethod(many)  # type: ignore[method-assign]
    QFileDialog._demo_guarded = True  # type: ignore[attr-defined]
