"""Compare the backups of two 09 BCM units offline and show what may be carried from A to B. Nothing is written."""

from __future__ import annotations

from collections.abc import Callable
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFileDialog, QGridLayout, QLabel, QMessageBox, QWidget

from contitool import demo
from contitool.core.bcm_transfer import (
    CATEGORIES,
    BcmBackup,
    BcmBackupError,
    Comparison,
    Item,
    check_name,
    compare_units,
    load_backup,
)
from contitool.gui.theme import mono_font, set_tone
from contitool.gui.widgets.page import (
    Callout,
    Dialog,
    Section,
    button,
    clear_layout,
    group_label,
    hint,
    status_readout,
)
from contitool.i18n import tr

_TONES = {"transferable": "ok", "incompatible": "err", "unknown": "warn", "authorized": "info"}


def category_title(category: str) -> str:
    return tr(f"ui.bcm_compare.category.{category}")


def _item_name(item: Item) -> str:
    return item.key if item.key.startswith("0x") else tr(f"ui.bcm_compare.item.{item.key}")


def grouped(comparison: Comparison, category: str) -> list[tuple[str, str]]:
    """(items, reason) of one category. A BCM has some 200 undocumented blocks, so equal reasons share a line."""
    groups: dict[str, list[str]] = {}
    for item in comparison.items:
        if item.category != category:
            continue
        reason = tr(f"ui.bcm_compare.reason.{item.reason}")
        if item.reason == "length":
            reason += f" ({item.size_a} ≠ {item.size_b})"
        elif category == "unknown" and item.same is not None:
            reason += " " + tr("ui.bcm_compare.content_same" if item.same else "ui.bcm_compare.content_differs")
        groups.setdefault(reason, []).append(_item_name(item))
    return [(", ".join(names), reason) for reason, names in groups.items()]


def _verdict(comparison: Comparison) -> tuple[str, str]:
    if comparison.compatible:
        return "ok", tr("ui.bcm_compare.verdict_compatible", count=comparison.count("transferable"))
    return "err", tr("ui.bcm_compare.verdict_incompatible")


def report_text(a: BcmBackup, b: BcmBackup, comparison: Comparison) -> str:
    """The comparison as text: block numbers, lengths and reasons. No content, no VIN and no FAZIT."""
    lines = [tr("ui.bcm_compare.title"), "", f"A: {a.name}", f"B: {b.name}", "", _verdict(comparison)[1], ""]
    for check in comparison.checks:
        lines.append(f"{check_name(check.name)}: {check.a or '?'} | {check.b or '?'} | {_state_text(check.state)}")
    for category in CATEGORIES:
        lines += ["", f"{category_title(category)} ({comparison.count(category)})"]
        lines += [f"  {names}\n      {reason}" for names, reason in grouped(comparison, category)]
    return "\n".join([*lines, "", tr("ui.bcm_compare.offline_note")]) + "\n"


def _state_text(state: str) -> str:
    return tr(f"ui.bcm_compare.state.{state}")


