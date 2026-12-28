"""Hide credentials and personal data in text that leaves the PC: computer and account names, folders, addresses,
serial numbers, and long data blocks. Vehicle keys and VIN / FAZIT are masked by `contitool.report.mask_ids`, which
runs these rules too. When a rule cannot tell harmless data from private data, it hides it."""

from __future__ import annotations

import os
import platform
import re

from contitool.localization.catalog import bundled

HIDDEN = "[REDACTED]"

# Whole, or cut short by the end of a log line or of the log: then the lines that can only be key data go.
_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY-----"
    r"(?:(?:(?!-----BEGIN)[\s\S]){0,8000}?-----END [A-Z0-9 ]{0,40}PRIVATE KEY-----"
    r"|(?:(?:\r?\n|\\n)[A-Za-z0-9+/=]*(?=\r?\n|\\n|[\"']|\Z))*)"
)
_CREDENTIAL = re.compile(
    r"(?<![A-Za-z])((?:password|passwd|passphrase|pwd|secret|token|api[_-]?key|authorization|cookie|user[_-]?name)"
    r"[\"']?\s*[:=]\s*)(?:(\")(?:\\.|[^\"\\\n])*\"|(')(?:\\.|[^'\\\n])*'|\[REDACTED\]|(?:(?:bearer|basic)\s+)?[^\s\"',;}\]]+)",
    re.IGNORECASE,
)
_BEARER = re.compile(r"\b(bearer|basic)\s+[A-Za-z0-9+/_.=~-]{12,}", re.IGNORECASE)
_TOKEN = re.compile(r"\b(?:gh[pousr]_|github_pat_|glpat-|xox[abprs]-|sk-|AKIA)[A-Za-z0-9_-]{12,}")
_URL_LOGIN = re.compile(r"(://)[^/\s:@\"']+(?::[^/\s@\"']*)?@")
_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_MAC = re.compile(r"(?<![0-9a-f:-])[0-9a-f]{2}([:-])(?:[0-9a-f]{2}\1){4}[0-9a-f]{2}(?![0-9a-f:-])", re.IGNORECASE)
_OCTET = r"(?:25[0-5]|2[0-4]\d|1?\d?\d)"
_LAN_ADDRESS = re.compile(
    rf"(?<![\d.])(?:10\.{_OCTET}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.{_OCTET}\.{_OCTET}(?![\d.]*\d)"
    rf"|(?<=//)(?!127\.){_OCTET}(?:\.{_OCTET}){{3}}(?!\d)"
)
# The label of the serial number in the log, in every bundled language.
_SERIAL_LABELS = "|".join(re.escape(c.messages["labels.can.workflows.serial_number"]) for c in bundled().values())
_SERIAL = re.compile(
    rf"((?<![A-Za-z])(?:serial(?:[ _-]?(?:number|no\.?))?|s/n)[\"']?|{_SERIAL_LABELS})"
    r"((?:\s*\([^)\n]{1,24}\))?\s*[:=\uff1a#]\s*[\"']?)(?=[\w./-]*\d)[\w./-]{5,}",
    re.IGNORECASE,
)
# usb-FTDI_FT232R_USB_UART_A50285BI-if00-port0, tty.usbserial-A50285BI: the end is the adapter's serial number
_SERIAL_DEVICE = re.compile(r"(/dev/(?:serial/by-id/usb-|(?:tty|cu)\.usb[a-z]*-?))[\w.:-]+", re.IGNORECASE)
_VCRN = re.compile(r"(VCRN(?![A-Za-z])(?:[^\n0-9A-Fa-f]|[0-9A-Fa-f](?![0-9A-Fa-f]{9})){0,40}?)(?:0x)?[0-9A-F]{10}(?![0-9A-F])", re.IGNORECASE)
_FEC_ACTIVATION = re.compile(r"(?<![0-9A-F])(1107[0-9A-F]{8}[0-9A-F]{2})[0-9A-F]{10}(?![0-9A-F])", re.IGNORECASE)  # ends with the VCRN
_KEY_ID = re.compile(r"((?:key|serial)[ _]?id(?:_hex)?[\"']?\s*[:=]\s*[\"']?(?:0x)?)[0-9A-F]{8}(?![0-9A-F])", re.IGNORECASE)

