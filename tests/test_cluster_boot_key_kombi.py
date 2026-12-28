"""The FBL RSA key actions belong to FPK_E; a Kombi dump must never be edited at the FPK_E key address."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QMessageBox, QPushButton

from contitool.core.fpke import FPKE_STOCK_FBL_RSA_MODULUS_BE, analyze_fpke_dflash_fbl_key
from contitool.core.kombi import build_kombi_eel_dflash
from contitool.gui.connection import CanConnection
from contitool.gui.screens.fpke import FpkeScreen
from contitool.gui.screens.kombi import KombiScreen
from contitool.gui.worker import OperationRunner
from contitool.i18n import tr
from contitool.progress import OperationReporter
from test_fpke import build_synthetic_fpke_dflash
from test_kombi import _build_synthetic_kombi_records

CUSTOM_MODULUS_BE = b"\x80" + b"\x11" * 126 + b"\x01"

ACTIONS: dict[str, Callable[[FpkeScreen, Path], None]] = {
    "generate": lambda screen, _key: screen.generate_and_embed_fbl_rsa_key(),
    "from_file": lambda screen, key: screen.embed_fbl_rsa_key_from_file(key),
    "from_file_dialog": lambda screen, _key: screen.embed_fbl_rsa_key_from_file(),
    "restore_stock": lambda screen, _key: screen.restore_stock_fbl_rsa_key(),
}


class _InlineRunner(OperationRunner):
    """Runs the task at once, so that an exception reaches the test instead of the worker's error dialog."""

    def run_task(self, title: str, func: Callable[..., Any], *_args: Any, on_success: Any = None, **_kw: Any) -> bool:
        result = func(OperationReporter())
        if on_success is not None:
            on_success(result)
        return True


@pytest.fixture
def open_screen(tmp_path: Path) -> Iterator[Callable[[type[FpkeScreen], bytes], FpkeScreen]]:
    assert QApplication.instance() or QApplication([])
    screens: list[FpkeScreen] = []

    def _open(cls: type[FpkeScreen], dump: bytes) -> FpkeScreen:
        folder = tmp_path / "dump"
        folder.mkdir()
        (folder / "Dflash.bin").write_bytes(dump)
        screen = cls(CanConnection(), _InlineRunner())
        screens.append(screen)
        screen.open_from_files({"dflash": folder / "Dflash.bin"}, folder=folder)
        screen.select("boot")
        assert screen._key == "boot"
        return screen

    yield _open
    for screen in screens:
        screen.deleteLater()


@pytest.fixture
def key_file(tmp_path: Path) -> Path:
    path = tmp_path / "key.bin"
    path.write_bytes(CUSTOM_MODULUS_BE)
    return path


def _buttons(screen: FpkeScreen) -> dict[str, bool]:
    return {btn.text(): btn.isEnabled() for btn in screen.page_area.widget().findChildren(QPushButton)}


def _labels(screen: FpkeScreen) -> list[str]:
    return [lbl.text() for lbl in screen.page_area.widget().findChildren(QLabel)]


@pytest.mark.parametrize("action", ACTIONS)
def test_kombi_key_actions_explain_and_change_nothing(
    action: str, open_screen: Any, key_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _unexpected(*_args: Any, **_kw: Any) -> None:
        raise AssertionError("no dialog expected")

    monkeypatch.setattr(QFileDialog, "getOpenFileName", _unexpected)
    monkeypatch.setattr(QMessageBox, "warning", _unexpected)
    screen = open_screen(KombiScreen, build_kombi_eel_dflash(_build_synthetic_kombi_records()))
    folder = screen.document.folder
    before = screen.document.working_dflash_bytes
    notes: list[str] = []
    screen.note.connect(notes.append)

    ACTIONS[action](screen, key_file)

    assert notes == [tr("ui.cluster.boot.fbl_key_unavailable_kombi")]
    assert screen.document.working_dflash_bytes == before
    assert screen.is_dflash_modified is False
    assert screen.document.fbl_key_file is None
    assert [p.name for p in folder.iterdir()] == ["Dflash.bin"]  # no key pair and no edited copy left behind


def test_kombi_boot_page_disables_key_actions(open_screen: Any) -> None:
    screen = open_screen(KombiScreen, build_kombi_eel_dflash(_build_synthetic_kombi_records()))
    assert screen._nav_items["boot"].isHidden()

    buttons = _buttons(screen)
    assert buttons[tr("ui.cluster.boot.generate_embed_key")] is False
    assert buttons[tr("ui.cluster.boot.file")] is False
    assert tr("common.restore_vag_key") not in buttons
    labels = _labels(screen)
    assert tr("ui.cluster.boot.fbl_key_unavailable") in labels
    assert tr("ui.cluster.boot.fbl_key_unavailable_kombi") in labels
    assert "0xFF20ED00" not in labels


def test_fpke_key_actions_still_edit_the_dump(open_screen: Any, key_file: Path) -> None:
    screen = open_screen(FpkeScreen, build_synthetic_fpke_dflash())
    notes: list[str] = []
    screen.note.connect(notes.append)

    def key() -> dict[str, Any]:
        return analyze_fpke_dflash_fbl_key(screen.document.working_dflash_bytes)

    buttons = _buttons(screen)
    for name in ("ui.cluster.boot.generate_embed_key", "ui.cluster.boot.file", "common.restore_vag_key"):
        assert buttons[tr(name)] is True
    labels = _labels(screen)
    assert "0xFF20ED00" in labels
    assert tr("ui.cluster.boot.fbl_key_unavailable_kombi") not in labels

    ACTIONS["from_file"](screen, key_file)
    assert key()["modulus_be_hex"] == CUSTOM_MODULUS_BE.hex().upper()

    ACTIONS["restore_stock"](screen, key_file)
    assert key()["modulus_be_hex"] == FPKE_STOCK_FBL_RSA_MODULUS_BE.hex().upper()

    ACTIONS["generate"](screen, key_file)
    assert key()["state"] == "custom"
    assert screen.document.fbl_key_file is not None and screen.document.fbl_key_file.is_file()
    assert len(notes) == 3
