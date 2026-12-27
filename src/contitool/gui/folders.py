"""Open folders in the system file manager and report the reason when that is not possible."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox, QWidget

from contitool.i18n import tr


def open_folder(path: Path, *, create: bool = False) -> str:
    """Show the folder. Returns "" or the reason it could not be opened."""
    try:
        if create:
            path.mkdir(parents=True, exist_ok=True)
        elif not path.is_dir():
            return str(path)
    except (OSError, ValueError) as exc:
        return str(exc)
    if QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))) is False:
        return str(path)
    return ""


def show_folder(parent: QWidget, path: Path, *, create: bool = False) -> None:
    if reason := open_folder(path, create=create):
        QMessageBox.warning(parent, tr("common.open_folder"), tr("ui.folders.open_error", reason=reason))
