"""Live switching, application restart preferences and translator actions in real Qt widgets."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialogButtonBox, QFileDialog

from contitool import i18n
from contitool.gui.app import create_window, resolve_startup_lang
from contitool.gui.dialogs.disclaimer import DisclaimerDialog
from contitool.gui.dialogs.languages import LanguagesDialog
from contitool.gui.language import LANGUAGE_SETTING
from contitool.localization.catalog import (
    PACK_DIRECTORY_ENV,
    Catalog,
    bundled,
    read_catalog,
    serialize,
)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    previous = i18n.get_lang()
    with monkeypatch.context() as environment:
        environment.setenv(PACK_DIRECTORY_ENV, str(tmp_path / "languages"))
        i18n.reload_languages()
        i18n.set_lang("ru")
        app, win = create_window()
        settings = QSettings()
        saved = settings.value(LANGUAGE_SETTING)
        try:
            win.resize(940, 640)
            win.show()
            app.processEvents()
            yield app, win
        finally:
            win.close()
            app.processEvents()
            if saved is None:
                settings.remove(LANGUAGE_SETTING)
            else:
                settings.setValue(LANGUAGE_SETTING, saved)
    i18n.reload_languages()
    i18n.set_lang(previous)


def _french(scan: str = "Analyser le bus") -> Path:
    directory = i18n.language_directory()
    directory.mkdir(exist_ok=True, parents=True)
    pack = Catalog(
        "fr",
        "Français",
        {
            "common.file": "Fichier",
            "common.cancel": "Annuler",
            "ui.start.scan_bus": scan,
            "ui.dialog.disclaimer.continue": "Continuer",
            "ui.language.title": "Langues et traductions",
            "labels.targets.full_can_bus": "Tout le bus CAN",
        },
    )
    path = directory / "fr.json"
    path.write_text(serialize(pack), encoding="utf-8")
    return path


def test_all_shipped_languages_are_selectable_without_losing_the_workspace(window) -> None:
    app, win = window
    switch = win.header.language
    assert switch.selector.isVisible()
    names = i18n.available_languages()
    assert {"en": "English", "tr": "Türkçe", "zh": "简体中文", "ru": "Русский"}.items() <= names.items()
    assert switch.language_actions.keys() == names.keys()
    for code in (*(code for code in names if code != "ru"), "ru"):
        name = names[code]
        win.start_screen.set_target_kind("fpke")
        action = switch.language_actions[code]
        assert action.text() == name
        action.trigger()
        app.processEvents()
        assert switch.selector.text() == code.upper()
        assert action.isChecked()
        assert i18n.get_lang() == resolve_startup_lang() == code
        assert win.start_screen.selected_target_kind() == "fpke"
        assert win.start_screen.btn_read.text() == bundled()[code].messages["ui.start.read_17_cluster"]
        assert win.menu_file.title() == bundled()[code].messages["common.file"]
        assert not win.runner.is_busy


def test_start_screen_fits_the_narrow_window_in_every_language(window) -> None:
    app, win = window
    for code in bundled():
        i18n.set_lang(code)
        app.processEvents()
        assert not win.start_screen.scroll_area.horizontalScrollBar().maximum(), code


def test_main_window_and_disclaimer_switch_together_and_save_the_selection(
    window, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, win = window
    _french()
    i18n.reload_languages()
    popup = DisclaimerDialog(win)
    popup.show()
    try:
        picker = popup.language
        assert picker.selector.isVisible()
        assert picker.manage_action is None
        assert win.header.language.manage_action is not None
        assert picker.language_actions["fr"].text() == "Français"
        picker.language_actions["fr"].trigger()
        app.processEvents()
        assert win.menu_file.title() == "Fichier"
        assert win.start_screen.btn_scan.text() == "Analyser le bus"
        assert win.start_screen._target_cards["all"].lbl_name.text() == "Tout le bus CAN"
        assert popup.btn_ok.text() == "Continuer"
        assert QSettings().value(LANGUAGE_SETTING) == "fr"
        assert resolve_startup_lang() == "fr"
        monkeypatch.setenv("CONTI_CP_LANG", "ru")
        assert resolve_startup_lang() == "ru"
        assert resolve_startup_lang(explicit_lang="en") == "en"
        assert QSettings().value(LANGUAGE_SETTING) == "fr"
        picker.language_actions["fr"].trigger()
        assert picker.language_actions["fr"].isChecked()
        assert win.header.language.language_actions["fr"].isChecked()
        assert win.header.language.selector.text() == "FR"
    finally:
        popup.reject()


def test_reload_same_language_keeps_current_selection_then_handles_removal(window) -> None:
    app, win = window
    original = _french()
    i18n.reload_languages()
    picker = win.header.language
    picker.language_actions["fr"].trigger()
    win.start_screen.set_target_kind("mrr")
    dialog = LanguagesDialog(win)
    dialog.show()
    try:
        assert dialog.windowTitle() == "Langues et traductions"
        assert dialog.language_code == "fr"
        _french("Rechercher les calculateurs")
        dialog.refresh.trigger()
        app.processEvents()
        assert i18n.get_lang() == "fr"
        assert win.start_screen.selected_target_kind() == "mrr"
        assert win.start_screen.btn_scan.text() == "Rechercher les calculateurs"
        original.unlink()
        dialog.refresh.trigger()
        app.processEvents()
        assert i18n.get_lang() == "en"
        assert win.start_screen.selected_target_kind() == "mrr"
        assert "fr" not in picker.language_actions
        assert dialog.language_code == "en"
        assert win.start_screen.btn_scan.text() == "Scan CAN bus"
    finally:
        dialog.reject()


def test_translation_files_menu_and_non_destructive_cancel(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, win = window
    dialog = LanguagesDialog(win)
    dialog.show()
    initial = QSettings().value(LANGUAGE_SETTING)
    try:
        visited = []
        monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: visited.append(url.toLocalFile()) or True)
        dialog.open_folder.trigger()
        assert [Path(folder) for folder in visited] == [i18n.language_directory()]
        assert i18n.language_directory().is_dir()
        output = tmp_path / "en.json"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(output), ""))
        dialog.template.trigger()
        template = read_catalog(output)
        assert template.messages == bundled()["en"].messages
        assert template.source.keys() == template.messages.keys()
        (i18n.language_directory() / "fr.json").write_text("bad", encoding="utf-8")
        dialog.refresh.trigger()
        app.processEvents()
        assert dialog.details.isVisible()
        assert dialog.language_code == "ru"
        _french()
        dialog.refresh.trigger()
        assert not dialog.details.isVisible()
        dialog.languages.setCurrentIndex(dialog.languages.findData("fr"))
        assert dialog.language_code == "fr"
        assert "6" in dialog.coverage.text()
        assert i18n.get_lang() == "ru"
    finally:
        dialog.reject()
    assert QSettings().value(LANGUAGE_SETTING) == initial


def test_narrow_picker_can_wrap_a_long_community_label(window) -> None:
    app, win = window
    title = "Centrale électrique et électronique de carrosserie"
    pack = Catalog("fr", "Français", {"labels.targets.central_electrics": title})
    directory = i18n.language_directory()
    directory.mkdir(exist_ok=True, parents=True)
    (directory / "fr.json").write_text(serialize(pack), encoding="utf-8")
    i18n.reload_languages()
    i18n.set_lang("fr")
    app.processEvents()
    start = win.start_screen
    name = start._target_cards["bcm"].lbl_name
    assert name.text() == title
    assert name.wordWrap()
    assert name.height() >= name.heightForWidth(name.width()) - 1
    assert start.scroll_area.horizontalScrollBar().maximum() == 0


def test_native_qt_button_captions_follow_contitool(window) -> None:
    app, _win = window
    directory = i18n.language_directory()
    directory.mkdir(exist_ok=True, parents=True)
    (directory / "it.json").write_text(serialize(Catalog("it", "Italiano", {"common.file": "File"})), encoding="utf-8")
    i18n.reload_languages()
    role = QDialogButtonBox.StandardButton.Cancel
    buttons = QDialogButtonBox(role)
    for code, text in (("ru", "Отмена"), ("en", "Cancel"), ("it", "Annulla"), ("ru", "Отмена")):
        i18n.set_lang(code)
        app.processEvents()
        assert buttons.button(role).text().replace("&", "") == text


def test_opening_the_menu_offers_a_pack_added_while_running(window) -> None:
    app, win = window
    picker = win.header.language
    assert "fr" not in picker.language_actions
    path = _french()
    picker.selector.menu().aboutToShow.emit()
    app.processEvents()
    assert picker.language_actions["fr"].text() == "Français"
    path.unlink()
    picker.selector.menu().aboutToShow.emit()
    assert "fr" not in picker.language_actions


def test_saved_language_survives_a_missing_pack(window, monkeypatch: pytest.MonkeyPatch) -> None:
    app, win = window
    monkeypatch.setattr("contitool.gui.app.detect_gui_system_lang", lambda: "en")
    path = _french()
    i18n.reload_languages()
    win.header.language.language_actions["fr"].trigger()
    path.unlink()
    i18n.reload_languages()
    app.processEvents()
    assert i18n.get_lang() == resolve_startup_lang() == "en"
    assert QSettings().value(LANGUAGE_SETTING) == "fr"
    _french()
    i18n.reload_languages()
    assert resolve_startup_lang() == "fr"


def test_bus_pin_mode_and_filter_labels_follow_all_five_languages(window) -> None:
    """These texts used to be literals in the GUI code and stayed English everywhere."""
    from contitool.gui.dialogs.zdc import _slot_short_name
    from contitool.gui.targets import TARGETS
    from contitool.gui.widgets.pinout_card import PinoutCard

    app, _win = window
    directory = i18n.language_directory()
    directory.mkdir(exist_ok=True, parents=True)
    draft = Path(__file__).parent.parent / "translations" / "drafts" / "it.json"
    (directory / "it.json").write_bytes(draft.read_bytes())
    i18n.reload_languages()
    assert not i18n.language_problems()
    targets = {target.code: target for target in TARGETS}
    card = PinoutCard()
    expected = {
        "en": ("Diagnosis CAN", "Extended CAN", "Komfort CAN", "Pin 9", "Individual", "All Files"),
        "ru": ("Диагностический CAN", "Extended CAN", "Komfort CAN", "Pin 9", "Individual", "Все файлы"),
        "tr": ("Tanılama CAN", "Extended CAN", "Komfort CAN", "Pin 9", "Individual", "Tüm dosyalar"),
        "zh": ("诊断 CAN", "Extended CAN", "Komfort CAN", "引脚 9", "个性化", "所有文件"),
        "it": ("CAN Diagnosi", "CAN Extended", "CAN Comfort", "Pin 9", "Individual", "Tutti i file"),
    }
    try:
        for language, (diagnosis, extended, komfort, pin, individual, all_files) in expected.items():
            i18n.set_lang(language)
            app.processEvents()
            assert targets["all"].protocol.startswith(f"{diagnosis}   ·   ")
            assert targets["mrr"].protocol.startswith(f"{extended}   ·   ")
            assert targets["elv"].protocol.startswith(f"{komfort}   ·   ")
            assert pin in [number.text() for number, _name, _description in card._pin_labels]
            assert _slot_short_name(7) == individual
            assert i18n.tr("common.all_files") == all_files
    finally:
        card.close()


def test_file_dialog_filters_have_no_english_literals() -> None:
    import ast

    root = Path(__file__).parent.parent / "src" / "contitool" / "gui"
    found = []
    for path in sorted(root.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                continue
            text = node.value
            # The VVDI / Autel filter still belongs to a Russian/English pair awaiting separate review.
            if "(*" in text and "Immo Data 189 B" not in text and ("All" in text or text.startswith(("Binary", "Text"))):
                found.append(f"{path.name}:{node.lineno}: {text}")
    assert not found
