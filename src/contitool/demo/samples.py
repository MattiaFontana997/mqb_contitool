"""The made-up control units of `examples/`, and how to recognise their files in the real program."""

from __future__ import annotations

import copy
import functools
import json
from pathlib import Path
import shutil
import sys
from typing import Any

from contitool.i18n import tr

MARK = b"DEMO-NOT-REAL"
KINDS = ("j533", "fpke", "kombi", "bcm", "mrr", "ars4b", "elv")
_MARK_SEARCH_LIMIT = 8 * 1024 * 1024


class DemoSampleRefused(ValueError):
    """A file of the demo was given to the real program."""


def source_folder() -> Path:
    """`examples/` of the source tree, or its copy inside the packaged program."""
    bundled = getattr(sys, "_MEIPASS", None)
    folder = Path(bundled) if bundled else Path(__file__).resolve().parents[3]
    folder /= "examples"
    if not (folder / "j533" / "unit.json").is_file():
        raise FileNotFoundError(tr("demo.samples.missing", folder=folder))
    return folder


@functools.cache
def _json(name: str) -> Any:
    return json.loads((source_folder() / name).read_text(encoding="utf-8"))


def unit(kind: str) -> dict[str, Any]:
    return _json(f"{kind}/unit.json")


def unit_by_request_id(tx_id: int) -> dict[str, Any] | None:
    return next((unit(kind) for kind in KINDS if unit(kind)["tx_id"] == tx_id), None)


def result(kind: str, name: str) -> Any:
    """What the engine would return for `name`, with its texts in the current language."""
    return localized(copy.deepcopy(_json(f"{kind}/results.json")[name]))


def has_result(kind: str, name: str) -> bool:
    return name in _json(f"{kind}/results.json")


def localized(value: Any) -> Any:
    if isinstance(value, list):
        return [localized(v) for v in value]
    if not isinstance(value, dict):
        return value
    if "$tr" in value:
        return tr(value["$tr"], **{k: localized(v) for k, v in value.get("fields", {}).items()})
    fields = {k: localized(v) for k, v in value.items() if k != "__dc__"}
    if "__dc__" in value:  # one of the engine's own record types
        from contitool.can import diag_filter

        return getattr(diag_filter, value["__dc__"])(**fields)
    return fields


@functools.cache
def codeflash() -> bytes:
    """The gateway CodeFlash of the demo, put together from the few fields the program reads. It is not firmware."""
    data = _json("j533/codeflash_fields.json")
    image = bytearray(b"\xff" * data["size"])
    for field in data["fields"]:
        at, content = int(field["offset"], 16), bytes.fromhex(field["hex"])
        image[at : at + len(content)] = content
    return bytes(image)


_FILES = {
    "j533": {"Dflash": "Dflash.bin", "Uflash": "Uflash.bin", "Eeprom": "Eeprom.bin", "Opbt": "Opbt.bin"},
    "fpke": {"Dflash": "Dflash.bin", "ExtraArea": "ExtraArea.bin"},
    "kombi": {"Dflash": "Dflash.bin"},
    "bcm": {
        "bcm_keys": "bcm_keys.json", "bcm_nvm": "bcm_nvm_backup.json",
        "bcm_nvm_l": "bcm_nvm_logical.bin", "bcm_nvm_p": "bcm_nvm_logical.bin",
    },
    "mrr": {"Dflash": "Dflash.bin"},
    "ars4b": {"dflash": "ars4b_dflash.bin"},
    "elv": {"dflash": "elv_dflash_32k.bin"},
}


def content(kind: str, file_name: str) -> bytes:
    """What the demo puts into a file that an operation on `kind` would have written."""
    if kind == "j533" and file_name.startswith("Cflash"):
        return codeflash()
    suffix = Path(file_name).suffix.lower()
    for stem, source in _FILES[kind].items():
        if file_name.lower().startswith(stem.lower()) or (kind == "elv" and suffix == ".bin"):
            if Path(source).suffix == suffix:
                return (source_folder() / kind / source).read_bytes()
    if suffix == ".json":
        return json.dumps({"demo": MARK.decode(), "ecu_kind": kind, "unit": unit(kind)["ident"]}, indent=1).encode()
    if suffix in (".txt", ".log", ".jsonl"):
        return f"{MARK.decode()}: ContiTool demo, {kind}, {file_name}\n".encode()
    return MARK + b"\xff" * (256 - len(MARK))


def copy_to(folder: Path) -> Path:
    """A working copy for the demo, so that exploring it never changes the program's own samples."""
    target = folder / "examples"
    shutil.copytree(source_folder(), target, dirs_exist_ok=True)
    for name in ("Cflash.bin",):
        (target / "j533" / name).write_bytes(codeflash())
    return target


def found_unit(kind: str, *, via_gateway: bool = False) -> Any:
    """The unit as a bus scan lists it. The engine only judges its identification here, it opens nothing."""
    from contitool.can import ecus

    ident = [dict(item) for item in unit(kind)["ident"]]
    spec = ecus.ECU_SPEC_BY_KIND[kind]
    if kind == "j533":
        return ecus.DiscoveredEcu(
            kind=kind, diag_addr=spec.diag_addr, uds_tx_id=spec.uds_tx_id, uds_rx_id=spec.uds_rx_id, ident=ident,
            capabilities=("uds", "memory", "zdc", "eeprom"),
        )
    return ecus._build_slave_ecu(
        spec, ident, via_gateway=via_gateway, gateway_bridge_capable=True, interface="slcan", bus_injected=True,
        in_fbl=False,
    )


def is_sample(data: bytes) -> bool:
    return MARK in data


def is_sample_path(path: Path) -> bool:
    """Whether a file, or any file directly in a folder, is one of the demo."""
    try:
        files = [f for f in path.iterdir() if f.is_file()] if path.is_dir() else [path]
        return any(f.stat().st_size <= _MARK_SEARCH_LIMIT and is_sample(f.read_bytes()) for f in files)
    except OSError:
        return False  # the caller opens the file next and reports what is wrong with it


def refuse_outside_demo(*paths: Path | str) -> None:
    """Keep made-up data out of the real program, where it could be written to a control unit."""
    from contitool import demo

    if demo.is_active():
        return
    for path in paths:
        if is_sample_path(Path(path)):
            raise DemoSampleRefused(tr("demo.samples.refused", name=Path(path).name))
