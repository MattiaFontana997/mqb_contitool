#!/usr/bin/env python3
"""Write the made-up data files of `examples/`: dumps, identifications, datasets and logs of units that do not exist.

`results.json` files are kept by hand: they are the answers the demo shows, in the shape the diagnostic engine returns.
Every key is the text "DEMO-...", every file carries `DEMO-NOT-REAL`, and there is no firmware: the gateway CodeFlash is
only a list of the few fields the program reads, put together by the demo at run time.

    python scripts/build_examples.py            # write
    python scripts/build_examples.py --check    # tell whether the files are what this script writes
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import struct
import sys
from typing import Any
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
OUT = ROOT / "examples"

MARK = b"DEMO-NOT-REAL"
VIN = "WVWZZZAUZNW000001"
FAZIT = "TST-DEM01.01.2400000001"
LABELS = {
    "F187": ("Номер детали", "Part number"),
    "F189": ("Версия ПО", "Software version"),
    "F191": ("Номер оборудования", "Hardware number"),
    "F1A3": ("Версия оборудования", "Hardware version"),
    "F197": ("Имя системы", "System name"),
    "F17C": ("FAZIT", "FAZIT"),
    "F190": ("VIN", "VIN"),
    "F19E": ("ODX", "ODX"),
}


def key(name: str) -> bytes:
    """16 bytes that nobody can take for a real key."""
    return f"DEMO-{name}".encode("ascii").ljust(16, b"*")[:16]


def unit(kind: str, addr: str, tx: int, rx: int, part: str, sw: str, hw: str, hw_ver: str, name: str, odx: str,
         dtcs: list[tuple[int, int]]) -> dict[str, Any]:
    values = {"F187": part, "F189": sw, "F191": hw, "F1A3": hw_ver, "F197": f"DEMO {name}", "F17C": FAZIT,
              "F190": VIN, "F19E": odx}
    return {
        "demo": True,
        "kind": kind,
        "address": addr,
        "tx_id": tx,
        "rx_id": rx,
        "ident": [{"did": d, "label_ru": LABELS[d][0], "label_en": LABELS[d][1], "value": v} for d, v in values.items()],
        "dtcs": [{"code": f"{code:06X}", "status": status} for code, status in dtcs],
    }


UNITS = {
    "j533": unit("j533", "19", 0x710, 0x77A, "3Q0907530AR", "5504", "3Q0907530AR", "527", "GW MQB High",
                 "EV_GatewConti", [(0x000401, 0x09), (0xC14600, 0x08)]),
    "fpke": unit("fpke", "17", 0x714, 0x77E, "83A920700E", "0295", "83A920700E", "H08", "Kombi FPK",
                 "EV_DashBoardFPKContiAU49X", [(0x844000, 0x09), (0xC15100, 0x08)]),
    "kombi": unit("kombi", "17", 0x714, 0x77E, "5NA920740B", "0310", "5NA920740B", "H06", "KOMBI",
                  "EV_DashBoardVDDMQBAB", [(0xC10000, 0x08)]),
    "bcm": unit("bcm", "09", 0x70E, 0x778, "5Q0937084EA", "0511", "5Q0937084EA", "H34", "BCM MQBAB H",
                "EV_BCMMQB", [(0xEA6400, 0x09), (0x001A0A, 0x09), (0x000A02, 0x08)]),
    "mrr": unit("mrr", "13", 0x757, 0x7C1, "3QF907561D", "0682", "3QF907561A", "H10", "MRRevo14F",
                "EV_ACCBOSCHVW416", [(0xD01100, 0x08)]),
    "ars4b": unit("ars4b", "13", 0x757, 0x7C1, "2Q0907572M", "0233", "2Q0907572B", "H02", "ACCCONTIMQB",
                  "EV_ACCMRRCONTIVW376", [(0xD01100, 0x09)]),
    "elv": unit("elv", "2B", 0x731, 0x79B, "3Q0905861", "0032", "3Q0905861", "H05", "ELV-MQBB",
                "EV_ELVMarquMQBB", [(0x100100, 0x09), (0xC14000, 0x08)]),
}


def put_mark(data: bytes, offset: int) -> bytes:
    if data[offset : offset + len(MARK)] != b"\xff" * len(MARK):
        raise SystemExit(f"no free space for the demo mark at {offset:#x}")
    return data[:offset] + MARK + data[offset + len(MARK) :]


def gateway() -> dict[str, bytes]:
    import conftest
    import test_eeprom_opbt as eeprom_builder

    from contitool.core.hw_extra import crc16_ccitt_false
    from contitool.core.patcher import apply_dflash_swap_fecs
    from contitool.core.zdc import apply_odis_zdc_file, build_odis_zdc_file, parse_odis_zdc_blocks, populated_zdc_blocks

    cflash = bytearray(conftest.make_synthetic_cflash())
    cflash[0xA240:0xA257] = FAZIT.encode("ascii")
    cflash[0xAB00:0xAB10] = b"DEMO-NOT-REAL-ID"
    fields = [(m.start(), m.group()) for m in re.finditer(rb"(?:(?!\xff{16}).)+", bytes(cflash), re.S)]
    sparse = {
        "demo": True,
        "note": "The fields ContiTool reads from a CodeFlash, everything else erased. This is not firmware.",
        "size": len(cflash),
        "fields": [{"offset": f"0x{at:06X}", "hex": data.hex()} for at, data in fields],
    }

    dflash = bytearray(conftest.make_synthetic_dflash())
    dflash = bytearray(apply_dflash_swap_fecs(bytes(dflash), enable_fecs=[0x10000200, 0x10000400], timestamp_unix=1_700_000_000)[0])
    dataset = zdc_dataset(bytes(dflash))
    dump = put_mark(dataset, len(dataset) - 0x20)

    eeprom = bytearray(eeprom_builder.make_synthetic_eeprom())
    vin = VIN.encode("ascii")
    eeprom[0x460:0x460 + 6 + 17] = struct.pack("<HHH", 0x440, 17, crc16_ccitt_false(vin)) + vin

    files = {
        "j533/codeflash_fields.json": dump_json(sparse),
        "j533/Dflash.bin": dump,
        "j533/Uflash.bin": put_mark(conftest.make_synthetic_uflash(), 0x7F00),
        "j533/Eeprom.bin": put_mark(bytes(eeprom), 0x1F80),
        "j533/Opbt.bin": eeprom_builder.make_synthetic_opbt36(),
    }
    for idx in populated_zdc_blocks(dump):
        xml = build_odis_zdc_file(dump, idx).replace(b"?>", b"?>\n<!-- " + MARK + b": synthetic dataset -->", 1)
        block = parse_odis_zdc_blocks(xml)[0]
        apply_odis_zdc_file(dump, block)  # the file must be accepted by the import
        files[f"datasets/zdc_block_{idx:02d}_demo.xml"] = xml
    return files


def zdc_dataset(dflash: bytes) -> bytes:
    """The program's own dataset templates under a dataset number that does not exist."""
    from contitool.core.zdc import apply_fpa_dataset, apply_zdc_passport, build_fpa_preset_block, inject_bem_preset, inject_mke_preset

    dflash = apply_zdc_passport(dflash, dataset_pn="DEMO0000000", dataset_ver="0001", equip="DEMO")
    dflash = apply_fpa_dataset(inject_mke_preset(dflash), build_fpa_preset_block("fwd_dcc"))
    return inject_bem_preset(dflash)


