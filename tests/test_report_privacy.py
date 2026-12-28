"""What a problem report may share: no secrets, credentials or personal data by default, and only what the preview
shows. Every value is synthetic."""

from __future__ import annotations

import hashlib
import json
import time
import zipfile
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog

from contitool import report, session_log
from contitool.gui.dialogs import problem_report
from contitool.i18n import set_lang, tr
from contitool.localization.catalog import bundled
from contitool.privacy import mask_private

VIN, FAZIT = "WVWZZZAUZNW000001", "TST-SYN01.01.2400000001"
KEY = "0F1E2D3C4B5A69788796A5B4C3D2E1F0"
VCRN = "31A40B99CC"
KEY_ID = "AA123456"
UNIT_SERIAL = "00098765432"
FRAME = "B2C3D4E5F6071829"

PERSONAL = {
    "password": ("smtp password: Tr0ub4dor&3 rejected", "Tr0ub4dor"),
    "quoted password": ('{"password": "two \\"words\\" here", "ok": 1}', "words"),
    "bearer": ("Authorization: Bearer abcDEF123456ghiJKL", "abcDEF123456ghiJKL"),
    "token": ("pushed with ghp_0123456789abcdefABCDEF0123456789abcd", "ghp_0123"),
    "API key": ("api_key=ZXCV-1234-asdf&x=1", "ZXCV-1234"),
    "URL login": ("GET https://mario:segreto@server.example/x", "segreto"),
    "private key": ("-----BEGIN RSA PRIVATE KEY-----\nMIICXAIBAAKBgQ\n-----END RSA PRIVATE KEY-----", "MIICXAIBAAKBgQ"),
    "cut private key": ("-----BEGIN PRIVATE KEY-----\nMIICXAIBAAKBgQ", "MIICXAIBAAKBgQ"),
    "e-mail": ("contact mario.rossi@example.com now", "mario.rossi"),
    "folder": (r"cannot open D:\Clienti\Mario Rossi\Golf 7\dump.bin: denied", "Rossi"),
    "folder in JSON": (json.dumps({"path": r"D:\Clienti\Mario Rossi\x.json"}), "Rossi"),
    "file name": (r"opened E:\Rossi Mario Dflash.bin", "Rossi"),
    "folder without a file": (r"saved to D:\Clienti\Mario Rossi", "Rossi"),
    "folder above the runs": (r"D:\Mario Rossi\ContiTool\Rossi\contitool_runs\unit\dumps\Dflash.bin", "Rossi"),
    "server": (r"\\NAS-ROSSI\officina\dump.bin", "ROSSI"),
    "POSIX folder": ("/media/luca/Rossi USB/dump.bin missing", "Rossi"),
    "LAN address": ("socketcand://192.168.1.44:29536 refused", "192.168.1.44"),
    "MAC address": ("adapter 00:1A:2B:3C:4D:5E", "1A:2B"),
    "adapter serial": ("/dev/serial/by-id/usb-FTDI_FT232R_A50285BI-if00-port0", "A50285BI"),
    "VCRN": (f"VCRN 3C0A: {VCRN}", VCRN),
    "VCRN in an activation": (f"SWaP HEX: 1107FFFFFFFF03{VCRN}", VCRN),
    "car key": (f"Slot #1: KeyID={KEY_ID}  Counter=12", KEY_ID),
    "VIN in a UDS answer": ("rx 62f190" + VIN.encode().hex(), VIN.encode().hex()),
    "VIN in a spaced UDS answer": ("rx " + (b"\x62\xf1\x90" + VIN.encode()).hex(" "), VIN.encode().hex(" ")),
    "FAZIT in a UDS answer": ("rx 62f17c" + FAZIT.encode().hex(), FAZIT.encode().hex()),
    "key container": ("tx 2E00BE" + KEY + KEY + "0011", KEY),
    "start of a write request": (f"UDS response timeout (2.0s) for 2e00be{KEY[:10]}", KEY[:10]),
    "consecutive frame": (f"Expected ConsecutiveFrame on 0x7C1, got: 21{KEY[2:16]}", KEY[6:16]),
    "two keys in a row": ("unnamed " + KEY + KEY[::-1], KEY),
}


