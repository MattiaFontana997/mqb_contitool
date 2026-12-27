"""General preferences: interface language, animations, working folder and update channel.

Every choice is kept in the dialog until Save, so Cancel never leaves a half-applied change."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from contitool import UPSTREAM_VERSION, __version__, storage
from contitool.gui import motion, preferences
from contitool.gui.connection import CanConnection
from contitool.gui.dialogs.languages import LanguagesDialog
from contitool.gui.folders import open_folder
from contitool.gui.language import (
    LANGUAGE_SETTING,
    detect_gui_system_lang,
    follow_system_lang,
    save_ui_lang,
)
from contitool.gui.update_check import OFFICIAL_UPDATES, get_update_channel, official_updates, set_update_channel
from contitool.gui.widgets.fields import WrappingComboBox
from contitool.gui.widgets.labels import PathLabel
from contitool.gui.widgets.page import Callout, Dialog, Section, button, group_label, hint, row, run_dialog
from contitool.i18n import available_languages, normalize_lang_code, tr
from contitool.updates import CHANNEL_CANDIDATE, CHANNEL_STABLE, normalize_channel

SYSTEM_LANGUAGE = ""


class SettingsDialog(Dialog):
    """`conn` receives a new working folder at once. `busy`: an operation is using the current one."""

    def __init__(
        self, parent: QWidget | None = None, conn: CanConnection | None = None, *, busy: bool = False
    ) -> None:
        super().__init__(
            parent,
            tr("common.settings_2"),
            tr("ui.dialog.settings.installed_version_contitool_version", version=__version__)
            + "\n"
            + tr("ui.dialog.settings.custom_version", version=UPSTREAM_VERSION),
            width=600,
        )
        self.conn = conn
        self._busy = busy
        self.initial_channel = get_update_channel()
        self.selected_channel = self.initial_channel
        self.check_now_requested = False

        self._build_interface()
        self._build_folders()
        self._build_updates()
        self.btn_defaults = button(
            tr("ui.dialog.settings.restore_defaults"), "InlineBtn", slot=self._restore_defaults, symbol="history"
        )
        self.body.addLayout(row(self.btn_defaults))
        self.save_error = Callout("err")
        self.save_error.hide()
        self.body.addWidget(self.save_error)

        self.btn_check = button(
            tr("ui.dialog.settings.save_check_updates"),
            "GhostBtn",
            slot=self._save_and_check, symbol="refresh",
        )
        self.btn_save = button(tr("common.save"), "PrimaryBtn", slot=self._save_only)
        self.finish(self.btn_check, ok=self.btn_save)

    # ────────────────────────────── interface ──────────────────────────────
    def _build_interface(self) -> None:
        sec = Section()
        sec.set_text(tr("ui.dialog.settings.interface"))
        caption = group_label(tr("ui.language.choose"))
        self.languages = WrappingComboBox()
        self.languages.setAccessibleName(caption.text())
        caption.setBuddy(self.languages)
        self.btn_languages = button(tr("ui.language.manage"), "InlineBtn", slot=self._manage_languages)
        sec.body.addWidget(caption)
        sec.body.addWidget(self.languages)
        sec.body.addLayout(row(self.btn_languages))

        # A saved language whose pack is missing leaves the system language in use, and stays saved.
        saved = normalize_lang_code(preferences.read_text(LANGUAGE_SETTING)) or SYSTEM_LANGUAGE
        self._fill_languages(saved)
        self._initial_language = self.languages.currentData()

        self.animations = QCheckBox(tr("ui.dialog.settings.smooth_transitions"))
        self.animations.setChecked(preferences.read_bool(motion.SETTING, True))
        sec.body.addWidget(self.animations)
        if motion.reduced_motion():
            self.animations.setChecked(False)
            self.animations.setEnabled(False)
            sec.body.addWidget(hint(tr("ui.dialog.settings.reduced_motion_enabled_system_settings")))
        self.body.addWidget(sec)

    def _fill_languages(self, selected: str) -> None:
        names = available_languages()
        with QSignalBlocker(self.languages):
            self.languages.clear()
            system = names[detect_gui_system_lang()]
            self.languages.addItem(tr("ui.dialog.settings.system_language", name=system), SYSTEM_LANGUAGE)
            for code, name in names.items():
                self.languages.addItem(f"{name}   ·   {code}", code)
            self.languages.setCurrentIndex(max(0, self.languages.findData(selected)))

    def _manage_languages(self) -> None:
        selected = self.languages.currentData()
        dialog = LanguagesDialog(self)
        if run_dialog(dialog):
            selected = dialog.language_code
        self._fill_languages(selected)  # packs may have been added or removed even without Apply

    # ────────────────────────────── working folder ──────────────────────────────
    def _build_folders(self) -> None:
        sec = Section()
        sec.set_text(tr("ui.dialog.settings.working_folder"), tr("ui.dialog.settings.working_folder_contents"))
        self._initial_custom = self._custom = preferences.saved_runs_folder()
        self._folder = self.conn.out_dir if self.conn is not None else storage.runs_root()
        self._unavailable = self._custom is not None and self._folder != self._custom

        self.lbl_folder = PathLabel()
        self.lbl_folder.setObjectName("FieldLabel")
        sec.body.addWidget(self.lbl_folder)
        self.btn_choose = button(tr("ui.dialog.settings.choose_folder"), "InlineBtn", slot=self._choose_folder)
        self.btn_automatic = button(tr("ui.dialog.settings.automatic_folder"), "InlineBtn", slot=self._use_automatic)
        self.btn_open = button(tr("common.open_2"), "InlineBtn", slot=self._open_folder, symbol="folder")
        sec.body.addLayout(row(self.btn_choose, self.btn_automatic, self.btn_open))
        self.folder_status = Callout("warn")
        sec.body.addWidget(self.folder_status)

        self._clear_recent = False
        self.btn_recent = button(tr("ui.dialog.settings.clear_recent"), "InlineBtn", slot=self._forget_recent)
        self.btn_recent.setEnabled(bool(preferences.read_list(preferences.RECENT_FOLDERS)))
        self.lbl_recent = hint(tr("ui.dialog.settings.clear_recent_pending"))
        self.lbl_recent.hide()
        sec.body.addLayout(row(self.btn_recent))
        sec.body.addWidget(self.lbl_recent)
        self.body.addWidget(sec)

        if self._busy:
            self._show_folder("info", tr("ui.main_window.unavailable_while_operation_runs"))
        elif self._unavailable:
            self._show_folder("warn", tr("ui.dialog.settings.folder_unavailable", path=self._custom))
        elif storage.path_too_long(self._folder):
            self._show_folder("warn", self._too_long(self._folder))
        else:
            self._show_folder()

    def _show_folder(self, tone: str = "", message: str = "") -> None:
        self.lbl_folder.set_path(str(self._folder))
        self.btn_choose.setEnabled(not self._busy)
        self.btn_automatic.setEnabled(not self._busy and self._custom is not None)
        self.folder_status.setVisible(bool(message))
        if message:
            self._say(self.folder_status, tone, message)
        self._refit()

    @staticmethod
    def _say(callout: Callout, tone: str, message: str) -> None:
        from html import escape

        callout.set_tone(tone)
        callout.label.setText(escape(message).replace("\n", "<br>"))

    @staticmethod
    def _too_long(folder: Path) -> str:
        return tr("ui.dialog.settings.folder_too_long", path=folder)

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, tr("ui.dialog.settings.choose_folder"), str(self._folder))
        if not chosen:
            return
        folder = Path(chosen)
        root = storage.custom_root(folder)
        if storage.path_too_long(root):
            self._show_folder("err", self._too_long(root))
            return
        try:
            storage.check_writable(folder)  # contitool_runs itself is only created on Save
        except OSError as exc:
            self._show_folder("err", tr("ui.dialog.settings.folder_error", reason=exc))
            return
        self._folder = self._custom = root
        self._show_moved()

    def _use_automatic(self) -> None:
        self._custom = None
        self._folder = storage.default_runs_root()
        self._show_moved()

    def _show_moved(self) -> None:
        if self._custom != self._initial_custom:
            self._show_folder("info", tr("ui.dialog.settings.folder_files_stay"))
        else:
            self._show_folder()

    def _open_folder(self) -> None:
        # A new folder does not exist before Save: show the one chosen to hold it.
        folder = self._folder if self._folder.is_dir() else self._folder.parent
        if reason := open_folder(folder):
            self._show_folder("err", tr("ui.folders.open_error", reason=reason))

    def _forget_recent(self) -> None:
        self._clear_recent = True
        self.btn_recent.setEnabled(False)
        self.lbl_recent.show()
        self._refit()

    # ────────────────────────────── updates ──────────────────────────────
    def _build_updates(self) -> None:
        sec = Section()
        sec.set_text(
            tr("ui.dialog.settings.updates"),
            tr("ui.dialog.settings.which_releases_should_contitool_look_github"),
        )

        self._group = QButtonGroup(self)

        self.rb_stable = QRadioButton(tr("ui.dialog.settings.stable_releases"))
        self._group.addButton(self.rb_stable)
        lbl_stable = hint(
            tr("ui.dialog.settings.tested_releases_everyday_use")
        )
        lbl_stable.setContentsMargins(24, 0, 0, 6)

        self.rb_candidate = QRadioButton(tr("ui.dialog.settings.preview_stable_releases"))
        self._group.addButton(self.rb_candidate)
        lbl_cand = hint(
            tr("ui.dialog.settings.get_early_access_new_features_stable_versions")
        )
        lbl_cand.setContentsMargins(24, 0, 0, 2)

        box_lay = QVBoxLayout()
        box_lay.setContentsMargins(0, 2, 0, 2)
        box_lay.setSpacing(5)
        box_lay.addWidget(self.rb_stable)
        box_lay.addWidget(lbl_stable)
        box_lay.addSpacing(6)
        box_lay.addWidget(self.rb_candidate)
        box_lay.addWidget(lbl_cand)
        self.official = QCheckBox(tr("ui.dialog.settings.official_updates"))
        self.official.setChecked(official_updates())
        lbl_official = hint(tr("ui.dialog.settings.official_updates_hint"))
        lbl_official.setContentsMargins(24, 0, 0, 2)
        box_lay.addSpacing(6)
        box_lay.addWidget(self.official)
        box_lay.addWidget(lbl_official)
        sec.body.addLayout(box_lay)
        self.body.addWidget(sec)

        self.warn_candidate = Callout("warn")
        self.warn_candidate.label.setText(
            tr("ui.dialog.settings.preview_versions_may_contain_bugs_use_bench")
        )
        self.body.addWidget(self.warn_candidate)

        self._select_channel(self.initial_channel)
        self.rb_stable.toggled.connect(self._sync_ui)
        self.rb_candidate.toggled.connect(self._sync_ui)
        self._sync_ui()

    def _select_channel(self, channel: str) -> None:
        (self.rb_candidate if channel == CHANNEL_CANDIDATE else self.rb_stable).setChecked(True)

    def _current_choice(self) -> str:
        return CHANNEL_CANDIDATE if self.rb_candidate.isChecked() else CHANNEL_STABLE

    def _sync_ui(self) -> None:
        self.warn_candidate.setVisible(self.rb_candidate.isChecked())
        self._refit()

    def _refit(self) -> None:
        if self._btn_cancel is not None:
            self.fit_height()

    # ────────────────────────────── save ──────────────────────────────
    def _restore_defaults(self) -> None:
        self.languages.setCurrentIndex(self.languages.findData(SYSTEM_LANGUAGE))
        if self.animations.isEnabled():
            self.animations.setChecked(True)
        if self.btn_automatic.isEnabled():
            self._use_automatic()
        self._select_channel(normalize_channel("", current=__version__))
        self.official.setChecked(False)

    def _save_only(self) -> None:
        self._save(check_now=False)

    def _save_and_check(self) -> None:
        self._save(check_now=True)

    def _save(self, *, check_now: bool) -> None:
        folder_changed = not self._busy and self._custom != self._initial_custom
        if folder_changed and self._custom is not None:
            try:
                storage.check_writable(self._custom)
            except OSError as exc:
                self._show_folder("err", tr("ui.dialog.settings.folder_error", reason=exc))
                self._scroll.ensureWidgetVisible(self.folder_status)
                return
        values: dict[str, object] = {OFFICIAL_UPDATES: self.official.isChecked()}
        if self.animations.isEnabled():
            values[motion.SETTING] = self.animations.isChecked()
        if folder_changed:
            values[preferences.RUNS_FOLDER] = str(self._custom) if self._custom is not None else None
        if self._clear_recent:
            values[preferences.RECENT_FOLDERS] = None
        if not preferences.store(values):
            self._say(self.save_error, "err", tr("ui.dialog.settings.not_saved"))
            self.save_error.show()
            self._refit()
            self._scroll.ensureWidgetVisible(self.save_error)
            return
        self.selected_channel = set_update_channel(self._current_choice())
        if folder_changed or (self._unavailable and not self._busy):  # the drive may be back
            root = preferences.apply_runs_folder()
            if self.conn is not None:
                self.conn.set_out_dir(root)
        self.check_now_requested = check_now
        self.accept()
        language = self.languages.currentData()
        if language != self._initial_language:
            # Last: every open window redraws its texts.
            save_ui_lang(language) if language else follow_system_lang()
