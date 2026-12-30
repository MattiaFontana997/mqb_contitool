"""KL15, learned CP modules and the CP counter next to key writes, on a simulated gateway and BCM with made-up keys.

The simulated BCM answers NRC 0x21 right after a restart and keeps its CP counter whatever is written. It does not
model how two units authenticate each other: the counter is an input here, not a result."""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from contitool.can import bcm as bcm_mod
from contitool.can.bcm import can_bcm_read_all, can_bcm_read_keys, can_bcm_write_keys
from contitool.core import analyze_cflash, analyze_dflash, bind_cp_turnkey, parse_slot_selector, write_dflash_slots
from contitool.core.bcm import bcm_detect_profile, bcm_support_info
from contitool.gui.app import create_window
from contitool.i18n import set_lang, tr
from contitool.report import mask_ids
from tests.test_bcm import BCM_UDS_RX_ID, FakeBcmBus

KEY_BCM, KEY_GATEWAY = bytes(range(0x21, 0x31)), bytes(range(0x81, 0x91))
GFA = bytes(range(0x61, 0x71))
UNIT = {
    "part_number": "5Q0937084DC", "hw_part_number": "5Q0937084CF", "hw_version": "H34",
    "sw_version": "0273", "asam_odx": "EV_BCMMQB",
}


class SimulatedBcm(FakeBcmBus):
    def __init__(self, *, kl15: bool, counter: int = 32) -> None:
        super().__init__(profile_id="dd_0273", ika=KEY_BCM, gfa=GFA, freq_code=0x03)
        self.kl15, self.cp_mismatch = kl15, counter
        self.busy: dict[int, int] = {}
        self.sent: list[bytes] = []

    def _handle_uds(self, pdu: bytes) -> None:
        self.sent.append(pdu)
        ident = {0xF187: b"5Q0937084DC ", 0xF191: b"5Q0937084CF ", 0x1992: bytes([self.kl15, 0, 0, 0x10]) + bytes(4)}
        did = int.from_bytes(pdu[1:3], "big")
        if pdu[:1] == b"\x11":
            self.busy = dict.fromkeys((0x03DE, 0x0440, 0x043F), 2)
        if pdu[:1] == b"\x22" and self.busy.get(did):
            self.busy[did] -= 1
            self._enqueue_isotp(BCM_UDS_RX_ID, b"\x7f\x22\x21")
        elif pdu[:1] == b"\x22" and did in ident:
            self._enqueue_isotp(BCM_UDS_RX_ID, b"\x62" + pdu[1:3] + ident[did])
        else:
            counter = self.cp_mismatch
            super()._handle_uds(pdu)
            self.cp_mismatch = counter  # not cleared by a write


@pytest.fixture(autouse=True)
def _english():
    set_lang("en")


def _gateway(cflash: bytes, dflash: bytes, key: bytes) -> tuple[bytes, bytes]:
    cf, df, _ = bind_cp_turnkey(cflash, dflash, [(parse_slot_selector("09"), key)])
    return cf, df


# ── which profile the unit gets ──


def test_a_dc_bcm_gets_the_dd_profile_from_its_software_number_alone() -> None:
    profile = bcm_detect_profile(UNIT)
    assert (profile["id"], profile["matched"]) == ("dd_0273", True)
    assert UNIT["part_number"] not in profile["part_prefixes"]
    assert UNIT["hw_part_number"] in bcm_detect_profile({"sw_version": "0236"})["part_prefixes"]  # as a part, not as hardware
    support = bcm_support_info(UNIT)
    assert support["verified"] is True and support["warning"] is None  # nothing says that DC itself was never listed


def test_without_a_software_number_the_bcm_is_unknown() -> None:
    assert bcm_detect_profile({**UNIT, "sw_version": ""})["matched"] is False


# ── key writes and the counter ──


@pytest.mark.parametrize("kl15", [False, True])
def test_writing_the_keys_the_bcm_already_holds_changes_nothing_it_can_show(kl15: bool, tmp_path: Path) -> None:
    bus = SimulatedBcm(kl15=kl15)
    before = can_bcm_read_keys("fake", interface="slcan", bus=bus, out_root=tmp_path)
    written = can_bcm_write_keys(
        "fake", current_ika=KEY_BCM, new_ika=KEY_BCM, new_gfa=GFA, interface="slcan", bus=bus, out_root=tmp_path
    )
    after = can_bcm_read_keys("fake", interface="slcan", bus=bus, out_root=tmp_path)
    assert before["ika_hex"] == after["ika_hex"] == KEY_BCM.hex()
    assert written["ika_written"] and written["gfa_written"] and written["unconfirmed"] == ["keys"]
    assert written["status_after"]["cp_mismatch_counter"] == 32  # read in spite of the NRC 0x21 answers
    assert after["status"]["cp_active"] is True


def test_reading_the_keys_restarts_the_bcm(tmp_path: Path) -> None:
    bus = SimulatedBcm(kl15=True)
    can_bcm_read_keys("fake", interface="slcan", bus=bus, out_root=tmp_path)
    assert b"\x11\x01" in bus.sent


