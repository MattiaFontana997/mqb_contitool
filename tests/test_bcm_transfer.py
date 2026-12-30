"""09 BCM backups and transfers: made-up units on an in-memory bus, never an adapter."""

from __future__ import annotations

import copy
import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import can
import pytest
from test_bcm import FakeBcmBus
from test_rc39_issues import _FakeBcmAutosaRepairBus

from contitool.can.bcm import (
    can_bcm_adapt_ffb,
    can_bcm_read_gfa,
    can_bcm_read_keys,
    can_bcm_read_nvm_backup,
    can_bcm_repair_nvm_and_b2000,
    can_bcm_write_keys,
    can_bcm_write_nvm_backup,
)
from contitool.core.bcm import (
    BCM_NVM_FFB_PROTECTED_IDS,
    BCM_UDS_RX_ID,
    BCM_UDS_TX_ID,
    BCM_WFS_TX_ID,
    bcm_decode_status_dids,
    bcm_encrypt_ffb_key_record,
    bcm_manufacturer,
    bcm_support_info,
)
from contitool.core.bcm_transfer import (
    AUTHORIZED,
    BCM_ADAPTATION_IDS,
    BCM_DATASET_IDS,
    BCM_MONITORED_IDS,
    INCOMPATIBLE,
    TRANSFERABLE,
    UNKNOWN,
    BcmBackupError,
    BcmRestoreRefused,
    backup_document,
    compare_units,
    load_backup,
)
from contitool.i18n import tr
from contitool.progress import OperationCancelledError, OperationReporter

IKA_BLOCK = b"\x5a" * 16


class Unit(_FakeBcmAutosaRepairBus):
    """A BCM with a chosen identity and, on request, one fault."""

    def __init__(self, *, rf: int = 0x06, **ids: str) -> None:
        super().__init__()
        self.ids = {
            0xF187: ids.get("pn", "5Q0937084EA"), 0xF189: ids.get("sw", "0511"), 0xF191: ids.get("hw", "5Q0937084"),
            0xF1A3: ids.get("hw_version", "H10"), 0xF19E: ids.get("odx", "EV_BCMMQB"),
            0xF17C: ids.get("fazit", "TST-SYN01.01.2600000001"),
        }
        self.nvm_store.update({0x1C: bytes([rf]) + bytes(6), 0x20: b"unknown", 0x69: IKA_BLOCK})
        self.silent: set[int] = set()
        self.unreadable: set[int] = set()
        self.dropped: set[int] = set()  # acknowledged, not stored
        self.refused: set[int] = set()
        self.lost_after: int | None = None  # writes until the connection is gone
        self.lost_for_good = True
        self.forgets_on_reset: dict[int, bytes] = {}
        self.dead = False
        self.writes: list[int] = []
        self.on_write: Callable[[], None] = lambda: None

    def _answer(self, data: bytes) -> None:
        self._enqueue_isotp(BCM_UDS_RX_ID, data)

    def _handle_uds(self, pdu: bytes) -> None:
        if self.dead:
            raise TimeoutError("connection lost")
        if pdu[:1] == b"\x22" and len(pdu) == 3:
            did = int.from_bytes(pdu[1:], "big")
            if did in self.silent:
                return self._answer(b"\x7f\x22\x31")
            value = self.ids[did].encode() if did in self.ids else {
                0x0600: bytes(range(30)), 0x0A65: self.nvm_store[0x1C]}.get(did)
            if value is not None:
                return self._answer(b"\x62" + pdu[1:] + value)
        if pdu[:2] == b"\x23\x12" and pdu[2] in self.unreadable:
            return self._answer(b"\x7f\x23\x22")
        if pdu == b"\x11\x01":
            self.nvm_store.update(self.forgets_on_reset)
        if pdu[:2] == b"\x3d\x12":
            nid = pdu[2]
            if self.lost_after is not None and len(self.writes) >= self.lost_after:
                self.dead, self.lost_after = self.lost_for_good, None
                raise TimeoutError("connection lost")
            self.writes.append(nid)
            self.on_write()
            if nid in self.refused:
                return self._answer(b"\x7f\x3d\x22")
            if nid in self.dropped:
                return self._answer(b"\x7d\x12" + pdu[2:5])
        if pdu[:1] == b"\x3e":
            return self._answer(b"\x7e\x00")
        super()._handle_uds(pdu)
        if not self.rx_queue:  # a real unit answers what it does not know; waiting for a timeout only takes time
            self._answer(bytes([0x7F, pdu[0], 0x11]))


@pytest.fixture
def saved(tmp_path: Path) -> Path:
    """A backup of unit A as the program writes it."""
    return Path(can_bcm_read_nvm_backup("fake", bus=Unit(), out_root=tmp_path / "a")["nvm_json_path"])


