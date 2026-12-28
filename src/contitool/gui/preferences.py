"""Typed access to saved preferences. A damaged or hand-edited value reads as its default, never as an error."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from PySide6.QtCore import QSettings

from contitool import demo, storage

RUNS_FOLDER = "storage/runs_folder"
WINDOW_GEOMETRY = "ui/window_geometry"
RECENT_FOLDERS = "workspace/recent"


def read_text(key: str, default: str = "") -> str:
    value = QSettings().value(key, default)
    return value if isinstance(value, str) else default


def read_bool(key: str, default: bool) -> bool:
    # The registry and INI files return booleans as text.
    value = str(QSettings().value(key, default)).strip().lower()
    return {"true": True, "1": True, "false": False, "0": False}.get(value, default)


def read_number(key: str, default: float) -> float:
    try:
        value = float(QSettings().value(key, default))
    except (TypeError, ValueError):
        return default
    return value if abs(value) < float("inf") else default


def read_list(key: str) -> list[str]:
    """QSettings returns a list with one entry as a plain string."""
    value = QSettings().value(key, [])
    items = [value] if isinstance(value, str) else value if isinstance(value, (list, tuple)) else []
    return [item for item in items if isinstance(item, str) and item]


def store(values: Mapping[str, object]) -> bool:
    """Write several preferences, None removes one. False when the system did not accept them."""
    settings = QSettings()
    for key, value in values.items():
        if value is None:
            settings.remove(key)
        else:
            settings.setValue(key, value)
    settings.sync()
    return settings.status() == QSettings.Status.NoError


def saved_runs_folder() -> Path | None:
    """The working folder chosen in Settings, None for the automatic one."""
    text = read_text(RUNS_FOLDER)
    path = Path(text) if text and "\x00" not in text else None
    return path if path is not None and path.is_absolute() else None


def apply_runs_folder() -> Path:
    """Tell storage.py about the saved folder and return the one in use, which differs if that is unavailable."""
    storage.set_custom_root(demo.folder() / storage.RUNS if demo.is_active() else saved_runs_folder())
    return storage.runs_root()