def test_a_bank_that_was_not_empty_keeps_the_learned_module_check(synth_cflash, synth_dflash) -> None:
    """The gateway had a factory record for 09, so binding leaves the learned-module check in the CodeFlash as it is.

    Binding does not look at the learned list in the EEPROM; the CP page shows it."""
    slot = parse_slot_selector("09")
    occupied, _ = write_dflash_slots(synth_dflash, [(slot, KEY_BCM)])
    cf, _df, summary = bind_cp_turnkey(synth_cflash, occupied, [(slot, KEY_GATEWAY)])
    assert summary["eeprom_mask_bypassed"] is False and summary["empty_retrofits"] == []
    assert analyze_cflash(cf).mask_bypassed is False


# ── what the screens tell the operator ──


@pytest.fixture()
def window(synth_cflash, synth_dflash, synth_uflash, tmp_path: Path):
    app, win = create_window()
    folder = tmp_path / "dumps"
    folder.mkdir()
    cf, df = _gateway(synth_cflash, synth_dflash, KEY_BCM)
    for name, raw in (("Cflash", cf), ("Dflash", df), ("Uflash", synth_uflash)):
        (folder / f"{name}.bin").write_bytes(raw)
    win.open_folder(str(folder))
    yield win, cf, df, tmp_path
    win.close()


def _shown(screen: Any) -> str:
    QApplication.processEvents()
    return "\n".join(label.text() for label in screen.page_area.widget().findChildren(QLabel))


# ── KL15 and learned modules: shown, never changed ──


@pytest.mark.parametrize(("kl15", "own_age", "text"), [
    (True, 1000.0, "kl15_on"), (True, 1.0, "kl15_own"), (False, 1.0, "kl15_off"),
])
def test_kl15_is_told_apart_from_our_own_wake_up_signal(monkeypatch, kl15: bool, own_age: float, text: str) -> None:
    link = bcm_mod.BcmCanLink("fake", interface="slcan", bus=SimulatedBcm(kl15=kl15))
    monkeypatch.setattr(bcm_mod, "_own_kl15_sent_at", time.monotonic() - own_age)
    status = bcm_mod._read_bcm_status_in_session(link, include_nvm_slots=False)
    assert bcm_mod.bcm_kl15_text(status) == tr(f"can.bcm.{text}")
    assert not status["unread_dids"]


def test_kl15_is_on_both_pages(window) -> None:
    win, _cf, _df, folder = window
    bus = SimulatedBcm(kl15=False)
    win.bcm_screen.open_from_read_result(can_bcm_read_all("fake", interface="slcan", bus=bus, out_root=folder))
    win.bcm_screen.select("status")
    win.ecu_screen.select("cp")
    for screen in (win.bcm_screen, win.ecu_screen):
        assert tr("ui.bcm.kl15") in _shown(screen) and tr("can.bcm.kl15_off") in _shown(screen)


def test_a_bcm_that_does_not_tell_kl15_leaves_it_unknown(tmp_path: Path) -> None:
    result = can_bcm_read_all("fake", interface="slcan", bus=FakeBcmBus(profile_id="dd_0273"), out_root=tmp_path)
    assert result["status"]["kl15"] is None and result["status"]["cp_mismatch_counter"] is not None


@pytest.mark.parametrize(("learned", "check_off", "missing"), [
    ((), False, True), (("09",), False, False), ((), True, False),
])
def test_the_gateway_page_shows_the_learned_modules(window, monkeypatch, learned, check_off: bool, missing: bool) -> None:
    win, *_ = window
    win.ecu_screen.select("cp")
    assert tr("ui.ecu.learned_unknown") in _shown(win.ecu_screen)  # no EEPROM dump in the folder
    slots = tuple(parse_slot_selector(a) for a in learned)
    info = SimpleNamespace(eeprom_info=SimpleNamespace(learned_cp_mask=len(slots) * 2, learned_cp_slots=slots))
    real = win.ws.info
    monkeypatch.setattr(real("cflash").cflash_info, "mask_bypassed", check_off)
    monkeypatch.setattr(win.ws, "info", lambda kind: info if kind == "eeprom" else real(kind))
    monkeypatch.setattr(win.ecu_screen, "_refresh_identity", lambda: None)
    before = {k: p.read_bytes() for k, p in win.ws.current.items()}
    win.ecu_screen._render_page()
    page = _shown(win.ecu_screen)
    assert tr("ui.ecu.learned_title").upper() in page and tr("ui.ecu.learned_modules") in page
    assert (tr("ui.ecu.learned_missing", items="09") in page) is missing
    assert {k: p.read_bytes() for k, p in win.ws.current.items()} == before


def test_a_problem_report_hides_the_shortened_keys() -> None:
    line = "[INFO] IKA: 1A2B...3C4D | GFA: 5e6f…7a8b | CP 0x03DE=32, 3 files... done, 5423...ok"
    assert mask_ids(line) == "[INFO] IKA: [REDACTED] | GFA: [REDACTED] | CP 0x03DE=32, 3 files... done, 5423...ok"
