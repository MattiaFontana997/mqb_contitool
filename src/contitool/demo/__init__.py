"""Demo mode: every screen of ContiTool with made-up control units and no hardware.

A process is either a demo or the real program, decided once at start and never changed: `contitool demo` calls
`activate()` before the first window exists, and nothing turns it off again. The diagnostic engine (`can/`, `core/`) is
not edited and does not know about the demo. `guard` closes every way to an adapter, `engine` puts simulated operations
in front of the real ones and refuses those that have no simulation.
"""

from __future__ import annotations

from pathlib import Path

_folder: Path | None = None


def is_active() -> bool:
    return _folder is not None


def folder() -> Path:
    """Where the demo keeps its files: never the folder of the real dumps."""
    if _folder is None:
        raise RuntimeError("Demo mode is not active")
    return _folder


def activate(root: Path | None = None) -> None:
    """Turn this process into a demo. There is no way back: close the program to leave."""
    global _folder
    if _folder is not None:
        return
    from contitool.demo import engine, guard, samples
    from contitool.storage import app_dir, check_writable

    if root is None:
        root = app_dir() / "contitool_demo"
        try:
            check_writable(root)
        except OSError:
            root = Path.home() / "Documents" / "ContiTool" / "contitool_demo"
    root.mkdir(parents=True, exist_ok=True)
    guard.install()  # first: from here on no adapter can be opened, whatever fails next
    _folder = root
    engine.install()
    samples.copy_to(root)
