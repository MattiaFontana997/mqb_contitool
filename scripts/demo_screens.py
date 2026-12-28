#!/usr/bin/env python3
"""Walk through the whole demo, take a picture of every page and list the texts that do not fit.

    python scripts/demo_screens.py OUTPUT_DIR [--lang it en ...] [--width 1180 --height 820] [--no-pictures]

Pictures go to OUTPUT_DIR/<language>/<unit or section>/, the findings to OUTPUT_DIR/<language>/findings.json. Nothing
is shown on the screen, no adapter is used and the settings of the real program are not touched. Languages are walked
side by side, one process each.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = ("it", "en", "ru", "tr", "zh")
SLACK = 2  # pixels lost to rounding


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", type=Path)
    parser.add_argument("--lang", nargs="+", default=list(LANGUAGES), choices=LANGUAGES)
    parser.add_argument("--width", type=int, default=1180)
    parser.add_argument("--height", type=int, default=820)
    parser.add_argument("--no-pictures", action="store_true")
    args = parser.parse_args()
    if len(args.lang) == 1:
        return walk(args.output.resolve(), args.lang[0], args.width, args.height, pictures=not args.no_pictures)
    common = [str(args.output), "--width", str(args.width), "--height", str(args.height)]
    common += ["--no-pictures"] if args.no_pictures else []
    runs = [subprocess.Popen([sys.executable, __file__, *common, "--lang", lang]) for lang in args.lang]
    return max([run.wait() for run in runs])


def walk(output: Path, lang: str, width: int, height: int, *, pictures: bool) -> int:
    folder = output / lang
    folder.mkdir(parents=True, exist_ok=True)
    # a screen as large as a common one: windows keep inside it, and the default of this platform is 800x800
    screen = {"name": "demo", "x": 0, "y": 0, "width": max(1366, width), "height": max(768, height),
              "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}
    (folder / "screen.json").write_text(json.dumps({"synchronousWindowSystemEvents": False, "windowFrameMargins": True, "screens": [screen]}))
    os.chdir(folder)  # Qt splits the option at ":", so the file is named without its drive
    os.environ["QT_QPA_PLATFORM"] = "offscreen:configfile=screen.json"
    if sys.platform == "win32":
        os.environ.setdefault("QT_QPA_FONTDIR", str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Fonts"))
    sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
    from contitool import demo

    demo.activate(folder / "_demo_files")

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox, QWidget
    from test_live_language import _dialogs

    from contitool.demo import samples
    from contitool.demo.scenario import KINDS, SCENARIO
    from contitool.gui import demo_mode, motion
    from contitool.gui.app import create_window
    from contitool.i18n import set_lang, tr

    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(folder / "_demo_files"))
    SCENARIO.speed = 0
    motion.enabled = lambda _widget: False
    set_lang(lang)
    app, window = create_window()
    window.resize(width, height)
    window.show()
    findings: list[dict[str, str]] = []
    count = 0

    def settle(limit: float = 15.0) -> None:
        end = time.monotonic() + limit
        while time.monotonic() < end:
            app.processEvents()
            if not window.runner.is_busy:
                break
            time.sleep(0.005)
        for _ in range(4):
            app.processEvents()

    def look(widget: QWidget, section: str, name: str) -> None:
        nonlocal count
        settle()
        for problem in misfits(widget):
            findings.append({"section": section, "page": name, **problem})
        if pictures:
            path = folder / section / f"{re.sub(r'[^A-Za-z0-9]+', '_', name).strip('_')}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            widget.grab().save(str(path))
        count += 1

    def message(name: str, icon: Any, *buttons: Any) -> Any:
        def shown(parent: QWidget, title: str, text: str, *_more: Any) -> Any:
            nonlocal messages
            box = QMessageBox(icon, title, text, buttons[0], parent)
            box.show()
            messages += 1
            look(box, "messages", f"{messages:02d} {name}")
            box.close()
            return QMessageBox.StandardButton.No

        return staticmethod(shown)

    messages = 0
    icons, ok = QMessageBox.Icon, QMessageBox.StandardButton.Ok
    choice = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    for name, icon, buttons in (
        ("about", icons.NoIcon, ok), ("information", icons.Information, ok), ("warning", icons.Warning, ok),
        ("critical", icons.Critical, ok), ("question", icons.Question, choice),
    ):
        setattr(QMessageBox, name, message(name, icon, buttons))

    look(window, "general", "start")
    window.scan_can_bus("all")
    look(window, "general", "bus scan")
    window.set_mode("terminal")
    look(window, "general", "terminal")
    window._set_console_visible(False)
    screens = {"j533": window.ecu_screen, **{k: getattr(window, f"{k}_screen") for k in samples.KINDS if k != "j533"}}
    for kind in samples.KINDS:
        demo_mode.open_unit(window, kind)
        settle()
        screen = screens[kind]
        for number, page in enumerate(list(screen._nav_items), start=1):
            screen.select(page)
            look(window, kind, f"{number:02d} {page}")
            for step, _ in enumerate(scroll_down(screen, app), start=2):
                look(window, kind, f"{number:02d} {page} part {step}")

    window.console.note("DEMO")
    window._set_console_visible(True)
    for outcome in KINDS:
        SCENARIO.choose(outcome)
        window.scan_can_bus("all")
        look(window, "log", outcome)
    SCENARIO.choose("normal")
    window._set_console_visible(False)

    window.show_about()
    QMessageBox.warning(window, tr("demo.samples.title"), tr("demo.samples.refused", name="Dflash.bin"))
    QMessageBox.critical(window, tr("common.file_read_error"), tr("demo.not_simulated", name="can_example"))
    QMessageBox.question(window, tr("ui.main_window.close_ecu"), tr("ui.main_window.there_changes_were_not_written_ecu_edited"))
    window.vnci_banner_wrap.setVisible(True)
    window._set_console_visible(True)
    look(window, "messages", "vnci notice")
    window.vnci_banner_wrap.setVisible(False)
    window._set_console_visible(False)

    for menu_name in ("menu_file", "menu_view", "menu_help"):
        menu = getattr(window, menu_name)
        menu.popup(window.mapToGlobal(window.rect().topLeft()))
        look(menu, "menus", menu_name[5:])
        menu.close()

    gateway_dump = samples.content("j533", "Dflash.bin")
    for name, build in _dialogs(window, folder, gateway_dump).items():
        dialog = build()
        dialog.show()
        look(dialog, "dialogs", name)
        for step, _ in enumerate(scroll_down(dialog, app), start=2):
            look(dialog, "dialogs", f"{name} part {step}")
        dialog.close()
        dialog.deleteLater()

    unique = list({(f["section"], f["page"].split(" part ")[0], f["kind"], f["text"]): f for f in findings}.values())
    (folder / "findings.json").write_text(json.dumps(unique, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{lang} {width}x{height}: {count} views, {len(unique)} findings")
    window.close()
    QApplication.processEvents()
    return 0


def scroll_down(widget: Any, app: Any) -> Iterator[None]:
    """The rest of a page that is longer than the window."""
    from PySide6.QtWidgets import QScrollArea

    areas = [a for a in widget.findChildren(QScrollArea) if a.isVisible() and a.verticalScrollBar().maximum() > 40]
    if not areas:
        return
    bar = max(areas, key=lambda a: a.width() * a.height()).verticalScrollBar()
    while bar.value() < bar.maximum():
        bar.setValue(bar.value() + max(80, bar.pageStep() - 60))
        app.processEvents()
        yield
    bar.setValue(0)


def misfits(root: Any) -> list[dict[str, str]]:
    """Texts that are cut, controls narrower than their caption, and neighbours that lie on top of each other."""
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QTextDocument
    from PySide6.QtWidgets import (
        QAbstractButton, QAbstractScrollArea, QComboBox, QHeaderView, QLabel, QLineEdit, QTableWidget, QTabBar,
        QTreeWidget, QWidget,
    )

    found = []

    def report(kind: str, widget: Any, text: str, need: int, have: int) -> None:
        found.append({
            "kind": kind, "class": type(widget).__name__, "name": widget.objectName(),
            "text": re.sub(r"<[^>]+>", "", text)[:160], "size": f"needs {need}, has {have}",
        })

    for widget in [root, *root.findChildren(QWidget)]:
        if not widget.isVisible() or widget.width() < 2 or widget.height() < 2:
            continue
        metrics = widget.fontMetrics()
        if isinstance(widget, QLabel) and widget.text():
            text, area = widget.text(), widget.contentsRect()
            rich = widget.textFormat() == Qt.TextFormat.RichText or "<" in text and ">" in text
            if widget.wordWrap():
                need = widget.heightForWidth(widget.width())
                if need > widget.height() + SLACK:
                    report("text cut below", widget, text, need, widget.height())
            else:
                if rich:
                    document = QTextDocument()
                    document.setDefaultFont(widget.font())
                    document.setDocumentMargin(0)
                    document.setHtml(text)
                    need = int(document.idealWidth())
                else:
                    need = max(metrics.horizontalAdvance(line) for line in text.split("\n"))
                if need > area.width() + SLACK:
                    report("text cut", widget, text, need, area.width())
        elif isinstance(widget, QAbstractButton) and widget.text():
            need = widget.sizeHint().width()
            if need > widget.width() + SLACK:
                report("button too narrow", widget, widget.text(), need, widget.width())
            if metrics.height() > widget.height() + SLACK:
                report("button too low", widget, widget.text(), metrics.height(), widget.height())
        elif isinstance(widget, QLineEdit):
            text = widget.text() if widget.isReadOnly() else "" if widget.text() else widget.placeholderText()
            need = metrics.horizontalAdvance(text) + widget.textMargins().left() + widget.textMargins().right() + 8
            if text and need > widget.width() + SLACK and not widget.toolTip():
                report("field cut", widget, text, need, widget.width())
        elif isinstance(widget, QComboBox) and widget.currentText():
            need = metrics.horizontalAdvance(widget.currentText()) + 28
            if need > widget.width() + SLACK:
                report("choice cut", widget, widget.currentText(), need, widget.width())
        elif isinstance(widget, QHeaderView) and widget.orientation() == Qt.Orientation.Horizontal:
            for section in range(widget.count()):
                if widget.isSectionHidden(section) or widget.model() is None:
                    continue
                text = str(widget.model().headerData(section, Qt.Orientation.Horizontal) or "")
                need = metrics.horizontalAdvance(text) + 8
                if text and need > widget.sectionSize(section) + SLACK:
                    report("column title cut", widget, text, need, widget.sectionSize(section))
        elif isinstance(widget, QTabBar):
            for tab in range(widget.count()):
                need = metrics.horizontalAdvance(widget.tabText(tab)) + 8
                if need > widget.tabRect(tab).width() + SLACK:
                    report("tab cut", widget, widget.tabText(tab), need, widget.tabRect(tab).width())
        if isinstance(widget, (QTableWidget, QTreeWidget)):
            model = widget.model()
            for row in range(widget.rowCount() if isinstance(widget, QTableWidget) else 0):
                for column in range(widget.columnCount()):
                    inside = widget.cellWidget(row, column)
                    if inside is not None and inside.minimumSizeHint().height() > widget.rowHeight(row) + SLACK:
                        report("row too low", inside, caption(inside), inside.minimumSizeHint().height(), widget.rowHeight(row))
            for row in range(min(model.rowCount(), 60)):
                for column in range(model.columnCount()):
                    index = model.index(row, column)
                    text, area = str(index.data() or ""), widget.visualRect(index)
                    need = max(metrics.horizontalAdvance(line) for line in text.split("\n"))
                    if need > area.width() > 0 and not widget.wordWrap() and not index.data(Qt.ItemDataRole.ToolTipRole):
                        report("cell cut", widget, text, need, area.width())
        if isinstance(widget, QAbstractScrollArea) and widget.horizontalScrollBar().isVisible():
            report("sideways scrolling", widget, caption(widget), widget.horizontalScrollBar().maximum(), widget.width())
        holder = widget.parentWidget()
        if holder is not None and not widget.isWindow() and holder.layout() is not None and holder.layout().indexOf(widget) >= 0:
            over = max(widget.geometry().right() - holder.rect().right(), widget.geometry().bottom() - holder.rect().bottom())
            if over > SLACK:
                report("outside its container", widget, caption(widget), over, 0)
        if widget.layout() is None:
            continue
        neighbours = [
            item.widget() for item in map(widget.layout().itemAt, range(widget.layout().count()))
            if item is not None and item.widget() is not None and item.widget().isVisible()
        ]
        for index, first in enumerate(neighbours):
            for second in neighbours[index + 1 :]:
                shared: QRect = first.geometry().intersected(second.geometry())
                if shared.width() > SLACK and shared.height() > SLACK and not isinstance(widget, QAbstractScrollArea):
                    report("overlap", first, f"{caption(first)} / {caption(second)}", shared.width(), 0)
    return found


def caption(widget: Any) -> str:
    text = getattr(widget, "text", None)
    return (str(text()) if callable(text) else "") or widget.objectName() or type(widget).__name__


if __name__ == "__main__":
    raise SystemExit(main())
