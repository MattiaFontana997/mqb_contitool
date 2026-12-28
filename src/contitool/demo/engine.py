"""Simulated operations in front of the diagnostic engine.

Every public function of `contitool.can` that takes a port or a link is replaced, in this process, by a simulation that
returns made-up data of the same shape. A function without a simulation is refused: nothing falls through to the engine.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
import contextlib
import functools
import importlib
import inspect
from pathlib import Path
import sys
import time
from typing import Any

from contitool.demo import samples
from contitool.demo.bus import DemoBus
from contitool.demo.scenario import SCENARIO, DemoError
from contitool.i18n import tr
from contitool.progress import NULL_REPORTER, OperationReporter

MODULES = ("workflows", "ecus", "bcm", "mrr", "ars4b", "elv", "fpke", "kombi", "diag_filter")
ADAPTER_TITLE = "DEMO"
PORT = "DEMO"
CODING = bytes.fromhex("030100347F085700000002581C0000000001000000000000000000000000")
# These only open a session and call the action they are given, whose own steps are simulated.
_SESSION_RUNNERS = {
    "can_fpke_run_level8_action", "can_kombi_run_sl7_action", "can_fpke_reset_b2000", "can_kombi_reset_b2000",
}
_WRITES = ("write", "flash", "patch", "adapt", "virginize", "reset", "clear", "restore", "activate", "deactivate",
           "cure", "sync", "upload", "repair", "learn", "coding", "set_swap", "finish", "prepare")

_cleared: set[str] = set()


def _kind(module: str, name: str) -> str:
    for kind in ("ars4b", "mrr", "bcm", "elv", "kombi", "fpke"):
        if kind in name or kind == module:
            return kind
    return "j533"


def _is_write(name: str) -> bool:
    return not any(w in name for w in ("read", "status", "check", "identify", "scan")) and any(w in name for w in _WRITES)


def _run_steps(name: str, reporter: OperationReporter) -> None:
    """Visible progress that can be cancelled, and the failure chosen in the demo bar halfway through."""
    writing = _is_write(name)
    work = tr("demo.step.write") if writing else tr("demo.step.read")
    reporter.step(1, 3, tr("demo.step.connect"))
    _wait(0.4, reporter)
    if SCENARIO.kind == "timeout":
        _wait(1.0, reporter)
        SCENARIO.raise_failure()
    reporter.step(2, 3, work)
    total = 64 * 1024
    for part in range(1, 33):
        _wait(0.05, reporter)
        reporter.progress(total * part // 32, total, unit="B", detail=tr("demo.badge"))
        if part == 16:
            SCENARIO.raise_failure()
    reporter.step(3, 3, tr("demo.step.finish"))
    _wait(0.2, reporter)
    if writing:
        reporter.warning(tr("demo.nothing_written"))
    reporter.success(tr("demo.result.done"))


def _wait(seconds: float, reporter: OperationReporter) -> None:
    end = time.monotonic() + seconds * SCENARIO.speed
    while True:
        reporter.check_cancelled()
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(left, 0.05))


# ────────────────────────────── results ──────────────────────────────


def _session_folder(kind: str, given: Any) -> Path:
    from contitool import demo

    folder = Path(given) if given else demo.folder() / "runs" / f"demo_{kind}" / time.strftime("%Y-%m-%d_%H-%M-%S")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _with_files(value: Any, kind: str, folder: Path, explicit: Path | None, field: str = "") -> Any:
    """Turn the `$file:` entries of a template into real files of the demo folder."""
    if isinstance(value, dict):
        return {k: _with_files(v, kind, folder, explicit, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_with_files(v, kind, folder, explicit, field) for v in value]
    if not isinstance(value, str) or not value.startswith("$file:"):
        return value
    if field.endswith("_dir"):
        return str(folder)
    path = explicit if explicit is not None and field in ("output", "output_file", "file") else folder / value[6:]
    if path.suffix:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(samples.content(kind, path.name))
    return str(path)


def _fault_texts(value: Any, kind: str) -> Any:
    """Descriptions of the fault codes come from the program's own tables, in the language shown now."""
    from contitool.core import dtc

    if isinstance(value, list):
        return [_fault_texts(v, kind) for v in value]
    if not isinstance(value, dict):
        return value
    if "display" in value and ("code_int" in value or "code" in value):
        code = value.get("code_int", value["code"])
        code = code if isinstance(code, int) else int(str(code), 16)
        describe = {"j533": dtc.describe, "kombi": dtc.describe_fpke}.get(kind) or getattr(dtc, f"describe_{kind}")
        display, description = describe(code)
        value = {**value, "display": display, "description": description}
        if "status_text" in value:
            status = value["status"]
            value["status_text"] = dtc.status_text(status if isinstance(status, int) else int(str(status), 16))
    return {k: _fault_texts(v, kind) for k, v in value.items()}