def edited(path: Path, change: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """The backup with other content and a matching checksum, i.e. what another unit would have given."""
    old = json.loads(path.read_text(encoding="utf-8"))
    change(old)
    blocks = {int(k, 16): bytes.fromhex(v) for k, v in old["nvm_blocks"].items()}
    return backup_document(old["passport"], old["profile_id"], blocks)


def other_datasets(document: dict[str, Any]) -> None:
    for name in ("0x66", "0xA1", "0xE2"):
        document["nvm_blocks"][name] = "77" * (len(document["nvm_blocks"][name]) // 2)


def logs() -> tuple[OperationReporter, list[Any]]:
    lines: list[Any] = []
    return OperationReporter(on_log=lines.append), lines


# ────────────────────────────── backup integrity ──────────────────────────────


def test_a_saved_backup_confirms_itself_and_its_second_file(saved: Path) -> None:
    backup = load_backup(saved)
    assert backup.verified and backup.passport["part_number"] == "5Q0937084EA" and backup.frequency == 3
    second = load_backup(saved.with_name("bcm_nvm_logical.bin"))
    assert second.verified and second.blocks == backup.blocks and second.passport == backup.passport


@pytest.mark.parametrize("damage", ["block", "passport", "count", "size", "duplicate", "cut", "pair"])
def test_a_changed_backup_is_refused(saved: Path, damage: str) -> None:
    text = saved.read_text(encoding="utf-8")
    document = json.loads(text)
    if damage == "block":
        document["nvm_blocks"]["0xA1"] = "ff" + document["nvm_blocks"]["0xA1"][2:]
    elif damage == "passport":
        document["passport"]["sw_version"] = "0273"
    elif damage == "count":
        document["nvm_block_count"] += 1
    elif damage == "size":
        document["nvm_total_bytes"] += 1
    text = json.dumps(document)
    if damage == "duplicate":
        text = text.replace('"nvm_blocks": {', '"nvm_blocks": {"0xA1": "00", ', 1)
    elif damage == "cut":
        text = text[: len(text) // 2]
    elif damage == "pair":
        del document["integrity"]  # an older file: only the second one can tell
        document["nvm_blocks"]["0xA1"] = "00" * 12
        text = json.dumps(document)
    saved.write_text(text, encoding="utf-8")
    with pytest.raises(BcmBackupError):
        load_backup(saved)


def test_a_binary_backup_with_a_repeated_or_cut_block_is_refused() -> None:
    block = b"\xa1\x00\x02\x01\x02"
    assert load_backup(block).blocks == {0xA1: b"\x01\x02"}
    for raw in (block + block, block[:-1]):
        with pytest.raises(BcmBackupError):
            load_backup(raw)


def test_an_older_backup_needs_a_confirmation_and_an_identity(saved: Path, tmp_path: Path) -> None:
    document = edited(saved, other_datasets)
    del document["integrity"]
    unit = Unit()
    with pytest.raises(BcmRestoreRefused):
        can_bcm_write_nvm_backup("fake", document, bus=unit, out_root=tmp_path)
    assert can_bcm_write_nvm_backup("fake", document, accept_unverified=True, bus=unit, out_root=tmp_path)["written_count"] == 3
    unit = Unit()
    with pytest.raises(BcmRestoreRefused):  # blocks alone do not say which unit they are from
        can_bcm_write_nvm_backup("fake", b"\xa1\x00\x0c" + bytes(12), accept_unverified=True, bus=unit, out_root=tmp_path)
    assert unit.writes == []


# ────────────────────────────── what a restore writes ──────────────────────────────


def test_a_restore_writes_only_datasets_that_differ(saved: Path, tmp_path: Path) -> None:
    def change(document: dict[str, Any]) -> None:
        for name, value in document["nvm_blocks"].items():
            if name not in ("0xE2", "0x1C"):
                document["nvm_blocks"][name] = "99" * (len(value) // 2)

    unit = Unit()
    unit.crc_latched_ids.clear()
    before = dict(unit.nvm_store)
    reporter, lines = logs()
    result = can_bcm_write_nvm_backup("fake", edited(saved, change), bus=unit, out_root=tmp_path, reporter=reporter)
    assert unit.writes == [0x66, 0xA1] and result["unchanged_ids"] == ["0xE2"]
    assert {nid for nid in before if unit.nvm_store[nid] != before[nid]} == {0x66, 0xA1}
    assert {"0x02", "0x13", "0x1C", "0x20", "0x2B", "0x62", "0x69"} <= set(result["excluded_ids"])
    assert result["verified"] and any(line.level == "success" for line in lines)
    backup = load_backup(Path(result["pre_write_json_path"]))
    assert backup.verified and backup.blocks == before
    states = json.loads(Path(result["journal_path"]).read_text(encoding="utf-8"))["blocks"]
    assert states == {"0x66": "verified", "0xA1": "verified"}


def test_identical_data_is_not_written_again(saved: Path, tmp_path: Path) -> None:
    unit = Unit()
    result = can_bcm_write_nvm_backup("fake", saved, bus=unit, out_root=tmp_path)
    assert result["written_count"] == 0 and unit.writes == [] and unit.hard_resets == 0


def test_a_fault_that_stays_after_the_restore_is_no_success(saved: Path, tmp_path: Path) -> None:
    reporter, lines = logs()
    result = can_bcm_write_nvm_backup(
        "fake", edited(saved, other_datasets), bus=Unit(), out_root=tmp_path, reporter=reporter
    )
    assert result["b2000_after"] and [line.level for line in lines].count("success") == 0
    assert any(line.level == "warning" and "B2000" in line.message for line in lines)


def test_monitored_blocks_go_back_to_their_own_unit_only(saved: Path, tmp_path: Path) -> None:
    document = edited(saved, lambda d: d["nvm_blocks"].update({"0x2C": "01020304"}))
    unit = Unit(fazit="TST-SYN01.01.2600000002")
    with pytest.raises(BcmRestoreRefused):
        can_bcm_write_nvm_backup("fake", document, include_monitored=True, bus=unit, out_root=tmp_path)
    assert unit.writes == []
    own = Unit()
    can_bcm_write_nvm_backup("fake", document, include_monitored=True, bus=own, out_root=tmp_path)
    assert own.writes == [0x2C]


def test_the_lists_of_blocks_do_not_overlap() -> None:
    assert not (BCM_DATASET_IDS | BCM_MONITORED_IDS) & BCM_ADAPTATION_IDS
    assert BCM_NVM_FFB_PROTECTED_IDS | {0x1C, 0x62, 0x69} == BCM_ADAPTATION_IDS


# ────────────────────────────── incompatible units ──────────────────────────────


@pytest.mark.parametrize("ids", [
    {"pn": "5Q0937084DD"}, {"sw": "0273"}, {"sw": "0999"}, {"hw": "5Q0937085"}, {"rf": 0x04},
    {"odx": "EV_BCMBOSCHMQB"}, {"odx": "EV_BCMOTHER"},
], ids=lambda ids: next(iter(ids.items())).__repr__())
@pytest.mark.parametrize("override", [None, "ea_0511"])
def test_an_incompatible_unit_is_refused_before_any_write(saved: Path, tmp_path: Path, ids, override) -> None:
    unit = Unit(**ids)
    before = dict(unit.nvm_store)
    with pytest.raises(RuntimeError):
        can_bcm_write_nvm_backup(
            "fake", edited(saved, other_datasets), sw_profile=override, bus=unit, out_root=tmp_path / "b"
        )
    assert unit.writes == [] and unit.nvm_store == before and unit.hard_resets == 0


@pytest.mark.parametrize("did", [0xF191, 0xF19E])
def test_a_unit_that_does_not_tell_what_it_is_is_refused(saved: Path, tmp_path: Path, did: int) -> None:
    unit = Unit()
    unit.silent = {did}
    with pytest.raises(BcmRestoreRefused):
        can_bcm_write_nvm_backup("fake", edited(saved, other_datasets), bus=unit, out_root=tmp_path)
    assert unit.writes == []


def test_a_known_memory_layout_is_required_even_when_both_units_are_equal(tmp_path: Path) -> None:
    saved = Path(can_bcm_read_nvm_backup("fake", bus=Unit(pn="5Q0937084ZZ", sw="0999"), out_root=tmp_path)["nvm_json_path"])
    unit = Unit(pn="5Q0937084ZZ", sw="0999")
    with pytest.raises(BcmRestoreRefused):
        can_bcm_write_nvm_backup("fake", edited(saved, other_datasets), bus=unit, out_root=tmp_path)
    assert unit.writes == []


def test_another_hardware_version_is_a_warning(saved: Path, tmp_path: Path) -> None:
    reporter, lines = logs()
    unit = Unit(hw_version="H11")
    can_bcm_write_nvm_backup("fake", edited(saved, other_datasets), bus=unit, out_root=tmp_path, reporter=reporter)
    assert any(line.level == "warning" and "H10 → H11" in line.message for line in lines)


@pytest.mark.parametrize("fault", ["length", "unreadable"])
def test_blocks_that_cannot_be_saved_or_differ_in_length_stop_the_restore(saved: Path, tmp_path: Path, fault: str) -> None:
    document, unit = edited(saved, other_datasets), Unit()
    if fault == "length":
        document = edited(saved, lambda d: (other_datasets(d), d["nvm_blocks"].update({"0x66": "0011"})))
    else:
        unit.unreadable = {0xE2}
    with pytest.raises(BcmRestoreRefused):
        can_bcm_write_nvm_backup("fake", document, bus=unit, out_root=tmp_path)
    assert unit.writes == []


# ────────────────────────────── missing backup ──────────────────────────────


@pytest.mark.parametrize("folder", ["none", "unusable", "disk full"])
@pytest.mark.parametrize("action", ["restore", "repair"])
def test_nothing_is_written_without_a_backup(saved: Path, tmp_path: Path, monkeypatch, folder: str, action: str) -> None:
    unit, options = Unit(), {}
    if folder == "unusable":
        (tmp_path / "file").write_text("not a folder")
        options = {"out_root": tmp_path / "file"}
    elif folder == "disk full":
        options = {"out_root": tmp_path}

        def full(*_args: Any) -> None:
            raise OSError("disk full")

        monkeypatch.setattr("contitool.can.bcm._atomic_write_bytes", full)
    with pytest.raises(RuntimeError):
        if action == "repair":
            can_bcm_repair_nvm_and_b2000("fake", bus=unit, **options)
        else:
            can_bcm_write_nvm_backup("fake", edited(saved, other_datasets), bus=unit, **options)
    assert unit.writes == [] and unit.hard_resets == 0


# ────────────────────────────── partial writes and lost connections ──────────────────────────────


@pytest.mark.parametrize("fault", ["dropped", "refused", "short interruption"])
def test_a_partial_write_is_undone(saved: Path, tmp_path: Path, fault: str) -> None:
    unit = Unit()
    before = dict(unit.nvm_store)
    if fault == "short interruption":
        unit.lost_after, unit.lost_for_good = 2, False
    else:
        setattr(unit, fault, {0xE2})
    reporter, lines = logs()
    with pytest.raises(RuntimeError) as err:
        can_bcm_write_nvm_backup("fake", edited(saved, other_datasets), bus=unit, out_root=tmp_path / "b", reporter=reporter)
    assert unit.nvm_store == before and unit.hard_resets == 0
    folder = next((tmp_path / "b").rglob("bcm_nvm_pre_write.json")).parent
    assert str(folder) in str(err.value) and not any(line.level == "success" for line in lines)
    states = json.loads((folder / "bcm_nvm_write_journal.json").read_text(encoding="utf-8"))["blocks"]
    assert states["0x66"] == states["0xA1"] == "restored"


def test_a_lost_connection_names_the_blocks_left_open(saved: Path, tmp_path: Path) -> None:
    unit = Unit()
    before = dict(unit.nvm_store)
    unit.lost_after = 1
    with pytest.raises(RuntimeError) as err:
        can_bcm_write_nvm_backup("fake", edited(saved, other_datasets), bus=unit, out_root=tmp_path / "b")
    assert "0x66, 0xA1" in str(err.value) and "0xE2" not in str(err.value)
    copy_of_unit = next((tmp_path / "b").rglob("bcm_nvm_pre_write.json"))
    assert load_backup(copy_of_unit).blocks == before
    states = json.loads(copy_of_unit.with_name("bcm_nvm_write_journal.json").read_text(encoding="utf-8"))["blocks"]
    assert states == {"0x66": "written", "0xA1": "sent"}

    unit.dead = False  # reconnected: the saved copy brings the unit back
    can_bcm_write_nvm_backup("fake", copy_of_unit, bus=unit, out_root=tmp_path / "c")
    assert unit.nvm_store == before


def test_blocks_lost_by_the_restart_are_reported(saved: Path, tmp_path: Path) -> None:
    unit = Unit()
    unit.forgets_on_reset = {0xA1: unit.nvm_store[0xA1]}
    reporter, lines = logs()
    with pytest.raises(RuntimeError, match="0xA1"):
        can_bcm_write_nvm_backup("fake", edited(saved, other_datasets), bus=unit, out_root=tmp_path / "b", reporter=reporter)
    report = json.loads(next((tmp_path / "b").rglob("bcm_report.json")).read_text(encoding="utf-8"))
    assert report["verified"] is False and "0xA1" in report["nvm_warning"]
    assert not any(line.level == "success" for line in lines)


@pytest.mark.parametrize("fault", ["refused", "gone", "unplugged"])
def test_a_restore_whose_restart_is_not_confirmed_is_no_success(saved: Path, tmp_path: Path, fault: str) -> None:
    class NoRestart(Unit):
        def _handle_uds(self, pdu: bytes) -> None:
            if pdu == b"\x11\x01":
                if fault == "refused":
                    return self._answer(b"\x7f\x11\x22")
                self.dead = True
                if fault == "unplugged":
                    raise OSError("adapter unplugged")
            super()._handle_uds(pdu)

    unit = NoRestart()
    reporter, lines = logs()
    with pytest.raises(RuntimeError):
        can_bcm_write_nvm_backup("fake", edited(saved, other_datasets), bus=unit, out_root=tmp_path / "b", reporter=reporter)
    report = json.loads(next((tmp_path / "b").rglob("bcm_report.json")).read_text(encoding="utf-8"))
    assert report["verified"] is False and report["nvm_warning"]
    assert not any(line.level == "success" for line in lines)


def test_a_restore_without_a_restart_is_not_called_verified(saved: Path, tmp_path: Path) -> None:
    reporter, lines = logs()
    result = can_bcm_write_nvm_backup(
        "fake", edited(saved, other_datasets), hard_reset=False, bus=Unit(), out_root=tmp_path / "b", reporter=reporter
    )
    assert result["verified"] is False
    assert not any(line.level == "success" for line in lines)


def test_an_unplugged_adapter_names_the_blocks_left_open(saved: Path, tmp_path: Path) -> None:
    unit = Unit()

    def unplug() -> None:
        unit.dead = True
        raise OSError("adapter unplugged")

    unit.on_write = unplug
    with pytest.raises(RuntimeError, match="0x66"):
        can_bcm_write_nvm_backup("fake", edited(saved, other_datasets), bus=unit, out_root=tmp_path / "b")


def test_a_cancel_waits_until_the_blocks_are_complete(saved: Path, tmp_path: Path) -> None:
    unit = Unit()
    cancel = threading.Event()
    unit.on_write = cancel.set
    reporter = OperationReporter(cancel_event=cancel)
    with pytest.raises(OperationCancelledError):
        can_bcm_write_nvm_backup("fake", edited(saved, other_datasets), bus=unit, out_root=tmp_path / "b", reporter=reporter)
    assert all(set(unit.nvm_store[nid]) == {0x77} for nid in (0x66, 0xA1, 0xE2))
    assert json.loads(next((tmp_path / "b").rglob("bcm_report.json")).read_text(encoding="utf-8"))["verified"] is True


# ────────────────────────────── repair ──────────────────────────────


def test_a_full_repair_leaves_keys_remotes_radio_and_cp_alone(tmp_path: Path) -> None:
    unit = Unit()
    before = dict(unit.nvm_store)
    result = can_bcm_repair_nvm_and_b2000("fake", rewrite_all_nvm=True, bus=unit, out_root=tmp_path)
    assert unit.nvm_store == before and not set(unit.writes) & BCM_ADAPTATION_IDS
    assert result["verified"] is True and result["unverified_ids"] == [] and result["b2000_cleared"] is True


@pytest.mark.parametrize("fault", ["changed", "unreadable"])
def test_a_repair_that_cannot_confirm_a_block_is_no_success(tmp_path: Path, fault: str) -> None:
    unit = Unit()
    if fault == "changed":
        unit.forgets_on_reset = {0x20: b"unknowN"}
    else:
        unit.on_write = lambda: unit.unreadable.add(0x20)
    reporter, lines = logs()
    result = can_bcm_repair_nvm_and_b2000("fake", rewrite_all_nvm=True, bus=unit, out_root=tmp_path, reporter=reporter)
    assert result["unverified_ids"] == ["0x20"] and result["verified"] is False
    assert not any(line.level == "success" for line in lines)


def test_a_unit_with_adaptation_data_only_gets_nothing_rewritten(tmp_path: Path) -> None:
    unit = Unit()
    unit.nvm_store = {nid: pay for nid, pay in unit.nvm_store.items() if nid in BCM_ADAPTATION_IDS}
    with pytest.raises(RuntimeError):
        can_bcm_repair_nvm_and_b2000("fake", bus=unit, out_root=tmp_path)
    assert unit.writes == []


def test_a_repair_with_a_refused_block_is_no_success(tmp_path: Path) -> None:
    unit = Unit()
    unit.refused = {0xE2}
    reporter, lines = logs()
    result = can_bcm_repair_nvm_and_b2000("fake", bus=unit, out_root=tmp_path, reporter=reporter)
    assert [item["id"] for item in result["skipped_blocks"]] == ["0xE2"]
    assert not any(line.level == "success" for line in lines)


# ────────────────────────────── identity, status and remotes ──────────────────────────────


def test_the_manufacturer_comes_from_the_unit_and_not_from_its_software() -> None:
    names = {"EV_BCMMQB": "continental", "EV_BCMCONTI": "continental", "EV_BCMBOSCHMQB": "bosch", "EV_BCMX": "other", "": "unknown"}
    for odx, maker in names.items():
        passport = {"part_number": "5Q0937084EA", "sw_version": "0511", "asam_odx": odx}
        assert bcm_manufacturer(passport) == maker
        assert bcm_support_info(passport)["verified"] is (maker in ("continental", "unknown"))


@pytest.mark.parametrize("odx", ["EV_BCMBOSCHMQB", "EV_BCMOTHER"])
def test_keys_are_not_written_to_another_maker(tmp_path: Path, odx: str) -> None:
    unit = Unit(odx=odx)
    with pytest.raises(RuntimeError):
        can_bcm_write_keys("fake", current_ika="11" * 16, new_gfa="22" * 16, bus=unit, out_root=tmp_path)
    assert unit.active_gfa is None and not unit.challenge_armed


def test_a_status_the_bcm_did_not_give_is_unknown() -> None:
    status = bcm_decode_status_dids({})
    assert status["freq_code"] is None and status["freq_label"] == "" and status["cp_active_fault"] is None
    status = bcm_decode_status_dids({0x0A65: b"\x06", 0x03DE: b"\x00\x22"})
    assert status["freq_code"] == 3 and status["cp_active_fault"] is True


REMOTE = [{"slot_number": 1, "serial_id": "A1B2C3D4", "rolling_counter": 7}]


def test_remotes_of_another_frequency_are_refused_before_the_stored_ones_are_erased(tmp_path: Path) -> None:
    bus = FakeBcmBus(profile_id="ea_0511", freq_code=0x03)
    options = {"gfa": bus.gfa, "k_ffb": "33" * 16, "keys": REMOTE, "bus": bus, "out_root": tmp_path}
    can_bcm_adapt_ffb("fake", freq_code=0x03, **options)
    before = copy.deepcopy((bus.ffb_serials, bus.ffb_counters, bus.k_ffb))
    with pytest.raises(RuntimeError) as err:
        can_bcm_adapt_ffb("fake", freq_code=0x02, **options)
    assert str(err.value).startswith(tr("can.bcm.remote_frequency_differs", remote="433.92 MHz", bcm="434.42 MHz"))
    assert (bus.ffb_serials, bus.ffb_counters, bus.k_ffb) == before


class RemoteBus(FakeBcmBus):
    """A BCM with one stored remote and, on request, one fault."""

    def __init__(self, fault: str = "") -> None:
        super().__init__(profile_id="ea_0511", freq_code=0x03)
        self.fault = fault
        self.k_ffb = bytes.fromhex("44" * 16)
        self.ffb_serials[1], self.ffb_counters[1] = bytes.fromhex("0BADF00D"), (5).to_bytes(4, "big")
        self.ffb_learned_mask = self.ffb_synced_mask = 1 << 1
        self._sync_ffb_ram_mirror()
        self.erased = self.stored = False
        self.on_erase: Callable[[], None] = lambda: None

    def _handle_uds(self, pdu: bytes) -> None:
        if self.fault == "no frequency" and pdu == b"\x22\x0a\x65":
            return self._enqueue_isotp(BCM_UDS_RX_ID, b"\x7f\x22\x31")
        if self.fault == "unreadable" and self.stored and pdu[:1] == b"\x23":
            return self._enqueue_isotp(BCM_UDS_RX_ID, b"\x7f\x23\x22")
        super()._handle_uds(pdu)

    def send(self, msg: can.Message, timeout: float | None = None) -> None:
        if self.fault == "unreadable" and self.stored and msg.arbitration_id not in (BCM_UDS_TX_ID, BCM_WFS_TX_ID):
            return  # the memory cannot be read the other way (XCP) either
        super().send(msg, timeout)

    def _handle_wfs(self, pdu: bytes) -> None:
        if pdu[:2] == b"\x80\x01":
            self.erased = True
            self.on_erase()
        if pdu[:2] == b"\x80\x02" and self.fault == "lost":
            raise TimeoutError("connection lost")
        super()._handle_wfs(pdu)
        self.stored = pdu[:2] == b"\x80\x02"
        if self.stored and self.fault == "not stored":
            self.ffb_serials[1] = bytes(4)
            self._sync_ffb_ram_mirror()


def record(freq: int, *, k_ffb: str = "33") -> list[tuple[int, bytes]]:
    return [(1, bcm_encrypt_ffb_key_record(bytes.fromhex(k_ffb * 16), 0xA1B2C3D4, rolling_counter=7, freq_code=freq))]


@pytest.mark.parametrize("fault, remotes", [
    ("no frequency", {"keys": REMOTE, "freq_code": 3}),
    ("no frequency", {"entries": record(3)}),
    ("no frequency", {"clear_all": True}),
    ("", {"keys": REMOTE}),  # nobody says what the remote sends on
    ("", {"keys": REMOTE, "freq_code": 2}),
    ("", {"keys": [{**REMOTE[0], "source_freq_code": 2}], "freq_code": 3}),
    ("", {"entries": record(2)}),
    ("", {"entries": record(2), "freq_code": 3}),
    ("", {"entries": record(3, k_ffb="55")}),  # cannot be decrypted
])
def test_stored_remotes_survive_an_unverified_frequency(tmp_path: Path, fault: str, remotes: dict[str, Any]) -> None:
    bus = RemoteBus(fault)
    with pytest.raises(RuntimeError):
        can_bcm_adapt_ffb("fake", gfa=bus.gfa, k_ffb="33" * 16, bus=bus, out_root=tmp_path, **remotes)
    assert not bus.erased and bus.ffb_serials[1].hex() == "0badf00d"


@pytest.mark.parametrize("read", [can_bcm_read_gfa, can_bcm_read_keys])
def test_a_key_read_does_not_erase_remotes_of_an_unknown_frequency(tmp_path: Path, read) -> None:
    bus = RemoteBus("no frequency")
    with pytest.raises(RuntimeError) as err:
        read("fake", bus=bus, out_root=tmp_path)
    assert str(err.value).startswith(tr("can.bcm.frequency_unverified")) and not bus.erased


def test_a_bcm_without_remotes_needs_no_frequency_for_a_key_read(tmp_path: Path) -> None:
    bus = RemoteBus("no frequency")
    bus.ffb_serials[1], bus.ffb_learned_mask, bus.ffb_synced_mask = bytes(4), 0, 0
    bus._sync_ffb_ram_mirror()
    assert can_bcm_read_gfa("fake", bus=bus, out_root=tmp_path)["gfa_working_hex"] == bus.gfa.hex()


@pytest.mark.parametrize("fault", ["", "lost", "not stored", "unreadable"])
def test_a_key_read_says_when_the_remotes_are_not_back(tmp_path: Path, fault: str) -> None:
    bus = RemoteBus(fault)
    reporter, lines = logs()
    result = can_bcm_read_gfa("fake", bus=bus, out_root=tmp_path, reporter=reporter)
    restored = tr("can.bcm.preserved_restored_entries_count_learned_ffb_key", entries_count=1)
    assert (restored in [line.message for line in lines]) is (not fault)
    assert ("0BADF00D" in result.get("remotes_warning", "")) is bool(fault)


@pytest.mark.parametrize("fault", ["lost", "not stored", "unreadable"])
def test_remotes_that_are_not_confirmed_are_no_success(tmp_path: Path, fault: str) -> None:
    bus = RemoteBus(fault)
    reporter, lines = logs()
    with pytest.raises((RuntimeError, TimeoutError)):
        can_bcm_adapt_ffb("fake", gfa=bus.gfa, k_ffb="33" * 16, keys=REMOTE, freq_code=3, bus=bus, out_root=tmp_path,
                          reporter=reporter)
    assert "bcm_ffb_slots_before.json" in "".join(line.message for line in lines if line.level != "success")
    assert next(tmp_path.rglob("bcm_ffb_slots_before.json")).is_file()
    for report in tmp_path.rglob("bcm_report.json"):
        assert json.loads(report.read_text(encoding="utf-8"))["verified"] is False


def test_a_cancel_waits_until_the_remotes_are_stored(tmp_path: Path) -> None:
    bus = RemoteBus()
    cancel = threading.Event()
    bus.on_erase = cancel.set
    with pytest.raises(OperationCancelledError):
        can_bcm_adapt_ffb("fake", gfa=bus.gfa, k_ffb="33" * 16, keys=REMOTE, freq_code=3, bus=bus, out_root=tmp_path,
                          reporter=OperationReporter(cancel_event=cancel))
    assert bus.ffb_serials[1].hex() == "a1b2c3d4"


def test_the_stored_remotes_are_saved_before_they_are_erased(tmp_path: Path) -> None:
    bus = FakeBcmBus(profile_id="ea_0511", freq_code=0x03)
    options = {"gfa": bus.gfa, "k_ffb": "33" * 16, "keys": REMOTE, "freq_code": 3, "bus": bus}
    can_bcm_adapt_ffb("fake", out_root=tmp_path, **options)
    before = copy.deepcopy(bus.ffb_serials)
    with pytest.raises(RuntimeError):  # no folder for the list
        can_bcm_adapt_ffb("fake", **options)
    assert bus.ffb_serials == before
    result = can_bcm_adapt_ffb("fake", out_root=tmp_path, **options)
    text = Path(result["remotes_before_path"]).read_text(encoding="utf-8")
    assert "A1B2C3D4" in text and "33" * 16 not in text


# ────────────────────────────── comparison ──────────────────────────────


def category(comparison, key: str) -> tuple[str, str]:
    return next((item.category, item.reason) for item in comparison.items if item.key == key)


def test_the_comparison_sorts_the_data_of_two_equal_units(saved: Path) -> None:
    def change(document: dict[str, Any]) -> None:
        document["passport"].update(fazit="TST-SYN01.01.2600000002")
        document["nvm_blocks"].update({"0xA1": "00" * 12, "0x66": "00"})

    a, b = load_backup(saved), load_backup(edited(saved, change))
    result = compare_units(a, b)
    assert result.compatible and not result.same_unit
    assert category(result, "0xA1") == (TRANSFERABLE, "dataset")
    assert category(result, "0xE2") == (TRANSFERABLE, "identical")
    assert category(result, "0x66") == (INCOMPATIBLE, "length")
    assert category(result, "coding") == (TRANSFERABLE, "identical")
    assert category(result, "0x20") == (UNKNOWN, "undocumented")
    assert category(result, "0x2B") == (UNKNOWN, "monitored")
    assert [category(result, key)[0] for key in ("cp", "ffb", "radio")] == [AUTHORIZED] * 3
    assert not any(item.key == f"0x{nid:02X}" for item in result.items for nid in BCM_ADAPTATION_IDS)


@pytest.mark.parametrize(("field", "value"), [
    ("part_number", "5Q0937084DD"), ("sw_version", "0273"), ("hw_part_number", ""), ("asam_odx", "EV_BCMBOSCHMQB"),
])
def test_nothing_is_transferable_between_units_that_do_not_match(saved: Path, field: str, value: str) -> None:
    b = load_backup(edited(saved, lambda d: d["passport"].update({field: value})))
    result = compare_units(load_backup(saved), b)
    assert not result.compatible and result.count(TRANSFERABLE) == 0
    assert category(result, "0xA1") == (INCOMPATIBLE, "unit") and category(result, "cp")[0] == AUTHORIZED


def test_remotes_do_not_fit_another_frequency(saved: Path) -> None:
    b = load_backup(edited(saved, lambda d: d["nvm_blocks"].update({"0x1C": "04" + "00" * 6})))
    result = compare_units(load_backup(saved), b)
    assert category(result, "ffb") == category(result, "radio") == (INCOMPATIBLE, "frequency")


@pytest.fixture
def dialog(saved: Path, qt_app):
    from contitool.gui.dialogs.bcm_compare import BcmCompareDialog

    window = BcmCompareDialog(folder=saved.parent)
    yield window
    window.close()
    window.deleteLater()


@pytest.fixture
def qt_app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _texts(window) -> str:
    from PySide6.QtWidgets import QLabel

    return "\n".join(label.text() for label in window.findChildren(QLabel))


def test_the_comparison_window_shows_all_groups_and_no_secrets(dialog, saved: Path, tmp_path: Path, monkeypatch) -> None:
    from PySide6.QtWidgets import QFileDialog

    from contitool.gui.dialogs.bcm_compare import category_title

    assert dialog.comparison is None and not dialog.btn_save.isEnabled()
    second = tmp_path / "second.json"
    second.write_text(json.dumps(edited(saved, other_datasets)), encoding="utf-8")
    dialog.load("A", saved)
    dialog.load("B", second)
    assert dialog.comparison.compatible and dialog.btn_save.isEnabled()
    report = tmp_path / "comparison.txt"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a: (str(report), ""))
    dialog.save_report()
    blocks = load_backup(saved).blocks
    for shown in (_texts(dialog), report.read_text(encoding="utf-8")):
        assert all(category_title(name) in shown for name in (TRANSFERABLE, INCOMPATIBLE, UNKNOWN, AUTHORIZED))
        assert not any(pay.hex() in shown.lower() for pay in blocks.values() if len(pay) >= 4)
        assert "2600000001" not in shown
    dialog.swap()
    assert dialog.backups["A"].name == "second.json"


def test_the_comparison_window_keeps_its_state_when_a_file_is_damaged(dialog, saved: Path, tmp_path: Path, monkeypatch) -> None:
    from PySide6.QtWidgets import QMessageBox

    warned: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, text: warned.append(text))
    dialog.load("A", saved)
    damaged = tmp_path / "damaged.json"
    damaged.write_text(saved.read_text(encoding="utf-8").replace('"0511"', '"0273"'), encoding="utf-8")
    dialog.load("B", damaged)
    assert warned and dialog.backups["B"] is None and dialog.backups["A"].name == saved.name


def test_the_restore_window_blocks_what_the_engine_would_refuse(saved: Path, qt_app) -> None:
    from contitool.gui.screens.bcm import BcmWriteNvmDialog

    backup = load_backup(saved)
    fits = BcmWriteNvmDialog(backup, passport=backup.passport, frequency=3)
    assert fits.btn_ok.isEnabled() and fits.chk_monitored.isEnabled() and not fits.chk_monitored.isChecked()
    assert not BcmWriteNvmDialog(backup, passport={**backup.passport, "sw_version": "0273"}).btn_ok.isEnabled()
    old = json.loads(saved.read_text(encoding="utf-8"))
    del old["integrity"]
    unconfirmed = BcmWriteNvmDialog(load_backup(old), passport=backup.passport, frequency=3)
    assert not unconfirmed.btn_ok.isEnabled()
    unconfirmed.chk_accept_unverified.setChecked(True)
    assert unconfirmed.btn_ok.isEnabled()
