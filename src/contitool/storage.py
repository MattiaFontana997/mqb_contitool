"""Where ContiTool keeps its files.

    contitool_runs/                       next to the program
      3Q0907530C_TST-SYN01.01.260000001/ one folder per gateway: hardware part number + FAZIT
        dumps/
          base_read/                      the first complete read of this gateway — what it came with
          2026-11-09_15-20-05_read/       later complete reads
          2026-11-09_15-34-12_flashed/    what it holds after a write, manifest.json: what changed vs base_read
        writes/
          2026-11-09_15-31-40_write/      every operation that changes the gateway (and the diagnostics):
                                          logs, results and the backups taken before writing
      unknown/                            a gateway whose identity could not be read
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sys
import time
from typing import Any

RUNS = "contitool_runs"
DUMPS, WRITES, BASE_READ = "dumps", "writes", "base_read"
AREA_FILES = ("Cflash.bin", "Dflash.bin", "Uflash.bin")
OPTIONAL_AREA_FILES = ("Eeprom.bin", "Opbt.bin")
AREA_SIZES = {"Cflash.bin": 0x180000, "Dflash.bin": 0x10000, "Uflash.bin": 0x8000}
OPTIONAL_AREA_SIZES: dict[str, tuple[int, ...]] = {"Eeprom.bin": (0x2000,), "Opbt.bin": (32, 36)}
FAZIT_OFFSET, HW_PN_OFFSET = 0xA240, 0xA25A  # in CodeFlash: 23 ASCII, 11 ASCII


def app_dir() -> Path:
    """The folder ContiTool is run from: next to the .exe (the .app bundle on macOS), or next to conti_cp_tool.py.
    Started any other way (`python -m contitool`, the `contitool` command) it is the working folder: not inside the
    installed package or the venv's bin folder, which go when the venv is rebuilt."""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        bundle = next((p for p in exe.parents if p.suffix == ".app"), None)
        return bundle.parent if bundle is not None else exe.parent
    main = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else None
    return main.parent if main is not None and main.name == "conti_cp_tool.py" and main.is_file() else Path.cwd()


# The longest path an operation creates below contitool_runs: unit folder, writes/, session, a report and the
# temporary name it is written under, with some room to spare.
LONGEST_RUN_PATH = 170
_WINDOWS_MAX_PATH = 259  # MAX_PATH without the terminating null character
_CUSTOM_ROOT: Path | None = None  # chosen in the GUI settings; the CLI has --output-dir


def set_custom_root(root: Path | None) -> None:
    """Use this folder instead of the automatic one, for as long as it can be written."""
    global _CUSTOM_ROOT
    _CUSTOM_ROOT = root


def custom_root(folder: Path) -> Path:
    """Sessions always get a contitool_runs of their own: problem reports collect recent files from the whole folder,
    so it must not be shared with unrelated documents."""
    return folder if folder.name.lower() == RUNS else folder / RUNS


def check_writable(root: Path) -> None:
    """Create the folder and a probe file. Raises OSError when ContiTool could not save there."""
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / f".write_test_{os.getpid()}_{secrets.token_hex(4)}"
        probe.write_bytes(b"")
        probe.unlink()
    except ValueError as exc:  # an embedded null character
        raise OSError(str(exc)) from exc


def long_paths_enabled() -> bool:
    """Whether this process may exceed MAX_PATH: needs both the Windows policy and the program's manifest."""
    if sys.platform != "win32":
        return True
    import ctypes

    try:
        return bool(ctypes.windll.ntdll.RtlAreLongPathsEnabled())
    except (AttributeError, OSError):  # before Windows 10 1607
        return False


def path_too_long(root: Path) -> bool:
    """Files in a session below this folder could exceed what Windows accepts, and a report would not be saved."""
    return len(str(root)) + 1 + LONGEST_RUN_PATH > _WINDOWS_MAX_PATH and not long_paths_enabled()


def default_runs_root() -> Path:
    """contitool_runs next to the program. Where that cannot be written (Program Files, a quarantined .app the system
    runs from a random read-only place) it is Documents/ContiTool/contitool_runs instead."""
    for root in (app_dir() / RUNS, Path.home() / "Documents" / "ContiTool" / RUNS):
        try:
            check_writable(root)
            return root
        except OSError:
            continue
    return Path.cwd() / RUNS