def _template(kind: str, name: str, args: dict[str, Any]) -> Any:
    result = samples.result(kind, name)
    given = next((args[k] for k in ("session_dir", "out_dir", "backup_dir", "output_dir") if args.get(k)), None)
    explicit = next((Path(args[k]) for k in ("output_path", "output_file") if args.get(k)), None)
    folder = _session_folder(kind, given or (explicit.parent if explicit else None))
    result = _fault_texts(_with_files(result, kind, folder, explicit), kind)
    if not isinstance(result, dict):
        return result
    for field in ("port", "interface", "via_gateway"):
        if field in result and args.get(field) is not None:
            result[field] = args[field]
    if "gateway_bridged" in result:
        result["gateway_bridged"] = bool(args.get("gateway_bridge"))
    if "session_dir" in result:
        result["session_dir"] = str(folder)
    if "dtcs" in result and kind in _cleared:
        result["dtcs"] = []
    result["demo"] = True
    return result


def _faults(kind: str) -> list[dict[str, Any]]:
    from contitool.core import dtc

    found = [] if kind in _cleared else samples.unit(kind)["dtcs"]
    return _fault_texts([
        {
            "code": f"0x{d['code']}", "code_int": int(d["code"], 16), "display": "", "description": "",
            "status": f"0x{d['status']:02X}", "status_text": "", "group": dtc.group(d["status"]),
            "active": dtc.group(d["status"]) == "active",
        }
        for d in found
    ], kind)


def _identify(args: dict[str, Any]) -> dict[str, Any]:
    kind = args.get("target") if args.get("target") in samples.KINDS else "j533"
    unit = samples.unit(kind)
    return {
        "responding": True, "ident": [dict(i) for i in unit["ident"]], "ecu_kind": kind, "diag_addr": unit["address"],
        "uds_tx_id": f"0x{unit['tx_id']:X}", "uds_rx_id": f"0x{unit['rx_id']:X}",
        "capabilities": ["uds", "memory"], "officially_supported": True, "demo": True,
    }


def _scan(args: dict[str, Any]) -> Any:
    from contitool.can import ecus

    wanted = args.get("target_kind")
    targets = args.get("targets")
    kinds = [k for k in samples.KINDS if (wanted in (None, "all", k)) and (not targets or k in targets)]
    found = [samples.found_unit(kind, via_gateway="j533" in kinds) for kind in kinds]
    gateway = found[0] if kinds[:1] == ["j533"] else None
    return ecus.BusScanResult(
        topology="gateway" if gateway else "direct", ecus=found, port=args.get("port") or PORT, interface="slcan",
        gateway=gateway, gateway_bridge_capable=True, scan_notes=[tr("demo.scan_note")], scanned_targets=tuple(kinds))


def _read_faults(args: dict[str, Any]) -> dict[str, Any]:
    kind = args.get("ecu_kind")
    if kind not in samples.KINDS:
        unit = samples.unit_by_request_id(int(args.get("tx_id") or 0x710))
        kind = unit["kind"] if unit else "j533"
    faults = _faults(kind)
    return {
        "tx_id": f"0x{samples.unit(kind)['tx_id']:X}", "rx_id": f"0x{samples.unit(kind)['rx_id']:X}", "dtcs": faults,
        "active_count": sum(f["active"] for f in faults), "stored_count": sum(not f["active"] for f in faults),
        "untested_count": 0, "demo": True,
    }


def _clear_faults(kind: str, args: dict[str, Any]) -> dict[str, Any]:
    kind = args.get("ecu_kind") if args.get("ecu_kind") in samples.KINDS else kind
    _cleared.add(kind)
    return {"ok": True, "tx_id": "", "rx_id": "", "summary": tr("demo.result.done"), "demo": True}


def _elv_dump(args: dict[str, Any]) -> dict[str, Any]:
    from contitool.core.elv import elv_parse_dflash

    result = _template("elv", "can_elv_read_dflash", args)
    data = samples.content("elv", "dump.bin")
    return {**result, "dflash_bytes": data, "dflash_parsed": elv_parse_dflash(data)}


def _swap_activation(args: dict[str, Any]) -> dict[str, Any]:
    from contitool.core.patcher import apply_dflash_swap_fecs

    _, summary = apply_dflash_swap_fecs(samples.content("j533", "Dflash.bin"), enable_fecs=args["fecs"])
    write = _template("j533", "can_write_dflash", args)
    return {"session_dir": write["session_dir"], "swap": summary, "write": write, "demo": True}


