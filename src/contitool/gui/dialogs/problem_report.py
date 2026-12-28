"""Offered after anything goes wrong: a report archive with the logs, and a prefilled GitHub issue."""

from __future__ import annotations

import html
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

from PySide6.QtCore import QEventLoop, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QApplication, QCheckBox, QFileDialog, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit, QSplitter, QWidget

from contitool import demo
from contitool.gui.connection import CanConnection
from contitool.gui.theme import mono_font, set_tone
from contitool.gui.widgets.page import Callout, Dialog, button, hint, run_dialog
from contitool.i18n import subscribe_lang_change, tr
from contitool.report import (
    GITHUB_ATTACH_LIMIT,
    ISSUES_URL,
    Failure,
    ReportContents,
    ReportEntry,
    collect_report,
    environment,
    issue_body,
    issue_url,
    write_report_zip,
)

_PREVIEW_LIMIT = 1_000_000  # characters; a longer log would freeze the text box


class ReportPreviewDialog(Dialog):
    """The files of the archive as they will be written, each with a check box, and the names of those left out."""

    def __init__(self, parent: QWidget | None, contents: ReportContents) -> None:
        super().__init__(parent, tr("ui.dialog.report_preview.title"), tr("ui.dialog.report_preview.subtitle"), width=940)
        self._entries = contents.entries
        self.files = QListWidget()
        self.files.setMinimumWidth(240)
        for entry in contents.entries:
            item = QListWidgetItem(entry.name)
            item.setToolTip(entry.name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.files.addItem(item)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(mono_font(12))
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(self.files)
        split.addWidget(self.text)
        split.setSizes([320, 580])
        split.setMinimumHeight(260)
        self.body.addWidget(split, 1)
        self.lbl_total = hint()
        self.body.addWidget(self.lbl_total)
        if contents.omitted:
            self.body.addWidget(hint(tr("ui.dialog.report_preview.left_out", count=len(contents.omitted))))
            self.omitted = QPlainTextEdit("\n".join(contents.omitted))
            self.omitted.setReadOnly(True)
            self.omitted.setFixedHeight(72)
            self.body.addWidget(self.omitted)
        self.btn_save = button(tr("ui.dialog.report_preview.save_zip"), "PrimaryBtn", slot=self.accept)
        self.finish(ok=self.btn_save)
        self.resize(self.width(), 640)
        self.files.currentRowChanged.connect(self._show)
        self.files.itemChanged.connect(lambda _item: self._refresh_total())
        self.files.setCurrentRow(0)
        self._refresh_total()

    def chosen(self) -> list[ReportEntry]:
        return [entry for row, entry in enumerate(self._entries)
                if self.files.item(row).checkState() == Qt.CheckState.Checked]

    def _refresh_total(self) -> None:
        chosen = self.chosen()
        self.lbl_total.setText(tr("ui.dialog.report_preview.files", count=len(chosen), size=_kb(sum(e.size for e in chosen))))
        self.btn_save.setEnabled(bool(chosen))

    def _show(self, row: int) -> None:
        if not 0 <= row < len(self._entries):
            return
        entry = self._entries[row]
        if isinstance(entry.payload, bytes):
            text = tr("ui.dialog.report_preview.binary", size=_kb(entry.size))
        else:
            text = entry.payload[:_PREVIEW_LIMIT]
            if rest := entry.payload[_PREVIEW_LIMIT:]:
                text += f"\n\n{tr("ui.dialog.report_preview.shortened", size=_kb(len(rest.encode())))}"
        self.text.setPlainText(text)


def _kb(size: int) -> str:
    return f"{size / 1024:.1f}"


class ProblemReportDialog(Dialog):
    def __init__(
        self, parent: QWidget | None, failure: Failure, conn: CanConnection, log_text: str = "",
        dumps: dict[str, Path] | None = None,
    ) -> None:
        super().__init__(parent, tr("ui.dialog.problem_report.report_problem"), self._subtitle(failure))
        self.failure, self.conn, self.log_text, self.dumps = failure, conn, log_text, dumps or {}
        self.report_path: Path | None = None
        if failure.message:
            err = QLabel()
            err.setTextFormat(Qt.TextFormat.PlainText)
            err.setText(failure.message.strip())
            err.setWordWrap(True)
            err.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            set_tone(err, "err")
            self.body.addWidget(err)
        self._intro = hint()
        self.body.addWidget(self._intro)
        if getattr(conn, "is_vnci", False):
            self.vnci_callout = Callout("warn")
            self.body.addWidget(self.vnci_callout)
        self._note = Callout("warn")
        self.body.addWidget(self._note)
        self.chk_dumps = QCheckBox()
        self.body.addWidget(self.chk_dumps)
        self._dumps_note = hint()
        self.body.addWidget(self._dumps_note)
        self.chk_traces = QCheckBox()
        self.body.addWidget(self.chk_traces)
        self._traces_note = hint()
        self.body.addWidget(self._traces_note)
        self.lbl_status = hint()
        self.lbl_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_status.hide()
        self.body.addWidget(self.lbl_status)

        self._status_message: tuple[str, dict[str, object]] | None = None
        self.btn_create = button(tr("ui.dialog.problem_report.save_report"), "PrimaryBtn", slot=self.create)
        self.btn_copy = button(tr("ui.dialog.problem_report.copy_text"), "GhostBtn", slot=self.copy_text)
        self._set_texts()
        self.finish(self.btn_copy, ok=self.btn_create, cancel_text=tr("common.close"))
        # The main window stays usable next to this one, its language menu included.
        self._unsub = subscribe_lang_change(self._on_lang_changed)

    @staticmethod
    def _subtitle(failure: Failure) -> str:
        return tr("ui.dialog.problem_report.what_failed", what=failure.title or "ContiTool") if failure.message else ""

    def _set_texts(self) -> None:
        self.setWindowTitle(tr("ui.dialog.problem_report.report_problem"))
        self._lbl_title.setText(self.windowTitle())
        self._lbl_subtitle.setText(self._subtitle(self.failure))
        self._intro.setText(tr("demo.report.intro") if demo.is_active() else
                            tr("ui.dialog.problem_report.contitool_saves_zip_operation_log_system_details"))
        if hasattr(self, "vnci_callout"):
            self.vnci_callout.label.setText(tr("common.vnci_instability_warning"))
        self._note.label.setText(tr("ui.dialog.problem_report.review_zip_before_posting_logs_may_contain"))
        self.chk_dumps.setText(tr("ui.dialog.problem_report.attach_memory_dumps"))
        self._dumps_note.setText(tr("ui.dialog.problem_report.dumps_may_contain_vin_fazit_vcrn_vehicle"))
        self.chk_traces.setText(tr("ui.dialog.problem_report.attach_raw_traces"))
        self._traces_note.setText(tr("ui.dialog.problem_report.raw_traces_note"))
        self.btn_create.setText(tr("ui.dialog.problem_report.save_report"))
        self.btn_copy.setText(tr("ui.dialog.problem_report.copy_text"))
        if self._btn_cancel is not None:
            self._btn_cancel.setText(tr("common.close"))
        if self._status_message is not None:
            key, fields = self._status_message
            self.lbl_status.setText(tr(key, **fields))

    def _on_lang_changed(self, _language: str) -> None:
        self._set_texts()
        self.fit_height()

    def done(self, result: int) -> None:
        self._unsub()
        super().done(result)

    def _env(self) -> dict[str, str]:
        return environment(self.conn.interface, self.conn.port, self.conn.title)

    def copy_text(self) -> None:
        QGuiApplication.clipboard().setText(issue_body(self.failure, self._env(), self.log_text))
        self._status("ui.dialog.problem_report.text_copied_clipboard")

    def create(self, dest: Path | None = None, *, open_browser: bool = True) -> Path | None:
        """Preview, then save. A given `dest` saves everything the preview would show, without asking."""
        env = self._env()
        dumps, traces = self.dumps if self.chk_dumps.isChecked() else None, self.chk_traces.isChecked()
        try:
            contents = _in_background(lambda: collect_report(
                self.failure, env, self.log_text, self.conn.out_dir, dumps=dumps, traces=traces))
        except OSError as exc:
            self._status("ui.dialog.problem_report.could_not_save_archive_exc", "err", exc=exc)
            return None
        entries = contents.entries
        if dest is None:
            preview = ReportPreviewDialog(self, contents)
            if not run_dialog(preview):
                return None
            entries = preview.chosen()
            stamp = time.strftime("%Y%m%d_%H%M%S")
            chosen, _f = QFileDialog.getSaveFileName(
                self, tr("ui.dialog.problem_report.save_report_2"), str(self.conn.out_dir / f"contitool_report_{stamp}.zip"), "ZIP (*.zip)"
            )
            if not chosen:
                return None
            dest = Path(chosen)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.report_path = write_report_zip(dest, entries)
        except OSError as exc:
            self._status("ui.dialog.problem_report.could_not_save_archive_exc", "err", exc=exc)
            return None
        finally:
            QApplication.restoreOverrideCursor()
        size = dest.stat().st_size
        dest_html = html.escape(str(dest))
        if demo.is_active():
            self._status("demo.report.saved", "ok", dest_html=dest_html)
        elif size > GITHUB_ATTACH_LIMIT:
            self._status(
                "ui.dialog.problem_report.archive_saved_dest_html_it_size_mb",
                "warn",
                dest_html=dest_html,
                size=f'{size / 2 ** 20:.0f}',
            )
        else:
            self._status(
                "ui.dialog.problem_report.archive_saved_selected_its_folder_dest_html", "ok", dest_html=dest_html
            )
        if open_browser and demo.is_active():  # an invented failure is nobody's issue
            _reveal(dest)
        elif open_browser:
            shared = any(entry.name == "issue.md" for entry in entries)  # left out in the preview: send no text at all
            QDesktopServices.openUrl(QUrl(issue_url(self.failure, env, self.log_text) if shared else ISSUES_URL))
            _reveal(dest)
        return self.report_path

    def _status(self, key: str, tone: str = "", **fields: object) -> None:
        self._status_message = key, fields
        self.lbl_status.setText(tr(key, **fields))
        set_tone(self.lbl_status, tone)
        self.lbl_status.show()
        self.fit_height()


def _in_background[T](work: Callable[[], T]) -> T:
    """Masking a long log takes seconds: the windows keep repainting, and nothing can be clicked meanwhile."""
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(work)
            while not future.done():
                QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
                wait([future], timeout=0.02)
            return future.result()
    finally:
        QApplication.restoreOverrideCursor()


def _reveal(path: Path) -> None:
    """Open the file's folder with the file selected, ready to drag into the browser."""
    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", f"/select,{path}"])  # noqa: S603, S607
            return
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)])  # noqa: S603, S607
            return
    except OSError:
        pass
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