def runs_root() -> Path:
    """The folder chosen in the settings while it is available, otherwise the automatic one."""
    if _CUSTOM_ROOT is not None:
        try:
            check_writable(_CUSTOM_ROOT)
            return _CUSTOM_ROOT
        except OSError:
            pass  # an unplugged drive or a disconnected share; the GUI says which folder is used instead
    return default_runs_root()


def unit_name(part: str, fazit: str) -> str:
    """`3Q0907530C_TST-SYN01.01.260000001`; what a file system may refuse becomes '-'. 'unknown' without both."""
    def clean(s: str) -> str:
        return re.sub(r"[^A-Za-z0-9.\-]+", "-", (s or "").strip()).strip("-.")

    part, fazit = clean(part), clean(fazit)
    return f"{part}_{fazit}" if part and fazit else "unknown"


def unit_of_cflash(cflash: bytes | None) -> str:
    """The gateway a CodeFlash image belongs to (its boot area carries both numbers)."""
    if not cflash or len(cflash) < HW_PN_OFFSET + 11:
        return "unknown"
    ascii_at = lambda off, n: cflash[off : off + n].decode("ascii", "replace")  # noqa: E731
    return unit_name(ascii_at(HW_PN_OFFSET, 11), ascii_at(FAZIT_OFFSET, 23))


def unit_of_ident(ident: list[dict[str, str]]) -> str:
    """The gateway as `can_identify` read it: hardware number (F191) and FAZIT (F17C)."""
    vals = {i.get("did"): i.get("value", "") for i in ident or []}
    return unit_name(vals.get("F191", ""), vals.get("F17C", ""))


def temp_sibling(path: Path) -> Path:
    """A temporary name next to `path`, to be moved onto it. Short, because Windows ends a path at 259 characters:
    a file that fits must not fail for the sake of its temporary name."""
    return path.with_name(f".{secrets.token_hex(4)}.tmp")


def new_session(root: Path, unit: str, kind: str, *, dumps: bool = False) -> Path:
    """A fresh `<date>_<time>_<kind>` folder under the gateway's dumps/ or writes/."""
    base = root / (unit or "unknown") / (DUMPS if dumps else WRITES)
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    cand, n = base / f"{stamp}_{kind}", 2
    while cand.exists():
        cand, n = base / f"{stamp}_{kind}_{n}", n + 1
    cand.mkdir(parents=True)
    return cand


def _repath(obj: Any, old: str, new: str) -> Any:
    if isinstance(obj, str):
        return obj.replace(old, new)
    if isinstance(obj, list):
        return [_repath(v, old, new) for v in obj]
    if isinstance(obj, dict):
        return {k: _repath(v, old, new) for k, v in obj.items()}
    return obj


def keep_as_base(read_dir: Path) -> Path:
    """A complete read becomes the gateway's base_read if it has none yet; returns where the read now is."""
    base = read_dir.parent / BASE_READ
    if base.exists() or not all(
        (read_dir / name).is_file() and (read_dir / name).stat().st_size == expected_sz
        for name, expected_sz in AREA_SIZES.items()
    ):
        return read_dir
    read_dir.rename(base)
    manifest = base / "manifest.json"
    if manifest.is_file():  # it names its own files by absolute path
        try:
            data = _repath(json.loads(manifest.read_text(encoding="utf-8")), str(read_dir), str(base))
        except (OSError, json.JSONDecodeError, ValueError):
            return base
        tmp = temp_sibling(manifest)
        try:
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, manifest)
        except OSError:
            tmp.unlink(missing_ok=True)
    return base


def has_full_read(unit_dir: Path) -> bool:
    """A complete read of this gateway is on disk (base_read or a later read). A write then reads only the area it
    writes: the others do not change, and their copy is already here. A read streams into its files, so one that
    broke off leaves them short: only full-size files count. An unidentified gateway ("unknown") never has one."""
    dumps = unit_dir / DUMPS
    if unit_dir.name == "unknown" or not dumps.is_dir():
        return False

    def complete(d: Path) -> bool:
        return all((d / n).is_file() and (d / n).stat().st_size == size for n, size in AREA_SIZES.items())

    return any(d.is_dir() and (d.name == BASE_READ or re.search(r"_read(_\d+)?$", d.name)) and complete(d) for d in dumps.iterdir())


