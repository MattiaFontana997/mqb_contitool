"""IKA/CP adaptation of the gateway and the 09 BCM: what is shown as edited, written, verified, confirmed or unknown.

Fake buses and synthetic dumps only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import can
import pytest
from PySide6.QtWidgets import QLabel, QMessageBox

from contitool.can import bcm as bcm_can
from contitool.can.bcm import BcmPartialKeyWriteError, can_bcm_status, can_bcm_write_keys, format_bcm_report_text
from contitool.core import bind_cp_turnkey, parse_slot_selector
from contitool.gui import freshness
from contitool.gui.app import create_window
from contitool.gui.connection import CanConnection
from contitool.gui.screens import ecu, status
from contitool.gui.screens.bcm import BcmScreen
from contitool.gui.worker import OperationRunner
from contitool.i18n import available_languages, set_lang, tr
from contitool.progress import OperationReporter
from tests.test_bcm import BCM_UDS_RX_ID, FakeBcmBus
from tests.test_gui_smoke import _dump_folder, _run_pending

IKA_A, IKA_B = bytes(range(0x21, 0x31)), bytes(range(0x41, 0x51))
GFA = bytes(range(0x61, 0x71))
CP_DIDS = {0x03DE, 0x0440, 0x043F}


class Bus(FakeBcmBus):
    """`busy`: how often each CP DID answers NRC 0x21 after a restart. `stores`: whether 2E 00BE/00BD is kept."""

    def __init__(self, *, busy: int = 0, stores: bool = True, restarts: bool = True, gfa_nrc: int = 0) -> None:
        super().__init__(profile_id="ea_0511", freq_code=0x03)
        self.busy, self.stores, self.restarts, self.gfa_nrc = busy, stores, restarts, gfa_nrc
        self.left: dict[int, int] = {}
        self.requests: list[bytes] = []

    def _handle_uds(self, pdu: bytes) -> None:
        self.requests.append(pdu)
        if pdu[:1] == b"\x11":
            if not self.restarts:
                self._enqueue_isotp(BCM_UDS_RX_ID, b"\x7f\x11\x22")
                return
            self.left = dict.fromkeys(CP_DIDS, self.busy)
        did = int.from_bytes(pdu[1:3], "big")
        if pdu[:1] == b"\x22" and self.left.get(did):
            self.left[did] -= 1
            self._enqueue_isotp(BCM_UDS_RX_ID, b"\x7f\x22\x21")
            return
        if pdu[:3] == b"\x2e\x00\xbd" and self.gfa_nrc:
            self._enqueue_isotp(BCM_UDS_RX_ID, bytes([0x7F, 0x2E, self.gfa_nrc]))
            return
        before = self.ika, self.gfa
        super()._handle_uds(pdu)
        if pdu[:3] in (b"\x2e\x00\xbe", b"\x2e\x00\xbd") and not self.stores:
            self.ika, self.gfa = before


class Log(OperationReporter):
    def __init__(self) -> None:
        super().__init__()
        self.warnings: list[str] = []

    def warning(self, text: str) -> None:
        self.warnings.append(text)
        super().warning(text)


@pytest.fixture(autouse=True)
def _english() -> None:
    set_lang("en")


def _write(bus: Bus, root: Path, *, gfa: bytes | None = GFA, **kw: Any) -> tuple[dict[str, Any], Log]:
    log = Log()
    res = can_bcm_write_keys(
        "fake", current_ika=bus.ika, new_ika=IKA_A, new_gfa=gfa, interface="slcan", bus=bus, out_root=root, reporter=log, **kw
    )
    return res, log


# ── the BCM engine ──


def test_a_busy_bcm_is_asked_again_and_the_cp_state_is_read(tmp_path: Path) -> None:
    bus = Bus(busy=2)
    res, log = _write(bus, tmp_path)
    after = res["status_after"]
    assert after["cp_mismatch_counter"] is not None and after["unread_dids"] == {} and after["read_at"]
    assert "cp_status" not in res["unconfirmed"]
    assert not any("unknown" in w for w in log.warnings)
    # Only the busy reads are repeated: the key writes go out once, in the same order as before.
    assert [p[:3].hex() for p in bus.requests if p[:1] == b"\x2e"] == ["2e00be", "2e00bd"]


def test_a_bcm_that_stays_busy_gives_unknown_and_a_warning(tmp_path: Path) -> None:
    res, log = _write(Bus(busy=10_000), tmp_path)
    after = res["status_after"]
    assert after["cp_active"] is None and after["cp_mismatch_counter"] is None
    assert after["unread_dids"] == dict.fromkeys(("0x03DE", "0x0440", "0x043F"), "busy")
    assert "cp_status" in res["unconfirmed"]
    assert any("busy" in w for w in log.warnings)
    text = Path(res["report_txt_path"]).read_text(encoding="utf-8")
    assert "Component Protection state unknown" in text and "INACTIVE" not in text


@pytest.mark.parametrize("answer, reason", [(b"\x7f\x22\x31", "refused"), (b"", "no_answer")])
def test_a_status_without_the_counter_says_why(answer: bytes, reason: str) -> None:
    class Silent(Bus):
        def _handle_uds(self, pdu: bytes) -> None:
            if pdu == b"\x22\x03\xde":
                if answer:
                    self._enqueue_isotp(BCM_UDS_RX_ID, answer)
                return
            super()._handle_uds(pdu)

    log = Log()
    st = can_bcm_status("fake", interface="slcan", bus=Silent(), reporter=log)["status"]
    assert st["cp_active"] is None and st["unread_dids"] == {"0x03DE": reason}
    assert any("unknown" in w for w in log.warnings)


def test_an_acknowledged_write_is_never_called_verified(tmp_path: Path) -> None:
    bus = Bus(stores=False)
    res, log = _write(bus, tmp_path, gfa=None)
    assert bus.ika != IKA_A  # the BCM said yes and kept the old key
    assert res["acknowledged"] is True and res["verified"] is None and "keys" in res["unconfirmed"]
    assert any("not read back" in w for w in log.warnings)
    assert "not read back" in format_bcm_report_text(res)


def test_a_failed_restart_is_reported(tmp_path: Path) -> None:
    res, log = _write(Bus(restarts=False), tmp_path)
    assert res["hard_reset_sent"] is False and {"restart", "cp_status"} <= set(res["unconfirmed"])
    assert any("restart is not confirmed" in w for w in log.warnings)
    skipped, quiet = _write(Bus(), tmp_path, hard_reset=False)
    assert "restart" in skipped["unconfirmed"] and not any("restart is not" in w for w in quiet.warnings)


def test_a_lost_adapter_after_the_write_keeps_its_result(tmp_path: Path, monkeypatch) -> None:
    def gone(*_a: Any, **_kw: Any) -> bool:
        raise can.CanOperationError("adapter gone")

    monkeypatch.setattr(bcm_can, "_hard_reset_and_wait_bcm", gone)
    monkeypatch.setattr(bcm_can, "_read_bcm_status_in_session", gone)
    monkeypatch.setattr(bcm_can, "_ensure_bcm_ks_nmh_active_before_write", lambda *_a, **_kw: False)
    res, _log = _write(Bus(), tmp_path)
    assert res["ika_written"] and res["gfa_written"] and res["unconfirmed"] == ["keys", "restart", "cp_status"]
    assert Path(res["report_txt_path"]).is_file()


def test_a_gfa_failure_names_the_report_and_not_the_key(tmp_path: Path) -> None:
    bus = Bus(gfa_nrc=0x22)
    with pytest.raises(BcmPartialKeyWriteError) as err:
        _write(bus, tmp_path)
    assert bus.ika == IKA_A and err.value.result["ika_written"] and not err.value.result["gfa_written"]
    assert IKA_A.hex() not in str(err.value).lower()
    report = Path(err.value.result["report_txt_path"])
    assert str(report) in str(err.value) and IKA_A.hex().upper() in report.read_text(encoding="utf-8")


def test_without_a_report_the_only_copy_of_the_key_is_shown(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(bcm_can, "_try_save_bcm_session_report", lambda *_a, **_kw: None)
    with pytest.raises(BcmPartialKeyWriteError, match=IKA_A.hex().upper()):
        _write(Bus(gfa_nrc=0x22), tmp_path)


def test_a_cancel_between_the_two_keys_waits_for_the_second(tmp_path: Path) -> None:
    import threading

    cancel = threading.Event()

    class Cancelled(Bus):
        def _handle_uds(self, pdu: bytes) -> None:
            super()._handle_uds(pdu)
            if pdu[:3] == b"\x2e\x00\xbe":
                cancel.set()

    bus = Cancelled()
    res = can_bcm_write_keys(
        "fake", current_ika=bus.ika, new_ika=IKA_A, new_gfa=GFA, interface="slcan", bus=bus, out_root=tmp_path,
        reporter=OperationReporter(cancel_event=cancel),
    )
    assert res["gfa_written"] and bus.gfa == GFA and Path(res["report_txt_path"]).is_file()


# ── the BCM screen ──


def _bcm_status(counter: int | None, **more: Any) -> dict[str, Any]:
    active = None if counter is None else counter >= 0x1F
    return {"cp_mismatch_counter": counter, "cp_active": active, "cp_active_fault": active, "ika_virgin": False,
            "read_at": freshness.now_iso(), **more}


@pytest.fixture()
def qt_app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture()
def bcm(tmp_path: Path, qt_app) -> BcmScreen:
    conn = CanConnection()
    conn.out_dir = tmp_path
    screen = BcmScreen(conn, OperationRunner())
    screen.open_from_read_result(
        {"passport": {"part_number": "5Q0937084EA", "sw_version": "0511"}, "status": _bcm_status(32), "dtcs": []}
    )
    return screen


def _pill(screen: BcmScreen, key: str) -> tuple[str, Any]:
    return screen.nav_rows[key].pill.text(), screen.nav_rows[key].pill.property("tone")


def _texts(widget: Any) -> str:
    return "\n".join(lbl.text() for lbl in widget.page_area.widget().findChildren(QLabel))


def _written(**more: Any) -> dict[str, Any]:
    return {"active_ika_hex": IKA_A.hex(), "new_gfa_hex": GFA.hex(), "ika_written": True, "gfa_written": True,
            "status_after": _bcm_status(None, unread_dids={"0x03DE": "busy"}), "unconfirmed": ["keys", "cp_status"], **more}


def _read(ika: bytes, counter: int | None = 32) -> dict[str, Any]:
    return {"ika_hex": ika.hex(), "gfa_working_hex": GFA.hex(), "status": _bcm_status(counter)}


def test_an_unread_state_after_a_write_never_turns_green(bcm: BcmScreen) -> None:
    assert _pill(bcm, "cp_keys")[0] == tr("ui.bcm.pill_cp_active")
    bcm._on_keys_written(_written())
    assert bcm._cp_view()[0] == "busy"
    assert _pill(bcm, "cp_keys") == (tr("ui.bcm.pill_not_verified"), "warn")
    assert _pill(bcm, "status") == (tr("ui.bcm.pill_unknown"), "warn")
    shown = _texts(bcm)
    assert "not read back" in shown and "busy" in shown and "Last known value: 0x03DE=32" in shown


@pytest.mark.parametrize("stored, state, tone", [(IKA_A, "verified", "ok"), (IKA_B, "mismatch", "err")])
def test_reading_the_keys_settles_a_write(bcm: BcmScreen, stored: bytes, state: str, tone: str) -> None:
    bcm._on_keys_written(_written())
    notes: list[str] = []
    bcm.note.connect(notes.append)
    bcm._on_keys_read(_read(stored, 0))
    assert bcm._key_checks["ika"][0] == state and bcm._key_badge("ika", True)[1] == tone
    assert bool(notes) == (state == "mismatch")
    assert _pill(bcm, "cp_keys")[1] == tone
    assert bcm._ika_hex == stored.hex()  # what the BCM holds, not what was sent
    bcm._on_keys_read(_read(stored, 0))  # reading the same again changes nothing about the write
    assert bcm._key_checks["ika"][0] == state


def test_an_erased_ika_does_not_confirm_a_write(bcm: BcmScreen) -> None:
    bcm._on_keys_written(_written())
    bcm._on_keys_read({"ika_hex": "", "ika_virgin": "true", "gfa_working_hex": GFA.hex(), "status": _bcm_status(0)})
    assert bcm._key_checks["ika"][0] == "mismatch"


def test_known_keys_alone_are_not_a_green_cp(bcm: BcmScreen) -> None:
    bcm._on_keys_read(_read(IKA_A, None))
    assert _pill(bcm, "cp_keys") == ("IKA + GFA", "info")
    bcm._on_status_read({"status": _bcm_status(0)})
    assert _pill(bcm, "cp_keys") == ("IKA + GFA", "ok") and bcm._cp_view()[0] == "ok"


def test_clearing_faults_and_gateway_writes_make_the_cp_state_outdated(bcm: BcmScreen) -> None:
    bcm._on_dtc_read({"operation": "clear_dtcs", "dtcs": []})
    assert bcm._cp_view()[0] == "outdated" and _pill(bcm, "status") == (tr("ui.bcm.pill_outdated"), "warn")
    bcm._on_status_read({"status": _bcm_status(32)})
    assert bcm._cp_view()[0] == "active"
    bcm._on_dtc_read({"dtcs": []})  # reading faults changes nothing
    assert bcm._cp_view()[0] == "active"
    bcm.mark_cp_outdated()
    assert bcm._cp_view()[0] == "outdated"


def test_the_status_page_tells_when_it_was_read_and_what_is_missing(bcm: BcmScreen) -> None:
    bcm.select("status")
    at = freshness.clock(bcm._status["read_at"])
    assert tr("ui.bcm.last_read", time=at) in _texts(bcm) and "Confirmed by the BCM" in _texts(bcm)
    bcm._on_status_read({"status": _bcm_status(None, unread_dids={"0x03DE": "busy", "0x24A6": "no_answer"})})
    assert "0x03DE (busy)" in _texts(bcm) and "0x24A6 (no answer)" in _texts(bcm)


def test_a_write_without_restart_leaves_the_old_counter_outdated(bcm: BcmScreen) -> None:
    bcm._on_keys_written(_written(status_after=_bcm_status(32), unconfirmed=["keys", "restart", "cp_status"]))
    assert bcm._cp_view()[0] == "outdated"


def test_a_partial_write_reaches_the_screen(bcm: BcmScreen) -> None:
    exc = BcmPartialKeyWriteError("partial", {
        "ika_written": True, "gfa_written": False, "active_ika_hex": IKA_A.hex(), "new_gfa_hex": GFA.hex(),
    })
    bcm._gfa_hex = IKA_B.hex()
    bcm._on_key_write_failed(exc)
    assert bcm._ika_hex == IKA_A.hex() and bcm._draft_cur_ika == IKA_A.hex().upper()  # needed for the next try
    assert bcm._gfa_hex == "" and bcm._key_checks["ika"][0] == "sent" and "gfa" not in bcm._key_checks
    assert bcm._cp_view()[0] == "outdated"


# ── the gateway screen ──


@pytest.fixture()
def gateway(synth_cflash, synth_dflash, synth_uflash, tmp_path: Path, monkeypatch):
    app, win = create_window()
    win.open_folder(str(_dump_folder(tmp_path, synth_cflash, synth_dflash, synth_uflash)))
    cf, df, _ = bind_cp_turnkey(synth_cflash, synth_dflash, [(parse_slot_selector("09"), IKA_A)])
    for kind, raw in (("cflash", cf), ("dflash", df)):
        path = tmp_path / f"{kind}_edited.bin"
        path.write_bytes(raw)
        win.ws.commit(kind, path)
    win.conn.out_dir = tmp_path / "runs"
    monkeypatch.setattr(ecu, "ensure_ready", lambda *_a: True)
    monkeypatch.setattr(QMessageBox, "question", lambda *_a, **_kw: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(win, "offer_problem_report", lambda *_a: None)
    monkeypatch.setattr(ecu, "can_write_uflash", lambda *_a, **_kw: {})
    monkeypatch.setattr(ecu, "can_write_dflash", _finished("dflash"))
    monkeypatch.setattr(ecu, "can_write_cflash", _finished("cflash"))
    win.ecu_screen.select("cp")
    yield app, win
    win.close()


def _finished(kind: str):
    def write(_port: str, path: Path, *, session_dir: Path, **_kw: Any) -> dict[str, Any]:
        session_dir.mkdir(parents=True, exist_ok=True)
        (session_dir / f"{kind.capitalize()}_readback.bin").write_bytes(Path(path).read_bytes())
        return {"complete": True}

    return write


def _broken(kind: str, record: dict[str, Any] | None):
    def write(_port: str, _path: Path, *, session_dir: Path, **_kw: Any) -> dict[str, Any]:
        session_dir.mkdir(parents=True, exist_ok=True)
        if record is not None:
            (session_dir / f"{kind}_write_result.json").write_text(json.dumps(record), encoding="utf-8")
        raise RuntimeError("link lost")

    return write


def test_a_bound_module_shows_whether_the_gateway_has_it(gateway) -> None:
    app, win = gateway
    assert win.ws.origin("dflash") == (freshness.LOCAL, None)
    assert "Changed locally" in _texts(win.ecu_screen)
    assert tr("ui.status.bound_not_in_ecu") in status.component_protection(win.ws).detail
    win.ecu_screen._write_to_ecu()
    _run_pending(app, win)
    state, at = win.ws.origin("dflash")
    assert state == freshness.VERIFIED and freshness.clock(at)
    shown = _texts(win.ecu_screen)
    assert f"Write verified · {freshness.clock(at)}" in shown and "Changed locally" not in shown
    assert tr("ui.status.bound_not_in_ecu") not in status.component_protection(win.ws).detail
    # Opened again from the disk, the record still says when it was verified. A changed file loses that.
    folder = win.ws.folder
    win.ws.open_folder(folder)
    assert win.ws.origin("dflash") == (freshness.VERIFIED, at)
    raw = bytearray((folder / "Dflash.bin").read_bytes())
    raw[0x100] ^= 1
    (folder / "Dflash.bin").write_bytes(raw)
    win.ws.open_folder(folder)
    assert win.ws.origin("dflash")[0] == freshness.FILE


@pytest.mark.parametrize(
    "record, state, pending",
    [
        ({"flash_commands_sent": True, "complete": False}, freshness.UNVERIFIED, True),
        ({"flash_commands_sent": True, "complete": False, "readback": {"reference_match": False}}, freshness.UNVERIFIED, True),
        ({"flash_commands_sent": True, "complete": False, "readback": {"reference_match": True}}, freshness.VERIFIED, False),
        ({"flash_commands_sent": False, "complete": False}, freshness.LOCAL, True),
        (None, freshness.LOCAL, True),
    ],
)
def test_a_write_that_ends_early_keeps_each_area_apart(gateway, monkeypatch, record, state: str, pending: bool) -> None:
    app, win = gateway
    monkeypatch.setattr(ecu, "can_write_cflash", _broken("cflash", record))
    log: list[str] = []
    win.runner.log_added.connect(lambda entry: log.append(entry.message))
    win.ecu_screen._write_to_ecu()
    _run_pending(app, win)
    assert win.ws.origin("dflash")[0] == freshness.VERIFIED and not win.ws.pending("dflash")
    assert win.ws.origin("cflash")[0] == state and win.ws.pending("cflash") is pending
    assert any("DataFlash: Write verified" in line and "CodeFlash" in line for line in log)
    saved = next((win.conn.out_dir).rglob("write_outcome.json"))
    assert json.loads(saved.read_text(encoding="utf-8"))["areas"]["dflash"] == "verified"
    tag, _tone, how = win.ecu_screen.change_state("dflash")
    assert tag.startswith("Write verified · ") and how == tr("ui.ecu.already_ecu")


def test_a_write_that_never_began_changes_nothing(gateway, monkeypatch) -> None:
    app, win = gateway
    monkeypatch.setattr(ecu, "can_write_dflash", _broken("dflash", None))
    told: list[bool] = []
    win.ecu_screen.gateway_written.connect(lambda: told.append(True))
    win.ecu_screen._write_to_ecu()
    _run_pending(app, win)
    assert {win.ws.origin(k)[0] for k in ("cflash", "dflash")} == {freshness.LOCAL} and not told


def test_an_acknowledged_dataset_upload_is_not_called_verified(gateway) -> None:
    _app, win = gateway
    win.ws.mark_written(["dflash"])
    tag, tone, how = win.ecu_screen.change_state("dflash")
    assert tag.startswith("Write completed") and tone == "warn" and "not read back" in how


def test_discarding_edits_after_a_write_claims_nothing_about_the_ecu(gateway) -> None:
    _app, win = gateway
    win.ws.mark_written(["dflash"], verified=True)
    win.ws.revert()
    assert win.ws.origin("dflash") == (freshness.FILE, None)


def test_the_gateway_page_shows_the_bcm_state_and_no_key(gateway) -> None:
    app, win = gateway
    assert tr("ui.ecu.bcm_09_last_known").upper() not in _texts(win.ecu_screen).upper()
    win.bcm_screen.open_from_read_result(
        {"passport": {"part_number": "5Q0937084EA", "sw_version": "0511"}, "dtcs": [], **_read(IKA_B)}
    )
    shown = _texts(win.ecu_screen)
    assert "CP active" in shown and tr("ui.ecu.bound_is_not_cp_ok") in shown
    assert IKA_B.hex() not in shown.lower()
    win.ecu_screen._write_to_ecu()
    _run_pending(app, win)
    assert win.bcm_screen._cp_view()[0] == "outdated"


def test_the_five_states_differ_in_every_language() -> None:
    try:
        for language in ("en", "it", "ru", "tr", "zh"):
            assert language in available_languages()
            set_lang(language)
            names = [freshness.state_text(s) for s in freshness.TONES]
            assert len(set(names)) == len(names) and not any(n.startswith("ui.") for n in names)
            cp = {tr(f"ui.bcm.{k}", counter=32) for k in ("cp_confirmed_active", "cp_confirmed_ok", "cp_outdated", "cp_unknown", "cp_unknown_busy", "cp_never_read")}
            assert len(cp) == 6
    finally:
        set_lang("en")


def test_times_are_local_and_carry_the_date_when_old() -> None:
    assert len(freshness.clock(freshness.now_iso())) == 8
    assert freshness.clock("2001-02-03T04:05:06+00:00").startswith("2001-02-0")
    assert freshness.clock("") == freshness.clock("not a time") == freshness.clock(None) == ""