class BcmCompareDialog(Dialog):
    def __init__(self, parent: QWidget | None = None, *, folder: Path | None = None) -> None:
        super().__init__(parent, tr("ui.bcm_compare.title"), tr("ui.bcm_compare.subtitle"), width=820)
        self._folder = folder
        self.backups: dict[str, BcmBackup | None] = {"A": None, "B": None}
        self.comparison: Comparison | None = None
        self._names: dict[str, QLabel] = {}
        self._states: dict[str, QLabel] = {}

        files = Section()
        files.set_text(tr("ui.bcm_compare.files"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        for line, side in enumerate(("A", "B")):
            badge = QLabel(tr("ui.bcm_compare.side_a") if side == "A" else tr("ui.bcm_compare.side_b"))
            name, state = QLabel(), hint()
            name.setTextFormat(Qt.TextFormat.PlainText)
            name.setWordWrap(True)
            self._names[side], self._states[side] = name, state
            pick = button(tr("ui.bcm_compare.choose"), slot=self._picker(side))
            grid.addWidget(badge, 2 * line, 0, Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(name, 2 * line, 1, Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(state, 2 * line + 1, 1)
            grid.addWidget(pick, 2 * line, 2, Qt.AlignmentFlag.AlignVCenter)
        grid.setColumnStretch(1, 1)
        files.body.addLayout(grid)
        self.body.addWidget(files)

        self._results = QWidget()
        self._holder = QGridLayout(self._results)
        self._holder.setContentsMargins(0, 0, 0, 0)
        self._holder.setVerticalSpacing(12)
        self.body.addWidget(self._results)
        self.body.addStretch(1)

        self.btn_swap = button(tr("ui.bcm_compare.swap"), "GhostBtn", slot=self.swap)
        self.btn_save = button(tr("ui.bcm_compare.save_report"), slot=self.save_report)
        self.finish(self.btn_swap, self.btn_save, cancel_text=tr("common.close"))
        if demo.is_active():
            samples = demo.folder() / "examples" / "bcm"
            for side, name in (("A", "bcm_nvm_backup.json"), ("B", "bcm_nvm_backup_B.json")):
                if (samples / name).is_file():
                    self.backups[side] = load_backup(samples / name)
        self._show()

    def _picker(self, side: str) -> Callable[[], None]:
        return lambda: self.choose(side)

    def choose(self, side: str) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("ui.bcm.select_bcm_nvm_backup_file"),
            str(self._folder or ""),
            f"{tr('ui.bcm.nvm_backup_files')} (*.json *.bin);;{tr('common.all_files')} (*)",
        )
        if path:
            self.load(side, Path(path))

    def load(self, side: str, path: Path) -> None:
        try:
            backup = load_backup(path)
        except (OSError, BcmBackupError) as exc:
            QMessageBox.warning(self, tr("ui.bcm.invalid_bcm_nvm_backup_title"), str(exc))
            return
        self._folder = path.parent
        self.backups[side] = backup
        self._show()

    def swap(self) -> None:
        self.backups = {"A": self.backups["B"], "B": self.backups["A"]}
        self._show()

    def save_report(self) -> None:
        a, b = self.backups["A"], self.backups["B"]
        if a is None or b is None or self.comparison is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("ui.bcm_compare.save_report"),
            str((self._folder or Path()) / "bcm_comparison.txt"),
            f"{tr('ui.bcm_compare.text_files')} (*.txt)",
        )
        if not path:
            return
        try:
            Path(path).write_text(report_text(a, b, self.comparison), encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, tr("ui.bcm_compare.save_report"), str(exc))

    def _show(self) -> None:
        for side, state in self._states.items():
            backup = self.backups[side]
            self._names[side].setText(backup.name if backup is not None else "—")
            if backup is None:
                state.setText(tr("ui.bcm_compare.no_file"))
            else:
                known = "ui.bcm_compare.integrity_ok" if backup.verified else "ui.bcm_compare.integrity_unknown"
                state.setText(tr(known))
            set_tone(state, "warn" if backup is not None and not backup.verified else "muted")
        a, b = self.backups["A"], self.backups["B"]
        self.comparison = compare_units(a, b) if a is not None and b is not None else None
        self.btn_save.setEnabled(self.comparison is not None)
        self.btn_swap.setEnabled(a is not None or b is not None)
        clear_layout(self._holder)
        if self.comparison is None:
            self._holder.addWidget(hint(tr("ui.bcm_compare.choose_both")), 0, 0)
        else:
            for line, widget in enumerate(self._result_widgets(self.comparison)):
                self._holder.addWidget(widget, line, 0)
        QTimer.singleShot(0, self, self.fit_height)  # wrapped texts know their height once they are laid out

    def _result_widgets(self, comparison: Comparison) -> list[QWidget]:
        tone, text = _verdict(comparison)
        verdict = Callout(tone)
        verdict.label.setText(escape(text))
        out: list[QWidget] = [verdict]
        if comparison.same_unit:
            same = Callout("info")
            same.label.setText(tr("ui.bcm_compare.same_unit"))
            out.append(same)

        checks = Section()
        checks.set_text(tr("ui.bcm_compare.checks"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(5)
        for column, title in enumerate(("", "A", "B", tr("ui.bcm_compare.result"))):
            grid.addWidget(group_label(title), 0, column)
        for line, check in enumerate(comparison.checks, start=1):
            grid.addWidget(QLabel(check_name(check.name)), line, 0)
            for column, value in ((1, check.a), (2, check.b)):
                shown = QLabel(value or "—")
                shown.setFont(mono_font(12))
                shown.setWordWrap(True)
                grid.addWidget(shown, line, column)
            state_tone = "ok" if check.state == "ok" else "err" if check.blocking else "warn"
            grid.addWidget(status_readout(_state_text(check.state), state_tone), line, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        checks.body.addLayout(grid)
        out.append(checks)

        for category in CATEGORIES:
            section = Section()
            section.set_text(category_title(category), tr(f"ui.bcm_compare.about.{category}"))
            section.head.addWidget(status_readout(str(comparison.count(category)), _TONES[category]))
            lines = grouped(comparison, category)
            if not lines:
                section.body.addWidget(hint(tr("ui.bcm_compare.none")))
            for names, reason in lines:
                what = QLabel(names)
                what.setTextFormat(Qt.TextFormat.PlainText)
                what.setWordWrap(True)
                what.setFont(mono_font(12))
                section.body.addWidget(what)
                section.body.addWidget(hint(reason))
            out.append(section)
        out.append(hint(tr("ui.bcm_compare.offline_note")))
        return out


__all__ = ["BcmCompareDialog", "category_title", "grouped", "report_text"]
