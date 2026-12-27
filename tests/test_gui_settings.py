"""General settings, language pack management, the working folder and small or scaled screens."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QFileDialog, QMessageBox

from contitool import i18n, storage
from contitool.gui import motion, preferences
from contitool.gui.app import create_window, resolve_startup_lang
from contitool.gui.dialogs import languages as languages_module
from contitool.gui.dialogs.languages import LanguagesDialog
from contitool.gui.dialogs.settings import SettingsDialog
from contitool.gui.language import LANGUAGE_SETTING
from contitool.gui.workspace import recent_folders
from contitool.localization import packs
from contitool.localization.catalog import (
    BUNDLED_DIR,
    PACK_DIRECTORY_ENV,
    Catalog,
    bundled,
    read_catalog,
    serialize,
)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FRENCH = {"common.file": "Fichier", "common.cancel": "Annuler"}


@pytest.fixture
def window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    with monkeypatch.context() as environment:
        environment.setenv(PACK_DIRECTORY_ENV, str(tmp_path / "languages"))
        i18n.reload_languages()
        i18n.set_lang("en")
        app, win = create_window()
        win.show()
        app.processEvents()
        yield app, win
        win.close()
        app.processEvents()
    i18n.reload_languages()


def _pack(path: Path, code: str = "fr", name: str = "Français", messages: dict[str, str] | None = None) -> Path:
    path.write_text(serialize(Catalog(code, name, FRENCH if messages is None else messages)), encoding="utf-8")
    return path


def _pick(monkeypatch: pytest.MonkeyPatch, method: str, path: Path | str) -> None:
    result = str(path) if method == "getExistingDirectory" else (str(path), "")
    monkeypatch.setattr(QFileDialog, method, lambda *_args: result)


def _answer(monkeypatch: pytest.MonkeyPatch, answer: QMessageBox.StandardButton) -> list[str]:
    asked: list[str] = []
    monkeypatch.setattr(QMessageBox, "question", lambda *args: asked.append(args[2]) or answer)
    return asked


# ────────────────────────────── preferences ──────────────────────────────


@pytest.mark.parametrize("damaged", ["", "abc", "nan", "inf", ["1", "2"]])
def test_damaged_preferences_read_as_defaults(damaged: object) -> None:
    settings = QSettings()
    for key in ("terminal/bitrate", "updates/last_check", motion.SETTING, preferences.WINDOW_GEOMETRY):
        settings.setValue(key, damaged)
    assert preferences.read_number("terminal/bitrate", 500_000) == 500_000
    assert preferences.read_bool(motion.SETTING, True) is True
    app, win = create_window()
    win.restore_window()
    assert win.terminal.cmb_bitrate.currentData() == 500_000
    win.close()
    app.processEvents()


def test_language_can_return_to_the_system_choice(window, monkeypatch: pytest.MonkeyPatch) -> None:
    _app, win = window
    for module in ("contitool.gui.language", "contitool.gui.dialogs.settings", "contitool.gui.app"):
        monkeypatch.setattr(f"{module}.detect_gui_system_lang", lambda: "tr")
    dialog = SettingsDialog(win, win.conn)
    assert dialog.languages.currentData() == ""
    assert "Türkçe" in dialog.languages.currentText()
    dialog.btn_save.click()
    assert QSettings().value(LANGUAGE_SETTING) is None  # saving something else is not a language choice
    dialog = SettingsDialog(win, win.conn)
    dialog.languages.setCurrentIndex(dialog.languages.findData("zh"))
    dialog.reject()
    assert i18n.get_lang() == "en"
    dialog = SettingsDialog(win, win.conn)
    dialog.languages.setCurrentIndex(dialog.languages.findData("zh"))
    dialog.btn_save.click()
    assert i18n.get_lang() == resolve_startup_lang() == "zh"
    assert win.menu_file.title() == bundled()["zh"].messages["common.file"]
    dialog = SettingsDialog(win, win.conn)
    assert dialog.languages.currentData() == "zh"
    dialog.btn_defaults.click()
    assert i18n.get_lang() == "zh"
    dialog.btn_save.click()
    assert QSettings().value(LANGUAGE_SETTING) is None
    assert i18n.get_lang() == resolve_startup_lang() == "tr"


def test_rejected_preferences_keep_the_dialog_open(window, monkeypatch: pytest.MonkeyPatch) -> None:
    app, win = window
    monkeypatch.setattr(preferences, "store", lambda _values: False)
    dialog = SettingsDialog(win, win.conn)
    dialog.show()
    dialog.languages.setCurrentIndex(dialog.languages.findData("ru"))
    dialog.btn_save.click()
    app.processEvents()
    assert dialog.isVisible() and dialog.save_error.isVisible()
    assert i18n.get_lang() == "en"
    dialog.reject()


def test_window_size_and_position_are_remembered_inside_the_screen(window) -> None:
    app, win = window
    avail = win.screen().availableGeometry()
    win.resize(win.minimumWidth() + 10, win.minimumHeight() + 10)
    app.processEvents()
    size = win.size()
    win.close()
    assert QSettings().contains(preferences.WINDOW_GEOMETRY)
    _app, second = create_window()
    second.restore_window()
    assert second.size() == size
    second.move(avail.right() + 500, avail.bottom() + 500)  # that monitor is gone
    preferences.store({preferences.WINDOW_GEOMETRY: second.saveGeometry()})
    second.restore_window()
    assert avail.contains(second.frameGeometry())


# ────────────────────────────── working folder ──────────────────────────────


def test_working_folder_applies_on_save_and_survives_a_restart(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, win = window
    automatic = win.conn.out_dir
    chosen = tmp_path / "Dump è 测试"
    chosen.mkdir()
    monkeypatch.setattr(storage, "long_paths_enabled", lambda: True)
    _pick(monkeypatch, "getExistingDirectory", chosen)
    dialog = SettingsDialog(win, win.conn)
    assert not dialog.btn_automatic.isEnabled()
    dialog.btn_choose.click()
    dialog.reject()
    assert win.conn.out_dir == automatic
    assert not list(chosen.iterdir())  # Cancel leaves nothing behind

    dialog = SettingsDialog(win, win.conn)
    dialog.btn_choose.click()
    dialog.btn_save.click()
    root = chosen / storage.RUNS
    assert win.conn.out_dir == storage.runs_root() == root
    assert win._create_session_dir("PN_FZ", "read", dumps=True).is_relative_to(root)
    storage.set_custom_root(None)
    _app, second = create_window()
    assert second.conn.out_dir == root
    second.close()

    dialog = SettingsDialog(win, win.conn)
    dialog.btn_automatic.click()
    dialog.btn_save.click()
    assert win.conn.out_dir == storage.runs_root() == automatic
    assert not QSettings().contains(preferences.RUNS_FOLDER)


def test_missing_working_folder_falls_back_and_is_not_forgotten(window, tmp_path: Path) -> None:
    app, win = window
    automatic = win.conn.out_dir
    blocker = tmp_path / "drive"
    blocker.write_text("not a folder", encoding="utf-8")
    missing = blocker / storage.RUNS
    preferences.store({preferences.RUNS_FOLDER: str(missing)})
    _app, second = create_window()
    assert second.conn.out_dir == automatic
    dialog = SettingsDialog(second, second.conn)
    dialog.show()
    app.processEvents()
    assert dialog.folder_status.isVisible() and str(missing) in dialog.folder_status.label.text()
    dialog.btn_save.click()
    assert preferences.saved_runs_folder() == missing
    assert second.conn.out_dir == automatic
    blocker.unlink()  # reconnected
    dialog = SettingsDialog(second, second.conn)
    dialog.btn_save.click()
    assert second.conn.out_dir == missing
    second.close()


@pytest.mark.parametrize("saved", ["", "relative/folder", "bad\x00name"])
def test_unusable_saved_folder_is_ignored(saved: str) -> None:
    preferences.store({preferences.RUNS_FOLDER: saved})
    assert preferences.saved_runs_folder() is None


def test_unwritable_and_too_long_folders_are_refused(window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _app, win = window
    automatic = win.conn.out_dir
    _pick(monkeypatch, "getExistingDirectory", tmp_path)
    dialog = SettingsDialog(win, win.conn)

    def refuse(_root: Path) -> None:
        raise PermissionError("read-only")

    with monkeypatch.context() as patch:
        patch.setattr(storage, "long_paths_enabled", lambda: True)
        patch.setattr(storage, "check_writable", refuse)
        dialog.btn_choose.click()
        assert "read-only" in dialog.folder_status.label.text()
    with monkeypatch.context() as patch:
        patch.setattr(storage, "path_too_long", lambda _root: True)
        dialog.btn_choose.click()
        assert "260" in dialog.folder_status.label.text()
    dialog.btn_save.click()
    assert win.conn.out_dir == automatic
    assert not QSettings().contains(preferences.RUNS_FOLDER)


def test_path_limit_depends_on_windows_long_path_support(monkeypatch: pytest.MonkeyPatch) -> None:
    short, long = Path("C:/ContiTool/contitool_runs"), Path("C:/" + "x" * 120)
    monkeypatch.setattr(storage, "long_paths_enabled", lambda: False)
    assert not storage.path_too_long(short) and storage.path_too_long(long)
    monkeypatch.setattr(storage, "long_paths_enabled", lambda: True)
    assert not storage.path_too_long(long)


def test_working_folder_is_locked_during_an_operation(window) -> None:
    _app, win = window
    preferences.store({preferences.RUNS_FOLDER: str(win.conn.out_dir)})
    dialog = SettingsDialog(win, win.conn, busy=True)
    assert not dialog.btn_choose.isEnabled() and not dialog.btn_automatic.isEnabled()
    dialog.btn_defaults.click()
    dialog.btn_save.click()
    assert preferences.saved_runs_folder() == win.conn.out_dir


def test_recent_folders_are_cleared_only_on_save(window, tmp_path: Path) -> None:
    _app, win = window
    preferences.store({preferences.RECENT_FOLDERS: [str(tmp_path)]})
    dialog = SettingsDialog(win, win.conn)
    dialog.btn_recent.click()
    dialog.reject()
    assert recent_folders() == [tmp_path]
    dialog = SettingsDialog(win, win.conn)
    dialog.btn_recent.click()
    dialog.btn_save.click()
    assert recent_folders() == [] and tmp_path.is_dir()


# ────────────────────────────── language packs ──────────────────────────────


def test_import_accepts_a_renamed_download_and_keeps_the_replaced_pack(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _app, win = window
    source = _pack(tmp_path / "fr (1).json")
    _pick(monkeypatch, "getOpenFileName", source)
    dialog = LanguagesDialog(win)
    dialog.import_pack.trigger()
    installed = i18n.language_directory() / "fr.json"
    assert installed.read_bytes() == source.read_bytes()
    assert dialog.language_code == "fr" and i18n.get_lang() == "en"

    _pack(source, messages={**FRENCH, "common.file": "Dossier"})
    asked = _answer(monkeypatch, QMessageBox.StandardButton.No)
    dialog.import_pack.trigger()
    assert asked and read_catalog(installed).messages["common.file"] == "Fichier"
    _answer(monkeypatch, QMessageBox.StandardButton.Yes)
    dialog.import_pack.trigger()
    assert read_catalog(installed).messages["common.file"] == "Dossier"
    assert "Fichier" in installed.with_name("fr.json.bak").read_text(encoding="utf-8")
    assert not list(installed.parent.glob("*.tmp"))
    assert not i18n.language_problems()
    dialog.reject()


def test_import_replaces_a_pack_with_another_spelling(window, tmp_path: Path) -> None:
    i18n.language_directory().mkdir(parents=True)
    old = _pack(i18n.language_directory() / "pt_BR.json", "pt-BR", "Português")
    packs.install_pack(packs.inspect_pack(_pack(tmp_path / "new.json", "pt-BR", "Português (Brasil)")))
    assert not old.exists()
    assert i18n.reload_languages()["pt-BR"] == "Português (Brasil)"
    assert not i18n.language_problems()


def test_import_explains_unusable_files(window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _app, win = window
    dialog = LanguagesDialog(win)
    broken = tmp_path / "broken.json"
    cases = {
        "no new texts for Türkçe": _pack(tmp_path / "tr.json", "tr", "X", {"common.file": "Dosya"}),
        "usable translations": _pack(tmp_path / "empty.json", messages={"common.file": ""}),
        "Could not import": broken,
    }
    for data in (b"{", b"\xff\xfe{\x00", b"[]", json.dumps({"version": 1, "language": "../x"}).encode()):
        broken.write_bytes(data)
        for expected, path in cases.items():
            _pick(monkeypatch, "getOpenFileName", path)
            dialog.import_pack.trigger()
            assert expected in dialog.status.text()
    assert not list(i18n.language_directory().glob("*"))
    dialog.reject()


def test_import_reports_skipped_entries(window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _app, win = window
    messages = {**FRENCH, "ui.start.open_recent": "Ouvrir {wrong}", "obsolete.key": "x"}
    _pick(monkeypatch, "getOpenFileName", _pack(tmp_path / "x.json", messages=messages))
    dialog = LanguagesDialog(win)
    dialog.import_pack.trigger()
    assert dialog.status.text().endswith("2")
    assert not dialog.details.isHidden()
    # The export still has the rejected text for the translator to correct.
    output = tmp_path / "out.json"
    _pick(monkeypatch, "getSaveFileName", output)
    dialog.export_pack.trigger()
    exported = read_catalog(output, check_name=False)
    assert exported.messages["ui.start.open_recent"] == "Ouvrir {wrong}"
    assert exported.messages.keys() == bundled()["en"].messages.keys() == exported.source.keys()
    dialog.reject()


def test_every_bundled_language_can_be_exported_and_imported_as_a_variant(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _app, win = window
    dialog = LanguagesDialog(win)
    for code, catalog in bundled().items():
        output = tmp_path / f"{code}.json"
        _pick(monkeypatch, "getSaveFileName", output)
        dialog.languages.setCurrentIndex(dialog.languages.findData(code))
        assert not dialog.remove_pack.isEnabled()
        dialog.export_pack.trigger()
        assert read_catalog(output).messages == catalog.messages
    data = json.loads((tmp_path / "zh.json").read_text(encoding="utf-8"))
    data.update(language="zh-Hant", name="繁體中文")
    (tmp_path / "zh.json").write_text(json.dumps(data), encoding="utf-8")
    candidate = packs.inspect_pack(tmp_path / "zh.json")
    assert not candidate.issues.errors and not candidate.issues.missing
    dialog.reject()


def test_bundled_language_can_be_updated_replaced_and_restored(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, win = window
    monkeypatch.setattr(languages_module, "_move_to_trash", lambda target: target.unlink() or True)
    i18n.set_lang("tr")
    original = (BUNDLED_DIR / "tr.json").read_bytes()
    dialog = LanguagesDialog(win)
    exported = tmp_path / "tr.json"
    _pick(monkeypatch, "getSaveFileName", exported)
    dialog.export_pack.trigger()
    data = json.loads(exported.read_text(encoding="utf-8"))
    data["messages"].update({"common.file": "Belge", "ui.start.open_recent": "Aç {wrong}"})
    exported.write_text(json.dumps(data), encoding="utf-8")
    _pick(monkeypatch, "getOpenFileName", exported)

    asked = _answer(monkeypatch, QMessageBox.StandardButton.No)
    dialog.import_pack.trigger()
    installed = i18n.language_directory() / "tr.json"
    assert "Türkçe" in asked[0] and not installed.exists()
    _answer(monkeypatch, QMessageBox.StandardButton.Yes)
    dialog.import_pack.trigger()
    app.processEvents()
    assert win.menu_file.title() == "Belge"
    # Only the differences are stored, the rejected one included.
    first = read_catalog(installed)
    assert first.messages.keys() == {"common.file", "ui.start.open_recent"} == first.source.keys()
    assert i18n.language_updates("tr") == 1 and not dialog.details.isHidden()

    _pack(exported, "tr", "Türkçe", {"common.file": "Evrak"})
    dialog.import_pack.trigger()
    app.processEvents()
    assert win.menu_file.title() == "Evrak"
    assert read_catalog(installed.with_name("tr.json.bak"), check_name=False) == first
    dialog.export_pack.trigger()
    assert read_catalog(exported).messages == {**bundled()["tr"].messages, "common.file": "Evrak"}

    assert dialog.remove_pack.isEnabled()
    dialog.remove_pack.trigger()
    app.processEvents()
    assert not installed.exists() and win.menu_file.title() == "Dosya"
    assert i18n.get_lang() == dialog.language_code == "tr"
    assert not dialog.remove_pack.isEnabled()
    assert (BUNDLED_DIR / "tr.json").read_bytes() == original
    dialog.reject()


def test_damaged_update_can_be_removed_from_the_dialog(window, monkeypatch: pytest.MonkeyPatch) -> None:
    _app, win = window
    i18n.language_directory().mkdir(parents=True)
    path = i18n.language_directory() / "en.json"
    path.write_text("{", encoding="utf-8")
    dialog = LanguagesDialog(win)
    assert not dialog.details.isHidden() and dialog.remove_pack.isEnabled()
    monkeypatch.setattr(languages_module, "_move_to_trash", lambda target: target.unlink() or True)
    _answer(monkeypatch, QMessageBox.StandardButton.Yes)
    dialog.remove_pack.trigger()
    assert dialog.details.isHidden() and not i18n.language_problems()
    dialog.reject()


def test_removing_the_language_in_use_returns_to_english(
    window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, win = window
    packs.install_pack(packs.inspect_pack(_pack(tmp_path / "x.json")))
    i18n.reload_languages()
    i18n.set_lang("fr")
    path = i18n.language_directory() / "fr.json"
    monkeypatch.setattr(languages_module, "_move_to_trash", lambda target: target.unlink() or True)
    dialog = LanguagesDialog(win)
    _answer(monkeypatch, QMessageBox.StandardButton.No)
    dialog.remove_pack.trigger()
    assert path.exists()
    _answer(monkeypatch, QMessageBox.StandardButton.Yes)
    dialog.remove_pack.trigger()
    app.processEvents()
    assert not path.exists() and i18n.get_lang() == "en"
    assert dialog.languages.findData("fr") == -1
    dialog.reject()


# ────────────────────────────── resolutions and scale ──────────────────────────────

_PROBE = """
import sys
from PySide6.QtCore import QSettings
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "settings")
sys.argv = [sys.argv[1]]
from contitool.gui.app import create_window
from contitool.gui.connection import ConnectionDialog
from contitool.gui.dialogs.languages import LanguagesDialog
from contitool.gui.dialogs.settings import SettingsDialog
from contitool.i18n import available_languages, set_lang
app, win = create_window()
assert win.screen().devicePixelRatio() == float(sys.stdin.read())
win.restore_window()
win.show()
app.processEvents()
avail = win.screen().availableGeometry()
assert avail.contains(win.frameGeometry()), (avail, win.frameGeometry())
for code in available_languages():
    set_lang(code)
    app.processEvents()
    assert not win.start_screen.scroll_area.horizontalScrollBar().maximum(), code
    for make in (lambda: SettingsDialog(win, win.conn), lambda: LanguagesDialog(win)):
        dialog = make()
        dialog.show()
        app.processEvents()
        name = (code, type(dialog).__name__, dialog.geometry())
        assert avail.contains(dialog.frameGeometry()), name
        assert not dialog._scroll.horizontalScrollBar().maximum(), name
        assert dialog.rect().contains(dialog._footer.geometry()), name
        for control in dialog._footer.findChildren(type(dialog._btn_cancel)):
            assert control.width() >= control.minimumSizeHint().width(), (name, control.text())
        dialog.reject()
