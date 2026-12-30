"""The CP state of a cluster: active, not active, unknown and not up to date, named as on the BCM page. Synthetic dumps."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QLabel

from contitool.gui.cluster.cp import cluster_cp_view
from contitool.i18n import available_languages, set_lang, tr
from tests.test_cluster_edit_commit_safety import editor  # noqa: F401 — FPK_E and Kombi, one after the other
from tests.test_ika_cp_states import _bcm_status, _pill, bcm, qt_app  # noqa: F401

STATES = {
    "active": ({"error_counter": 32, "active": True, "adapted": False}, "pill_cp_active", "err"),
    "ok": ({"error_counter": 0, "active": False, "adapted": True}, "pill_cp_ok", "info"),
    "unknown": ({"error_counter": None, "active": False, "adapted": False}, "pill_unknown", "warn"),
}


@pytest.fixture(autouse=True)
def _english():
    set_lang("en")
    yield
    set_lang("en")


def _page(screen: Any) -> str:
    return "\n".join(label.text() for label in screen.page_area.widget().findChildren(QLabel))


@pytest.mark.parametrize("state", STATES)
def test_each_state_has_its_own_name_on_every_cluster(editor, state: str) -> None:  # noqa: F811
    fields, pill, tone = STATES[state]
    editor.document.dflash_info = {**editor.document.dflash_info, "component_protection_state": fields}
    editor.select("cp")
    editor.refresh()
    assert _pill(editor, "cp") == (tr(f"ui.bcm.{pill}"), tone)
    key, text, _tone = cluster_cp_view(editor)
    assert key == state and text in _page(editor)
    assert (tr("ui.cluster.navigation.adapted") in text) is bool(fields["adapted"])


def test_only_an_edited_cp_record_makes_the_state_outdated(editor) -> None:  # noqa: F811
    doc = editor.document
    original = doc.orig_dflash_bytes
    read = cluster_cp_view(editor)[0]
    assert read in ("active", "ok", "unknown")
    editor._commit_dflash_bytes(editor._apply_dflash_edits(original, vin="TESTVIN0000000012"), "")
    assert cluster_cp_view(editor)[0] == read
    reset = editor._apply_dflash_edits(original, ika_key_hex="31" * 16, reset_cp_counter=True)
    editor._commit_dflash_bytes(reset, "")
    changed = doc.dflash_info["component_protection_state"] != doc.read_cp_state[1]
    assert changed and cluster_cp_view(editor)[0] == "outdated"
    assert _pill(editor, "cp") == (tr("ui.bcm.pill_outdated"), "warn")
    editor.revert_dflash_edits()
    assert cluster_cp_view(editor)[0] == read and doc.orig_dflash_bytes == original


def test_a_dump_read_over_can_may_be_green_and_a_file_not(editor) -> None:  # noqa: F811
    editor.document.dflash_info = {**editor.document.dflash_info, "component_protection_state": STATES["ok"][0]}
    assert cluster_cp_view(editor)[2] == "info"
    editor.document.source = "can"
    assert cluster_cp_view(editor)[2] == "ok"


def test_without_a_dump_nothing_is_claimed(editor) -> None:  # noqa: F811
    editor.document.dflash_info = None
    editor.refresh()
    assert cluster_cp_view(editor)[0] == "never" and _pill(editor, "cp") == ("—", "muted")


def test_the_bcm_row_tells_the_same_states_without_keys(bcm) -> None:  # noqa: F811
    assert _pill(bcm, "cp_keys") == (tr("ui.bcm.pill_cp_active"), "err")
    bcm.mark_cp_outdated()
    assert _pill(bcm, "cp_keys") == (tr("ui.bcm.pill_outdated"), "warn")
    bcm._on_status_read({"status": _bcm_status(0)})
    assert _pill(bcm, "cp_keys") == (tr("ui.bcm.pill_cp_ok"), "ok")
    bcm._on_status_read({"status": _bcm_status(None)})
    assert _pill(bcm, "cp_keys") == (tr("ui.bcm.pill_unknown"), "warn")


def test_the_states_differ_in_every_language_and_the_old_name_is_gone() -> None:
    folder = Path(__file__).parents[1] / "src" / "contitool" / "locales"
    for lang in ("en", "it", "ru", "tr", "zh"):
        assert lang in dict(available_languages()) or lang in available_languages()
        messages = json.loads((folder / f"{lang}.json").read_text(encoding="utf-8"))["messages"]
        pills = [messages[f"ui.bcm.{k}"] for k in ("pill_cp_active", "pill_cp_ok", "pill_unknown", "pill_outdated")]
        assert len(set(pills)) == 4
        assert not [k for k, v in messages.items() if k.startswith("ui.cluster.") and "SAFE CP" in str(v)]
