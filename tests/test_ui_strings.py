"""Every text the user reads comes from the translation catalogs."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("check_ui_strings", ROOT / "scripts" / "check_ui_strings.py")
assert _SPEC is not None and _SPEC.loader is not None
checker = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = checker  # its dataclass looks the module up
_SPEC.loader.exec_module(checker)


def test_no_text_for_the_user_is_written_in_the_code() -> None:
    findings, stale = checker.check_package()
    assert not findings, "move these texts to src/contitool/locales:\n" + "\n".join(map(str, findings))
    assert not stale, f"exceptions that match nothing any more: {stale}"


@pytest.mark.parametrize(
    ("file", "source", "rule"),
    [
        ("gui/x.py", 'tr("Файл не найден", "File not found")', "legacy-pair"),
        ("gui/x.py", 'tr(f"Файл {name}", f"File {name}")', "legacy-pair"),
        ("gui/x.py", 'tr(ru="Файл", en="File")', "legacy-pair"),
        ("gui/x.py", 'tr("ui.main_window.no_such_text")', "unknown-key"),
        ("can/x.py", 'source_pair("labels.no_such_text")', "unknown-key"),
        ("core/x.py", 'tr("core.crypto.tested_candidates", label="N")', "fields"),
        ("can/x.py", 'raise RuntimeError("Блок не отвечает на запрос!")', "cyrillic"),
        ("gui/x.py", 'QLabel("Select the dump first")', "untranslated"),
        ("gui/x.py", 'label.setText(f"Dump loaded: {name}")', "untranslated"),
        ("gui/x.py", 'button(tr("common.cancel"), tip="Stop the operation")', "untranslated"),
        ("gui/x.py", 'text = "Wrong key" if bad else ""\nlabel.setText(text)', "untranslated"),
        ("gui/x.py", 'raise ValueError("Enter the key first")', "untranslated"),
        ("gui/x.py", 'label.setText("<b style=\'color:red\'>Wrong key</b>")', "untranslated"),
        ("cli/x.py", 'print("✓ Backup folder: " + path)', "untranslated"),
        ("cli/x.py", 'parser.add_argument("--dump", help="Path of the dump")', "untranslated"),
        ("can/x.py", 'reporter.progress(1, 2, detail=f"Reading block {n}")', "untranslated"),
        ("core/x.py", 'def format_report(d):\n    lines.append(f"  Odometer : {d}")', "untranslated"),
    ],
)
def test_the_checker_finds(file: str, source: str, rule: str) -> None:
    assert [finding.rule for finding in checker.check_source(file, source)] == [rule]


@pytest.mark.parametrize(
    ("file", "source"),
    [
        ("gui/x.py", 'QLabel(tr("common.cancel"))'),
        ("gui/x.py", 'ledger_row("IKA (00BE)", value, "warn")'),
        ("gui/x.py", 'label.setObjectName("Page title")'),
        ("gui/x.py", '"""Opens the dump."""'),
        ("cli/x.py", 'print(f"✓ DataFlash -> {path} (CRC-16: 0x{crc:04X})")'),
        ("core/x.py", 'def format_report(d):\n    lines.append(f"  SHA-256 : {d}")'),
        ("core/x.py", 'if d["Dump type"] == "Full dump": pass'),
        ("can/x.py", 'raise RuntimeError("ISO-TP frame out of order")'),  # protocol errors stay in English
    ],
)
def test_the_checker_accepts(file: str, source: str) -> None:
    assert checker.check_source(file, source) == []