print("fits")
"""


@pytest.mark.parametrize(
    ("width", "height", "scale"),
    [(1920, 1080, 1.0), (1366, 768, 1.0), (1280, 720, 1.5), (1097, 617, 1.75), (960, 540, 2.0)],
)
def test_windows_and_dialogs_fit_the_screen(tmp_path: Path, width: int, height: int, scale: float) -> None:
    """Each entry is a simulated display in logical pixels, e.g. 1920x1080 at 175 % leaves 1097x617."""
    screen = {"name": "test", "x": 0, "y": 0, "width": width, "height": height, "dpr": scale,
              "logicalDpi": 96, "logicalBaseDpi": 96}  # fmt: skip
    (tmp_path / "screen.json").write_text(json.dumps({"screens": [screen]}), encoding="utf-8")
    launcher = tmp_path / "conti_cp_tool.py"
    launcher.touch()
    source = Path(__file__).resolve().parents[1] / "src"
    environment = {
        **os.environ,
        "QT_QPA_PLATFORM": "offscreen:configfile=screen.json",
        "PYTHONPATH": os.pathsep.join(filter(None, (str(source), os.environ.get("PYTHONPATH")))),
        "PYTHONUTF8": "1",
    }
    result = subprocess.run(
        [sys.executable, "-c", _PROBE, str(launcher)], cwd=tmp_path, env=environment, input=str(scale),
        capture_output=True, text=True, encoding="utf-8", timeout=180, check=False,
    )  # fmt: skip
    assert result.returncode == 0 and "fits" in result.stdout, result.stderr[-1500:]
