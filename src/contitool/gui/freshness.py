"""Where a shown value comes from and when it was read: an edited file, a finished write or an answer of the ECU."""

from __future__ import annotations

from datetime import datetime, timezone

from contitool.i18n import tr

FILE = "file"  # opened from a file: says nothing about the ECU now
READ = "read"  # read from the ECU
LOCAL = "local"  # edited on this computer only
WRITTEN = "written"  # the ECU acknowledged the write, nothing was read back
VERIFIED = "verified"  # read back after the write and equal
MATCHING = "matching"  # read and already equal: nothing was written
UNVERIFIED = "unverified"  # a write was started, but its result could not be confirmed

TONES = {FILE: "muted", READ: "info", LOCAL: "warn", WRITTEN: "warn", VERIFIED: "ok", MATCHING: "ok", UNVERIFIED: "err"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def clock(when: str | float | None) -> str:
    """Local time of an ISO text or a timestamp; with the date when it was not today. "" if unknown."""
    if when in (None, ""):
        return ""
    try:
        if isinstance(when, str):
            moment = datetime.fromisoformat(when)
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
        else:
            moment = datetime.fromtimestamp(float(when), timezone.utc)  # type: ignore[arg-type]
        moment = moment.astimezone()
    except (ValueError, OSError, OverflowError):
        return ""
    today = datetime.now().astimezone().date()
    return moment.strftime("%H:%M:%S" if moment.date() == today else "%Y-%m-%d %H:%M:%S")


def state_text(state: str) -> str:
    return {
        FILE: tr("ui.state.file"),
        READ: tr("ui.state.read"),
        LOCAL: tr("ui.state.local"),
        WRITTEN: tr("ui.state.written"),
        VERIFIED: tr("ui.state.verified"),
        MATCHING: tr("ui.state.matching"),
        UNVERIFIED: tr("ui.state.unverified"),
    }[state]


def with_time(text: str, when: str | float | None) -> str:
    at = clock(when)
    return f"{text} · {at}" if at else text
