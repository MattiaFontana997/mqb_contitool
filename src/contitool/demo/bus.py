"""A control unit that exists only in memory: answers the UDS requests of the CAN terminal, in this process only."""

from __future__ import annotations

from collections import deque
import threading
import time
from typing import Any

import can

from contitool.demo import samples
from contitool.demo.scenario import SCENARIO

POSITIVE = 0x40


class DemoBus:
    """The part of a python-can bus that ContiTool uses. It is no `can.BusABC`: there is nothing to open or close."""

    def __init__(self) -> None:
        self._rx: deque[tuple[float, can.Message]] = deque()
        self._lock = threading.Lock()
        self._expected, self._request = 0, bytearray()
        self._next_beat = time.monotonic() + 0.5
        self._beat = 0
        self.closed = False

    # ── python-can interface ──
    def send(self, msg: can.Message, timeout: float | None = None) -> None:  # noqa: ARG002
        SCENARIO.raise_if_lost()
        unit = samples.unit_by_request_id(msg.arbitration_id)
        data = bytes(msg.data)
        if unit is None or not data:
            return
        kind = data[0] >> 4
        if kind == 0:
            self._answer(unit, data[1 : 1 + (data[0] & 0x0F)])
        elif kind == 1 and len(data) > 1:
            self._expected = ((data[0] & 0x0F) << 8) | data[1]
            self._request = bytearray(data[2:])
            self._put(unit["rx_id"], b"\x30\x00\x00")
        elif kind == 2 and self._expected:
            self._request += data[1:]
            if len(self._request) >= self._expected:
                request, self._expected = bytes(self._request[: self._expected]), 0
                self._answer(unit, request)

    def recv(self, timeout: float | None = None) -> can.Message | None:
        deadline = time.monotonic() + (timeout or 0.0)
        while True:
            now = time.monotonic()
            self._background(now)
            with self._lock:
                if self._rx and self._rx[0][0] <= now:
                    return self._rx.popleft()[1]
            if now >= deadline:
                return None
            time.sleep(min(0.002, max(0.0, deadline - now)))

    def shutdown(self) -> None:
        self.closed = True

    def flush_tx_buffer(self) -> None:
        pass

    # ── the simulated unit ──
    def _background(self, now: float) -> None:
        """A few cyclic frames, so that the trace and its filters have something to show."""
        if now < self._next_beat:
            return
        self._next_beat = now + 0.5
        self._beat = (self._beat + 1) & 0xFF
        self._put(0x3C0, bytes([0xDE, 0x30, self._beat, 0x00]), pad=0x00)
        self._put(0x17F00010, bytes([0xDE, 0x30, 0x00, self._beat]), pad=0x00)

    def _put(self, arb_id: int, data: bytes, pad: int = 0xAA) -> None:
        message = can.Message(
            arbitration_id=arb_id, data=data.ljust(8, bytes([pad])), is_extended_id=arb_id > 0x7FF, timestamp=time.time()
        )
        with self._lock:
            self._rx.append((time.monotonic() + 0.004, message))

    def _answer(self, unit: dict[str, Any], request: bytes) -> None:
        if not request or SCENARIO.kind == "timeout":
            return  # nobody answers: the terminal reports its own timeout
        payload = b"\x7f" + request[:1] + b"\x22" if SCENARIO.kind == "error" else respond(unit, request)
        if len(payload) <= 7:
            self._put(unit["rx_id"], bytes([len(payload)]) + payload)
            return
        self._put(unit["rx_id"], bytes([0x10 | (len(payload) >> 8), len(payload) & 0xFF]) + payload[:6])
        for number, start in enumerate(range(6, len(payload), 7), start=1):
            self._put(unit["rx_id"], bytes([0x20 | (number & 0x0F)]) + payload[start : start + 7])


def respond(unit: dict[str, Any], request: bytes) -> bytes:
    """The answer to one UDS request. Reading works, everything that could change a unit is refused."""
    service = request[0]
    if service == 0x3E and len(request) == 2:
        return b"\x7e" + request[1:2]
    if service == 0x10 and len(request) == 2:
        if request[1] in (1, 3):
            return bytes([0x50, request[1], 0x00, 0x32, 0x01, 0xF4])
        return b"\x7f\x10\x12"  # no programming session in a demo
    if service == 0x22 and len(request) == 3:
        did = request[1:].hex().upper()
        value = next((item["value"] for item in unit["ident"] if item["did"] == did), None)
        return b"\x62" + request[1:] + value.encode("ascii") if value is not None else b"\x7f\x22\x31"
    if service == 0x19 and request[1:2] == b"\x02":
        records = b"".join(bytes.fromhex(d["code"]) + bytes([d["status"]]) for d in unit["dtcs"])
        return b"\x59\x02\xff" + records
    return bytes([0x7F, service, 0x11])  # serviceNotSupported
