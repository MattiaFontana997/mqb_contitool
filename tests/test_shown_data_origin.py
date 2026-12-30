"""What the gateway and BCM screens say about data that is missing, comes from elsewhere or was never written.

Synthetic dumps and simulated answers only."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from contitool import storage
from contitool.core import analyze_eeprom
from contitool.gui import freshness
from contitool.gui.app import create_window
from contitool.gui.screens.ecu import _area_outcome
from contitool.i18n import set_lang, tr
from tests.test_cp_readings import KEY_BCM, _gateway, _shown
from tests.test_eeprom_opbt import make_synthetic_eeprom
from tests.test_ika_cp_states import _bcm_status, _pill

PASSPORT = {"part_number": "5Q0937084DC", "sw_version": "0273"}
ACTIVE_DTC = {"code": "EA6200", "display_code": "U110100", "status": "0x09", "active": True, "confirmed": True}


@pytest.fixture()
def bench(synth_cflash, synth_dflash, synth_uflash, tmp_path: Path):
    """A complete reading, then a write that changed the DataFlash and found the CodeFlash equal already."""
    set_lang("en")
    unit = tmp_path / "runs" / "PN_FZ"
    cf, df = _gateway(synth_cflash, synth_dflash, KEY_BCM)
    read = unit / "dumps" / "2026-01-02_10-00-00_read"
    read.mkdir(parents=True)
    for name, raw in (("Cflash", cf), ("Dflash", synth_dflash), ("Uflash", synth_uflash), ("Eeprom", make_synthetic_eeprom())):
        (read / f"{name}.bin").write_bytes(raw)
    session = unit / "writes" / "2026-01-02_11-00-00_write"
    files = {}
    for kind, raw in (("cflash", cf), ("dflash", df)):
        name = f"{kind.capitalize()}.bin"
        (session / kind).mkdir(parents=True)
        files[name] = session / kind / name.replace(".bin", "_readback.bin")
        files[name].write_bytes(raw)
        result = {"already_matching": True} if kind == "cflash" else {"complete": True, "flash_commands_sent": True}
        (session / kind / f"{kind}_write_result.json").write_text(json.dumps(result))
    files["Uflash.bin"] = read / "Uflash.bin"
    flashed = storage.record_flashed(unit, files, session, {}, ["Cflash.bin", "Dflash.bin"])
    _app, win = create_window()
    win.open_folder(str(flashed))
    yield SimpleNamespace(win=win, read=read, flashed=flashed, session=session)
    win.close()


def _open_bcm(win: Any, **passport: Any) -> Any:
    screen = win.bcm_screen
    screen.open_from_read_result(
        {"passport": {**PASSPORT, **passport}, "status": _bcm_status(32), "dtcs": [ACTIVE_DTC], "ecu_kind": "bcm"}
    )
    return screen


# ── gateway ──


def test_after_a_write_the_saved_eeprom_is_pointed_out_and_not_adopted(bench) -> None:
    win, name = bench.win, bench.read.name
    before = {p: p.read_bytes() for p in (*bench.read.iterdir(), *bench.flashed.iterdir())}
    assert not (bench.flashed / "Eeprom.bin").exists() and win.ws.path("eeprom") is None
    learned = [s.ecu_addr for s in analyze_eeprom(make_synthetic_eeprom()).learned_cp_slots]
    win.ecu_screen.select("cp")
    page = _shown(win.ecu_screen)
    assert tr("ui.ecu.learned_unknown") not in page
    assert tr("ui.ecu.learned_from_saved", folder=name) in page and tr("ui.ecu.other_reading") in page
    assert (", ".join(learned) or tr("common.none")) in page
    win.ecu_screen.select("hw")
    page = _shown(win.ecu_screen)
    assert f"saved in {name}" in page and tr("ui.ecu.not_loaded") in page
    assert win.ws.path("eeprom") is None
    assert {p: p.read_bytes() for p in before} == before


@pytest.mark.parametrize("content", [None, bytes(100), b"\xff" * 0x2000], ids=["missing", "short", "blank"])
def test_without_a_usable_eeprom_the_learned_modules_stay_unknown(bench, content: bytes | None) -> None:
    saved = bench.read / "Eeprom.bin"
    saved.unlink() if content is None else saved.write_bytes(content)
    bench.win.ecu_screen.select("cp")
    bench.win.ecu_screen._render_page()
    assert tr("ui.ecu.learned_unknown") in _shown(bench.win.ecu_screen)


def test_an_eeprom_of_another_gateway_is_never_used(bench) -> None:
    other = bench.read.parents[2] / "OTHER" / "dumps" / bench.read.name
    other.mkdir(parents=True)
    (bench.read / "Eeprom.bin").replace(other / "Eeprom.bin")
    assert bench.win.ws.saved_eeprom() is None


@pytest.mark.parametrize("old_manifest", [False, True])
def test_an_area_that_was_already_equal_is_not_called_written(bench, old_manifest: bool) -> None:
    win, manifest = bench.win, bench.flashed / "manifest.json"
    if old_manifest:  # recorded before the mark existed
        data = json.loads(manifest.read_text(encoding="utf-8"))
        assert data["areas"]["Cflash.bin"].pop("already_matching") is True
        manifest.write_text(json.dumps(data), encoding="utf-8")
        win.open_folder(str(bench.flashed))
    assert [win.ws.origin(k)[0] for k in ("cflash", "dflash", "uflash")] == [
        freshness.MATCHING, freshness.VERIFIED, freshness.FILE
    ]
    win.ecu_screen.select("cp")
    page = _shown(win.ecu_screen)
    assert tr("ui.state.matching") in page and tr("ui.state.verified") in page


def test_an_area_programmed_on_the_way_counts_as_written(bench) -> None:
    record = bench.session / "cflash" / "cflash_write_result.json"
    assert _area_outcome(record, True) == "matching"
    (record.parent / "uds_first").mkdir()  # UDS programmed it, direct programming then found nothing left to do
    assert _area_outcome(record, True) == "verified"
    assert not storage.found_matching(bench.session, "dflash") and not storage.found_matching(bench.session, "uflash")


def test_the_gateway_fault_page_claims_nothing_before_reading(bench) -> None:
    bench.win.ecu_screen.select("dtc")
    page = _shown(bench.win.ecu_screen)
    assert tr("ui.ecu.dtc_read_restarts") in page and "restart the gateway" in page
    assert "are stored" not in page


# ── BCM ──


def test_keys_never_read_are_not_called_absent(bench) -> None:
    screen = _open_bcm(bench.win)
    assert screen._key_ledger("ika", "") == screen._key_ledger("gfa", "") == tr("ui.bcm.key_not_read")
    screen._gfa_virgin = True  # the BCM said so itself
    assert screen._key_ledger("gfa", "") == tr("common.virgin")
    assert screen._key_ledger("ika", "") == tr("ui.bcm.key_not_read")


def test_the_bcm_fault_page_tells_when_it_was_read(bench) -> None:
    screen = _open_bcm(bench.win)
    screen._on_dtc_read({"dtcs": [ACTIVE_DTC], "ecu_kind": "bcm"})
    screen.select("dtc")
    assert tr("ui.bcm.last_read", time=freshness.clock(screen._dtcs_at)) in _shown(screen)
    screen._take_dtcs(None)
    screen.refresh()
    assert "Last read" not in _shown(screen) and screen._dtcs_at == ""


def test_an_active_cp_is_named_as_such(bench) -> None:
    assert _pill(_open_bcm(bench.win), "cp_keys") == ("CP ACTIVE", "err")


@pytest.mark.parametrize("counter", [0, 32])
def test_a_coding_of_zeros_is_information_and_never_a_fault(bench, counter: int) -> None:
    def look(coding: str | None) -> tuple[str, list[Any]]:
        screen = _open_bcm(bench.win, **({"coding_hex": coding} if coding else {}))
        screen._take_status(_bcm_status(counter))
        screen.refresh()
        screen.select("status")
        return _shown(screen), [_pill(screen, k) for k in screen.nav_rows] + [screen._cp_view()]

    zero, zero_state = look("00" * 30)
    assert tr("ui.bcm.coding_zero", count=30) in zero and tr("ui.bcm.coding_zero_hint") in zero
    coded, coded_state = look("0102" + "00" * 28)
    assert tr("ui.bcm.coding_zero_hint") not in coded and "01 02 00" in coded
    unread, unread_state = look(None)
    assert tr("ui.bcm.coding").upper() not in unread.upper()
    assert zero_state == coded_state == unread_state  # no state, colour or CP verdict depends on it
