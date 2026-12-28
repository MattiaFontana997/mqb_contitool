"""Catalog and runtime contracts, including old bilingual records in exported reports."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from contitool import i18n
from contitool.core import dtc
from contitool.localization.catalog import (
    BUNDLED_DIR,
    PACK_DIRECTORY_ENV,
    Catalog,
    bundled,
    canonical_code,
    check_message,
    fingerprint,
    is_technical,
    prose_words,
    read_catalog,
    serialize,
    unchanged_messages,
    validate_catalog,
)


@pytest.fixture
def packs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    previous = i18n.get_lang()
    with monkeypatch.context() as environment:
        environment.setenv(PACK_DIRECTORY_ENV, str(tmp_path))
        i18n.reload_languages()
        yield tmp_path
    i18n.reload_languages()
    i18n.set_lang(previous)


def install(directory: Path, code: str, **messages: str) -> Path:
    path = directory / f"{code}.json"
    path.write_text(serialize(Catalog(code, code.upper(), messages)), encoding="utf-8")
    return path


def test_bundled_languages_have_one_contract() -> None:
    reference = bundled()["en"]
    paths = sorted(BUNDLED_DIR.glob("*.json"))
    codes = {read_catalog(path).language for path in paths}
    assert {"ru", "en", "it", "tr", "zh"} <= codes
    assert len(codes) == len(paths)
    assert set(i18n.available_languages()) == codes
    assert not i18n.language_problems()
    for path in paths:
        catalog = read_catalog(path)
        assert path.name == f"{catalog.language}.json"
        valid, issues = validate_catalog(catalog, reference)
        assert not issues.errors, issues.errors[:5]
        assert not issues.unknown, issues.unknown[:5]
        assert not issues.missing, issues.missing[:5]
        assert valid.messages == catalog.messages
        assert path.read_text(encoding="utf-8") == serialize(catalog)


def test_all_generated_diagnostic_codes_keep_their_source_descriptions() -> None:
    tables = {
        "j533": dtc.J533_DTCS,
        "bcm": dtc.BCM_DTCS,
        "ars4b": dtc.ARS4B_DTCS,
        "elv": dtc.ELV_DTCS,
        "mrr": dtc.MRR_DTCS,
        "fpke": dtc.FPKE_DTCS,
    }
    expected = set()
    for family, table in tables.items():
        for code, (_display, russian, english) in table.items():
            key = f"dtc.{family}.{code:06x}"
            assert i18n.source_pair(key) == (russian, english)
            expected.add(key)
    assert {key for key in bundled()["en"].messages if key.startswith("dtc.")} == expected


def test_discovery_locale_variants_and_fallback(packs: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install(packs, "pt", **{"common.file": "Ficheiro", "common.cancel": "Cancelar"})
    install(packs, "pt-BR", **{"common.file": "Arquivo", "ui.start.open_recent": "{folder} — Abrir"})
    languages = i18n.reload_languages()
    assert languages["pt-BR"] == "PT-BR"
    assert i18n.lang_from_locale("pt_BR.UTF-8") == "pt-BR"
    assert i18n.lang_from_locale("pt_PT") == "pt"
    assert i18n.detect_early_cli_lang(["gui", "--lang=pt_BR"]) == "pt-BR"
    assert i18n.detect_early_cli_lang(["-lpt_BR", "gui"]) == "pt-BR"
    monkeypatch.setenv("CONTI_CP_LANG", "pt-BR")
    assert i18n.detect_system_lang() == "pt-BR"
    assert i18n.set_lang("pt_br") == "pt-BR"
    assert i18n.tr("common.file") == "Arquivo"
    assert i18n.tr("common.cancel") == "Cancelar"
    assert i18n.tr("ui.start.scan_bus") == "Scan CAN bus"
    assert i18n.tr("ui.start.open_recent", folder="ABC {123}") == "ABC {123} — Abrir"
    assert i18n.tr("custom.unknown") == "custom.unknown"
    assert i18n.tr("неизвестно", "legacy") == "legacy"
    assert i18n.tr("Файл", "File") == "Arquivo"
    assert i18n.language_coverage("pt-BR") == (2, len(bundled()["en"].messages))


def test_refresh_notifies_open_windows_and_removal_selects_english(packs: Path) -> None:
    path = install(packs, "fr", **{"common.file": "Fichier"})
    i18n.reload_languages()
    events = []
    unsubscribe = i18n.subscribe_lang_change(lambda code: events.append((code, i18n.tr("common.file"))))
    try:
        i18n.set_lang("fr")
        i18n.set_lang("fr")
        install(packs, "fr", **{"common.file": "Fichiers"})
        i18n.reload_languages()
        path.unlink()
        i18n.reload_languages()
        assert events == [("fr", "Fichier"), ("fr", "Fichiers"), ("en", "File")]
        assert i18n.normalize_lang_code("fr") is None
        with pytest.raises(ValueError):
            i18n.set_lang("fr")
    finally:
        unsubscribe()


def test_listener_registration_is_safe_during_notification(packs: Path) -> None:
    i18n.set_lang("ru")
    seen: list[str] = []
    cleanups = []

    def first(code: str) -> None:
        seen.append(code)
        unsubscribe()
        cleanups.append(i18n.subscribe_lang_change(lambda new: seen.append(new + "!")))

    unsubscribe = i18n.subscribe_lang_change(first)
    try:
        i18n.set_lang("en")
        i18n.set_lang("ru")
        assert seen == ["en", "ru!"]
    finally:
        unsubscribe()
        for cleanup in cleanups:
            cleanup()


def test_broken_packs_do_not_mask_good_messages_or_other_languages(packs: Path) -> None:
    invalid = install(
        packs,
        "fr",
        **{
            "common.file": "Fichier",
            "common.cancel": "",
            "ui.start.open_recent": "Ouvrir {file}",
            "ui.start.scan_bus": "<img src='http://invalid.local/'>",
            "common.new_key": "Test",
        },
    )
    duplicate = packs / "en.json"
    duplicate.write_text('{"version": 1, "language": "en", "name": "English", "messages": {', encoding="utf-8")
    malformed = packs / "es.json"
    malformed.write_text("bad JSON", encoding="utf-8")
    empty = install(packs, "nl", **{"common.file": ""})
    i18n.reload_languages()
    assert {invalid, duplicate, malformed, empty} <= i18n.language_problems().keys()
    assert "nl" not in i18n.available_languages()
    i18n.set_lang("fr")
    assert i18n.tr("common.file") == "Fichier"
    assert i18n.tr("common.cancel") == "Cancel"
    assert i18n.tr("ui.start.open_recent", folder="logs") == "Open logs"
    assert i18n.tr("ui.start.scan_bus") == "Scan CAN bus"
    i18n.set_lang("en")
    assert i18n.tr("common.file") == "File"


def test_update_lies_over_a_bundled_language_and_leaves_the_original_alone(packs: Path) -> None:
    original = (BUNDLED_DIR / "tr.json").read_bytes()
    path = install(
        packs,
        "tr",
        **{
            "common.file": "Belge",
            "common.cancel": "",
            "ui.start.open_recent": "Aç {wrong}",
            "ui.start.scan_bus": bundled()["tr"].messages["ui.start.scan_bus"],
            "obsolete.key": "x",
        },
    )
    assert i18n.reload_languages()["tr"] == "Türkçe"
    assert i18n.language_updates("tr") == 1 and i18n.language_updates("zh") == 0
    assert len(i18n.language_problems()[path]) == 2
    i18n.set_lang("tr")
    assert i18n.tr("common.file") == "Belge"
    for key in ("common.cancel", "ui.start.open_recent", "ui.start.scan_bus"):
        assert i18n.tr(key) == bundled()["tr"].messages[key]
    assert bundled()["tr"].messages["common.file"] == "Dosya"
    assert (BUNDLED_DIR / "tr.json").read_bytes() == original
    for broken in (b"{", b"\xff\xfe{\x00", b'{"version": 9}'):
        path.write_bytes(broken)
        i18n.reload_languages()
        assert i18n.get_lang() == "tr" and i18n.tr("common.file") == "Dosya"
        assert path in i18n.language_problems()
    path.unlink()
    i18n.reload_languages()
    assert not i18n.language_problems() and not i18n.language_updates("tr")


def test_update_made_from_older_english_text_returns_to_the_original(packs: Path) -> None:
    update = Catalog(
        "tr",
        "Türkçe",
        {"common.file": "Belge", "common.cancel": "İptal et"},
        source={"common.file": "00000000", "common.cancel": fingerprint(bundled()["en"].messages["common.cancel"])},
    )
    path = packs / "tr.json"
    path.write_text(serialize(update), encoding="utf-8")
    i18n.reload_languages()
    i18n.set_lang("tr")
    assert (i18n.tr("common.file"), i18n.tr("common.cancel")) == ("Dosya", "İptal et")
    assert ["common.file" in problem for problem in i18n.language_problems()[path]] == [True]


def test_english_update_is_the_fallback_but_never_the_reference(packs: Path) -> None:
    install(packs, "en", **{"common.file": "Document", "ui.start.open_recent": "Show {folder}"})
    install(packs, "fr", **{"common.cancel": "Annuler", "ui.start.open_recent": "Ouvrir {folder}"})
    i18n.reload_languages()
    assert not i18n.language_problems()
    i18n.set_lang("fr")
    assert i18n.tr("common.file") == "Document"
    assert i18n.tr("ui.start.open_recent", folder="x") == "Ouvrir x"


def test_updates_reach_bilingual_labels_but_not_exported_records(packs: Path) -> None:
    key = "labels.can.ecus.j533_gateway"
    pair = i18n.source_pair(key)
    templated = next(k for k, v in bundled()["en"].messages.items() if v.count("{") == 1 and "{code}" in v)
    label = i18n.source_pair(templated, code="7")
    install(packs, "ru", **{key: "Шлюз новый", templated: "Код {code}"})
    install(packs, "en", **{key: "New gateway"})
    i18n.reload_languages()
    for code, expected in (("ru", "Шлюз новый"), ("en", "New gateway")):
        i18n.set_lang(code)
        assert i18n.localized(*pair) == expected
        assert i18n.source_pair(key) == pair and i18n.source_text(key, code) in pair
        assert i18n.localized("нет в каталоге", "not in the catalog") == {
            "ru": "нет в каталоге", "en": "not in the catalog"
        }[code]
    i18n.set_lang("ru")
    assert i18n.localized(*label) == "Код 7"


def test_language_specific_display_preserves_exported_records_and_codes(packs: Path) -> None:
    code, (display, _, _) = next(iter(dtc.J533_DTCS.items()))
    install(
        packs,
        "fr",
        **{
            f"dtc.j533.{code:06x}": "Défaut",
            "common.ecu_code": "Calculateur 0x{code}",
            "labels.targets.full_can_bus": "Bus CAN complet",
        },
    )
    record = i18n.source_pair("common.ecu_code", code="11")
    assert json.loads(json.dumps(record)) == ["Блок 0x11", "ECU 0x11"]
    i18n.reload_languages()
    i18n.set_lang("fr")
    assert dtc.describe(code) == (display, "Défaut")
    assert i18n.localized(*deepcopy(record)) == "Calculateur 0x11"
    assert i18n.localized(*i18n.source_pair("labels.targets.full_can_bus")) == "Bus CAN complet"
    assert i18n.source_text("common.file", "ru") == "Файл"


def test_loaded_diagnostics_use_the_current_language_without_rewriting_history(packs: Path) -> None:
    from contitool.gui.diagnostics import display_fault

    i18n.set_lang("en")
    code, (display, russian, english) = next(iter(dtc.BCM_DTCS.items()))
    recorded = {
        "code": f"0x{code:06X}",
        "display": display,
        "description": english,
        "status": "0x0B",
        "status_text": dtc.status_text(11),
    }
    saved = recorded.copy()
    i18n.set_lang("ru")
    current = display_fault(recorded, "bcm")
    assert current["description"] == russian
    assert current["status_text"] == dtc.status_text(11)
    assert recorded == saved
    vendor = {"description": "OEM", "code": "unrecognized", "status_text": "Custom status"}
    assert display_fault(vendor, "bcm") == vendor


def test_saved_radar_rows_retranslate_only_the_captions(packs: Path) -> None:
    from contitool.core.ars4b import ars4b_describe_patched_swap
    from contitool.gui.ars4b.reports import feature_rows

    i18n.set_lang("en")
    groups = [0, 0, 0, 0]
    saved = ars4b_describe_patched_swap(groups)
    original = deepcopy(saved)
    i18n.set_lang("ru")
    current = feature_rows({"swap_rows": saved, "swap_groups": groups})
    assert current == ars4b_describe_patched_swap(groups)
    assert saved == original
    assert current[0]["status_text"] != original[0]["status_text"]
    assert feature_rows({"swap_rows": saved}) == original
    foreign = [{"code": "vendor", "label": "Custom label"}]
    assert feature_rows({"swap_rows": foreign, "swap_groups": groups}) == foreign


@pytest.mark.parametrize("value", ["", "../ru", "fr.json", "fr////", "a", "foo-", "EN@extra", "zh_CN/.."])
def test_locale_codes_are_not_filenames(value: str) -> None:
    assert canonical_code(value) is None


def test_catalog_meta_and_duplicate_keys(tmp_path: Path) -> None:
    pack = Catalog("zh-Hant-TW", "繁體中文", {"common.file": "檔案"})
    path = tmp_path / "zh-Hant-TW.json"
    path.write_text(serialize(pack), encoding="utf-8-sig")
    assert read_catalog(path) == pack
    for raw in (
        '{"version": 1, "version": 1}',
        '{"version": 1,"language":"zh-Hant-TW","name":"中文","messages":{"k":"1","k":"2"}}',
        serialize(pack).replace('"version": 1', '"version": true'),
        serialize(pack).replace('"version": 1', '"version": 99'),
        serialize(pack).replace("zh-Hant-TW", "es"),
        serialize(pack).replace("繁體中文", ""),
        '{"version":1,"language":"zh-Hant-TW","name":"中文","messages":[]}',
        serialize(pack).replace('"version": 1', '"version": 1, "source": {"common.file": "x"}'),
    ):
        path.write_text(raw, encoding="utf-8")
        with pytest.raises(ValueError):
            read_catalog(path)


@pytest.mark.parametrize(
    "unsafe",
    (
        "{other}",
        "{value.error}",
        "{value[0]}",
        "{value!r}",
        "{value:>4000}",
        "{}",
        "{0}",
        "{",
        "{value}\x00",
        "{value}\ud800",
        "<b>{value}",
        '<a href="other">{value}</a>',
        "",
    ),
)
def test_translation_cannot_inject_format_expressions_or_links(unsafe: str) -> None:
    with pytest.raises(ValueError):
        check_message("Current: {value}", unsafe)


def test_markup_preserves_link_and_allows_named_values_to_move() -> None:
    source = '<a href="{url}">{name}</a><br>{count}'
    check_message(source, '{count}<br><a href="{url}">{name}</a>')
    with pytest.raises(ValueError):
        check_message(source, '<a href="other">{name}</a><br>{count}{url}')


@pytest.mark.parametrize(
    "text",
    ("UDS 10 03 + DID 0514", "{odo} km", "SW {sw}", "CodeFlash (3 MB, 0x00000000..0x002FFFFF)", "<b>CRC OK</b>", "Ω"),
)
def test_technical_terms_may_stay_in_english(text: str) -> None:
    assert is_technical(text)


@pytest.mark.parametrize("text", ("Write", "Read ECU", "bank", "SW version {sw}", "CP OFF: not available"))
def test_prose_is_not_mistaken_for_a_technical_term(text: str) -> None:
    assert not is_technical(text)


def test_capitalized_headings_are_prose_when_the_catalog_uses_the_words() -> None:
    prose = prose_words(bundled()["en"])
    for text in ("KEY SOURCE", "REJECTED", "ODOMETER (KM)"):
        assert is_technical(text) and not is_technical(text, prose)
    for text in ("RSA-1024 + CRC OK", "KS VCRN (0x02F9)", "EEPROM + OPBT", "CAN"):
        assert is_technical(text, prose)


def test_untranslated_text_is_separate_from_missing_and_confirmed_terms() -> None:
    reference = Catalog("en", "English", {"a.a": "Write", "a.b": "UDS", "a.c": "Terminal", "a.d": "Read", "a.e": "Open"})
    pack = Catalog("fr", "Français", {"a.a": "Write", "a.b": "UDS", "a.c": "Terminal", "a.d": "", "a.e": "Ouvrir"},
                   frozenset({"a.c", "a.e"}))
    usable, issues = validate_catalog(pack, reference)
    assert issues.missing == ["a.d"]
    same = unchanged_messages(usable, reference)
    assert (same.suspect, same.technical, same.confirmed, same.stale) == (["a.a"], ["a.b"], ["a.c"], ["a.e"])


def test_bundled_catalogs_have_no_unreviewed_english_text() -> None:
    for code, catalog in bundled().items():
        if code != "en":
            same = unchanged_messages(catalog, bundled()["en"])
            assert not same.suspect, (code, same.suspect)
            assert not same.stale, (code, same.stale)


def test_folder_changes_are_noticed_without_an_explicit_reload(packs: Path) -> None:
    assert not i18n.refresh_languages()
    path = install(packs, "fr", **{"common.file": "Fichier"})
    assert i18n.refresh_languages() and "fr" in i18n.available_languages()
    assert not i18n.refresh_languages()
    path.unlink()
    assert i18n.refresh_languages() and "fr" not in i18n.available_languages()


@pytest.mark.parametrize(
    "ui_locale, expected", (("it_IT", "it"), ("it_CH", "it"), ("tr_TR", "tr"), ("zh_CN", "zh"), ("de_DE", "en"))
)
def test_windows_display_language_is_detected(
    ui_locale: str, expected: str, packs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(packs, "it", **{"common.file": "File"})
    i18n.reload_languages()
    for name in ("CONTI_CP_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(i18n, "_windows_ui_locale", lambda: ui_locale)
    assert i18n.detect_system_lang() == expected


def test_uninstalled_system_language_uses_english(packs: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("CONTI_CP_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(i18n, "_windows_ui_locale", lambda: "fr_FR")
    assert i18n.detect_system_lang() == "en"
    install(packs, "fr", **{"common.file": "Fichier"})
    i18n.refresh_languages()
    assert i18n.detect_system_lang() == "fr"


def test_files_that_are_not_utf8_are_reported_without_hiding_other_packs(packs: Path) -> None:
    text = serialize(Catalog("fr", "Français", {"common.file": "Fichier"}))
    (packs / "fr.json").write_bytes(text.encode("cp1252"))
    (packs / "es.json").write_bytes(text.replace('"fr"', '"es"').encode("utf-16"))
    install(packs, "ja", **{"common.file": "ファイル 📁"})
    i18n.reload_languages()
    assert {path.name for path in i18n.language_problems()} == {"fr.json", "es.json"}
    i18n.set_lang("ja")
    assert i18n.tr("common.file") == "ファイル 📁"


def test_italian_names_and_number_format(packs: Path) -> None:
    install(packs, "it", **{"common.file": "File"})
    i18n.reload_languages()
    for name in ("it", "IT", "ita", "Italiano", "it_IT", "it-CH"):
        assert i18n.normalize_lang_code(name) == "it"
    assert i18n.lang_from_locale("Italian_Italy.1252") == "it"
    i18n.set_lang("it")
    assert i18n.grouped_number(1234567) == "1.234.567"
