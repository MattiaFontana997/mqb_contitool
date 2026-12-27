"""Read UTF-8 language packs for the GUI and CLI without importing Qt."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field, replace
from functools import cache
from pathlib import Path
from string import Formatter

SCHEMA_VERSION = 1
BUNDLED_DIR = Path(__file__).resolve().parents[1] / "locales"
BASE_LANGUAGES = ("ru", "en")
PACK_DIRECTORY_ENV = "CONTI_CP_LANG_DIR"
_CODE = re.compile(r"[a-zA-Z]{2,3}(?:[-_][a-zA-Z]{4})?(?:[-_](?:[a-zA-Z]{2}|[0-9]{3}))?")
_FINGERPRINT = re.compile(r"[0-9a-f]{8}")
_FIELD = re.compile(r"[a-z][a-z0-9_]*")
_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9]*(?:\s+[^<>]*?)?\s*/?>")
_FORMATTER = Formatter()
_WORD = re.compile(r"[^\W\d_]{2,}")
_UNITS = frozenset({"bin", "bit", "bps", "json", "kbit", "kbps", "km", "mm", "ms", "pem", "rpm", "sec"})


@dataclass(frozen=True, slots=True)
class Catalog:
    language: str
    name: str
    messages: dict[str, str] = field(repr=False)
    # Keys a translator reviewed and deliberately left identical to English.
    unchanged: frozenset[str] = field(default=frozenset(), repr=False)
    # Fingerprint of the English text each message was translated from.
    source: dict[str, str] = field(default_factory=dict, repr=False)


@dataclass(slots=True)
class Validation:
    errors: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    # Only for updates of a bundled language: the original is newer than these translations.
    outdated: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Library:
    catalogs: dict[str, Catalog]
    problems: dict[Path, list[str]] = field(default_factory=dict)
    signature: tuple[tuple[str, int, int], ...] = ()
    # Keys of each bundled language whose text currently comes from a user file.
    updates: dict[str, frozenset[str]] = field(default_factory=dict)


def user_directory() -> Path:
    """A writable location outside the signed application and the installation tree."""
    override = os.environ.get(PACK_DIRECTORY_ENV, "").strip()
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    elif sys.platform == "win32":
        root = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return root / "ContiTool" / "translations"


def canonical_code(value: str) -> str | None:
    """Normalize language, optional script and optional territory, e.g. zh-Hant-TW."""
    if not _CODE.fullmatch(value):
        return None
    language, *parts = value.replace("_", "-").split("-")
    return "-".join([language.lower(), *(s.title() if len(s) == 4 else s.upper() for s in parts)])


def _unique(items: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def read_catalog(path: Path, *, check_name: bool = True) -> Catalog:
    """Reject ambiguous files before any of their contents enter the interface."""
    if not path.is_file():
        raise ValueError("expected a regular file")
    if path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("language pack exceeds 16 MiB")
    obj = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    if not isinstance(obj, dict) or type(obj.get("version")) is not int or obj["version"] != SCHEMA_VERSION:
        raise ValueError(f"expected a JSON object with version {SCHEMA_VERSION}")
    language = obj.get("language")
    if not isinstance(language, str) or not (code := canonical_code(language)):
        raise ValueError("invalid language code")
    if check_name and code != canonical_code(path.stem):
        raise ValueError(f"expected filename {code}.json")
    name = obj.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60 or not name.isprintable():
        raise ValueError("expected a short native language name")
    messages = obj.get("messages")
    if not isinstance(messages, dict) or any(not key.isprintable() for key in messages):
        raise ValueError("expected a messages object with printable keys")
    unchanged = obj.get("unchanged", [])
    if not isinstance(unchanged, list) or any(not isinstance(key, str) for key in unchanged):
        raise ValueError("expected unchanged to be a list of message keys")
    source = obj.get("source", {})
    if not isinstance(source, dict) or any(
        not isinstance(value, str) or not _FINGERPRINT.fullmatch(value) for value in source.values()
    ):
        raise ValueError("expected source to map message keys to 8-digit fingerprints")
    return Catalog(code, name.strip(), messages, frozenset(unchanged), source)


def placeholders(text: str) -> set[str]:
    """Accept plain named values only. Formatting of identifiers belongs in Python."""
    names = set()
    for _, name, spec, conversion in _FORMATTER.parse(text):
        if name is None:
            continue
        if not _FIELD.fullmatch(name) or spec or conversion:
            raise ValueError(f"invalid placeholder {{{name}}}")
        names.add(name)
    return names


def _markup(text: str) -> Counter[str]:
    """Allow emphasis to move. Keep line breaks and link targets intact."""
    tags = Counter(_TAG.findall(text))
    for tag in ("b", "i", "code"):
        if tags.pop(f"<{tag}>", 0) != tags.pop(f"</{tag}>", 0):
            raise ValueError(f"unbalanced <{tag}> tags")
    # <name> in command examples is a localized argument, not an HTML element.
    tags.pop("<name>", None)
    return tags


def check_message(reference: str, text: str) -> None:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("expected non-empty text")
    if "\x00" in text:
        raise ValueError("embedded null character")
    # JSON escape sequences may encode an unpaired UTF-16 surrogate.
    text.encode("utf-8")
    names = placeholders(reference)
    translated = placeholders(text)
    if names != translated:
        missing = sorted(names - translated)
        extra = sorted(translated - names)
        raise ValueError(f"placeholder mismatch (missing {missing}, unexpected {extra})")
    if _markup(reference) != _markup(text):
        raise ValueError("preserve the original markup and link targets")


def validate_catalog(catalog: Catalog, reference: Catalog) -> tuple[Catalog, Validation]:
    """Return a usable subset and diagnostics. Missing or broken messages fall back individually."""
    issues = Validation()
    accepted = {}
    for key, value in catalog.messages.items():
        if key not in reference.messages:
            issues.unknown.append(key)
            continue
        if value == "":
            continue
        try:
            check_message(reference.messages[key], value)
        except ValueError as exc:
            issues.errors.append(f"{key}: {exc}")
        else:
            accepted[key] = value
    issues.missing = sorted(reference.messages.keys() - accepted.keys())
    return replace(catalog, messages=accepted), issues


def prose_words(reference: Catalog) -> frozenset[str]:
    """Words the catalog also writes in lower case, to tell a heading such as KEY SOURCE from an acronym."""
    tokens = (token.strip(".,;:!?()“”\"'") for text in reference.messages.values() for token in text.split())
    return frozenset(token for token in tokens if token == "key" or (len(token) > 3 and token.isalpha() and token.islower()))


def is_technical(text: str, prose: frozenset[str] = frozenset()) -> bool:
    """Whether a message has no prose: only identifiers, acronyms, numbers, units and placeholders."""
    literal = " ".join(part for part, *_ in _FORMATTER.parse(_TAG.sub(" ", text)))
    for token in re.split(r"[\s/()\[\]]+", literal):
        if any(char.isdigit() or char == "_" for char in token):
            continue
        for word in _WORD.findall(token):
            if word.lower() in _UNITS:
                continue
            if not any(char.isupper() for char in word[1:]) or (word.isupper() and word.lower() in prose):
                return False
    return True


@dataclass(slots=True)
class Unchanged:
    """Messages identical to English, separated from messages that are missing altogether."""

    technical: list[str] = field(default_factory=list)
    confirmed: list[str] = field(default_factory=list)
    suspect: list[str] = field(default_factory=list)
    stale: list[str] = field(default_factory=list)


def unchanged_messages(catalog: Catalog, reference: Catalog) -> Unchanged:
    """Tell technical terms from English text that was probably never translated."""
    result = Unchanged()
    prose = prose_words(reference)
    for key, text in catalog.messages.items():
        if text != reference.messages.get(key):
            continue
        if key in catalog.unchanged:
            result.confirmed.append(key)
        elif is_technical(text, prose):
            result.technical.append(key)
        else:
            result.suspect.append(key)
    # A confirmation is void once the English source or the translation changes.
    result.stale = sorted(catalog.unchanged.difference(result.confirmed))
    return result


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def with_source(catalog: Catalog, english: dict[str, str]) -> Catalog:
    """Record the English text behind each message. Known fingerprints of translated messages are kept."""
    source = {
        key: catalog.source[key] if text and key in catalog.source else fingerprint(english[key])
        for key, text in catalog.messages.items()
        if key in english
    }
    return replace(catalog, source=source)


def outdated_messages(catalog: Catalog, reference: Catalog) -> list[str]:
    """Translated messages whose English text has changed under the same key."""
    return sorted(
        key
        for key, recorded in catalog.source.items()
        if catalog.messages.get(key) and key in reference.messages and recorded != fingerprint(reference.messages[key])
    )


def updated_catalog(update: Catalog, original: Catalog, reference: Catalog) -> tuple[Catalog, frozenset[str], Validation]:
    """Lay a user file over a bundled language in memory. The original supplies every text the file cannot.

    Unlike a user language, which would otherwise show English, a bundled one always has a
    reviewed text to return to. A translation of English wording that has since changed is not used.
    """
    usable, issues = validate_catalog(update, reference)
    different = {key: text for key, text in usable.messages.items() if text != original.messages.get(key)}
    issues.outdated = [key for key in outdated_messages(usable, reference) if key in different]
    for key in issues.outdated:
        del different[key]
    return replace(original, messages={**original.messages, **different}), frozenset(different), issues


def _discover(root: Path, result: Library) -> None:
    try:
        paths = sorted(root.glob("*.json"))
    except OSError as exc:
        result.problems[root] = [str(exc)]
        return
    for path in paths:
        if root == BUNDLED_DIR and path.stem in BASE_LANGUAGES:
            continue
        try:
            candidate = read_catalog(path)
            code = candidate.language
            original = bundled().get(code) if root != BUNDLED_DIR else None
            if code in result.updates or (code in result.catalogs and original is None):
                raise ValueError(f"language {code!r} is already installed")
            if original is None:
                reference = result.catalogs["en"] if root == BUNDLED_DIR else bundled()["en"]
                valid, issues = validate_catalog(candidate, reference)
            else:
                valid, result.updates[code], issues = updated_catalog(candidate, original, bundled()["en"])
            if issues.errors or issues.unknown or issues.outdated:
                result.problems[path] = [
                    *issues.errors,
                    *(f"unknown message {key}" for key in issues.unknown),
                    *(f"{key}: the English text has changed, the original translation is used" for key in issues.outdated),
                ]
            if valid.messages:
                result.catalogs[valid.language] = valid
            else:
                result.problems.setdefault(path, []).append("no usable translations")
        except (OSError, ValueError, RecursionError) as exc:
            result.problems[path] = [str(exc)]


@cache
def _packaged() -> Library:
    """Read packaged resources once. Only user files change while the app runs."""
    sources = {code: read_catalog(BUNDLED_DIR / f"{code}.json") for code in BASE_LANGUAGES}
    result = Library(sources)
    _discover(BUNDLED_DIR, result)
    return result


def bundled() -> dict[str, Catalog]:
    return _packaged().catalogs


def user_signature() -> tuple[tuple[str, int, int], ...]:
    """Cheap fingerprint of the user folder, to notice added, edited and removed packs."""
    entries = []
    try:
        for path in sorted(user_directory().glob("*.json")):
            info = path.stat()
            entries.append((path.name, info.st_mtime_ns, info.st_size))
    except OSError:
        pass  # load_library reports unreadable files
    return tuple(entries)


def load_library() -> Library:
    """Build a complete snapshot before publishing it to GUI and worker threads."""
    packaged = _packaged()
    # Taken before reading: a file edited meanwhile is picked up by the next check.
    result = Library(dict(packaged.catalogs), dict(packaged.problems), user_signature())
    root = user_directory()
    if root != BUNDLED_DIR:
        _discover(root, result)
    return result


def serialize(catalog: Catalog) -> str:
    """Deterministic output for translators, code review and the built-in template export."""
    data = {
        "version": SCHEMA_VERSION,
        "language": catalog.language,
        "name": catalog.name,
        "messages": dict(sorted(catalog.messages.items())),
    }
    if catalog.unchanged:
        data["unchanged"] = sorted(catalog.unchanged)
    if catalog.source:
        data["source"] = dict(sorted(catalog.source.items()))
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"