_VEHICLE_ID = re.compile(rb"[A-HJ-NPR-Z0-9]{11}[A-HJ-NPR-Z0-9]{2}\d{4}|[A-Z0-9]{3}-[A-Z0-9]{3}\d{2}\.\d{2}\.\d{2}\d{4}", re.IGNORECASE)
_LONG_HEX = re.compile(r"(?<![0-9a-f])[0-9a-f]{33,}", re.IGNORECASE)
_SPACED_HEX = re.compile(r"(?<![0-9a-f])[0-9a-f]{2}(?:[ :-][0-9a-f]{2}){16,}(?![0-9a-f])", re.IGNORECASE)
# A frame or the start of a UDS request in an error message ("timeout for 2e00be…"): 7 to 15 bytes that can be a piece
# of a key. Not after "data" of a trace line, nor with the leading CAN ID of a driver log, nor 20261228181530.
_FRAME = re.compile(
    r"(?<![0-9a-z_.])(?<!\"data\":\")(?<!\"data\": \")(0x)?(?!0000|20\d{12}(?!\d))([0-9a-f]{6})(?:[0-9a-f]{2}){4,12}(?![0-9a-z_])",
    re.IGNORECASE,
)
_DIGEST_NAME = re.compile(r"(?:sha|hash|digest|md5|ripemd)[^\n]{0,60}$", re.IGNORECASE)

# A folder can carry a customer's name: "D:\Customers\Mario Rossi\dump.bin". Segments may contain spaces, and JSON
# doubles the backslashes.
_FOLDERS = re.compile(
    r"(?<![A-Za-z0-9])((?:~|[A-Za-z]:|\\\\(?:\\\\)?[^\\/:*?\"<>|\s]+|/(?:home|Users|media|mnt|run/media|Volumes)(?=/))[\\/]+)"
    r"((?:[^\\/:*?\"<>|\r\n]+[\\/]+)*)"
    r"((?:(?!\s[A-Za-z]:[\\/])[^\\/:*?\"'<>|\r\n(),;\[\]])*)"
)
_FILE_NAME = re.compile(r".*?(\.[A-Za-z0-9]{1,5})(?![A-Za-z0-9])")
_SYSTEM_FOLDERS = ("windows", "program files", "program files (x86)", "programdata")
_OWN_FOLDER = re.compile(r"(?:mqb_)?contitool\w*$|contitool[ -][\w.-]+$|site-packages$|_internal$|_MEI\d+$", re.IGNORECASE)
_KNOWN_CONTENT = re.compile(r"contitool_runs$|site-packages$|_internal$|_MEI\d+$", re.IGNORECASE)  # only the program fills these
_COMMON_NAMES = frozenset({
    "user", "users", "utente", "admin", "administrator", "root", "runner", "guest", "test", "public", "default",
    "home", "localhost", "system", "desktop", "laptop", "windows", "contitool", "adapter", "python", "error",
})


def _hide_folders(match: re.Match[str]) -> str:
    root, folders, name = match.groups()
    parts = [part for part in re.split(r"[\\/]+", folders) if part]
    if re.match(r"[A-Za-z]:", root) and (parts[0] if parts else name.strip()).lower() in _SYSTEM_FOLDERS:
        return match.group(0)
    if not parts and not name.strip():
        return match.group(0)
    start = "~/" if root.startswith("~") else ""
    pieces = re.split(r"([\\/]+)", folders)  # folder, separator, folder, separator, ""
    known = next((i for i, part in enumerate(parts) if _KNOWN_CONTENT.match(part)), None)
    if known is None and re.search(r"\.py\b", name):  # a source file of the program, in a traceback
        known = next((i for i, part in enumerate(parts) if _OWN_FOLDER.match(part)), None)
    above = []
    for part in parts[:known]:  # of the folders above, only the program's own are named
        shown = part if _OWN_FOLDER.match(part) else "…"
        if shown != "…" or above[-1:] != ["…"]:
            above.append(shown)
    if not start and above[:1] != ["…"]:
        above.insert(0, "…")
    prefix = start + "".join(part + "/" for part in above)
    if known is not None:
        return prefix + "".join(pieces[known * 2:]) + name
    if _OWN_FOLDER.match(name.strip()):
        return prefix + name
    file = _FILE_NAME.match(name)
    return prefix + (f"[file]{file[1]}{name[file.end():]}" if file else f"[path]{name[len(name.rstrip()):]}")


