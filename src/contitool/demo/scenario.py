"""How the next simulated operations end, chosen in the demo bar."""

from __future__ import annotations

import can

from contitool.i18n import tr

KINDS = ("normal", "error", "timeout", "lost")


class DemoError(RuntimeError):
    """An error the demo invented. Its text says so."""


class Scenario:
    def __init__(self) -> None:
        self.kind = "normal"
        self.speed = 1.0  # 0: no waiting, for the tests

    def choose(self, kind: str) -> None:
        if kind not in KINDS:
            raise ValueError(kind)
        self.kind = kind

    def raise_if_lost(self) -> None:
        if self.kind == "lost":
            raise can.CanOperationError(tr("demo.failure.lost"))

    def raise_failure(self) -> None:
        if self.kind == "error":
            raise DemoError(tr("demo.failure.error"))
        if self.kind == "timeout":
            raise TimeoutError(tr("demo.failure.timeout"))
        self.raise_if_lost()


SCENARIO = Scenario()
