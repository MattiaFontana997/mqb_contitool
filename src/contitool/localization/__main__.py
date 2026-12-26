"""Offline language-pack tools. Run with python -m contitool.localization."""

from __future__ import annotations

import argparse
import contextlib
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from contitool.localization.catalog import (
    BUNDLED_DIR,
    Catalog,
    bundled,
    canonical_code,
    load_library,
    outdated_messages,
    read_catalog,
    serialize,
    unchanged_messages,
    user_directory,
    validate_catalog,
    with_source,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="contitool-i18n", description="Manage ContiTool JSON translations offline."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="Show installed languages, coverage and file errors.")
    commands.add_parser("path", help="Print the user translations folder.")
    create = commands.add_parser("create", help="Start a new pack. Empty translations fall back to English.")
    create.add_argument("language", help="Language code, e.g. fr or pt-BR.")
    create.add_argument("--name", required=True, help="Name in the language itself, e.g. Français.")
    create.add_argument(
        "--scope",
        action="append",
        metavar="PREFIX",
        help="Limit to a section, e.g. common or ui.start. Can be repeated.",
    )
    create.add_argument(
        "--base", choices=("empty", "en", "ru"), default="empty", help="Fill entries from a catalog."
    )
    create.add_argument("--output", type=Path, default=Path.cwd(), metavar="DIR", help="Destination directory.")
    check = commands.add_parser("check", help="Check JSON, entries, placeholders and markup.")
    check.add_argument("files", nargs="*", type=Path, help="Packs to validate. Defaults to all bundled files.")
    check.add_argument("--strict", action="store_true", help="Also fail on missing, outdated and unconfirmed English text.")
    check.add_argument("--missing", action="store_true", help="List every untranslated key.")
    check.add_argument("--unchanged", action="store_true", help="List technical terms identical to English.")
    previous_help = "Earlier English catalog, or a Git tag or commit, for packs that do not record their source text."
    check.add_argument("--previous", metavar="FILE_OR_TAG", help=previous_help)
    sync = commands.add_parser("sync", help="Copy a pack to a new directory, adding empty entries for new keys.")
    sync.add_argument("file", type=Path)
    sync.add_argument("--output", type=Path, required=True, metavar="DIR", help="A separate output directory.")
    sync.add_argument("--previous", metavar="FILE_OR_TAG", help=previous_help)
    sync.add_argument(
        "--confirm", action="append", default=[], metavar="KEY",
        help="Accept a translation reviewed after its English text changed. Repeat it, or use 'all'.",
    )
    return parser


def _use_utf8_output() -> None:
    """Language names and paths do not fit the legacy code page Windows uses for redirected output."""
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", "") or "").lower().replace("-", "")
        if encoding != "utf8" and hasattr(stream, "reconfigure"):
            with contextlib.suppress(OSError, ValueError):
                stream.reconfigure(encoding="utf-8", errors="replace")