def fpke() -> dict[str, bytes]:
    import test_fpke as builder

    dflash = builder.build_synthetic_fpke_dflash()
    extra = bytearray(builder.build_synthetic_extra_area())
    extra[0x50:0x60] = b"DEMO-NOT-REAL-ID"
    return {"fpke/Dflash.bin": put_mark(dflash, 0xFF00), "fpke/ExtraArea.bin": bytes(extra)}


def kombi() -> dict[str, bytes]:
    from test_kombi import _build_synthetic_kombi_records

    from contitool.core.kombi import build_kombi_eel_dflash

    records = _build_synthetic_kombi_records(
        vin=VIN, sl6_key=key("SL6"), sl7_key=key("SL7"), cs_kc=key("NOT-REAL"), ika=key("IKA"), gfa=key("GFA"),
        fd11_id=key("FD11")[:15], odometer_km=12345 * 2,
    )
    for ident, at in ((0x0069, 0x02), (0x0069, 0x12)):  # S0 / S1
        record = bytearray(records[ident])
        record[at : at + 16] = key(f"S{at >> 4}")
        records[ident] = bytes(record)
    return {"kombi/Dflash.bin": put_mark(build_kombi_eel_dflash(records), 0xFF00)}


def bcm() -> dict[str, bytes]:
    from contitool.core.bcm_transfer import backup_document

    def document(unit: str, passport: dict[str, str], blocks: dict[int, bytes]) -> dict[str, Any]:
        """A backup of one made-up unit. The second unit is there to be compared with the first."""
        mark = {"demo": MARK.decode(), "ecu_kind": "bcm", "operation": "read_nvm_backup", "unit": unit}
        return {**mark, **backup_document(passport, "ea_0511", blocks)}

    blocks = {n: key(f"NVM-{n:02X}") + MARK for n in (0x05, 0x10, 0x11, 0x20, 0x30, 0x2B, 0x31, 0x66, 0xA1, 0xA2, 0xA3)}
    blocks[0x1C] = bytes([0x06, 0, 0, 0, 0, 0, 0])
    other = {**blocks, 0x05: MARK, 0x20: MARK, 0xA1: key("NVM-B-A1") + MARK, 0xA3: MARK}
    del other[0x30]
    ident = {"part_number": "5Q0937084EA", "hw_part_number": "5Q0937084", "hw_version": "H10", "sw_version": "0511",
             "asam_odx": "EV_BCMMQB"}
    backup = document("A", {**ident, "fazit": FAZIT, "vin": VIN, "coding_hex": "000102030405060708090A0B"}, blocks)
    replacement = document("B", {**ident, "fazit": FAZIT[:-1] + "9", "coding_hex": "000102030405060708090AFF"}, other)
    tlv = b"".join(bytes([n]) + len(data).to_bytes(2, "big") + data for n, data in sorted(blocks.items()))
    keys = {"demo": MARK.decode(), "ecu_kind": "bcm", "passport": backup["passport"], "ika_hex": key("IKA").hex(),
            "gfa_working_hex": key("GFA").hex(), "k_ffb_hex": key("KFFB").hex()}
    return {"bcm/bcm_nvm_backup.json": dump_json(backup), "bcm/bcm_nvm_backup_B.json": dump_json(replacement),
            "bcm/bcm_nvm_logical.bin": tlv, "bcm/bcm_keys.json": dump_json(keys)}


