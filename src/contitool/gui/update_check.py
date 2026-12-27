"""Asks GitHub for the newest release in the background and offers it.

QtNetwork rather than urllib: it takes the system's certificate store (Schannel, Keychain), which a frozen Python
on macOS does not find on its own."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass

from PySide6.QtCore import QObject, QSettings, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QMessageBox, QWidget

from contitool import __version__
from contitool.gui import preferences
from contitool.i18n import tr
from contitool.updates import (
    CHANNEL_CANDIDATE,
    CHECK_EVERY,
    Release,
    newer_release,
    normalize_channel,
    releases_api_url,
)

# The official names stay as they are: an official ContiTool on this PC reads the same settings.
_LAST, _SKIP, _CHANNEL = "updates/last_check", "updates/skip", "updates/channel"
OFFICIAL_UPDATES = "updates/official"


@dataclass(frozen=True, slots=True)
class Source:
    """A release list, with its own cooldown and skipped version."""

    fork: bool
    last: str
    skip: str


FORK = Source(True, "updates/fork_last_check", "updates/fork_skip")
OFFICIAL = Source(False, _LAST, _SKIP)


def official_updates() -> bool:
    """Whether to report official releases too. Off by default: they lack the changes of this version."""
    return preferences.read_bool(OFFICIAL_UPDATES, False)


def get_update_channel() -> str:
    """Return the persisted update channel (`stable` or `candidate`), defaulting by build type."""
    return normalize_channel(QSettings().value(_CHANNEL, ""), current=__version__)


def set_update_channel(channel: str) -> str:
    """Persist the chosen update channel; reset cooldown and skipped version if it changed."""
    qs = QSettings()
    prev = get_update_channel()
    chosen = normalize_channel(channel, current=__version__)
    qs.setValue(_CHANNEL, chosen)
    if chosen != prev:
        for source in (FORK, OFFICIAL):
            qs.setValue(source.last, 0)
            qs.setValue(source.skip, "")
    return chosen


def channel_label(channel: str) -> str:
    """Human-readable localized name for an update channel."""
    if normalize_channel(channel, current=__version__) == CHANNEL_CANDIDATE:
        return tr("ui.update_check.candidate_release_candidates")
    return tr("ui.update_check.stable")


class UpdateChecker(QObject):
    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._win = window
        self._net = QNetworkAccessManager(self)
        self._busy = False

    def check(self, *, manual: bool) -> None:
        """`manual`: from the menu or Settings — always asks, and reports when up to date or unreachable.
        Otherwise at most once per CHECK_EVERY, silent unless a release the user has not skipped is out."""
        if self._busy:
            return
        now = time.time()
        sources = [
            source
            for source in ((FORK, OFFICIAL) if official_updates() else (FORK,))
            if manual or now - preferences.read_number(source.last, 0) >= CHECK_EVERY
        ]
        if sources:
            self._busy = True
            self._ask(sources, manual, get_update_channel(), [], "")

    def _ask(
        self, sources: list[Source], manual: bool, channel: str, found: list[tuple[Source, Release]], error: str
    ) -> None:
        """One repository after the other, so that the answers never open two boxes at once."""
        if not sources:
            self._busy = False
            self._report(manual, channel, found, error)
            return
        source, *rest = sources
        req = QNetworkRequest(QUrl(releases_api_url(channel, fork=source.fork)))
        req.setRawHeader(b"Accept", b"application/vnd.github+json")
        req.setRawHeader(b"User-Agent", f"ContiTool/{__version__}".encode())
        req.setTransferTimeout(10_000)
        reply = self._net.get(req)

        def done() -> None:
            failure = self._read(reply, source, channel, found)
            self._ask(rest, manual, channel, found, error or failure)

        reply.finished.connect(done)

    @staticmethod
    def _read(reply: QNetworkReply, source: Source, channel: str, found: list[tuple[Source, Release]]) -> str:
        """Add a newer release of this source to `found`. Returns the reason when it could not be asked."""
        reply.deleteLater()
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                raise ValueError(reply.errorString())
            data = json.loads(bytes(reply.readAll().data()))
        except ValueError as exc:
            return str(exc)
        QSettings().setValue(source.last, time.time())
        if release := newer_release(data, __version__, channel=channel, fork=source.fork):
            found.append((source, release))
        return ""

    def _report(self, manual: bool, channel: str, found: list[tuple[Source, Release]], error: str) -> None:
        for source, release in found:
            if manual or QSettings().value(source.skip, "") != release.version:
                self._offer(release, source)
        if not manual:
            return
        title = tr("ui.update_check.checking_updates")
        if error:
            QMessageBox.warning(self._win, title, tr("ui.update_check.could_not_reach_github_exc", exc=error))
        elif not found:
            QMessageBox.information(
                self._win,
                title,
                tr(
                    "ui.update_check.you_have_latest_contitool_version_update_channel",
                    version=__version__,
                    ch_txt=channel_label(channel),
                ),
            )

    def _offer(self, release: Release, source: Source = FORK) -> None:
        box = QMessageBox(self._win)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(tr("ui.update_check.contitool_update"))
        if not source.fork:
            box.setWindowTitle(tr("ui.update_check.official_title"))
            box.setText(tr("ui.update_check.official_out", version=release.version, installed=__version__))
            box.setInformativeText(tr("ui.update_check.official_note"))
        elif release.prerelease:
            box.setText(
                tr(
                    "ui.update_check.contitool_version_release_candidate_out_you_have",
                    version=release.version,
                    version_2=__version__,
                )
            )
            box.setInformativeText(
                tr("ui.update_check.early_preview_build_candidate_channel_some_features")
            )
        else:
            box.setText(
                tr(
                    "ui.update_check.contitool_version_out_you_have_version_2",
                    version=release.version,
                    version_2=__version__,
                )
            )
            box.setInformativeText(
                tr("ui.update_check.download_archive_unpack_it_into_new_folder")
            )
        download = box.addButton(tr("ui.update_check.download"), QMessageBox.ButtonRole.AcceptRole)
        notes = box.addButton(tr("ui.update_check.whats_new"), QMessageBox.ButtonRole.ActionRole)
        skip = box.addButton(tr("ui.update_check.skip_version"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(tr("ui.update_check.later"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is download:
            QDesktopServices.openUrl(QUrl(release.download))
        elif clicked is notes:
            QDesktopServices.openUrl(QUrl(release.page))
        elif clicked is skip:
            QSettings().setValue(source.skip, release.version)
