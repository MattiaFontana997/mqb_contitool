"""The Component Protection state of an open cluster, told apart the way the 09 BCM page does.

It comes from a memory dump, not from an answer of the running unit, so the text names the source."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from contitool.i18n import tr

if TYPE_CHECKING:
    from contitool.gui.screens.fpke import FpkeScreen

STATE_FIELDS = ("error_counter", "active", "adapted", "record_2_first_10")


def _changed_since_read(screen: FpkeScreen, shown: dict[str, Any]) -> bool:
    """The shown CP record is an edited one. Other edits (odometer, keys) leave the state as it was read."""
    doc = screen.document
    raw = doc.orig_dflash_bytes
    if raw is None or doc.working_dflash_bytes in (None, raw):
        return False
    if doc.read_cp_state is None or doc.read_cp_state[0] is not raw:
        try:
            info = screen._analyze_dflash(raw, doc.cflash_bytes)
        except (OSError, ValueError, RuntimeError):
            return True
        doc.read_cp_state = raw, dict(info.get("component_protection_state") or {})
    before = doc.read_cp_state[1]
    return any(before.get(name) != shown.get(name) for name in STATE_FIELDS)


def cluster_cp_view(screen: FpkeScreen) -> tuple[str, str, str]:
    """("active" | "ok" | "outdated" | "unknown" | "never", text, tone)."""
    info = screen.document.dflash_info
    if not info:
        return "never", tr("ui.bcm.cp_never_read"), "muted"
    state = info.get("component_protection_state") or {}
    counter = state.get("error_counter")
    if _changed_since_read(screen, state):
        return "outdated", tr("ui.cluster.cp.outdated"), "warn"
    if counter is None:
        key, text, tone = "unknown", tr("ui.cluster.cp.unknown"), "warn"
    elif state.get("active"):
        key, text, tone = "active", tr("ui.cluster.cp.active", counter=counter), "err"
    else:
        key, text = "ok", tr("ui.cluster.cp.ok", counter=counter)
        tone = "ok" if screen.document.source == "can" else "info"
    if state.get("adapted"):
        text = f"{text} · {tr('ui.cluster.navigation.adapted')}"
    return key, text, tone


def cluster_cp_pill(screen: FpkeScreen) -> tuple[str, str]:
    key, _text, tone = cluster_cp_view(screen)
    return {
        "active": tr("ui.bcm.pill_cp_active"),
        "ok": tr("ui.bcm.pill_cp_ok"),
        "outdated": tr("ui.bcm.pill_outdated"),
        "unknown": tr("ui.bcm.pill_unknown"),
        "never": "—",
    }[key], tone
