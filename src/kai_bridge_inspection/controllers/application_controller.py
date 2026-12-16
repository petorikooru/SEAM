"""Application metadata and GitHub release updates."""

from __future__ import annotations

import hashlib
import json
import platform
import re
import sys
from urllib.parse import urlsplit

from PySide6.QtCore import Property, QIODevice, QObject, QSaveFile, QTemporaryDir, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from kai_bridge_inspection import __version__

_REPO = "petorikooru/SEAM"


def _version_tuple(tag: str) -> tuple[int, ...]:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag)
    if match is None:
        raise ValueError("Invalid release version")
    return tuple(int(part) for part in match.groups())


def _windows_installer(release: dict[str, object]) -> tuple[str, str, int, str] | None:
    tag = release.get("tag_name")
    if not isinstance(tag, str):
        return None
    version = ".".join(map(str, _version_tuple(tag)))
    suffix = f"_v{version}_Windows_x64_Setup.exe"
    assets = release.get("assets")
    if not isinstance(assets, list):
        return None
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = asset.get("name")
        if not isinstance(name, str) or name not in {"SEAM" + suffix, "KAI_Bridge_Inspection" + suffix}:
            continue
        url, size, digest = (asset.get(key) for key in ("browser_download_url", "size", "digest"))
        if (not isinstance(url, str) or type(size) is not int or not 0 < size < 2**31
                or not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
            continue
        parsed = urlsplit(url)
        if (parsed.scheme == "https" and parsed.netloc == "github.com"
                and parsed.path == f"/{_REPO}/releases/download/{tag}/{name}"
                and not parsed.query and not parsed.fragment):
            return url, name, size, digest.removeprefix("sha256:")
    return None


class ApplicationController(QObject):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._network = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None
        self._installer: tuple[str, str, int, str] | None = None
        self._status = ""

    @Property(str, constant=True)
    def applicationName(self) -> str:
        return "SEAM"

    @Property(str, constant=True)
    def version(self) -> str:
        return __version__

    @Property(str, notify=changed)
    def updateStatus(self) -> str:
        return self._status

    @Property(bool, notify=changed)
    def updateBusy(self) -> bool:
        return self._reply is not None

    @Property(bool, notify=changed)
    def updateInstallable(self) -> bool:
        return self._installer is not None

    @Slot()
    def checkForUpdates(self) -> None:
        if self._reply is not None:
            return
        self._installer = None
        request = self._request(QUrl(f"https://api.github.com/repos/{_REPO}/releases/latest"))
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        reply = self._reply = self._network.get(request)
        self._set_status("Checking GitHub for updates…")

        def finished() -> None:
            self._reply = None
            try:
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                if status == 404:
                    self._set_status("GitHub returned no published stable release. Check repository access or release availability.")
                elif reply.error() != QNetworkReply.NetworkError.NoError:
                    self._set_status(f"Update check failed: {reply.errorString()}")
                else:
                    data = json.loads(bytes(reply.readAll()))
                    tag = data["tag_name"]
                    if _version_tuple(tag) <= _version_tuple(__version__):
                        self._set_status(f"Version {__version__} is up to date.")
                    else:
                        if sys.platform == "win32" and platform.machine().lower() in {"amd64", "x86_64"}:
                            self._installer = _windows_installer(data)
                        self._set_status(
                            f"Version {tag} is available."
                            if self._installer else
                            f"Version {tag} is available. Open GitHub Releases for installation packages."
                        )
            except (KeyError, AttributeError, TypeError, ValueError):
                self._set_status("GitHub returned invalid release information.")
            finally:
                reply.deleteLater()

        reply.finished.connect(finished)

    @Slot()
    def installUpdate(self) -> None:
        if self._installer is None or self._reply is not None:
            return
        url, expected_name, expected_size, expected_digest = self._installer
        directory = QTemporaryDir()
        path = directory.filePath(expected_name)
        output = QSaveFile(path)
        if not directory.isValid() or not output.open(QIODevice.OpenModeFlag.WriteOnly):
            self._set_status("Could not create a temporary installer file.")
            return
        reply = self._reply = self._network.get(self._request(QUrl(url)))
        digest = hashlib.sha256()
        received = 0
        failed = False
        self._set_status("Downloading the update…")

        def read() -> None:
            nonlocal received, failed
            chunk = bytes(reply.readAll())
            received += len(chunk)
            if received > expected_size or output.write(chunk) != len(chunk):
                failed = True
                reply.abort()
                return
            digest.update(chunk)

        def finished() -> None:
            self._reply = None
            reply.deleteLater()
            if (failed or reply.error() != QNetworkReply.NetworkError.NoError
                    or received != expected_size or digest.hexdigest() != expected_digest):
                output.cancelWriting()
                self._set_status("Update download failed or could not be verified.")
            elif not output.commit():
                self._set_status("Could not save the verified installer.")
            elif QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
                directory.setAutoRemove(False)
                self._set_status("Verified installer opened. Follow the setup prompts.")
            else:
                self._set_status("Could not open the verified installer.")

        reply.readyRead.connect(read)
        reply.finished.connect(finished)

    @Slot()
    def openReleases(self) -> None:
        QDesktopServices.openUrl(QUrl(f"https://github.com/{_REPO}/releases"))

    @staticmethod
    def _request(url: QUrl) -> QNetworkRequest:
        request = QNetworkRequest(url)
        request.setRawHeader(b"User-Agent", b"SEAM-desktop")
        request.setTransferTimeout(15_000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        return request

    def _set_status(self, status: str) -> None:
        self._status = status
        self.changed.emit()
