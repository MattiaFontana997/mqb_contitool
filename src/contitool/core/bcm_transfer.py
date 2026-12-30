"""09 BCM backups: integrity, compatibility of two units and what may be carried from one to the other. Offline only.

A block is restored because it is listed as harmless, never because nobody listed it as harmful: of the blocks a BCM
returns only some are documented. Keys, remotes, radio setup and Component Protection state are not configuration.
They belong to one unit and one vehicle and are set by an authorized adaptation, so no value of them is ever shown.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from contitool.core.bcm import (
    BCM_B2000_MONITORED_NVM_IDS,
    BCM_DATASET_NVM_IDS,
    BCM_FREQUENCIES,
    BCM_NVM_CP_MISMATCH_ID,
    BCM_NVM_FFB_PROTECTED_IDS,
    BCM_NVM_RF_ADAPT_ID,
    bcm_detect_profile,
    bcm_manufacturer,
    bcm_parse_nvm_backup_payload,
)
from contitool.i18n import tr

BCM_NVM_IKA_ID = 0x69  # personalized IKA on SW 0112 / 0137 / 0173 / 0175; treated as a key on every version
BCM_DATASET_IDS: frozenset[int] = frozenset(BCM_DATASET_NVM_IDS)
BCM_MONITORED_IDS: frozenset[int] = frozenset(BCM_B2000_MONITORED_NVM_IDS)
BCM_CP_IDS: frozenset[int] = frozenset({BCM_NVM_CP_MISMATCH_ID, BCM_NVM_IKA_ID})
BCM_ADAPTATION_IDS: frozenset[int] = BCM_NVM_FFB_PROTECTED_IDS | BCM_CP_IDS | {BCM_NVM_RF_ADAPT_ID}

TRANSFERABLE, INCOMPATIBLE, UNKNOWN, AUTHORIZED = "transferable", "incompatible", "unknown", "authorized"
CATEGORIES = (TRANSFERABLE, INCOMPATIBLE, UNKNOWN, AUTHORIZED)

# The two files that one backup consists of.
_PAIRS = {"bcm_nvm_logical.bin": "bcm_nvm_backup.json", "bcm_nvm_backup.json": "bcm_nvm_logical.bin"}


class BcmBackupError(ValueError):
    """The file is damaged, contradicts itself or is not a BCM backup."""


class BcmRestoreRefused(RuntimeError):
    """The backup must not be written to this unit. Raised before anything is written."""


# ────────────────────────────── backup files ──────────────────────────────


@dataclass(frozen=True)
class BcmBackup:
    blocks: dict[int, bytes]
    passport: dict[str, Any] = field(default_factory=dict)
    verified: bool = False  # a checksum, or the second file of the backup, confirms the content
    name: str = ""

    @property
    def frequency(self) -> int | None:
        raw = self.blocks.get(BCM_NVM_RF_ADAPT_ID)
        return (raw[0] >> 1) & 0x03 if raw else None


def _digest(passport: Any, profile_id: Any, blocks: Any) -> str:
    content = {"passport": passport, "profile_id": profile_id, "nvm_blocks": blocks}
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def backup_document(passport: dict[str, Any], profile_id: Any, blocks: dict[int, bytes]) -> dict[str, Any]:
    """The JSON file of a backup. The checksum finds damage; it does not prove who made the file."""
    hex_blocks = {f"0x{nid:02X}": pay.hex() for nid, pay in sorted(blocks.items())}
    return {
        "passport": passport,
        "profile_id": profile_id,
        "nvm_block_count": len(hex_blocks),
        "nvm_total_bytes": sum(map(len, blocks.values())),
        "nvm_blocks": hex_blocks,
        "integrity": {"algorithm": "sha256", "digest": _digest(passport, profile_id, hex_blocks)},
    }


def _damaged(reason: str) -> BcmBackupError:
    return BcmBackupError(tr("core.bcm_transfer.backup_damaged", reason=reason))


def _load_document(document: dict[str, Any]) -> BcmBackup:
    try:
        blocks = bcm_parse_nvm_backup_payload(document)
    except (ValueError, TypeError) as exc:
        raise _damaged(str(exc)) from exc
    raw = document.get("nvm_blocks", document)
    passport = document.get("passport")
    passport = dict(passport) if isinstance(passport, dict) else {}
    integrity = document.get("integrity")
    if integrity is not None:
        if (
            not isinstance(integrity, dict)
            or integrity.get("algorithm") != "sha256"
            or integrity.get("digest") != _digest(document.get("passport"), document.get("profile_id"), raw)
        ):
            raise _damaged("SHA-256")
    if "nvm_blocks" in document:
        sizes = [len("".join(str(value).split()).removeprefix("0x")) // 2 for value in raw.values()]
        for name, actual in (("nvm_block_count", len(sizes)), ("nvm_total_bytes", sum(sizes))):
            if name in document and document[name] != actual:
                raise _damaged(f"{name}: {document[name]} != {actual}")
    return BcmBackup(blocks, passport, integrity is not None)


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("duplicate JSON key")
    return out


def _load_raw(raw: bytes) -> BcmBackup:
    if raw.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"{"):
        try:
            document = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_keys)
        except ValueError as exc:
            raise _damaged(str(exc)) from exc
        return _load_document(document)
    try:
        return BcmBackup(bcm_parse_nvm_backup_payload(raw))
    except ValueError as exc:
        raise _damaged(str(exc)) from exc


def load_backup(source: Path | bytes | bytearray | str | dict[str, Any]) -> BcmBackup:
    """Read and check a backup. A .bin has no identity of its own: it is taken from the JSON saved next to it."""
    if isinstance(source, dict):
        return _load_document(source)
    if isinstance(source, str):
        return _load_raw(source.encode("utf-8"))
    if not isinstance(source, Path):
        return _load_raw(bytes(source))
    own = _load_raw(source.read_bytes())
    other_name = _PAIRS.get(source.name)
    if other_name is None and source.stem in ("bcm_nvm_pre_write", "bcm_nvm_pre_repair"):
        other_name = source.stem + (".json" if source.suffix == ".bin" else ".bin")
    pair = source.with_name(other_name) if other_name else None
    if pair is None or not pair.is_file():
        return BcmBackup(own.blocks, own.passport, own.verified, source.name)
    other = _load_raw(pair.read_bytes())
    if other.blocks != own.blocks:
        raise _damaged(tr("core.bcm_transfer.pair_differs", name=pair.name))
    return BcmBackup(own.blocks, own.passport or other.passport, True, source.name)


# ────────────────────────────── two units ──────────────────────────────


@dataclass(frozen=True)
class Check:
    name: str
    a: str
    b: str
    state: str  # "ok", "different" or "unknown"
    blocking: bool  # nothing is transferable when it is set


def _text(passport: dict[str, Any], name: str) -> str:
    value = "".join(str(passport.get(name) or "").split()).upper()
    return "" if value in ("-", "—") else value


def _coding(passport: dict[str, Any]) -> str:
    return _text(passport, "coding_hex")


def same_unit(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return bool(_text(a, "fazit")) and _text(a, "fazit") == _text(b, "fazit")


def frequency_label(code: int | None) -> str:
    return "" if code is None else BCM_FREQUENCIES.get(code, f"0x{code:02X}")


def compatibility(a: dict[str, Any], b: dict[str, Any], freq_a: int | None, freq_b: int | None) -> list[Check]:
    """Hardware, software, maker and radio of both units. What cannot be confirmed counts as not compatible."""

    def compare(name: str, left: str, right: str, *, unknown_blocks: bool = True, difference_blocks: bool = True) -> Check:
        if not left or not right:
            return Check(name, left, right, "unknown", unknown_blocks)
        if left != right:
            return Check(name, left, right, "different", difference_blocks)
        return Check(name, left, right, "ok", False)

    maker_a, maker_b = bcm_manufacturer(a), bcm_manufacturer(b)
    maker = compare("manufacturer", *("" if m == "unknown" else m for m in (maker_a, maker_b)))
    if maker.state == "ok" and maker_a != "continental":
        maker = Check("manufacturer", maker_a, maker_b, "different", True)
    checks = [
        maker,
        compare("part_number", _text(a, "part_number"), _text(b, "part_number")),
        compare("hw_part_number", _text(a, "hw_part_number"), _text(b, "hw_part_number")),
        compare("hw_version", _text(a, "hw_version"), _text(b, "hw_version"), unknown_blocks=False, difference_blocks=False),
        compare("sw_version", _text(a, "sw_version"), _text(b, "sw_version")),
        compare("frequency", frequency_label(freq_a), frequency_label(freq_b), unknown_blocks=False),
    ]
    labels = [str(p["label"]) if p["matched"] else "" for p in map(bcm_detect_profile, (a, b))]
    checks.append(compare("profile", *labels))
    return checks


@dataclass(frozen=True)
class Item:
    key: str  # "coding", "cp", "ffb", "radio" or a block such as "0xA1"
    category: str
    reason: str
    size_a: int | None = None
    size_b: int | None = None
    same: bool | None = None  # None: not compared, e.g. because the content is a secret


@dataclass(frozen=True)
class Comparison:
    checks: list[Check]
    items: list[Item]
    same_unit: bool

    @property
    def compatible(self) -> bool:
        return not any(check.blocking for check in self.checks)

    def count(self, category: str) -> int:
        return sum(item.category == category for item in self.items)


def compare_units(a: BcmBackup, b: BcmBackup) -> Comparison:
    """Sort everything known about A and B by whether it may be carried from A to B. Never returns key material."""
    checks = compatibility(a.passport, b.passport, a.frequency, b.frequency)
    fits = not any(check.blocking for check in checks)
    radio_differs = any(check.name == "frequency" and check.state == "different" for check in checks)

    def config(key: str, left: bytes | None, right: bytes | None, ready: str) -> Item:
        sizes = (None if left is None else len(left), None if right is None else len(right))
        same = None if left is None or right is None else left == right
        if not fits:
            return Item(key, INCOMPATIBLE, "unit", *sizes, same)
        if left is None or right is None:
            return Item(key, INCOMPATIBLE, "missing_a" if left is None else "missing_b", *sizes, same)
        if sizes[0] != sizes[1]:
            return Item(key, INCOMPATIBLE, "length", *sizes, same)
        return Item(key, TRANSFERABLE, "identical" if same else ready, *sizes, same)

    items: list[Item] = []
    try:
        coding_a, coding_b = (bytes.fromhex(_coding(p)) or None for p in (a.passport, b.passport))
    except ValueError:
        coding_a = coding_b = None
    if coding_a is None or coding_b is None:
        items.append(Item("coding", UNKNOWN, "coding_missing", *(c and len(c) for c in (coding_a, coding_b))))
    else:
        items.append(config("coding", coding_a, coding_b, "coding"))

    for nid in sorted(set(a.blocks) | set(b.blocks)):
        if nid in BCM_ADAPTATION_IDS:
            continue
        key, left, right = f"0x{nid:02X}", a.blocks.get(nid), b.blocks.get(nid)
        if nid in BCM_DATASET_IDS:
            items.append(config(key, left, right, "dataset"))
            continue
        sizes = (None if left is None else len(left), None if right is None else len(right))
        same = None if left is None or right is None else left == right
        items.append(Item(key, UNKNOWN, "monitored" if nid in BCM_MONITORED_IDS else "undocumented", *sizes, same))

    items.append(Item("cp", AUTHORIZED, "cp"))
    for key, reason in (("ffb", "ffb"), ("radio", "radio")):
        items.append(Item(key, INCOMPATIBLE, "frequency") if radio_differs else Item(key, AUTHORIZED, reason))
    return Comparison(checks, items, same_unit(a.passport, b.passport))


# ────────────────────────────── restoring ──────────────────────────────


def check_name(name: str) -> str:
    return tr(f"core.bcm_transfer.check.{name}")


def describe(check: Check) -> str:
    """One line for a message, e.g. "Software: 0511 → 0273"."""
    return f"{check_name(check.name)}: {check.a or '?'} → {check.b or '?'}"


def restore_plan(backup: BcmBackup, *, include_monitored: bool = False, accept_unverified: bool = False) -> dict[int, bytes]:
    """The blocks of a backup that a restore may write, judged by the file alone."""
    if not backup.verified and not accept_unverified:
        raise BcmRestoreRefused(tr("core.bcm_transfer.integrity_unconfirmed"))
    allowed = BCM_DATASET_IDS | (BCM_MONITORED_IDS if include_monitored else frozenset())
    plan = {nid: pay for nid, pay in sorted(backup.blocks.items()) if nid in allowed and pay}
    if not plan:
        raise ValueError(tr("can.bcm.no_matching_nvm_blocks_in_backup"))
    return plan


def require_compatible(
    backup: BcmBackup, passport: dict[str, Any], frequency: int | None, *, include_monitored: bool = False
) -> list[Check]:
    """Refuse a unit the backup does not fit. Returns the differences that are allowed but worth a warning."""
    checks = compatibility(backup.passport, passport, backup.frequency, frequency)
    blocking = [describe(check) for check in checks if check.blocking]
    if blocking:
        raise BcmRestoreRefused(tr("core.bcm_transfer.not_compatible", differences="; ".join(blocking)))
    if include_monitored and not same_unit(backup.passport, passport):
        raise BcmRestoreRefused(tr("core.bcm_transfer.monitored_same_unit_only"))
    return [check for check in checks if check.state != "ok"]


def require_matching_blocks(plan: dict[int, bytes], current: dict[int, bytes]) -> None:
    """Every block to be written must have been read from the unit first, with the same length."""
    unread = [f"0x{nid:02X}" for nid in plan if nid not in current]
    if unread:
        raise BcmRestoreRefused(tr("core.bcm_transfer.blocks_not_backed_up", blocks=", ".join(unread)))
    lengths = [f"0x{nid:02X} ({len(pay)} ≠ {len(current[nid])})" for nid, pay in plan.items() if len(pay) != len(current[nid])]
    if lengths:
        raise BcmRestoreRefused(tr("core.bcm_transfer.block_lengths_differ", blocks=", ".join(lengths)))
