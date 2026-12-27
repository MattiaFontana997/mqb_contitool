"""Installed languages, reloadable user packs and a translation template."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFile, QSignalBlocker, Qt
from PySide6.QtWidgets import QComboBox, QFileDialog, QMessageBox, QWidget

from contitool.gui.folders import open_folder
from contitool.gui.widgets.commands import CommandMenu
from contitool.gui.widgets.page import (
    Dialog,
    TextResultDialog,
    button,
    divider,
    group_label,
    hint,
    run_dialog,
)
from contitool.i18n import (
    available_languages,
    get_lang,
    grouped_number,
    language_catalog,
    language_coverage,
    language_directory,
    language_problems,
    language_updates,
    refresh_languages,
    reload_languages,
    tr,
)
from contitool.localization.catalog import Catalog, bundled, read_catalog
from contitool.localization.packs import (
    Candidate,
    EmptyPackError,
    NothingNewError,
    export_pack,
    inspect_pack,
    install_pack,
    installed_pack,
)


def _move_to_trash(path: Path) -> bool:
    return QFile(str(path)).moveToTrash()


class LanguagesDialog(Dialog):
    """Refresh files independently of applying the user's pending language choice."""

    def __init__(self, parent: QWidget | None = None) -> None:
        refresh_languages()
        super().__init__(parent, tr("ui.language.title"), width=540)
        self.caption = group_label()
        self.languages = QComboBox()
        self.languages.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.caption.setBuddy(self.languages)
        self.languages.currentIndexChanged.connect(self._selection_changed)
        self.coverage = hint()
        self.custom = group_label()
        self.instructions = hint()
        self.status = hint()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.details = button("", slot=self._show_problems, symbol="alert")
        for control in (
            self.caption,
            self.languages,
            self.coverage,
            divider(),
            self.custom,
            self.instructions,
            self.status,
            self.details,
        ):
            self.body.addWidget(control)

        self.files = CommandMenu()
        self.import_pack = self.files.add("download", self._import_pack)
        self.export_pack = self.files.add("upload", self._export_pack)
        self.template = self.files.add("save", self._export_template)
        self.files.separate()
        self.open_folder = self.files.add("folder", self._open_folder)
        self.refresh = self.files.add("refresh", self._refresh)
        self.files.separate()
        self.remove_pack = self.files.add("trash", self._remove_pack)
        self.apply_button = button("", "PrimaryBtn", slot=self.accept)
        self.finish(self.files, ok=self.apply_button)
        self._populate(get_lang())

    @property
    def language_code(self) -> str:
        return self.languages.currentData() or get_lang()

    def _populate(self, selected: str) -> None:
        self.setWindowTitle(tr("ui.language.title"))
        self._lbl_title.setText(self.windowTitle())
        self.caption.setText(tr("ui.language.choose"))
        self.languages.setAccessibleName(self.caption.text())
        self.custom.setText(tr("ui.language.custom"))
        self.instructions.setText(tr("ui.language.instructions"))
        self.files.setText(tr("ui.language.more"))
        self.open_folder.setText(tr("ui.language.open_folder"))
        self.open_folder.setToolTip(str(language_directory()))
        self.refresh.setText(tr("ui.language.refresh"))
        self.template.setText(tr("ui.language.template"))
        self.import_pack.setText(tr("ui.language.import"))
        self.apply_button.setText(tr("ui.language.choose_confirm"))
        assert self._btn_cancel is not None
        self._btn_cancel.setText(tr("common.cancel"))
        self.details.setText(tr("ui.language.problems"))
        self.details.setVisible(bool(language_problems()))
        self.status.hide()

        languages = available_languages()
        with QSignalBlocker(self.languages):
            self.languages.clear()
            for code, name in languages.items():
                self.languages.addItem(f"{name}   ·   {code}", code)
            chosen = selected if selected in languages else get_lang()
            self.languages.setCurrentIndex(self.languages.findData(chosen))
        self._selection_changed()

    def _selection_changed(self) -> None:
        code = self.language_code
        name = available_languages()[code]
        self.export_pack.setText(tr("ui.language.export", name=name))
        included = code in bundled()
        self.remove_pack.setText(tr("ui.language.restore" if included else "ui.language.remove", name=name))
        # Also available for a damaged update that is not in use.
        self.remove_pack.setEnabled(not included or installed_pack(code) is not None)
        if included:
            description = tr("ui.language.bundled")
            if count := language_updates(code):
                description += ". " + tr("ui.language.updated_count", count=grouped_number(count))
        else:
            count, total = language_coverage(code)
            description = tr("ui.language.coverage", count=grouped_number(count), total=grouped_number(total))
            if count != total:
                description += ". " + tr("ui.language.fallback")
        self.coverage.setText(description)
        self.fit_height()

    def _notify(self, text: str) -> None:
        self.status.setText(text)
        self.status.show()
        self.fit_height()

    def _refresh(self) -> None:
        selected = self.language_code
        reload_languages()
        self._populate(selected)
        if not language_problems():
            self._notify(tr("ui.language.refreshed"))

    def _open_folder(self) -> None:
        if reason := open_folder(language_directory(), create=True):
            self._notify(tr("ui.language.folder_error", reason=reason))

    def _import_pack(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, tr("ui.language.import"), str(Path.home()), tr("ui.language.file_type")
        )
        if not filename:
            return
        try:
            candidate = inspect_pack(Path(filename))
            name = candidate.catalog.name
            question = self._import_question(candidate)
            if question and not self._confirm(question):
                return
            install_pack(candidate)
        except NothingNewError as exc:
            self._notify(tr("ui.language.nothing_new", name=exc.original.name))
        except EmptyPackError:
            self._notify(tr("ui.language.import_empty"))
        except (OSError, ValueError, RecursionError) as exc:
            self._notify(tr("ui.language.import_error", reason=exc))
        else:
            reload_languages()
            self._populate(candidate.catalog.language)
            message = (
                tr("ui.language.imported", name=name)
                if candidate.updates is None
                else tr("ui.language.updated", name=name, count=grouped_number(candidate.updates))
            )
            if candidate.skipped:
                message += "\n" + tr("ui.language.import_skipped", count=grouped_number(candidate.skipped))
            if outdated := len(candidate.issues.outdated):
                message += "\n" + tr("ui.language.import_outdated", count=grouped_number(outdated))
            self._notify(message)

    @staticmethod
    def _import_question(candidate: Candidate) -> str:
        """An update always asks: a template saved without changing its code would rewrite English."""
        name = candidate.catalog.name
        if candidate.updates is None:
            return tr("ui.language.replace", name=name) if candidate.installed else ""
        question = tr("ui.language.update_confirm", name=name, count=grouped_number(candidate.updates))
        if candidate.installed:
            question += "\n\n" + tr("ui.language.update_replaces")
        return question

    def _confirm(self, question: str) -> bool:
        choice = QMessageBox.question(
            self,
            tr("ui.language.title"),
            question,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return choice == QMessageBox.StandardButton.Yes

    def _save_catalog(self, catalog: Catalog, title: str, done: str) -> None:
        filename, _ = QFileDialog.getSaveFileName(
            self, title, str(Path.home() / f"{catalog.language}.json"), tr("ui.language.file_type")
        )
        if not filename:
            return
        try:
            export_pack(catalog, Path(filename))
        except OSError as exc:
            self._notify(tr("ui.language.template_error", reason=exc))
        else:
            self._notify(done)

    def _export_pack(self) -> None:
        code = self.language_code
        try:
            # The file itself also has the entries that were rejected, which the translator still has to correct.
            path = None if code in bundled() else installed_pack(code)
            catalog = language_catalog(code) if path is None else read_catalog(path)
        except (OSError, ValueError, KeyError, RecursionError) as exc:
            self._notify(tr("ui.language.template_error", reason=exc))
            return
        self._save_catalog(catalog, self.export_pack.text(), tr("ui.language.exported", name=catalog.name))

    def _remove_pack(self) -> None:
        code = self.language_code
        name = available_languages()[code]
        included = code in bundled()
        path = installed_pack(code)
        question = "ui.language.restore_confirm" if included else "ui.language.remove_confirm"
        if path is None or not self._confirm(tr(question, name=name)):
            return
        if not _move_to_trash(path):
            self._notify(tr("ui.language.remove_error", reason=path))
            return
        reload_languages()
        self._populate(code if included else get_lang())
        self._notify(tr("ui.language.restored" if included else "ui.language.removed", name=name))

    def _export_template(self) -> None:
        self._save_catalog(bundled()["en"], tr("ui.language.template"), tr("ui.language.template_done"))

    def _show_problems(self) -> None:
        problems = language_problems()
        details = "\n\n".join(f"{path}\n" + "\n".join(errors) for path, errors in problems.items())
        run_dialog(TextResultDialog(self, tr("ui.language.problems"), details))
