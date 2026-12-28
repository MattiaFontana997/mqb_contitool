"""Offered after anything goes wrong: a report archive with the logs, and a prefilled GitHub issue."""

from __future__ import annotations

import html
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QApplication, QCheckBox, QFileDialog, QLabel, QWidget

from contitool.gui.connection import CanConnection
from contitool.gui.theme import set_tone
from contitool.gui.widgets.page import Callout, Dialog, button, hint
from contitool.i18n import subscribe_lang_change, tr
from contitool.report import GITHUB_ATTACH_LIMIT, Failure, build_report_zip, environment, issue_body, issue_url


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
        self._intro.setText(tr("ui.dialog.problem_report.contitool_saves_zip_operation_log_system_details"))
        if hasattr(self, "vnci_callout"):
            self.vnci_callout.label.setText(tr("common.vnci_instability_warning"))
        self._note.label.setText(tr("ui.dialog.problem_report.review_zip_before_posting_logs_may_contain"))
        self.chk_dumps.setText(tr("ui.dialog.problem_report.attach_memory_dumps"))
        self._dumps_note.setText(tr("ui.dialog.problem_report.dumps_may_contain_vin_fazit_vcrn_vehicle"))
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
        if dest is None:
            stamp = time.strftime("%Y%m%d_%H%M%S")
            chosen, _f = QFileDialog.getSaveFileName(
                self, tr("ui.dialog.problem_report.save_report_2"), str(self.conn.out_dir / f"contitool_report_{stamp}.zip"), "ZIP (*.zip)"
            )
            if not chosen:
                return None
            dest = Path(chosen)
        env = self._env()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.report_path = build_report_zip(dest, self.failure, env, self.log_text, self.conn.out_dir,
                                                dumps=self.dumps if self.chk_dumps.isChecked() else None)
        except OSError as exc:
            self._status("ui.dialog.problem_report.could_not_save_archive_exc", "err", exc=exc)
            return None
        finally:
            QApplication.restoreOverrideCursor()
        size = dest.stat().st_size
        dest_html = html.escape(str(dest))
        if size > GITHUB_ATTACH_LIMIT:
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
        if open_browser:
            QDesktopServices.openUrl(QUrl(issue_url(self.failure, env, self.log_text)))
            _reveal(dest)
        return self.report_path

    def _status(self, key: str, tone: str = "", **fields: object) -> None:
        self._status_message = key, fields
        self.lbl_status.setText(tr(key, **fields))
        set_tone(self.lbl_status, tone)
        self.lbl_status.show()
        self.fit_height()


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
