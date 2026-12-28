"""Opening a unit never closes another one, with or without a bus scan before it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from contitool.gui import app as gui_app, main_window

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("j533", "fpke", "kombi", "bcm", "mrr", "ars4b", "elv")


def _pump() -> None:
    for _ in range(4):
        QApplication.processEvents()


@pytest.fixture
def window(monkeypatch: pytest.MonkeyPatch):
    # The invented files are the only complete set for these units; the refusal itself is covered by test_demo.
    monkeypatch.setattr(main_window.demo_mode, "refused", lambda *_a, **_k: False)
    monkeypatch.setattr(QMessageBox, "question", lambda *_a, **_k: QMessageBox.StandardButton.Yes)
    _app, win = gui_app.create_window()
    win.resize(1180, 820)
    win.show()
    _pump()
    assert win.demo_bar is None and not win.bus_screen.has_scan
    yield win
    win.close()


def _open(win: Any, kind: str, as_files: bool) -> None:
    folder = ROOT / "examples" / kind
    if as_files:
        win._load_paths(sorted(p for p in folder.glob("*.bin")))
    else:
        win.open_folder(str(folder))
    _pump()


def _tabs(win: Any) -> set[str]:
    return {key for key, tab in win.header.units.items() if tab.isVisible()}


@pytest.mark.parametrize("as_files", [False, True])
@pytest.mark.parametrize("cluster", ["fpke", "kombi"])
@pytest.mark.parametrize("gateway_first", [True, False])
def test_gateway_and_cluster_stay_open_together(window: Any, cluster: str, gateway_first: bool, as_files: bool) -> None:
    order = ("j533", cluster) if gateway_first else (cluster, "j533")
    for kind in order:
        _open(window, kind, as_files)
        assert window._active_screen == kind
    assert _tabs(window) == set(order)
    assert all(window._documents[kind].is_open for kind in order)


def test_edits_of_a_cluster_survive_opening_a_gateway(window: Any) -> None:
    _open(window, "kombi", False)
    document = window.kombi_screen.document
    document.working_dflash_bytes = bytes([document.working_dflash_bytes[0] ^ 1]) + document.working_dflash_bytes[1:]
    assert window.kombi_screen.is_dflash_modified
    _open(window, "j533", False)
    assert window.kombi_screen.document is document and window.kombi_screen.is_dflash_modified


def test_every_tab_leads_to_its_own_unit(window: Any) -> None:
    opened = []
    for kind in ("j533", "fpke", "kombi", "elv"):
        _open(window, kind, False)
        opened.append(kind)
        assert _tabs(window) == (set(opened) if len(opened) > 1 else set())
    parts = {kind: window._documents[kind].part_number for kind in opened}
    for kind in [*opened, *reversed(opened)]:
        window.header.units[kind].click()
        _pump()
        assert window.stack.currentWidget() is window._screens[kind]
        assert window._active_unit() == kind and window.header.units[kind].isChecked()
        assert {k: window._documents[k].part_number for k in opened} == parts

    window.header.units["fpke"].click()
    window.close_ecu()
    _pump()
    assert _tabs(window) == set(opened) - {"fpke"}
    assert not window.fpke_screen.is_open and window.ws.is_open and window.kombi_screen.is_open


def test_reopening_the_same_kind_replaces_only_that_one(window: Any) -> None:
    for kind in ("j533", "kombi", "j533"):
        _open(window, kind, False)
    assert _tabs(window) == {"j533", "kombi"} and window._active_screen == "j533"


@pytest.mark.parametrize("kind", ["fpke", "kombi"])
def test_restoring_a_cluster_keeps_the_gateway(window: Any, kind: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _open(window, "j533", False)
    screen = window._screens[kind]
    asked: list[str] = []
    monkeypatch.setattr(screen, "restore_dflash_from_file", lambda: asked.append(kind))
    window._restore_cluster_backup(kind, {"ident": []})
    _pump()
    assert asked == [kind] and window._active_screen == kind and window.ws.is_open
