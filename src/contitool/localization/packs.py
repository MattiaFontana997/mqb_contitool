"""Install, export and remove user language packs. Shares the checks of catalog.py and does not import Qt."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from contitool.localization.catalog import (
    Catalog,
    Validation,
    bundled,
    canonical_code,
    read_catalog,
    serialize,
    user_directory,
    validate_catalog,
    with_source,
)


class BundledLanguageError(ValueError):
    """The file carries the code of a language that ships with ContiTool."""

    def __init__(self, catalog: Catalog) -> None:
        super().__init__(f"language {catalog.language!r} is included with ContiTool")
        self.catalog = catalog


class EmptyPackError(ValueError):
    """Valid JSON without a single usable translation."""


@dataclass(frozen=True, slots=True)
class Candidate:
    """A checked file that is ready to be installed."""

    source: Path
    catalog: Catalog
    issues: Validation
    installed: Path | None  # the pack of the same language it would replace


def installed_pack(code: str) -> Path | None:
    """The user file of a language. Its name may be spelled pt_BR.json or PT-br.json."""
    try:
        return next((p for p in sorted(user_directory().glob("*.json")) if canonical_code(p.stem) == code), None)
    except OSError:
        return None


def inspect_pack(path: Path) -> Candidate:
    """Check a file before it is copied. Its name does not matter: browsers save "fr (1).json"."""
    catalog = read_catalog(path, check_name=False)
    if catalog.language in bundled():
        raise BundledLanguageError(catalog)
    usable, issues = validate_catalog(catalog, bundled()["en"])
    if not usable.messages:
        raise EmptyPackError("no usable translations")
    return Candidate(path, usable, issues, installed_pack(catalog.language))


def _write(path: Path, data: bytes) -> None:
    """Replace the file in one step, so an interrupted copy never leaves half a pack behind."""
    temporary = path.with_name(f".{secrets.token_hex(4)}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def install_pack(candidate: Candidate) -> Path:
    """Copy the file under the name the application expects. A replaced pack is kept as <name>.json.bak."""
    data = candidate.source.read_bytes()
    directory = user_directory()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{candidate.catalog.language}.json"
    previous = candidate.installed
    if previous is not None and previous.is_file():
        if previous.samefile(candidate.source):
            return previous
        _write(previous.with_name(previous.name + ".bak"), previous.read_bytes())
    _write(target, data)
    if previous is not None and previous.is_file() and not previous.samefile(target):
        previous.unlink()  # the same language under another spelling would hide the new file
    return target


def export_pack(catalog: Catalog, path: Path) -> None:
    """Write every key, with empty text for those not translated yet, so the file can be completed and imported."""
    english = bundled()["en"].messages
    messages = {key: catalog.messages.get(key, "") for key in english}
    complete = Catalog(catalog.language, catalog.name, messages, catalog.unchanged, catalog.source)
    _write(path, serialize(with_source(complete, english)).encode("utf-8"))
