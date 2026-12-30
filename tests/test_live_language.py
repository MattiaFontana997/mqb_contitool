"""Every open window follows a language change, and shows nothing that bypasses the catalogs.

The test language wraps each message in marks. After switching to it, a text without marks was either
written in the code or left behind in the previous language.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QTableWidget,
    QTreeWidget,
    QWidget,
)
from test_ui_strings import checker

from contitool import i18n
from contitool.gui.app import create_window
from contitool.localization.catalog import PACK_DIRECTORY_ENV, Catalog, bundled, serialize

_OPEN, _CLOSE = "⟦", "⟧"


@pytest.fixture
def window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    packs = tmp_path / "languages"
    packs.mkdir()
    marked = {  # some labels are shown without the code before the dot: mark both parts
        key: "·".join(f"{_OPEN}{part}{_CLOSE}" for part in text.split("·"))
        for key, text in bundled()["en"].messages.items()
    }
    (packs / "qq.json").write_text(serialize(Catalog("qq", "Marked", marked)), encoding="utf-8")
    monkeypatch.setenv(PACK_DIRECTORY_ENV, str(packs))
    i18n.reload_languages()
    i18n.set_lang("en")
    app, win = create_window()
    win.show()
    app.processEvents()
    yield app, win
    win.close()
    app.processEvents()
    monkeypatch.undo()
    i18n.reload_languages()


def _texts(root: QWidget) -> Iterator[tuple[str, str]]:
    widgets = [root, *root.findChildren(QWidget)]
    for widget in widgets:
        if not isinstance(widget, QMenu) and not (widget is root or widget.isVisibleTo(root)):
            continue  # a screen that is not open, or another window; both have a test of their own
        kind = type(widget).__name__
        yield f"{kind} tooltip", widget.toolTip()
        if isinstance(widget, QLabel | QAbstractButton):
            yield kind, widget.text()
        elif isinstance(widget, QGroupBox | QMenu):
            yield kind, widget.title()
        elif isinstance(widget, QLineEdit):
            yield f"{kind} placeholder", widget.placeholderText()
        elif isinstance(widget, QComboBox):
            yield from ((kind, widget.itemText(i)) for i in range(widget.count()))
        elif isinstance(widget, QListWidget):
            yield from ((kind, widget.item(i).text()) for i in range(widget.count()))
        elif isinstance(widget, QTreeWidget):
            header = widget.headerItem()
            yield from ((f"{kind} header", header.text(i)) for i in range(widget.columnCount()))
        elif isinstance(widget, QTableWidget):
            for column in range(widget.columnCount()):
                if (item := widget.horizontalHeaderItem(column)) is not None:
                    yield f"{kind} header", item.text()
                for line in range(widget.rowCount()):
                    if (item := widget.item(line, column)) is not None:
                        yield kind, item.text()
    for action in root.findChildren(QAction):
        owner = action.parent()
        while owner is not None and not (isinstance(owner, QWidget) and not isinstance(owner, QMenu)):
            owner = owner.parent()
        if owner is root or (owner is not None and owner.isVisibleTo(root)):
            yield "action", action.text()
    yield "title", root.windowTitle()


# Names of the languages, of the folder with the opened files, of manufacturers, pins and ODX fields.
_DATA = (
    *(pack.name for pack in bundled().values()), "Marked", "dumps",
    "Bosch", "Denso / SEG", "Valeo", "Diag CAN-H", "Diag CAN-L", "SOURCE-START-ADDRESS", "UNCOMPRESSED-SIZE",
)  # fmt: skip


def _unmarked(root: QWidget, data: tuple[str, ...] = _DATA) -> list[str]:
    """Prose outside the marks, except names that belong to the opened files."""
    check = checker._Checker("gui/x.py", "")
    found = set()
    for where, text in _texts(root):
        rest = text
        while (inner := re.sub(rf"{_OPEN}[^{_OPEN}{_CLOSE}]*{_CLOSE}", " ", rest)) != rest:
            rest = inner
        for name in data:
            rest = rest.replace(name, " ")
        if check._is_prose(rest) and not Path(text).is_absolute():
            found.add(f"{where}: {text[:160]!r}")
    return sorted(found)


def _switch(app) -> None:
    i18n.set_lang("qq")
    app.processEvents()


def _pages(app, screen) -> Iterator[str]:
    """Each navigation entry of an ECU screen, selected in turn."""
    for key in list(screen._nav_items):
        screen.select(key)
        app.processEvents()
        yield key


def _open_gateway(win, folder: Path, synth) -> QWidget:
    for name, data in zip(("Cflash.bin", "Dflash.bin", "Uflash.bin"), synth, strict=True):
        (folder / name).write_bytes(data)
    win.open_folder(str(folder))
    return win.ecu_screen


def _open_fpke(win, folder: Path, _synth) -> QWidget:
    from test_fpke import build_synthetic_extra_area, build_synthetic_fpke_dflash

    (folder / "Dflash.bin").write_bytes(build_synthetic_fpke_dflash())
    (folder / "ExtraArea.bin").write_bytes(build_synthetic_extra_area())
    win.open_folder(str(folder))
    return win.fpke_screen


def _open_kombi(win, folder: Path, _synth) -> QWidget:
    from test_kombi import _build_synthetic_kombi_records

    from contitool.core.kombi import build_kombi_eel_dflash

    (folder / "Dflash.bin").write_bytes(build_kombi_eel_dflash(_build_synthetic_kombi_records()))
    win.open_folder(str(folder))
    return win.kombi_screen


def _open_elv(win, folder: Path, _synth) -> QWidget:
    from test_elv import make_synth_elv_dflash

    dump = folder / "elv.bin"
    dump.write_bytes(make_synth_elv_dflash())
    win.elv_screen.open_from_dflash_file(dump)
    return win.elv_screen


def _open_mrr(win, _folder: Path, _synth) -> QWidget:
    from test_mrr import FakeMrrBus

    from contitool.can.mrr import can_mrr_status

    win.mrr_screen.open_from_status_result(can_mrr_status("fake", bus=FakeMrrBus(sw_profile="0192")))
    return win.mrr_screen


def _open_bcm(win, _folder: Path, _synth) -> QWidget:
    from test_bcm import FakeBcmBus

    from contitool.can.bcm import can_bcm_status

    win.bcm_screen.open_from_read_result(can_bcm_status("fake", bus=FakeBcmBus(profile_id="ea_0511", freq_code=0x03)))
    return win.bcm_screen


def _open_ars4b(win, folder: Path, _synth) -> QWidget:
    report = {
        "passport": {"part_number": "2Q0907572AA", "sw_version": "0396"},
        "state": {"cp_active": False, "cp_counter": 0, "code_flash_patch": {"swap_patched": False, "swap_rows": []}},
    }
    source = folder / "report.json"
    source.write_text(json.dumps(report), encoding="utf-8")
    win.ars4b_screen.open_offline(source)
    return win.ars4b_screen


@pytest.mark.parametrize("mode", ["start", "bus", "terminal"])
def test_general_screens_follow_the_language(window, mode: str) -> None:
    app, win = window
    if mode != "start":
        win.set_mode({"bus": "bus", "terminal": "term"}[mode])
    win._set_console_visible(True)
    app.processEvents()
    _switch(app)
    missed = _unmarked(win)
    assert not missed, "\n".join(missed)


@pytest.mark.parametrize(
    "opener", [_open_gateway, _open_fpke, _open_kombi, _open_elv, _open_mrr, _open_bcm, _open_ars4b]
)
def test_ecu_screens_follow_the_language(
    window, tmp_path: Path, opener, synth_cflash: bytes, synth_dflash: bytes, synth_uflash: bytes
) -> None:
    app, win = window
    folder = tmp_path / "dumps"
    folder.mkdir()
    screen = opener(win, folder, (synth_cflash, synth_dflash, synth_uflash))
    app.processEvents()
    missed = {}
    for key in _pages(app, screen):
        i18n.set_lang("en")
        _switch(app)  # live, with this page in view
        if found := _unmarked(screen.window()):
            missed[key] = found
    i18n.set_lang("en")
    win.set_mode("bus")
    _switch(app)  # with the ECU out of view
    win.set_mode("ecu")
    app.processEvents()
    if found := _unmarked(screen.window()):
        missed["back from the bus view"] = found
    assert not missed, json.dumps(missed, ensure_ascii=False, indent=1)


def _dialogs(win, folder: Path, dflash: bytes) -> dict[str, Callable[[], QWidget]]:
    """The secondary windows, with enough data to show their conditional parts."""
    from test_fpke import build_synthetic_fpke_dflash

    from contitool.core import analyze_dflash
    from contitool.core.fpke import analyze_fpke_dflash
    from contitool.core.fpke_dataset import analyze_fpke_dataset
    from contitool.core.bcm_transfer import BcmBackup
    from contitool.gui.connection import ConnectionDialog
    from contitool.gui.dialogs import ars4b, cluster, crypto, zdc
    from contitool.gui.dialogs.bcm_compare import BcmCompareDialog
    from contitool.gui.dialogs.cp import CpBindDialog
    from contitool.gui.dialogs.fpke_dataset import FpkeFuelTankDialog
    from contitool.gui.dialogs.guide import GuideDialog
    from contitool.gui.dialogs.problem_report import ReportPreviewDialog
    from contitool.gui.dialogs.restore import RestoreDialog
    from contitool.gui.dialogs.settings import SettingsDialog
    from contitool.gui.dialogs.sync_calculator import ClusterSyncCalculatorDialog
    from contitool.gui.screens import bcm, elv
    from contitool.gui.screens.fpke import FpkeCanDialog, FpkeCoilKeyLearnDialog
    from contitool.report import ReportContents, ReportEntry

    cluster_dump = build_synthetic_fpke_dflash()
    info = analyze_fpke_dflash(cluster_dump)
    part = {"part_number": "2Q0907572AA", "parent": win}

    def bcm_comparison() -> QWidget:
        dialog = BcmCompareDialog(win)
        for side, other in (("A", b"1"), ("B", b"22")):
            dialog.backups[side] = BcmBackup({0x20: b"1", 0x2B: other, 0xA1: other}, {"fazit": "F"}, name="nvm.bin")
        dialog._show()
        return dialog

    def warned_calculator() -> QWidget:
        """The cluster lists a gearbox, but only the engine CS is known: the result comes with a warning."""
        dialog = ClusterSyncCalculatorDialog(win, conn=win.conn, runner=win.runner, dflash_bytes=cluster_dump)
        dialog.ed_ecu_cs.setText("00112233445566778899AABBCCDDEEFF")
        return dialog

    return {
        "adapter": lambda: ConnectionDialog(win.conn, win),
        "settings": lambda: SettingsDialog(win, win.conn),
        "guide": lambda: GuideDialog(win),
        "restore": lambda: RestoreDialog(win),
        "calculator": warned_calculator,
        "empty calculator": lambda: ClusterSyncCalculatorDialog(win),
        "learning": lambda: FpkeCoilKeyLearnDialog(win.conn, win.runner, dflash_info=info, parent=win),
        "cluster CAN": lambda: FpkeCanDialog(win.conn, win.runner, parent=win),
        "cluster ODX": lambda: cluster._FpkeOdxSignDialog(parent=win),
        "cluster DTC": lambda: cluster.FpkeDtcDialog([{"code": "844000", "status": 9}], parent=win),
        "fuel tank": lambda: FpkeFuelTankDialog(win, analyze_fpke_dataset(cluster_dump)),
        "CP banks": lambda: CpBindDialog(analyze_dflash(dflash), win),
        "RSA key": lambda: crypto.RsaKeyDialog("swap", win),
        "FSC": lambda: crypto.FscDialog(parent=win),
        "ODX": lambda: crypto.OdxSignDialog(parent=win),
        "radar FSC": lambda: crypto.MrrFscDialog(parent=win),
        "FPA": lambda: zdc.FpaEditorDialog(dflash, parent=win),
        "MKE": lambda: zdc.MkeEditorDialog(dflash, win),
        "range": lambda: zdc.RangeEditorDialog(dflash, win),
        "SSA": lambda: zdc.SsaEditorDialog(dflash, win),
        "BEM": lambda: zdc.BemEditorDialog(dflash, win),
        "ZDC blocks": lambda: zdc.ZdcPassportBlocksDialog(dflash, win),
        "radar keys": lambda: ars4b.Ars4bWriteKeysDialog(new_ika="00" * 16, new_gfa="11" * 16, **part),
        "radar flash": lambda: ars4b.Ars4bFlashDialog(image_name="i.bin", image_bytes=1024, driver_name="d.bin", **part),
        "radar patch": lambda: ars4b.Ars4bAutoPatchDialog(driver_name="d.bin", cp_off=True, swap_groups=(8, 3, 4, 7), **part),
        "radar ODX": lambda: ars4b.Ars4bOdxPatchFlashDialog(
            source_name="s.odx", sw_label="0396", has_db51=True, cp_off=True, swap_groups=None, **part
        ),
        "BCM keys": lambda: bcm.BcmReadKeysDialog(parent=win),
        "BCM repair": lambda: bcm.BcmRepairNvmDialog(cp_active=True, parent=win),
        "BCM NvM": lambda: bcm.BcmWriteNvmDialog(
            BcmBackup({0xA1: b"1", 0x2B: b"2"}, {"part_number": "A"}, name="nvm.bin"), passport={"part_number": "B"}, parent=win),
        "BCM comparison": bcm_comparison,
        "report preview": lambda: ReportPreviewDialog(win, ReportContents(
            [ReportEntry("issue.md", ""), ReportEntry("dumps/Dflash.bin", b"1")], ["can.jsonl"])),
        "ELV IDp": lambda: elv.ElvReadIdpDialog(idac_locked=True, parent=win),
    }


def test_secondary_windows_open_in_the_current_language(window, tmp_path: Path, synth_dflash: bytes) -> None:
    app, win = window
    _switch(app)
    missed = {}
    for name, build in _dialogs(win, tmp_path, synth_dflash).items():
        dialog = build()
        dialog.show()
        app.processEvents()
        if found := _unmarked(dialog):
            missed[name] = found
        dialog.close()
        dialog.deleteLater()
    app.processEvents()
    assert not missed, json.dumps(missed, ensure_ascii=False, indent=1)


def test_the_report_window_stays_open_and_follows_the_language(window, tmp_path: Path) -> None:
    from contitool.gui.dialogs.problem_report import ProblemReportDialog
    from contitool.report import Failure

    app, win = window
    win.conn.interface = "dpdu"  # with the VNCI notice
    dialog = ProblemReportDialog(win, Failure("ISO-TP", "0x7F 0x22"), win.conn)
    dialog.setModal(False)
    dialog.show()
    try:
        dialog.create(tmp_path / "report.zip", open_browser=False)
        app.processEvents()
        _switch(app)
        assert not _unmarked(dialog, (*_DATA, "ISO-TP", str(tmp_path / "report.zip"))), "live"
        assert dialog.lbl_status.text().startswith(_OPEN)
        for language in ("it", "zh", "ru"):
            i18n.set_lang(language)
            assert dialog.btn_create.text() == bundled()[language].messages["ui.dialog.problem_report.save_report"]
    finally:
        dialog.close()
    i18n.set_lang("en")  # a closed window no longer listens
    assert dialog.btn_create.text() == bundled()["ru"].messages["ui.dialog.problem_report.save_report"]


def test_the_log_makes_room_for_the_vnci_notice(window, monkeypatch: pytest.MonkeyPatch) -> None:
    from contitool.gui import motion

    monkeypatch.setattr(motion, "enabled", lambda _widget: False)
    app, win = window

    def show_notice(show: bool) -> None:
        win.conn.interface, win.conn.port = ("dpdu", "test") if show else ("slcan", "")
        win._refresh_header()
        app.processEvents()
        app.processEvents()
        assert win.vnci_banner.isVisible() == show

    win.resize(1180, 840)
    win._set_console_visible(True)
    show_notice(False)
    page, log = win.stack.height(), win.console.height()
    show_notice(True)
    assert 120 <= win.console.height() < log
    assert win.stack.height() >= page - 2 or win.console.height() == 120
    show_notice(False)
    assert (win.stack.height(), win.console.height()) == (page, log)

    win.splitter.setSizes([400, 240])  # the user drags the handle
    win.splitter.splitterMoved.emit(400, 1)
    chosen = win.console.height()
    show_notice(True)
    assert win.console.height() == chosen
