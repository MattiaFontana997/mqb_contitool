"""The demo reaches no hardware, invents every result, and its files stay out of the real program."""

from __future__ import annotations

import importlib
import inspect
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any

import can
from can.interfaces.virtual import VirtualBus
import pytest
from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox
import serial

from contitool import demo
import contitool.cli.main  # noqa: F401  (the package exports its function of the same name)
from contitool.demo import engine, guard, samples
from contitool.demo.bus import DemoBus
from contitool.demo.scenario import KINDS, SCENARIO, DemoError
from contitool.gui import app as gui_app, demo_mode
from contitool.i18n import set_lang, tr
from contitool.progress import OperationCancelledError, OperationReporter

ROOT = Path(__file__).resolve().parents[1]
cli = sys.modules["contitool.cli.main"]
ENGINE = engine.engine_functions()  # the real ones: read before any demo starts


@pytest.fixture
def demo_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The demo inside the test process. Only tests can leave it again."""
    root = tmp_path / "demo"
    root.mkdir()
    open_guard = guard.install()
    monkeypatch.setattr(demo, "_folder", root)
    remove_simulations = engine.install()
    monkeypatch.setattr(SCENARIO, "speed", 0)
    samples.copy_to(root)
    yield root
    remove_simulations()
    open_guard()
    app = QCoreApplication.instance()
    if hasattr(app, "_demo_title_mark"):
        app.removeEventFilter(app._demo_title_mark)
        del app._demo_title_mark


def _settle(app: Any, window: Any) -> None:
    end = time.monotonic() + 15
    while time.monotonic() < end:
        app.processEvents()
        if not window.runner.is_busy:
            break
        time.sleep(0.005)
    for _ in range(3):
        app.processEvents()
    assert not window.runner.is_busy


@pytest.fixture
def window(demo_on: Path):
    app, win = gui_app.create_window()
    win.show()
    app.processEvents()
    yield app, win
    _settle(app, win)
    win.close()


# ────────────────────────────── no hardware ──────────────────────────────


def test_no_driver_can_be_opened(demo_on: Path) -> None:
    from contitool.can import canhacker, dpdu, fpke, j2534, ports, transport

    attempts = [
        lambda: can.Bus(interface="virtual"),
        lambda: can.interface.Bus(interface="slcan", channel="COM1"),
        lambda: VirtualBus("any"),
        lambda: serial.Serial("COM1"),
        lambda: dpdu.DPduBus(),
        lambda: dpdu.open_session(),
        lambda: j2534.J2534Bus(),
        lambda: canhacker.CanHackerBus(),
        lambda: transport._validate_and_open_can_bus("COM1", "slcan", 500_000),
        lambda: transport.J533CanLink("COM1", bus=object()),
        lambda: fpke.FpkeCanLink("COM1", bus=object()),
    ]
    for attempt in attempts:
        with pytest.raises(guard.DemoHardwareBlocked):
            attempt()
    assert [a.interface for a in ports.discover_adapters()] == ["slcan"]
    assert ports.discover_serial_ports() == [] and ports.discover_gs_usb() == []


def test_a_link_gets_the_bus_in_memory_whatever_the_port(demo_on: Path) -> None:
    from contitool.can.transport import J533CanLink

    link = J533CanLink("COM1", interface="slcan")
    assert type(link.bus) is DemoBus
    link.close()


def test_every_operation_of_the_engine_is_replaced_everywhere(demo_on: Path) -> None:
    assert len(ENGINE) > 100
    real = {id(function) for _module, function in ENGINE.values()}
    for module_name, module in list(sys.modules.items()):
        if module_name.startswith("contitool.") and ".demo" not in module_name:
            left = [n for n, v in vars(module).items() if id(v) in real]
            assert not left, f"{module_name} can still reach the engine: {left}"
    for name, (module_name, original) in ENGINE.items():
        simulated = getattr(importlib.import_module(f"contitool.can.{module_name}"), name)
        assert simulated.__module__ == "contitool.demo.engine" or simulated.demo_simulation, name
        assert not hasattr(simulated, "__wrapped__"), name
        if hasattr(simulated, "demo_simulation"):
            assert inspect.signature(simulated) == inspect.signature(original)


def test_an_operation_without_a_simulation_is_refused(demo_on: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from contitool.can import ecus

    monkeypatch.setattr(engine.samples, "has_result", lambda *_a: False)
    unknown = next(n for n in ENGINE if n not in engine.SPECIAL)
    function = getattr(importlib.import_module(f"contitool.can.{ENGINE[unknown][0]}"), unknown)
    required = [p for p in inspect.signature(function).parameters.values() if p.default is p.empty and p.kind is not p.VAR_KEYWORD]
    with pytest.raises(DemoError):
        function(**{p.name: "DEMO" for p in required})
    assert ecus.can_scan_bus("DEMO").ecus  # the others go on working


def test_the_real_engine_comes_back_after_a_test() -> None:
    assert not demo.is_active()
    for name, (module_name, original) in ENGINE.items():
        assert getattr(importlib.import_module(f"contitool.can.{module_name}"), name) is original


# ────────────────────────────── results and failures ──────────────────────────────


@pytest.mark.parametrize("kind", samples.KINDS)
def test_recorded_results_belong_to_the_engine_and_can_be_built(demo_on: Path, kind: str) -> None:
    import json

    for name in json.loads((ROOT / "examples" / kind / "results.json").read_text(encoding="utf-8")):
        assert name in ENGINE or name in engine._SESSION_RUNNERS, name
        assert engine._template(kind, name, {}) is not None


def test_scan_shows_every_unit_as_made_up(demo_on: Path) -> None:
    from contitool.can import ecus

    result = ecus.can_scan_bus("DEMO")
    assert [e.kind for e in result.ecus] == list(samples.KINDS)
    assert all("DEMO" in str(e.ident) or "TST-" in str(e.ident) for e in result.ecus)


@pytest.mark.parametrize(("outcome", "error"), [("error", DemoError), ("timeout", TimeoutError), ("lost", can.CanOperationError)])
def test_chosen_failure_happens(demo_on: Path, outcome: str, error: type[Exception]) -> None:
    from contitool.can import ecus

    SCENARIO.choose(outcome)
    with pytest.raises(error):
        ecus.can_scan_bus("DEMO")


def test_progress_is_reported_and_can_be_cancelled(demo_on: Path) -> None:
    from contitool.can import ecus

    seen: list[Any] = []
    ecus.can_scan_bus("DEMO", reporter=OperationReporter(on_step=seen.append, on_progress=seen.append))
    assert len(seen) > 30
    stopped = OperationReporter()
    stopped.cancel()
    with pytest.raises(OperationCancelledError):
        ecus.can_scan_bus("DEMO", reporter=stopped)


def test_bus_in_memory_answers_reads_and_refuses_writes(demo_on: Path) -> None:
    from contitool.can.transport import J533CanLink

    link = J533CanLink("DEMO")
    try:
        assert b"3Q0907530AR" in link.request_uds(bytes.fromhex("22F187"))
        link.bus.send(can.Message(arbitration_id=0x710, data=bytes.fromhex("042EF15A01"), is_extended_id=False))
        end, answers = time.monotonic() + 2, []
        while time.monotonic() < end and not answers:
            message = link.bus.recv(0.05)
            if message is not None and message.arbitration_id == 0x77A:
                answers.append(bytes(message.data))
        assert answers and answers[0][1:3] == b"\x7f\x2e"
    finally:
        link.close()


# ────────────────────────────── the window ──────────────────────────────


def test_every_window_says_demo(window: Any) -> None:
    app, win = window
    assert win.windowTitle().startswith("[") and win.demo_bar.isVisible()
    dialog = QDialog(win)
    dialog.setWindowTitle("Example")
    dialog.show()
    app.processEvents()
    assert dialog.windowTitle().endswith("] Example")
    dialog.close()


def test_every_unit_opens_and_shows_its_pages(window: Any) -> None:
    app, win = window
    for kind in samples.KINDS:
        demo_mode.open_unit(win, kind)
        _settle(app, win)
        screen = win.ecu_screen if kind == "j533" else getattr(win, f"{kind}_screen")
        assert screen.isVisible(), kind
        assert screen._nav_items
        for page in list(screen._nav_items):
            screen.select(page)
            app.processEvents()


def test_choice_in_the_bar_decides_the_next_operation(window: Any) -> None:
    _app, win = window
    for index, kind in enumerate(KINDS):
        win.demo_bar.scenario.setCurrentIndex(index)
        assert SCENARIO.kind == kind


def test_demo_texts_follow_a_language_change(window: Any) -> None:
    app, win = window
    for lang in ("en", "it", "ru", "tr", "zh"):
        set_lang(lang)
        app.processEvents()
        assert win.demo_bar.badge.text() == tr("demo.badge"), lang
        assert win.demo_bar.text.text() == tr("demo.bar.text"), lang
        assert win.conn.title == tr("demo.adapter.title"), lang
        assert win.header._adapter_name.startswith(tr("demo.adapter.title")), lang


def test_simulated_failure_never_leads_to_github(window: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from contitool.gui.dialogs import problem_report
    from contitool.report import Failure

    _app, win = window
    opened: list[str] = []
    monkeypatch.setattr(problem_report.QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toString())))
    monkeypatch.setattr(problem_report, "_reveal", lambda _path: None)
    dialog = problem_report.ProblemReportDialog(win, Failure("DEMO", "DEMO"), win.conn)
    assert dialog._intro.text() == tr("demo.report.intro")
    assert dialog.create(tmp_path / "report.zip") is not None
    assert opened == [] and "GitHub" not in dialog.lbl_status.text()
    dialog.close()


def test_demo_keeps_its_own_settings_and_folder(window: Any, demo_on: Path) -> None:
    _app, win = window
    assert QSettings().applicationName() == "ContiTool Demo"
    assert Path(win.conn.out_dir).is_relative_to(demo_on)


# ────────────────────────────── the files ──────────────────────────────


def test_examples_are_up_to_date() -> None:
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_examples.py"), "--check"],
                          capture_output=True, text=True, encoding="utf-8", timeout=100, check=False)
    assert done.returncode == 0, done.stdout + done.stderr


def test_examples_are_recognisable_and_hold_no_firmware() -> None:
    folder = ROOT / "examples"
    for kind in samples.KINDS:
        assert samples.is_sample_path(folder / kind), kind
    for path in folder.rglob("*"):
        if path.is_file():
            assert path.stat().st_size <= 256 * 1024, f"{path.name} is as large as a firmware image"
    for path in [*folder.rglob("*.json"), *folder.rglob("*.xml"), *folder.rglob("*.jsonl"), *folder.rglob("*.log")]:
        text = path.read_text(encoding="utf-8")
        for vin in re.findall(r"\b[WVTS][A-HJ-NPR-Z0-9]{2}[A-HJ-NPR-Z0-9]{8}[A-Z0-9]\d{5}\b", text):
            assert vin.endswith(("000001", "000002")) or vin.startswith("TESTVIN"), f"{path.name}: {vin}"
        assert "PRIVATE KEY" not in text


def test_codeflash_of_the_demo_is_almost_empty() -> None:
    image = samples.codeflash()
    assert image.count(0xFF) > len(image) * 0.99
    assert samples.is_sample(image)


def test_real_program_refuses_the_samples(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dump = ROOT / "examples" / "j533" / "Dflash.bin"
    with pytest.raises(samples.DemoSampleRefused):
        samples.refuse_outside_demo(dump)
    own = tmp_path / "Dflash.bin"
    own.write_bytes(b"\xff" * 64)
    samples.refuse_outside_demo(own)
    assert cli.main(["inspect", "--dflash", str(dump)]) == 0
    assert "patch-dflash" not in cli._OFFLINE_COMMANDS
    assert not {c for c in cli._OFFLINE_COMMANDS if c.startswith("can") or "write" in c or "flash-" in c}
    capsys.readouterr()


def test_real_window_and_its_file_pickers_refuse_the_samples(monkeypatch: pytest.MonkeyPatch) -> None:
    warned: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda _p, _t, text, *_a: warned.append(text)))
    dump = str(ROOT / "examples" / "j533" / "Dflash.bin")
    monkeypatch.setattr(QFileDialog, "_demo_guarded", False, raising=False)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *_a, **_k: (dump, "")))
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", staticmethod(lambda *_a, **_k: ([dump], "")))
    demo_mode.guard_file_pickers()
    app, win = gui_app.create_window()
    win.show()
    app.processEvents()
    assert not win.windowTitle().startswith("[")
    assert QFileDialog.getOpenFileName(win)[0] == "" and QFileDialog.getOpenFileNames(win)[0] == []
    win.open_folder(str(ROOT / "examples" / "j533"))
    assert not win.ws.is_open and len(warned) == 3
    win.close()


def test_demo_command_starts_the_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(demo, "activate", lambda root=None: calls.append("activate"))
    monkeypatch.setattr(cli, "cmd_gui", lambda _args: calls.append("window") or 0)
    assert cli.main(["demo"]) == 0
    assert calls == ["activate", "window"]


def test_all_samples_stay_open_without_a_scan(window: Any) -> None:
    app, win = window
    for count, kind in enumerate(samples.KINDS, 1):
        demo_mode.open_unit(win, kind)
        _settle(app, win)
        assert sum(doc.is_open for doc in win._documents.values()) == count, kind
    assert not win.bus_screen.has_scan
    for kind in samples.KINDS:
        assert win.header.units[kind].isVisible()
        win.header.units[kind].click()
        app.processEvents()
        assert win.stack.currentWidget() is win._screens[kind]