@pytest.mark.parametrize("case", PERSONAL)
def test_personal_data_and_credentials_are_hidden(case: str) -> None:
    text, private = PERSONAL[case]
    assert private in text
    masked = report.mask_ids(text)
    assert private.lower() not in masked.lower()
    assert report.mask_ids(masked) == masked  # nothing is left that a second pass would find


def test_json_stays_readable_after_masking() -> None:
    record = {"password": 'a "b" c', "path": r"D:\Clienti\Mario Rossi\x.json", "run": r"C:\A\contitool_runs\u\x.bin",
              "email": "a.b@example.com", "vcrn": VCRN, "size": 12}
    masked = json.loads(report.mask_ids(json.dumps(record)))
    assert masked["size"] == 12 and masked["run"].endswith(r"contitool_runs\u\x.bin")
    assert "Rossi" not in str(masked) and "a.b@" not in str(masked)


def test_account_and_computer_names_are_hidden_but_generic_ones_are_not(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USERNAME", "mrossi")
    monkeypatch.setenv("COMPUTERNAME", "OFFICINA-ROSSI")
    masked = mask_private("run by MRossi on officina-rossi, mrossini stays")
    assert masked == "run by [user] on [computer], mrossini stays"
    monkeypatch.setenv("USERNAME", "Admin")
    assert "admin rights" in mask_private("admin rights")


@pytest.mark.parametrize("language", list(bundled()))
def test_unit_serial_is_hidden_in_every_language(language: str) -> None:
    set_lang(language)
    line = f"F18C {tr('labels.can.workflows.serial_number')}: {UNIT_SERIAL}"
    assert UNIT_SERIAL not in report.mask_ids(line)


@pytest.mark.parametrize("text", [
    "ContiTool 2.3.0, OS Windows-11-10.0.26300-SP0, driver 27.2.0.1",
    "HW 3Q0907530AR SW 5502, NRC 0x31 at 0x01000EF0, CRC-32 1A2B3C4D, frame 0x6F1",
    "SHA-256: " + "ab" * 32,
    "https://github.com/perkthefox/mqb_contitool/issues",
    r"loaded C:\Program Files (x86)\Softing\D-PDU API\vecom.dll",
    "SHA-256 " + "ab" * 8 + "…, session 20261228181530, address 0xFF201000",
    "UDS response timeout (2.0s) for 22f190",
    "CAN | tx=120 rx=118 | 12:01:33 block 5/384",
    "Security access: seed 1A2B3C4D, key accepted",
])
def test_diagnostics_stay_readable(text: str) -> None:
    assert report.mask_ids(text) == text


def test_a_traceback_keeps_the_source_line() -> None:
    line = r'File "C:\Mario Rossi\mqb_contitool\src\contitool\can\transport.py", line 96, in send'
    masked = report.mask_ids(line)
    assert r'src\contitool\can\transport.py", line 96, in send' in masked and "Rossi" not in masked


def test_a_cut_private_key_does_not_hide_the_rest_of_the_log() -> None:
    log = "start\n-----BEGIN PRIVATE KEY-----\nMIICXAIBAAKBgQ\nBlock 5 of 384 failed\n"
    assert report.mask_ids(log) == "start\n[REDACTED]\nBlock 5 of 384 failed\n"


def test_a_long_log_is_masked_to_the_end() -> None:
    line = f"block read, VIN {VIN}, IKA={KEY}, D:\\Mario Rossi\\x.bin\n"
    key = "-----BEGIN PRIVATE KEY-----\n" + "MIICXAIBAAKBgQ\n" * 40 + "-----END PRIVATE KEY-----\n"
    masked = report.mask_ids((line * 900 + key) * 3)
    assert masked == (report.mask_ids(line) * 900 + "[REDACTED]\n") * 3
    assert not any(value in masked for value in (VIN, KEY, "Rossi", "MIIC"))


# ────────────────────────────── the archive ──────────────────────────────


def _operation(tmp_path: Path) -> tuple[Path, Path, report.Failure, str]:
    """A failed operation whose every file holds something private."""
    runs = tmp_path / "runs"
    unit = runs / f"3Q0907530AR_{FAZIT}" / "writes"
    logs = runs / "_logs" / "session"
    driver = tmp_path / "ProgramData/Volkswagen/VW_D_PDU_API_OE/logs"
    for folder in (unit, logs, driver):
        folder.mkdir(parents=True)
    private = "\n".join(text for text, _ in PERSONAL.values()) + f"\nVIN {VIN}\nIKA={KEY}\n"
    trace = json.dumps({"id": "0x710", "data": FRAME}) + "\n"
    (logs / "session.log").write_text(private, encoding="utf-8")
    (logs / "can_trace.jsonl").write_text(trace, encoding="utf-8")
    (logs / "meta.json").write_text(json.dumps({"argv": ["--vin", VIN], "email": "a.b@example.com"}), encoding="utf-8")
    (unit / "can.jsonl").write_text(trace, encoding="utf-8")
    (unit / "fpke.can.log").write_text(f"710#{FRAME}\n", encoding="utf-8")
    (unit / "capture.asc").write_text(f"1.0 1 710 Rx d 8 {FRAME}\n", encoding="utf-8")
    (unit / "report.txt").write_text(private, encoding="utf-8")
    (unit / "result.json").write_text(json.dumps({
        "complete": False, "vin": VIN, "learned_key_ids": [KEY_ID], "transponder_known": True, "vcrn": VCRN,
        "serial_number": UNIT_SERIAL, "folder": r"D:\Clienti\Mario Rossi\x.bin", "secrets": {"k": KEY},
    }), encoding="utf-8")
    (unit / "Dflash.bin").write_bytes(b"\x01" * 64)
    (driver / "PDUAPI_VW_#1.log").write_text(f"tx 710 {FRAME}\n", encoding="utf-8")
    failure = report.Failure(r"Reading D:\Clienti\Mario Rossi", private, "Traceback\n" + private, time.time() - 1)
    return runs, driver, failure, private


def _private_values() -> list[str]:
    return [private for _, private in PERSONAL.values()] + [VIN, FAZIT, KEY, VCRN, KEY_ID, UNIT_SERIAL, FRAME]


def test_the_default_report_holds_nothing_private(tmp_path: Path) -> None:
    runs, driver, failure, log = _operation(tmp_path)
    contents = report.collect_report(failure, {"Adapter": "x"}, log, runs, driver_dirs=[driver])
    names = {entry.name.rsplit("/", 1)[-1] for entry in contents.entries}
    assert names == {"README.txt", "issue.md", "contitool_log.txt", "traceback.txt", "session.log", "meta.json", "result.json"}
    left_out = {name.rsplit("/", 1)[-1] for name in contents.omitted}
    assert {"can_trace.jsonl", "can.jsonl", "fpke.can.log", "capture.asc", "report.txt", "Dflash.bin", "PDUAPI_VW_#1.log"} <= left_out
    shared = "\n".join([*contents.omitted, *(f"{e.name}\n{e.payload}" for e in contents.entries)]).lower()
    assert not [value for value in _private_values() if value.lower() in shared]
    result = json.loads(next(e.payload for e in contents.entries if e.name.endswith("result.json")))
    assert result["complete"] is False and result["transponder_known"] is True


def test_raw_traces_go_in_only_when_asked(tmp_path: Path) -> None:
    runs, driver, failure, log = _operation(tmp_path)
    contents = report.collect_report(failure, {}, log, runs, driver_dirs=[driver], traces=True)
    names = {entry.name.rsplit("/", 1)[-1] for entry in contents.entries}
    assert {"can.jsonl", "can_trace.jsonl", "fpke.can.log", "PDUAPI_VW_#1.log"} <= names
    assert not names & {"Dflash.bin", "report.txt"}  # dumps are a separate choice
    with_dumps = report.collect_report(failure, {}, log, runs, driver_dirs=[driver], dumps={})
    assert not any(e.name.endswith((".jsonl", ".can.log", ".asc")) or "driver_logs" in e.name for e in with_dumps.entries)


def test_the_original_files_are_never_changed(tmp_path: Path) -> None:
    runs, driver, failure, log = _operation(tmp_path)

    def state() -> dict[str, tuple[str, int]]:
        return {str(p): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
                for folder in (runs, driver) for p in folder.rglob("*") if p.is_file()}

    before = state()
    for options in ({}, {"traces": True}, {"traces": True, "dumps": {}}):
        report.build_report_zip(tmp_path / "out" / "r.zip", failure, {}, log, runs, driver_dirs=[driver], **options)
    assert state() == before


# ────────────────────────────── the preview ──────────────────────────────


@pytest.fixture
def dialog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from contitool.gui.app import create_window

    set_lang("en")
    runs, driver, failure, log = _operation(tmp_path)
    monkeypatch.setattr(report, "driver_log_dirs", lambda: [driver])
    app, win = create_window()
    win.conn.out_dir = runs
    dlg = problem_report.ProblemReportDialog(win, failure, win.conn, log)
    monkeypatch.setattr(problem_report, "_reveal", lambda _path: None)
    dlg.opened = []
    monkeypatch.setattr(problem_report.QDesktopServices, "openUrl", lambda url: dlg.opened.append(url.toString()))
    yield dlg
    dlg.close()
    win.close()
    app.processEvents()
    assert session_log.active_session_dir() is None or session_log.active_session_dir().is_dir()


def test_traces_and_dumps_are_off_by_default(dialog) -> None:
    assert not dialog.chk_traces.isChecked() and not dialog.chk_dumps.isChecked()


def test_the_zip_is_what_the_preview_showed(dialog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shown: dict[str, str] = {}

    def look(preview) -> int:
        for row in range(preview.files.count()):
            preview.files.setCurrentRow(row)
            shown[preview.files.item(row).text()] = preview.text.toPlainText()
        assert "can.jsonl" in preview.omitted.toPlainText()
        name = next(name for name in shown if name.endswith("result.json"))
        preview.files.findItems(name, Qt.MatchFlag.MatchExactly)[0].setCheckState(Qt.CheckState.Unchecked)
        del shown[name]
        return 1

    monkeypatch.setattr(problem_report, "run_dialog", look)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a: (str(tmp_path / "saved.zip"), ""))
    path = dialog.create()
    with zipfile.ZipFile(path) as z:
        assert {n: z.read(n).decode().replace("\r\n", "\n") for n in z.namelist()} == shown
    assert dialog.opened and "log=" in dialog.opened[0]


def test_nothing_is_written_or_sent_when_the_preview_is_cancelled(dialog, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(problem_report, "run_dialog", lambda _preview: 0)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a: pytest.fail("must not ask for a file"))
    assert dialog.create() is None and not dialog.opened and dialog.report_path is None


def test_leaving_out_the_issue_text_keeps_it_from_github(dialog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def without_issue(preview) -> int:
        preview.files.findItems("issue.md", Qt.MatchFlag.MatchExactly)[0].setCheckState(Qt.CheckState.Unchecked)
        return 1

    monkeypatch.setattr(problem_report, "run_dialog", without_issue)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a: (str(tmp_path / "saved.zip"), ""))
    dialog.create()
    assert dialog.opened == [report.ISSUES_URL]
