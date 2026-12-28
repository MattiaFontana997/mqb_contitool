"""Close every way from this process to a CAN adapter.

Three independent layers: the entry points of the engine are replaced (`engine`), a CAN link gets only the bus in
memory, and the drivers below it (python-can, J2534, D-PDU, CAN Hacker, serial ports) refuse to open. Any one of them is
enough to keep a frame from leaving the program.
"""

from __future__ import annotations

from collections.abc import Callable
import functools
from typing import Any

import can
import serial

from contitool.i18n import tr


class DemoHardwareBlocked(RuntimeError):
    """Something in a demo tried to reach an adapter."""

    def __init__(self, what: str = "") -> None:
        super().__init__(tr("demo.guard.blocked", what=what))


def _refuse(what: str) -> Callable[..., Any]:
    def refused(*_args: Any, **_kwargs: Any) -> Any:
        raise DemoHardwareBlocked(what)

    refused.demo_guard = True  # type: ignore[attr-defined]
    return refused


def _nothing(*_args: Any, **_kwargs: Any) -> list[Any]:
    return []


def install() -> Callable[[], None]:
    """Block the hardware for the life of the process. The returned undo is for the test suite only."""
    from contitool.can import canhacker, dpdu, fpke, j2534, ports, transport
    from contitool.demo.bus import DemoBus

    done: list[tuple[Any, str, Any]] = []

    def put(owner: Any, name: str, value: Any) -> None:
        done.append((owner, name, vars(owner)[name]))
        setattr(owner, name, value)

    # drivers
    put(can.interface, "Bus", _refuse("python-can"))
    put(can, "Bus", _refuse("python-can"))
    put(can.BusABC, "__init__", _refuse("python-can"))
    put(can, "detect_available_configs", _nothing)
    put(serial.Serial, "__init__", _refuse("serial port"))
    put(serial.Serial, "open", _refuse("serial port"))
    put(dpdu.DPduBus, "__init__", _refuse("D-PDU"))
    put(dpdu, "open_session", _refuse("D-PDU"))
    put(dpdu, "discover_dpdu", _nothing)
    put(j2534.J2534Bus, "__init__", _refuse("J2534"))
    put(j2534, "_load_j2534_win_dll", _refuse("J2534"))
    put(j2534, "discover_j2534", _nothing)
    put(canhacker.CanHackerBus, "__init__", _refuse("CAN Hacker"))
    put(canhacker, "save_defaults", lambda: None)  # a settings file shared with the real program
    put(ports, "discover_serial_ports", _nothing)
    put(ports, "discover_gs_usb", _nothing)
    put(ports, "ensure_libusb_backend", _refuse("USB"))
    put(transport, "_validate_and_open_can_bus", _refuse("python-can"))

    # links: whatever still opens one gets the bus in memory, and a bus of any other kind is refused
    def in_memory_only(link_class: type) -> None:
        open_link = link_class.__init__

        @functools.wraps(open_link)
        def opened(self: Any, *args: Any, bus: Any | None = None, **kwargs: Any) -> None:
            if bus is not None and type(bus) is not DemoBus:
                raise DemoHardwareBlocked("CAN link")
            open_link(self, *args, bus=bus or DemoBus(), **kwargs)

        del opened.__wrapped__  # functools.wraps leaves the unguarded one there
        put(link_class, "__init__", opened)

    in_memory_only(transport.J533CanLink)
    in_memory_only(fpke.FpkeCanLink)

    def undo() -> None:
        while done:
            setattr(*done.pop())

    return undo