def latest_area(unit_dir: Path, name: str) -> Path | None:
    """The newest full-size copy of one area (Cflash.bin, ...) the gateway is known to hold: base_read, then the later
    reads and writes (dumps/<date>_read, <date>_flashed) by date. None for an unidentified gateway or without one."""
    dumps = unit_dir / DUMPS
    if name in AREA_SIZES:
        expected_sizes: tuple[int, ...] = (AREA_SIZES[name],)
    elif name in OPTIONAL_AREA_SIZES:
        val = OPTIONAL_AREA_SIZES[name]
        expected_sizes = (val,) if isinstance(val, int) else tuple(val)
    else:
        return None
    if unit_dir.name == "unknown" or not dumps.is_dir():
        return None
    dirs = sorted((d for d in dumps.iterdir() if d.is_dir() and (d.name == BASE_READ or re.search(r"_(read|flashed)(_\d+)?$", d.name))),
                  key=lambda d: "" if d.name == BASE_READ else d.name)
    hits = [d / name for d in dirs if (d / name).is_file() and (d / name).stat().st_size in expected_sizes]
    return hits[-1] if hits else None


def changed_ranges(a: bytes, b: bytes, *, merge_gap: int = 16) -> list[tuple[int, int]]:
    """[start, end) byte ranges where `a` and `b` differ (equal lengths); ranges closer than `merge_gap` merge."""
    out: list[tuple[int, int]] = []
    step, n = 256, min(len(a), len(b))
    for blk in range(0, n, step):
        if a[blk : blk + step] == b[blk : blk + step]:
            continue
        for i in range(blk, min(blk + step, n)):
            if a[i] != b[i]:
                if out and i - out[-1][1] <= merge_gap:
                    out[-1] = (out[-1][0], i + 1)
                else:
                    out.append((i, i + 1))
    return out


def found_matching(session: Path, kind: str) -> bool:
    """A write session read this area, found it equal to the file and programmed nothing, so its own record says."""
    folder = session / kind
    try:
        res = json.loads((folder / f"{kind}_write_result.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (isinstance(res, dict) and bool(res.get("already_matching")) and not res.get("flash_commands_sent")
            and not (folder / "uds_first").exists())


def record_flashed(
    unit_dir: Path,
    files: dict[str, Path],
    session: Path,
    base_fallback: dict[str, Path],
    verified: Collection[str] = (),
) -> Path:
    """What the gateway holds after a write, as dumps/<date>_flashed with a manifest of what changed against
    base_read. `files`: area file name -> the file now true for the ECU. Without a base_read yet, the backups the
    write took first (`*_before.bin` in `session`) become it, else `base_fallback` (the files the write started from).
    `verified`: names of the areas read back from the ECU in this session and equal to these files. An area that
    already was equal, so that nothing was programmed, is marked as such."""
    dumps = unit_dir / DUMPS
    base = dumps / BASE_READ
    if not base.exists():
        before = {p.name.replace("_before", ""): p for p in session.rglob("*_before.bin")}
        src = {name: before.get(name) or base_fallback.get(name) for name in (*AREA_FILES, *OPTIONAL_AREA_FILES)}
        src = {k: v for k, v in src.items() if v is not None and v.is_file()}
        if src:
            base.mkdir(parents=True)
            for name, p in src.items():
                shutil.copy2(p, base / name)
            (base / "manifest.json").write_text(json.dumps(
                {"source": "backup before the first write", "session": str(session)}, indent=2), encoding="utf-8")
    out = new_session(unit_dir.parent, unit_dir.name, "flashed", dumps=True)
    areas: dict[str, Any] = {}
    for name, p in files.items():
        shutil.copy2(p, out / name)
        now = p.read_bytes()
        entry: dict[str, Any] = {"sha256": hashlib.sha256(now).hexdigest()}
        if name in verified:
            entry["verified_at"] = datetime.now(timezone.utc).isoformat()
            if found_matching(session, Path(name).stem.lower()):
                entry["already_matching"] = True
        ref = base / name
        if ref.is_file():
            old = ref.read_bytes()
            rng = changed_ranges(old, now)
            entry.update(
                base_sha256=hashlib.sha256(old).hexdigest(),
                changed_bytes=sum(e - s for s, e in rng),
                changed_ranges=[f"0x{s:06X}..0x{e - 1:06X}" for s, e in rng[:500]],
                changed_ranges_total=len(rng),
            )
        areas[name] = entry
    (out / "manifest.json").write_text(json.dumps(
        {"created": time.strftime("%Y-%m-%d %H:%M:%S"), "base": BASE_READ if base.exists() else None,
         "write_session": str(session), "areas": areas}, indent=2, ensure_ascii=False), encoding="utf-8")
    return out
