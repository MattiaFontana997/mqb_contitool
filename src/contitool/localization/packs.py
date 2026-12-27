"""Install and export user language packs and updates of the bundled languages.

Shares the checks of catalog.py and does not import Qt. The bundled catalogs are never written to:
an update is a file in the user folder, so removing it brings the original translation back.
"""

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
    updated_catalog,
    user_directory,
    validate_catalog,
    with_source,
)


class EmptyPackError(ValueError):
    """Valid JSON without a single usable translation."""


class NothingNewError(ValueError):
    """An update that would leave every text of the bundled language as it is."""

    def __init__(self, original: Catalog) -> None:
        super().__init__(f"no new texts for {original.language!r}")
        self.original = original


@dataclass(frozen=True, slots=True)
class Candidate:
    """A checked file that is ready to be installed."""

    source: Path
    catalog: Catalog
    issues: Validation
    installed: Path | None  # the pack of the same language it would replace
    data: bytes  # what is written to the user folder
    updates: int | None = None  # texts changed in a bundled language, None for a language of its own

    @property
    def skipped(self) -> int:
        return len(self.issues.errors) + len(self.issues.unknown)


def installed_pack(code: str) -> Path | None:
    """The user file of a language. Its name may be spelled pt_BR.json or PT-br.json."""
    try:
        return next((p for p in sorted(user_directory().glob("*.json")) if canonical_code(p.stem) == code), None)
    except OSError:
        return None


def inspect_pack(path: Path) -> Candidate:
    """Check a file before it is copied. Its name does not matter: browsers save "fr (1).json"."""
    catalog = read_catalog(path, check_name=False)
    data = path.read_bytes()
    english = bundled()["en"]
    usable, issues = validate_catalog(catalog, english)
    if not usable.messages:
        raise EmptyPackError("no usable translations")
    previous = installed_pack(catalog.language)
    original = bundled().get(catalog.language)
    if original is None:
        return Candidate(path, usable, issues, previous, data)
    merged, changed, issues = updated_catalog(catalog, original, english)
    if not changed:
        raise NothingNewError(original)
    return Candidate(path, merged, issues, previous, _update_data(catalog, original, english), len(changed))


def _update_data(catalog: Catalog, original: Catalog, english: Catalog) -> bytes:
    """Keep only what differs from the original, with the English text each entry was made from.

    A full copy would hide improvements to the untouched texts in later releases. Rejected
    entries stay in the file, so the application can go on listing what has to be corrected.
    """
    messages = {k: v for k, v in catalog.messages.items() if v != "" and v != original.messages.get(k)}
    update = Catalog(
        original.language,
        original.name,
        messages,
        catalog.unchanged.intersection(messages),
        catalog.source,
    )
    return serialize(with_source(update, english.messages)).encode("utf-8")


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
    directory = user_directory()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{candidate.catalog.language}.json"
    previous = candidate.installed
    if previous is not None and previous.is_file():
        if previous.samefile(candidate.source):
            return previous
        _write(previous.with_name(previous.name + ".bak"), previous.read_bytes())
    _write(target, candidate.data)
    if previous is not None and previous.is_file() and not previous.samefile(target):
        previous.unlink()  # the same language under another spelling would hide the new file
    return target


def export_pack(catalog: Catalog, path: Path) -> None:
    """Write every key, with empty text for those not translated yet, so the file can be completed and imported."""
    english = bundled()["en"].messages
    messages = {key: catalog.messages.get(key, "") for key in english}
    complete = Catalog(catalog.language, catalog.name, messages, catalog.unchanged, catalog.source)
    _write(path, serialize(with_source(complete, english)).encode("utf-8"))
