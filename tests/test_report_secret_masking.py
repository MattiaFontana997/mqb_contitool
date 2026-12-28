"""The problem report hides vehicle keys whatever language, label or wording surrounds them (synthetic data only)."""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import zipfile
from pathlib import Path

import pytest
from test_fpke import build_synthetic_extra_area, build_synthetic_fpke_dflash
from test_kombi import _build_synthetic_kombi_records

from contitool import report
from contitool.core.fpke import analyze_fpke_dflash, analyze_fpke_extra_area, format_fpke_report
from contitool.core.kombi import analyze_kombi_dflash, build_kombi_eel_dflash, format_kombi_report
from contitool.i18n import get_lang, set_lang, tr

KEY = "0F1E2D3C4B5A69788796A5B4C3D2E1F0"
SEED10 = "A1B2C3D4E5F60718293A"
SHA = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
LANGS = ("ru", "en", "it", "tr", "zh")


@pytest.fixture(params=LANGS)
def lang(request):
    before = get_lang()
    set_lang(request.param)
    yield request.param
    set_lang(before)


def _secrets(info: dict) -> set[str]:
    cp, slots, immo = info["component_protection_state"], info["slot_secrets"], info["immo_config"]
    values = [item["hex"] for item in info["items"]]
    values += [cp.get("prng_0"), cp.get("record_2_first_10"), info.get("fd11_identifier")]
    values += [slots.get("S0"), slots.get("S1"), immo.get("k_ffb_hex")]
    return {v.lower() for v in values if v}


def _reports() -> list[tuple[str, dict, set[str]]]:
    fpke = analyze_fpke_dflash(build_synthetic_fpke_dflash())
    kombi = analyze_kombi_dflash(build_kombi_eel_dflash(_build_synthetic_kombi_records()))
    out = []
    for info, formatter in ((fpke, format_fpke_report), (kombi, format_kombi_report)):
        # The builders leave some fields erased or absent; every secret line must be in the text under test.
        info["slot_secrets"].update(S0=KEY.lower(), S1=KEY[::-1].lower(), A_crc32_le="1a2b3c4d", B_crc32_le="5e6f7a8b")
        info["immo_config"]["k_ffb_hex"] = "5A" * 15 + "C3"
        info["metadata"]["coding_hex"] = "05A50A186B8400080188720B1001000000000000"
        info["component_protection_state"].update(prng_0="3c" * 15 + "a5", record_2_first_10=SEED10.lower())
        extra = {}
        secrets = _secrets(info)
        if formatter is format_fpke_report:
            extra["extra_info"] = analyze_fpke_extra_area(build_synthetic_extra_area())
            extra["bolo_info"] = {"fbl_aes_key_hex": "77" * 15 + "E1"}
            secrets |= {extra["extra_info"]["idcode_spaced"].lower(), "77" * 15 + "e1"}
        out.append((formatter(dflash_info=info, **extra), info, secrets))
    return out


def test_cluster_reports_lose_every_key_and_keep_the_rest(lang) -> None:
    for text, info, secrets in _reports():
        assert len(secrets) >= 12
        assert all(s in text.lower() for s in secrets)  # otherwise the test proves nothing
        masked = report.mask_ids(text)
        assert not [s for s in secrets if s in masked.lower()]
        assert not re.search(r"(?<![0-9a-fA-F])[0-9a-fA-F]{32}(?![0-9a-fA-F])", masked)
        assert masked.count("\n") == text.count("\n")
        meta = info["metadata"]
        for kept in (info["sha256"], meta["part_number"], meta["coding_hex"], "1A2B3C4D / 5E6F7A8B"):
            assert kept in masked, kept
        for line in masked.splitlines():
            if "S0 / S1" in line:
                assert line.count("[REDACTED]") == 2


def test_elv_log_lines_are_masked_in_issue_url_and_zip(lang, tmp_path: Path) -> None:
    lines = [
        tr("can.elv.cs_recovered_verified", elv_cs=KEY),
        tr("can.elv.applied_pflash_explicit_seed10_seed10_hex", seed10_hex=SEED10, crc_valid_count=8, crc_total_count=8),
        tr("can.elv.non_default_uniform_seed10_seed10_hex_auto", seed10_hex=SEED10, crc_valid_count=8, crc_total_count=8),
        tr("can.fpke.extra_area_read_verified_idcode_idcode_spaced", idcode_spaced=bytes.fromhex(KEY).hex(" "),
           idst_before="00000001", idst_after="00000000"),
    ]
    log = "\n".join(lines) + "\n"
    failure = report.Failure("ELV", lines[0], "Traceback\n" + log, time.time())
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(report.issue_url(failure, {"OS": "x"}, log)).query)
    texts = [report.issue_body(failure, {"OS": "x"}, log), *(v for values in query.values() for v in values)]
    archive = report.build_report_zip(tmp_path / "r.zip", failure, {}, log, tmp_path / "runs", driver_dirs=[])
    with zipfile.ZipFile(archive) as z:
        texts += [z.read(n).decode() for n in z.namelist()]
    for text in texts:
        flat = text.replace(" ", "").upper()
        assert KEY[:8] not in flat and SEED10[:8] not in flat
    assert "02F9" in query["log"][0] and "8/8" in query["log"][0] and "00000001" in query["log"][0]


@pytest.mark.parametrize("text", [
    f"wording nobody listed {KEY}, more",
    f"密钥{KEY}。",
    f"ключ:{KEY.lower()};",
    f"0x{KEY}",
    f"backup_{KEY}.txt",
    f"(2E 00BE {bytes.fromhex(KEY).hex(' ')})",
    f"x = {bytes.fromhex(KEY).hex('-')}",
    f"x = {bytes.fromhex(KEY).hex(':')}",
])
def test_key_is_recognized_by_its_shape(text: str) -> None:
    masked = report.mask_ids(text)
    assert "[REDACTED]" in masked and KEY[:4].lower() not in re.sub(r"[ :\-]", "", masked).lower()


def test_json_values_of_component_protection_are_masked() -> None:
    masked = report.mask_ids(json.dumps({"prng_0": KEY, "record_2_first_10": SEED10, "fbl_aes_key_hex": KEY}))
    assert set(json.loads(masked).values()) == {"[REDACTED]"}


@pytest.mark.parametrize("text", [
    f"SHA-256 : {SHA}",
    f"FD11 dump read, SHA-256: {SHA}",
    json.dumps({"note": "FD11", "sha256": SHA}),
    f"sha1 {SHA[:40]}, SHA-256: {SHA[:16]}…, CRC-32 0x1A2B3C4D / 5E6F7A8B",
    "3Q0907530AR SW 0310, 0xFF200000..0xFF20FFFF, 0x6F1",
    "rx 00 00 07 7E 03 7F 22 31 AA AA",  # driver log: CAN ID with a 6-byte frame, 10 bytes in all
    "tx 000007100322F1905555",
    "rx 00 00 07 7E 10 14 62 F1 90 33 51 30",
    "coding 05A50A186B8400080188720B1001000000000000",
    json.dumps({"id": "0x714", "dlc": 23, "data": KEY.lower()}),  # can.jsonl keeps the first 16 bytes of a UDS message
    json.dumps({"id": "0x714", "len": 16, "data": KEY.lower()}, separators=(",", ":")),
])
def test_diagnostic_values_stay_readable(text: str) -> None:
    assert report.mask_ids(text) == text