def _hide_block(match: re.Match[str]) -> str:
    """More than 16 bytes in a row: a container, a memory block or a UDS answer. Only sums and coding are kept."""
    text = match.group(0)
    digits = re.sub(r"[^0-9A-Fa-f]", "", text)
    if digits == text and len(digits) % 2 == 0 and not _VEHICLE_ID.search(bytes.fromhex(digits)):
        if len(digits) == 40:  # long coding, SHA-1
            return text
        if len(digits) == 64 and _DIGEST_NAME.search(match.string, max(0, match.start() - 70), match.start()):
            return text
    return HIDDEN


def _hide_frame(match: re.Match[str]) -> str:
    """Keep the service and the identifier, which say what was asked."""
    if _DIGEST_NAME.search(match.string, max(0, match.start() - 70), match.start()):
        return match.group(0)
    return f"{match.group(1) or ''}{match.group(2)}{HIDDEN}"


def _machine_names() -> list[tuple[re.Pattern[str], str]]:
    out = []
    for names, label in (
        ((os.environ.get("USERNAME"), os.environ.get("USER"), os.environ.get("LOGNAME")), "[user]"),
        ((os.environ.get("COMPUTERNAME"), os.environ.get("HOSTNAME"), platform.node()), "[computer]"),
    ):
        for name in {n.strip().lower() for n in names if n}:
            if len(name) >= 3 and name not in _COMMON_NAMES:
                out.append((re.compile(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", re.IGNORECASE), label))
    return out


def _credential(match: re.Match[str]) -> str:
    quote = match.group(2) or match.group(3) or ""
    return f"{match.group(1)}{quote}{HIDDEN}{quote}"


def mask_private_keys(text: str) -> str:
    """The one rule that spans lines: run it before cutting a long log into pieces."""
    return _PRIVATE_KEY.sub(HIDDEN, text)


def mask_frames(text: str) -> str:
    """Last of all: a labelled key of the same length must go whole, not keep its first bytes."""
    return _FRAME.sub(_hide_frame, text)


def mask_private(text: str) -> str:
    """Everything except vehicle keys, VIN and FAZIT; the home folder must already read "~"."""
    text = _CREDENTIAL.sub(_credential, text)
    text = _BEARER.sub(rf"\1 {HIDDEN}", text)
    text = _TOKEN.sub(HIDDEN, text)
    text = _URL_LOGIN.sub(rf"\1{HIDDEN}@", text)
    text = _EMAIL.sub("[email]", text)
    text = _FOLDERS.sub(_hide_folders, text)
    text = _SERIAL_DEVICE.sub(rf"\1{HIDDEN}", text)
    text = _SERIAL.sub(rf"\1\2{HIDDEN}", text)
    text = _VCRN.sub(rf"\1{HIDDEN}", text)
    text = _FEC_ACTIVATION.sub(rf"\1{HIDDEN}", text)
    text = _KEY_ID.sub(rf"\1{HIDDEN}", text)
    text = _LONG_HEX.sub(_hide_block, text)
    text = _SPACED_HEX.sub(_hide_block, text)
    text = _MAC.sub("[address]", text)
    text = _LAN_ADDRESS.sub("[address]", text)
    for pattern, label in _machine_names():
        text = pattern.sub(label, text)
    return text