def _radar_flash(mode: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    def run(args: dict[str, Any]) -> dict[str, Any]:
        stock = bool(args.get("restore_stock"))
        return {**_template("mrr", "can_mrr_deactivate_cp", args), "mode": f"{'restore' if stock else 'set'}_{mode}"}

    return run


def _procedure(kind: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    def run(args: dict[str, Any]) -> dict[str, Any]:
        name = str(args.get("proc_id"))
        result = {**_template(kind, f"{kind}_run_procedure", args), "procedure": name, "ok": True}
        if name == "read_dtc":
            result["dtcs"] = _faults(kind)
        elif name == "clear_dtc":
            _cleared.add(kind)
        if name != "immo_status":
            result["summary"] = tr("demo.result.done")
        return result

    return run


def _reset_b2000(kind: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    return lambda _args: {
        "procedure": "reset_b2000", "ok": True, "summary": tr("demo.result.done"), "before_b2000": [],
        "after_b2000": [], "dtcs": _faults(kind), "erased_event_ids": [], "sw_profile": None, "demo": True,
    }


def _steering_secret(_args: dict[str, Any]) -> dict[str, Any]:
    status = samples.result("elv", "can_elv_status")
    return {
        "ecu_kind": "elv", "diag_addr": "2B", "via_gateway": False, "elv_cs_hex": b"DEMO-NOT-REAL-CS".hex().upper(),
        "candidates_tested": 1, "did_02f9_hex": status["status"]["did_02f9_hex"], "c_diag_hex": "00000000",
        "vin": status["passport"]["vin"], "fazit": status["passport"]["fazit"], "passport": status["passport"],
        "status": status["status"], "demo": True,
    }


SPECIAL: dict[str, Callable[[dict[str, Any]], Any]] = {
    "can_identify": _identify,
    "can_scan_bus": _scan,
    "can_uds_read_dtc": _read_faults,
    "can_uds_clear_dtc": lambda a: _clear_faults("j533", a),
    "can_bcm_clear_dtcs": lambda a: {**_template("bcm", "can_bcm_clear_dtcs", a), **_clear_faults("bcm", a)},
    "can_elv_clear_dtc": lambda a: {**_template("elv", "can_elv_clear_dtc", a), **_clear_faults("elv", a)},
    "can_elv_read_dflash": _elv_dump,
    "can_elv_read_dflash_spc": _elv_dump,
    "can_elv_recover_cs_via_02f9": _steering_secret,
    "can_activate_swap": _swap_activation,
    "can_read_gateway_coding": lambda _a: {"coding": CODING, "coding_hex": CODING.hex().upper()},
    "can_write_gateway_coding": lambda a: {"coding": bytes(a["coding30"]), "coding_hex": bytes(a["coding30"]).hex().upper()},
    "can_sync_zdc_coding": lambda a: {"blocks": a["blocks"], "before": CODING.hex().upper()},
    "can_learn_mfl_button": lambda _a: {
        "captured": True, "keycode": 0x23, "event_byte": 1, "label_ru": "DEMO", "label_en": "DEMO",
        "raw_1f07": "23010000", "gra_button_detected": False, "timed_out": False},
    "can_mrr_patch_fblv_rsa": _radar_flash("fblv_rsa"),
    "can_mrr_patch_swap_rsa_check": _radar_flash("swap_rsa_check"),
    "can_mrr_set_swap_rsa_key": _radar_flash("swap_rsa"),
    "can_mrr_stil_jump_fblv": lambda a: {"part_number": a.get("part_number"), "complete": True, "stil_recovery": {}},
    "fpke_run_procedure": _procedure("fpke"),
    "kombi_run_procedure": _procedure("kombi"),
    "fpke_reset_b2000": _reset_b2000("fpke"),
    "kombi_reset_b2000": _reset_b2000("kombi"),
}


# ────────────────────────────── the cluster link of the demo ──────────────────────────────


class DemoClusterLink:
    """Stands in for an open cluster session: switches that remember their position, and a bus in memory."""

    def __init__(self, kind: str) -> None:
        self.ecu_kind = kind
        self.port, self.interface, self.via_gateway = PORT, "slcan", False
        self.bus = DemoBus()
        self.level8_active, self.is_closed = True, False
        self.sim_speed_kmh, self.sim_rpm, self.sim_temp_c, self.sim_auto_sweep = 0.0, 800.0, 90.0, True
        self._kl15 = self._driving = False

    def set_kl15(self, on: bool, **_kwargs: Any) -> None:
        self._kl15 = bool(on)

    def start_keepalive(self, *_args: Any, **_kwargs: Any) -> None:
        self._kl15 = True

    def stop_keepalive(self, *_args: Any, **_kwargs: Any) -> None:
        self._kl15 = False

    def is_keepalive_running(self) -> bool:
        return self._kl15

    def start_drive_simulation(self, *_args: Any, **_kwargs: Any) -> None:
        self._driving = True

    def stop_drive_simulation(self, *_args: Any, **_kwargs: Any) -> None:
        self._driving = False

    def is_drive_simulation_running(self) -> bool:
        return self._driving

    def set_drive_targets(self, **targets: Any) -> None:
        for name, attribute in (("speed_kmh", "sim_speed_kmh"), ("rpm", "sim_rpm"), ("temp_c", "sim_temp_c"),
                                ("auto_sweep", "sim_auto_sweep")):
            if targets.get(name) is not None:
                setattr(self, attribute, targets[name])

    def close(self, *_args: Any, **_kwargs: Any) -> None:
        self.is_closed, self.level8_active, self._kl15, self._driving = True, False, False, False


_link: DemoClusterLink | None = None


def _open_link(_port: str = PORT, *, ecu_kind: str = "fpke", **_kwargs: Any) -> DemoClusterLink:
    global _link
    if _link is None or _link.is_closed or _link.ecu_kind != ecu_kind:
        SCENARIO.raise_failure()
        _link = DemoClusterLink(ecu_kind)
    return _link


def _active_link(_port: Any = None, _interface: Any = None, ecu_kind: str | None = None, **_kwargs: Any) -> Any:
    alive = _link is not None and not _link.is_closed and ecu_kind in (None, _link.ecu_kind)
    return _link if alive else None


def _close_link(*_args: Any, **_kwargs: Any) -> None:
    global _link
    if _link is not None:
        _link.close()
    _link = None


@contextlib.contextmanager
def _fpke_session(_port: str = PORT, **_kwargs: Any) -> Iterator[tuple[DemoClusterLink, bool]]:
    yield _open_link(), False


@contextlib.contextmanager
def _kombi_session(_port: str = PORT, **_kwargs: Any) -> Iterator[DemoClusterLink]:
    yield _open_link(ecu_kind="kombi")


# ────────────────────────────── installation ──────────────────────────────


def _simulation(module: str, original: Callable[..., Any]) -> Callable[..., Any]:
    name, signature = original.__name__, inspect.signature(original)
    kind = _kind(module, name)

    @functools.wraps(original)
    def simulated(*args: Any, **kwargs: Any) -> Any:
        given = dict(signature.bind(*args, **kwargs).arguments)
        special = SPECIAL.get(name)
        if special is None and not samples.has_result(kind, name):
            raise DemoError(tr("demo.not_simulated", name=name))
        _run_steps(name, given.get("reporter") or NULL_REPORTER)
        return special(given) if special else _template(kind, name, given)

    simulated.demo_simulation = True  # type: ignore[attr-defined]
    simulated.__signature__ = signature  # type: ignore[attr-defined]
    del simulated.__wrapped__  # functools.wraps leaves the real function there
    return simulated


def engine_functions() -> dict[str, tuple[str, Callable[..., Any]]]:
    """Public functions of the engine that work on a port or an open link, by name."""
    found = {}
    for module_name in MODULES:
        module = importlib.import_module(f"contitool.can.{module_name}")
        for name, value in vars(module).items():
            if name.startswith("_") or not inspect.isfunction(value) or value.__module__ != module.__name__:
                continue
            first = next(iter(inspect.signature(value).parameters), "")
            if first in ("port", "link", "bus") and name not in _SESSION_RUNNERS:
                found[name] = (module_name, value)
    return found


def _adapters() -> list[Any]:
    from contitool.can.ports import FoundAdapter

    return [FoundAdapter("slcan", PORT, tr("demo.adapter.title"), tr("demo.adapter.detail"))]


def install() -> Callable[[], None]:
    """Put the simulations in place for the life of the process. The returned undo is for the test suite only."""
    from contitool.can import fpke, kombi, ports

    replaced: dict[int, tuple[Any, Any]] = {}
    for module_name, original in engine_functions().values():
        replaced[id(original)] = (original, _simulation(module_name, original))
    for owner, name, value in (
        (fpke, "open_or_reuse_fpke_link", _open_link), (fpke, "get_active_fpke_link", _active_link),
        (fpke, "close_active_fpke_link", _close_link), (fpke, "set_active_fpke_link", lambda *_a, **_k: None),
        (fpke, "_managed_fpke_session", _fpke_session), (fpke, "_managed_fpke_link", _fpke_session),
        (kombi, "_managed_kombi_session", _kombi_session), (ports, "discover_adapters", _adapters),
    ):
        original = getattr(owner, name)
        replaced[id(original)] = (original, value)

    done: list[tuple[Any, str, Any]] = []
    for module in [m for n, m in list(sys.modules.items()) if n.startswith("contitool.") and ".demo" not in n]:
        for name, value in list(vars(module).items()):
            original, simulated = replaced.get(id(value), (None, None))
            if original is value and original is not None:
                done.append((module, name, value))
                setattr(module, name, simulated)

    def undo() -> None:
        _close_link()
        _cleared.clear()
        SCENARIO.choose("normal")
        while done:
            setattr(*done.pop())

    return undo
