"""Desktop role selection, tray lifecycle and asynchronous remote requests."""

from __future__ import annotations

import secrets
from typing import Any

from PySide6.QtCore import Property, QObject, QSettings, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QWindow
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtWebSockets import QWebSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from kai_bridge_inspection.application.lan import PREFIX, private_host, seal, unseal
from kai_bridge_inspection.application.sharing import MAX_BYTES, SharingServer, token, valid_key
from kai_bridge_inspection.controllers.backend_controller import BackendController


def valid_endpoint(url: QUrl) -> bool:
    return (
        url.isValid()
        and bool(url.host())
        and not url.userInfo()
        and not url.hasQuery()
        and not url.hasFragment()
        and (
            url.scheme() == "wss"
            or (
                url.scheme() == "ws"
                and private_host(url.host())
                and 1024 <= url.port() <= 65535
                and url.path() in ("", "/")
            )
        )
    )


class Workstation(QObject):
    changed = Signal()
    response = Signal(dict)

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self.config = QSettings("SEAM", "Workstation")
        self.role = str(self.config.value("role", "Standalone"))
        self.url = QUrl(str(self.config.value("url", "ws://127.0.0.1:8765")))
        self.port = int(str(self.config.value("port", "8765")))
        self.bind_host = str(self.config.value("listenHost", "127.0.0.1"))
        self.tray = QSystemTrayIcon(app.windowIcon(), self)
        self.tray.setToolTip("SEAM · " + self.role)
        self.menu = QMenu()
        self.menu.addAction("Show SEAM", self.show)
        if self.role != "Client":
            self.menu.addAction("Start server", self.start)
            self.menu.addAction("Stop server", self.stop)
        self.menu.addSeparator()
        self.menu.addAction("Exit SEAM", self.exit_app)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.activated)
        self.exiting = False
        self.backend: BackendController | None = None
        self.server: SharingServer | None = None
        self.socket: QWebSocket | None = None
        self.message = self.role
        self.enable_tray(bool(self.config.value("background", False, type=bool)))

    def enable_tray(self, enabled: bool) -> None:
        self.tray.setVisible(enabled and QSystemTrayIcon.isSystemTrayAvailable())
        self.changed.emit()

    @Property(str, notify=changed)
    def status(self) -> str:
        return self.message

    @Slot(str)
    def report(self, message: str) -> None:
        self.message = message
        self.tray.setToolTip("SEAM · " + message)
        self.changed.emit()

    @Slot(result="QVariantMap")
    def preferences(self) -> dict[str, Any]:
        saved = QUrl(str(self.config.value("url", "ws://127.0.0.1:8765")))
        addresses = sorted(
            {
                addr.toString()
                for addr in QNetworkInterface.allAddresses()
                if private_host(addr.toString()) and not addr.isLoopback()
            }
        )
        return {
            "role": self.config.value("role", "Standalone"),
            "addresses": [*addresses, "127.0.0.1"],
            "listenHost": self.config.value("listenHost", addresses[0] if addresses else "127.0.0.1"),
            "host": saved.toString() if saved.scheme() == "wss" else saved.host(),
            "clientPort": str(saved.port(8765)),
            "port": self.config.value("port", "8765"),
            "background": self.tray.isVisible(),
        }

    @Slot(str, result=bool)
    def copyAccessKey(self, key: str) -> bool:
        key = key or str(self.config.value("serverAccessKey", ""))
        if not valid_key(key):
            return False
        QApplication.clipboard().setText(key)
        return True

    @Slot(result=str)
    def generateAccessKey(self) -> str:
        return secrets.token_hex(32)

    @Slot(str, str, str, bool, result=str)
    @Slot(str, str, str, bool, str, result=str)
    def configure(self, role: str, host: str, port: str, background: bool, access_key: str = "") -> str:
        if role not in ("Standalone", "Client", "Server"):
            return "Invalid role"
        if access_key and not valid_key(access_key):
            return "Enter a valid access key."
        secure_url = role == "Client" and host.startswith("wss://")
        if role != "Standalone" and not secure_url:
            if not private_host(host):
                return "Enter a private IPv4 address or 127.0.0.1."
            if not port.isdecimal() or len(port) > 5 or not 1024 <= int(port) <= 65535:
                return "Choose a port between 1024 and 65535."
        if role == "Client":
            url = QUrl(host if secure_url else f"ws://{host}:{int(port)}")
            if not valid_endpoint(url):
                return "Check the server address."
            self.config.setValue("url", url.toString())
        if role == "Server":
            self.config.setValue("listenHost", host)
            self.config.setValue("port", port)
        if access_key and role in ("Server", "Client"):
            self.config.setValue(role.lower() + "AccessKey", access_key)
        self.config.setValue("role", role)
        self.config.setValue("background", background)
        self.config.sync()
        if self.config.status() != QSettings.Status.NoError:
            return "Could not save workstation settings."
        self.enable_tray(background)
        if background and not self.tray.isVisible():
            return "Saved. No system tray detected. Closing exits SEAM. Restart to change roles."
        return "Saved. Restart SEAM to apply role or connection changes."

    def attach(self, window: QObject, backend: BackendController | None) -> None:
        if not isinstance(window, QWindow):
            raise TypeError("Expected a desktop window")
        self.window = window
        self.backend = backend
        if backend and self.role == "Server":
            self.server = SharingServer(backend, str(self.config.value("serverAccessKey", "")))
            self.server.status.connect(self.report)
            self.server.start(self.port, self.bind_host)

    @Slot(result=bool)
    def hideOnClose(self) -> bool:
        if self.exiting or not self.tray.isVisible() or not QSystemTrayIcon.isSystemTrayAvailable():
            return False
        self.window.hide()
        return True

    def activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show()

    @Slot()
    def show(self) -> None:
        if self.window.windowState() == Qt.WindowState.WindowMinimized:
            self.window.showNormal()
        else:
            self.window.show()
        self.window.raise_()
        self.window.requestActivate()

    @Slot()
    def start(self) -> None:
        if self.backend and not self.exiting:
            self.backend.startServices()
            self.backend.daemon_controller.startCollection()
            self.report("Collection started")
            if self.server:
                self.server.start(self.port, self.bind_host)

    @Slot()
    def stop(self) -> None:
        if self.server:
            self.server.stop()
        if self.backend:
            self.backend.daemon_controller.stopNodeRed()
            self.backend.stopInfluxDB()
        self.report("Server stopped")

    @Slot()
    def exit_app(self) -> None:
        self.exiting = True
        self.show()
        self.window.close()

    @Slot()
    def endSharing(self) -> None:
        if self.server:
            self.server.stop()

    @Slot()
    def shutdown(self) -> None:
        self.tray.hide()
        if self.socket:
            self.socket.abort()
        if self.server:
            self.server.shutdown()

    @Slot("QVariantMap")
    def request(self, data: dict[str, Any]) -> None:
        if self.socket or self.role != "Client":
            return
        key = str(self.config.value("clientAccessKey", "")) or token() or token("SEAM_VIEW_TOKEN")
        if not key or not valid_endpoint(self.url):
            self.response.emit(
                {"error": "Check the server address and paste its access key in Workstation settings."}
            )
            return
        socket = QWebSocket(parent=self)
        self.socket = socket
        socket.setMaxAllowedIncomingMessageSize(MAX_BYTES)
        socket.setMaxAllowedIncomingFrameSize(MAX_BYTES)

        reply_id = secrets.token_hex(32)
        sent = False

        def finish(raw: str = "") -> None:
            if self.socket is not socket:
                return
            self.socket = None
            socket.abort()
            socket.deleteLater()
            try:
                reply = unseal(key, "reply/" + reply_id, raw)
            except (ValueError, RecursionError):
                reply = {"error": "No valid reply. Verify server state before retrying a write."}
            self.response.emit(reply)

        def receive(raw: str) -> None:
            nonlocal sent
            if sent:
                finish(raw)
            elif raw.startswith(PREFIX) and len(raw) == len(PREFIX) + 64:
                sent = True
                socket.sendTextMessage(seal(key, raw, {**data, "reply_id": reply_id}))
            else:
                finish()

        socket.textMessageReceived.connect(receive)
        socket.disconnected.connect(finish)
        socket.errorOccurred.connect(lambda _: finish())
        QTimer.singleShot(32000, socket, finish)
        socket.open(self.url)