def _write_new(pack: Catalog, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{pack.language}.json"
    with path.open("x", encoding="utf-8", newline="\n") as dest:
        dest.write(serialize(pack))
    print(path)


def _create(args: argparse.Namespace) -> None:
    code = canonical_code(args.language)
    if not code or code in bundled():
        raise ValueError("use a new language code, e.g. fr, pt-BR or zh-Hant")
    name = args.name.strip()
    if not 1 <= len(name) <= 60 or not name.isprintable():
        raise ValueError("expected a short native language name")
    if args.base == "empty":
        messages = dict.fromkeys(bundled()["en"].messages, "")
        unchanged = frozenset()
    else:
        messages = bundled()[args.base].messages
        unchanged = bundled()[args.base].unchanged
    if args.scope:
        selected = {}
        for prefix in args.scope:
            subset = {k: v for k, v in messages.items() if k.startswith(prefix.rstrip(".") + ".")}
            if not subset:
                raise ValueError(f"unknown section: {prefix}")
            selected.update(subset)
        messages = selected
    pack = Catalog(code, name, messages, unchanged.intersection(messages))
    _write_new(with_source(pack, bundled()["en"].messages), args.output)


def _git_messages(revision: str, language: str) -> dict[str, str] | None:
    """Read a bundled catalog from history as bytes, so the console code page plays no part."""
    if revision.startswith("-"):
        raise ValueError(f"invalid revision: {revision}")
    try:
        result = subprocess.run(
            ["git", "-C", str(BUNDLED_DIR), "show", f"{revision}:./{language}.json"], capture_output=True, check=False
        )
    except OSError as exc:
        raise ValueError(f"cannot run git: {exc}") from exc
    return json.loads(result.stdout.decode("utf-8"))["messages"] if result.returncode == 0 else None


def _with_previous(pack: Catalog, previous: str) -> Catalog:
    """Date messages without a fingerprint to an earlier English catalog."""
    path = Path(previous)
    if path.is_file():
        english, translated = read_catalog(path).messages, None
    else:
        english = _git_messages(previous, "en")
        if english is None:
            raise ValueError(f"no such English catalog or Git revision: {previous}")
        translated = _git_messages(previous, pack.language)
    older = {
        key: text
        for key, text in pack.messages.items()
        # A translation edited since that revision was made from newer English text.
        if key not in pack.source and (translated is None or translated.get(key) == text)
    }
    dated = with_source(replace(pack, messages=older), english).source
    return replace(pack, source={**dated, **pack.source})


def _sync(args: argparse.Namespace) -> None:
    original = read_catalog(args.file)
    reference = bundled()["en"]
    _, issues = validate_catalog(original, reference)
    if issues.errors:
        raise ValueError("\n".join(issues.errors))
    messages = {key: original.messages.get(key, "") for key in reference.messages}
    confirmed = original.unchanged.difference(unchanged_messages(original, reference).stale)
    source = (_with_previous(original, args.previous) if args.previous else original).source
    if unknown := set(args.confirm) - {"all"} - reference.messages.keys():
        raise ValueError(f"unknown message: {', '.join(sorted(unknown))}")
    if args.confirm:
        source = {k: v for k, v in source.items() if "all" not in args.confirm and k not in args.confirm}
    pack = with_source(Catalog(original.language, original.name, messages, confirmed, source), reference.messages)
    outdated = outdated_messages(pack, reference)
    _write_new(pack, args.output)
    print(
        f"{len(issues.missing)} untranslated, {len(issues.unknown)} obsolete, "
        f"{len(outdated)} with changed English text. The original is unchanged."
    )
    for key in outdated:
        print(f"  English text changed: {key}")
    for key in issues.unknown:
        print(f"  obsolete: {key}")


def _check(args: argparse.Namespace) -> int:
    paths = args.files or sorted(BUNDLED_DIR.glob("*.json"))
    reference = bundled()["en"]
    failed = False
    for path in paths:
        try:
            pack = read_catalog(path)
            if args.previous and pack.language != "en":
                pack = _with_previous(pack, args.previous)
        except (OSError, ValueError, RecursionError) as exc:
            print(f"{path}: {exc}", file=sys.stderr)
            failed = True
            continue
        usable, issues = validate_catalog(pack, reference)
        # The reference itself is English by definition.
        same = unchanged_messages(usable if pack.language != "en" else Catalog("en", pack.name, {}), reference)
        outdated = outdated_messages(usable, reference) if pack.language != "en" else []
        print(
            f"{path.name}: {len(usable.messages)}/{len(reference.messages)} translated, "
            f"{len(issues.missing)} missing, {len(issues.unknown)} unknown, {len(issues.errors)} invalid, "
            f"{len(same.technical) + len(same.confirmed)} technical, {len(same.suspect)} to verify, "
            f"{len(outdated)} outdated"
        )
        for error in issues.errors:
            print(f"  {error}", file=sys.stderr)
        for key in issues.unknown:
            print(f"  unknown: {key}", file=sys.stderr)
        if args.missing:
            for key in issues.missing:
                print(f"  missing: {key}")
        for key in same.suspect:
            print(f"  to verify (same as English): {key}", file=sys.stderr)
        for key in outdated:
            print(f"  English text changed: {key}", file=sys.stderr)
        for key in same.stale:
            print(f"  outdated 'unchanged' entry: {key}", file=sys.stderr)
        if args.unchanged:
            for key in sorted(same.technical + same.confirmed):
                print(f"  technical: {key}")
        incomplete = issues.missing or same.suspect or same.stale or outdated
        if issues.errors or issues.unknown or (args.strict and incomplete):
            failed = True
    return int(failed)


def main(argv: list[str] | None = None) -> int:
    _use_utf8_output()
    args = _parser().parse_args(argv)
    try:
        if args.command == "path":
            print(user_directory())
        elif args.command == "list":
            library = load_library()
            total = len(library.catalogs["en"].messages)
            for code, pack in library.catalogs.items():
                print(f"{code}\t{pack.name}\t{len(pack.messages)}/{total}")
            for path, problems in library.problems.items():
                for problem in problems:
                    print(f"{path}: {problem}", file=sys.stderr)
            return int(bool(library.problems))
        elif args.command == "create":
            _create(args)
        elif args.command == "check":
            return _check(args)
        elif args.command == "sync":
            _sync(args)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"contitool-i18n: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
