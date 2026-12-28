"""Find user-visible texts written in the code instead of the translation catalogs.

    python scripts/check_ui_strings.py            # list what is not localized; exit code 1 if anything is

The check reads the source only. It reports:
  legacy-pair   tr("ru", "en") with the texts in the code
  unknown-key   a key that no catalog contains
  fields        tr("key", ...) without a value for a {placeholder} of that message
  cyrillic      Russian text that is not a catalog message (a bilingual record needs a catalog entry as well)
  untranslated  prose passed to a widget, a dialog, the console, a progress line or a text report

Technical identifiers (DID, IKA, CRC-32, PowerClass...) are not prose. Everything else that has to stay as it is
belongs in ALLOWED below, with the reason. An entry that no longer matches is an error too, so the list cannot rot.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contitool.localization.catalog import bundled, is_technical, placeholders, prose_words  # noqa: E402

PACKAGE = ROOT / "src" / "contitool"
_CYRILLIC = re.compile("[Ѐ-ӿ]")
_KEY = re.compile(r"[a-z][a-z0-9_]*(\.[a-z0-9_]+)+")
# Tags, also the halves of a tag that an f-string splits, CSS declarations, entities and file patterns.
_MARKUP = re.compile(r"<[^<>]*>|<[^<>]*$|^[^<>]*[\"']>|;\s*[a-z-]+:'?$|&[a-z]+;|\*?\.[a-z0-9.-]+")

# Calls whose text arguments the user reads.
_SINKS = frozenset(
    """
    QLabel QPushButton QCheckBox QRadioButton QGroupBox QAction QToolButton WrapCheckBox Callout Section Dialog
    TextResultDialog button copy_button group_label hint field_box status_readout ledger_row metric_strip set_pill
    setText setPlainText setHtml setToolTip setStatusTip setWindowTitle setTitle setPlaceholderText setInformativeText
    setDetailedText setHorizontalHeaderLabels setLabelText setTabText addTab addAction addMenu addItem addItems
    insertItem addRow showMessage information warning critical question about getOpenFileName getOpenFileNames
    getSaveFileName getExistingDirectory getText getItem copy_hex _copy_text
    print input info success log step progress emit_status
    """.split()
)
_SINK_KEYWORDS = frozenset({"help", "description", "epilog", "metavar_help", "detail", "tip", "badge_text", "title", "subtitle"})
# Calls that never show their arguments, even inside a sink.
_NOT_SHOWN = frozenset(
    """
    tr localized source_pair source_text setObjectName setProperty setStyleSheet getattr hasattr setattr get pop
    split rsplit partition join encode decode startswith endswith replace strip rstrip lstrip removeprefix removesuffix
    index find count compile sub match search findall fullmatch fromhex strftime isinstance QSettings value setValue
    font mono_font record_event set_tone findChild findChildren icon isoformat
    """.split()
)

# Values of an argument that selects a colour, a memory or a mode; the user never reads them.
_IDENTIFIERS = frozenset("all can cflash Chip custom dflash eeprom err info muted ok opbt surgical uflash warn".split())
# Modules without texts for the user of the application.
EXCLUDED = {
    "localization/__main__.py": "translator command line, documented in English",
    "gui/icons.py": "SVG drawings",
    "gui/theme.py": "font families and style sheets",
}

# (file, text) -> why it stays in the code.
_OPTION_ALIAS = "answer or keyword accepted on input, not a message"
_BYTES_UNIT = "Russian byte unit, chosen by the language next to it"
_ODX = "tag name in the ODX file"
_CHECK = "result mark of a checksum, always paired with OK"
_RECORD = "field or record name, not a message"
ALLOWED: dict[tuple[str, str], str] = {
    ("cli/formatting.py", "Б"): _BYTES_UNIT,
    ("gui/widgets/execution_panel.py", "Б"): _BYTES_UNIT,
    ("gui/worker.py", "Б"): _BYTES_UNIT,
    ("progress.py", "Б"): _BYTES_UNIT,
    ("cli/main.py", "д"): _OPTION_ALIAS,
    ("core/patcher.py", "слот"): _OPTION_ALIAS,
    ("core/patcher.py", "блок"): _OPTION_ALIAS,
    ("i18n.py", "р"): _OPTION_ALIAS,
    ("i18n.py", "ру"): _OPTION_ALIAS,
    ("i18n.py", "рус"): _OPTION_ALIAS,
    ("i18n.py", "русский"): _OPTION_ALIAS,
    ("i18n.py", "англ"): _OPTION_ALIAS,
    ("i18n.py", "Unsupported language / Неподдерживаемый язык: "): "raised when no language could be selected",
    ("gui/dialogs/cluster.py", "SOURCE-START-ADDRESS"): _ODX,
    ("gui/dialogs/cluster.py", "UNCOMPRESSED-SIZE"): _ODX,
    ("core/fpke.py", "FAIL"): _CHECK,
    ("core/kombi.py", "FAIL"): _CHECK,
    ("cli/main.py", "active"): _RECORD,
    ("cli/main.py", "stored"): _RECORD,
    ("can/bcm.py", "status"): _RECORD,
    ("gui/connection.py", " (COM4, /dev/cu.usbmodem…, can0)"): "examples of adapter addresses",
}
# (file, rule) -> why a whole rule does not apply there.
ALLOWED_RULES: dict[tuple[str, str], str] = {
    ("report.py", "cyrillic"): "GitHub issue template, bilingual on purpose: users and maintainers both read it",
}
# Names with one spelling in every language: products, protocols, memories, registers and record fields.
TECHNICAL_NAMES = re.compile(
    r"""(?x) \b(?:
        Slot\ [AB] | Slot\ S0 | Block\ 33 | MSG_2\ CS\ \(Slave | Kc      # immobilizer records
      | Dash\ CS | Dash | Dealer\ Sync | Sync | Power\ ?Class | SAFE\ CP
      | Kombi | Immo\ JSON | Immo | 13\ ACC\ Radar | Continental | Gateway | Radar
      | Code\ Flash | Data\ Flash | Dflash | Uflash | Extra\ Area | Opbt | Eeprom | CHIP\ ID
      | Security\ word | ICU\ bound | relock | LAUNCH-GATE | BRES | Boot\ Manager | RAM-Loader | Loader
      | App\ CRC-16 | Multi-FSC | PLAIN | Showroom | Feature\ 0x\S+ | UDS\ Routine | BOOT
      | Ctrl\+F
      | bne | cmov | seed | cnt | ver | raw | state | Erase | Write | Read             # key=value fields and opcodes
    )\b""",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True, order=True)
class Finding:
    file: str
    line: int
    rule: str
    text: str

    def __str__(self) -> str:
        return f"src/contitool/{self.file}:{self.line}: {self.rule}: {self.text!r}"


def _name(call: ast.Call) -> str:
    return getattr(call.func, "id", getattr(call.func, "attr", ""))


def _texts(node: ast.expr) -> bool:
    return isinstance(node, ast.JoinedStr) or (isinstance(node, ast.Constant) and isinstance(node.value, str))


@cache
def _reference() -> tuple[dict[str, str], frozenset[str], frozenset[str]]:
    english = bundled()["en"]
    return english.messages, frozenset(bundled()["ru"].messages.values()), prose_words(english)


class _Checker:
    def __init__(self, file: str, source: str) -> None:
        self.file = file
        self.tree = ast.parse(source)
        self.english, self.russian, self.prose = _reference()
        self.parents = {child: node for node in ast.walk(self.tree) for child in ast.iter_child_nodes(node)}
        self.docstrings = {
            node.value for node in ast.walk(self.tree) if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        }

    def run(self) -> Iterator[Finding]:
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Call):
                yield from self._call(node)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node not in self.docstrings:
                yield from self._constant(node)

    def _call(self, call: ast.Call) -> Iterator[Finding]:
        name = _name(call)
        if name not in ("tr", "localized", "source_pair", "source_text"):
            return
        texts = [*call.args, *(k.value for k in call.keywords if k.arg in ("ru", "en"))]
        if name in ("tr", "localized") and len(texts) >= 2 and all(_texts(a) for a in texts[:2]):
            yield Finding(self.file, call.lineno, "legacy-pair", ast.unparse(texts[1])[:120])
            return
        if name == "localized" or not call.args or not isinstance(call.args[0], ast.Constant):
            return
        key = call.args[0].value
        if len(call.args) > 1 and name != "source_text":
            return
        if key not in self.english:
            yield Finding(self.file, call.lineno, "unknown-key", str(key))
        elif name != "source_text" and all(k.arg for k in call.keywords):
            given = {k.arg for k in call.keywords}
            needed = {re.split(r"[.\[!:]", field)[0].strip("{") for field in placeholders(self.english[key])}
            # A message without values is a template that the caller fills in later.
            if given and needed - given:
                yield Finding(self.file, call.lineno, "fields", f"{key}: {', '.join(sorted(needed - given))}")

    def _constant(self, node: ast.Constant) -> Iterator[Finding]:
        text = node.value
        if _CYRILLIC.search(text):
            if text not in self.russian and not self._in_legacy_pair(node):
                yield Finding(self.file, node.lineno, "cyrillic", text)
        elif self._is_prose(text) and self._is_shown(node):
            yield Finding(self.file, node.lineno, "untranslated", text)

    def _in_legacy_pair(self, node: ast.AST) -> bool:
        while (node := self.parents.get(node)) and not isinstance(node, ast.stmt):  # type: ignore[assignment]
            if isinstance(node, ast.Call) and _name(node) in ("tr", "localized"):
                return True
        return False

    def _is_prose(self, text: str) -> bool:
        if text in _IDENTIFIERS or _KEY.fullmatch(text):
            return False
        plain = _MARKUP.sub(" ", text).replace("{", " ").replace("}", " ")
        plain = TECHNICAL_NAMES.sub(" ", plain)
        return any(len(w) > 2 for w in re.findall(r"[^\W\d_]+", plain)) and not is_technical(plain, self.prose)

    def _is_shown(self, node: ast.Constant) -> bool:
        child: ast.AST = node
        parent = self.parents.get(node)
        while parent is not None and not isinstance(parent, ast.stmt):
            if isinstance(parent, ast.Compare | ast.Subscript | ast.Lambda):
                return False
            if isinstance(parent, ast.IfExp) and child is parent.test:
                return False
            if isinstance(parent, ast.Dict) and child in parent.keys:
                return False
            if isinstance(parent, ast.keyword):
                if parent.arg in _SINK_KEYWORDS:
                    return True
            elif isinstance(parent, ast.Call) and child is not parent.func:
                name = _name(parent)
                if name in _NOT_SHOWN:
                    return False
                if name in _SINKS:
                    return not (isinstance(child, ast.keyword) and child.arg not in _SINK_KEYWORDS)
            child, parent = parent, self.parents.get(parent)
        if isinstance(parent, ast.Assert):
            return False
        if isinstance(parent, ast.Raise):  # the GUI and the CLI show the messages of their own exceptions
            return self.file.startswith(("cli/", "gui/"))
        # A sentence in a GUI module reaches a widget through a variable, a table or a return value.
        return self._in_text_report(node) or (self.file.startswith("gui/") and " " in str(node.value).strip())

    def _in_text_report(self, node: ast.AST) -> bool:
        while node := self.parents.get(node):  # type: ignore[assignment]
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                return node.name.startswith(("format_", "summarize_", "print_"))
        return False


def check_source(file: str, source: str) -> list[Finding]:
    """Findings in one module, without applying the ALLOWED list."""
    return sorted(set(_Checker(file, source).run()))


def check_package(package: Path = PACKAGE) -> tuple[list[Finding], list[tuple[str, str]]]:
    """Texts that are not localized, and entries of ALLOWED that match nothing any more."""
    findings, used = [], set()
    for path in sorted(package.rglob("*.py")):
        file = path.relative_to(package).as_posix()
        if file in EXCLUDED:
            continue
        for finding in check_source(file, path.read_text(encoding="utf-8")):
            if (entry := (file, finding.text)) in ALLOWED or (entry := (file, finding.rule)) in ALLOWED_RULES:
                used.add(entry)
            else:
                findings.append(finding)
    return findings, sorted((ALLOWED.keys() | ALLOWED_RULES.keys()) - used)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0]).parse_args(argv)
    if isinstance(sys.stdout, __import__("io").TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    findings, stale = check_package()
    for finding in findings:
        print(finding)
    for file, text in stale:
        print(f"scripts/check_ui_strings.py: ALLOWED entry matches nothing: {file}: {text!r}")
    print(f"{len(findings)} texts to localize, {len(stale)} obsolete exceptions, {len(ALLOWED) + len(ALLOWED_RULES)} documented exceptions")
    return int(bool(findings or stale))


if __name__ == "__main__":
    raise SystemExit(main())