def radars() -> dict[str, bytes]:
    from test_mrr import _build_synthetic_mrr_dflash

    mrr = _build_synthetic_mrr_dflash(ika=key("IKA"), gfa=key("GFA"), prng_seed=key("SEED"), ecu_boot_sum=key("BOOTSUM"))
    ars = bytearray(b"\xff" * 0x8000)
    ars[:8] = b"GRMSTRM\x00"
    ars[0x40:0x46] = b"ARS410"
    return {"mrr/Dflash.bin": put_mark(mrr, 0x9000), "ars4b/ars4b_dflash.bin": put_mark(bytes(ars), 0x100)}


def elv() -> dict[str, bytes]:
    from test_elv import make_synth_elv_dflash

    dump = make_synth_elv_dflash(vin=VIN, k5_hex=key("K5").hex(), fazit=FAZIT)
    return {"elv/elv_dflash_32k.bin": put_mark(dump, 0x1000)}


def reports() -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    text = [
        "ContiTool - DEMO",
        f"{MARK.decode()}: made-up log, no control unit took part in it",
        "",
    ]
    trace, clock = [], 0.0
    for name, data in UNITS.items():
        dtcs = {"demo": MARK.decode(), "unit": name, "address": data["address"], "dtcs": data["dtcs"]}
        files[f"reports/dtc_{name}.json"] = dump_json(dtcs)
        text.append(f"[{name}] {data['ident'][0]['value']} SW {data['ident'][1]['value']}: {len(data['dtcs'])} DTC")
        for direction, arb, payload in (("tx", data["tx_id"], "0322F187AAAAAAAA"), ("rx", data["rx_id"], "100E62F187334451")):
            clock = round(clock + 0.004, 3)
            trace.append(json.dumps({"t": clock, "dir": direction, "id": f"0x{arb:X}", "data": payload, "demo": True}))
    return {
        **files,
        "reports/session.log": ("\n".join(text) + "\n").encode("utf-8"),
        "reports/can_trace.jsonl": ("\n".join(trace) + "\n").encode("utf-8"),
    }


def dump_json(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def build() -> dict[str, bytes]:
    files: dict[str, bytes] = {f"{name}/unit.json": dump_json(data) for name, data in UNITS.items()}
    for part in (gateway, fpke, kombi, bcm, radars, elv, reports):
        files.update(part())
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="write nothing, fail when a file differs")
    check = parser.parse_args().check
    differing = []
    for name, data in build().items():
        path = OUT / name
        old = path.read_bytes() if path.is_file() else None
        if old == data or old and path.suffix != ".bin" and old.replace(b"\r\n", b"\n") == data.replace(b"\r\n", b"\n"):
            continue
        differing.append(name)
        if not check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    print("\n".join(differing) or "examples are up to date")
    return 1 if check and differing else 0


if __name__ == "__main__":
    raise SystemExit(main())
