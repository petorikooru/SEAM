"""Node-RED stream controller exposed through the legacy daemon QML contract.

The class name and QML properties are retained to avoid a broad UI migration.
No MQTT client, Sparkplug decoder, parser daemon, or local IPC server is used by
the desktop runtime. Node-RED owns those responsibilities and publishes only
canonical JSON over named WebSocket endpoints.
"""

from __future__ import annotations

import logging
import os
import shutil
from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import Property, QIODevice, QObject, QProcess, QTimer, QUrl, Signal, Slot
from PySide6.QtNetwork import QAbstractSocket, QTcpSocket
from PySide6.QtWebSockets import QWebSocket, QWebSocketProtocol

from kai_bridge_inspection.domain.enums import DropPolicy
from kai_bridge_inspection.domain.models import TelemetryPoint
from kai_bridge_inspection.ipc.protocol import telemetry_point_to_dict
from kai_bridge_inspection.nodered.payload import NodeRedPayloadError, parse_node_red_payload
from kai_bridge_inspection.settings.influx import INFLUX_SETUP_REQUIRED
from kai_bridge_inspection.settings.repository import SettingsRepository
from kai_bridge_inspection.telemetry.batch_writer import TelemetryBatchWriter
from kai_bridge_inspection.telemetry.influx_repository import InfluxTelemetryRepository

LOGGER = logging.getLogger(__name__)


def _live_batch(points: Sequence[TelemetryPoint], limit: int = 1_000) -> tuple[TelemetryPoint, ...]:
    if len(points) <= limit:
        return tuple(points)
    channels: dict[tuple[str, str], deque[int]] = defaultdict(deque)
    for index, point in enumerate(points):
        channels[(point.device_id, point.metric_name)].append(index)
    # Round-robin newest points across channels, then restore commit order.
    active = deque(sorted(channels.values(), key=lambda indexes: indexes[-1], reverse=True))
    selected: list[int] = []
    while active and len(selected) < limit:
        indexes = active.popleft()
        selected.append(indexes.pop())
        if indexes:
            active.append(indexes)
    return tuple(points[index] for index in sorted(selected))


class DaemonController(QObject):
    """Connect Node-RED WebSocket Out endpoints to the existing widget facade."""

    stateChanged = Signal()
    statusChanged = Signal("QVariant")
    telemetryBatch = Signal("QVariant")
    errorOccurred = Signal(str)
    nodeRedReady = Signal(QUrl, str)
    nodeRedInstallNeeded = Signal()
    nodeRedProcessChanged = Signal()
    nodeRedServiceChanged = Signal(bool)
    _batchCommitted = Signal(object)
    storageError = Signal(str)

    def __init__(
        self,
        settings: SettingsRepository,
        telemetry_repository: InfluxTelemetryRepository,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._node_red_probe: QTcpSocket | None = None
        self._node_red_probe_url = QUrl()
        self._node_red_manual_request = False
        self._node_red_process: QProcess | None = None
        self._node_red_process_port = 0
        self._node_red_stopping = False
        self._state = "STOPPED"
        self._running = False
        self._collection_enabled = False
        self._mqtt_connected = False  # compatibility name: means a Node-RED stream is connected
        self._ipc_connected = False  # compatibility name: no longer used
        self._last_error = ""
        self._sockets: dict[str, QWebSocket] = {}
        self._connected_endpoints: set[str] = set()
        self._server_config: tuple[str, str] | None = None
        self._endpoint_streams: dict[str, tuple[str, frozenset[str]]] = {}
        self._metric_units: dict[str, str] = {}
        self._repository = telemetry_repository
        self._writer = TelemetryBatchWriter(
            self._repository,
            queue_capacity=2_048,
            batch_size=1_000,
            flush_interval_seconds=0.35,
            drop_policy=DropPolicy.DROP_NEWEST,
            on_batch_written=self._on_batch_written,
            on_write_error=self.storageError.emit,
        )
        self._batchCommitted.connect(self._publish_committed_batch)
        self._reconnect_timer = QTimer(self)
        self._reconnect_timer.setInterval(3_000)
        self._reconnect_timer.timeout.connect(self._ensure_connections)
        self._reconnect_timer.start()
        self._initial_collection = QTimer(self, singleShot=True)
        self._initial_collection.timeout.connect(self.startCollection)
        if self._settings.get_setting("data_gathering", "true") == "true":
            self._initial_collection.start(0)

    @Property(str, notify=stateChanged)
    def state(self) -> str:
        return self._state

    @Property(bool, notify=stateChanged)
    def running(self) -> bool:
        return self._running

    @Property(bool, notify=stateChanged)
    def collectionEnabled(self) -> bool:
        return self._collection_enabled

    @Property(bool, notify=stateChanged)
    def mqttConnected(self) -> bool:
        """Compatibility property: true when at least one Node-RED endpoint is live."""
        return self._mqtt_connected

    @Property(bool, notify=stateChanged)
    def ipcConnected(self) -> bool:
        return self._ipc_connected

    @Property(str, notify=stateChanged)
    def lastError(self) -> str:
        return self._last_error

    @Property(int, notify=stateChanged)
    def connectedEndpointCount(self) -> int:
        return len(self._connected_endpoints)

    @Slot(str, result=bool)
    def isEndpointConnected(self, endpoint: str) -> bool:
        normalized = endpoint.strip().strip("/")
        return bool(normalized and normalized in self._connected_endpoints)

    @Slot()
    def connectStreams(self) -> None:
        self._close_sockets()
        self.connectNodeRed(
            self._settings.get_setting("nr_address", "127.0.0.1"),
            self._settings.get_setting("nr_port", "1880"),
        )
        self.startCollection()

    @Slot(str, str)
    def connectNodeRed(self, address: str, port: str) -> None:
        self._connect_node_red(address, port, automatic=False)

    def start_local_node_red(self, address: str, port: str) -> None:
        self._connect_node_red(address, port, automatic=True)

    @Property(bool, notify=nodeRedProcessChanged)
    def nodeRedProcessActive(self) -> bool:
        return self._node_red_process is not None or self._node_red_probe is not None

    @Property(bool, notify=nodeRedProcessChanged)
    def nodeRedConnecting(self) -> bool:
        return self._node_red_probe is not None

    def _connect_node_red(self, address: str, port: str, *, automatic: bool) -> None:
        if address == "::1":
            address = "[::1]"
        url = QUrl(address if "://" in address else "http://" + address)
        if (not url.isValid() or url.scheme() not in {"http", "https"} or not url.host()
                or url.userInfo() or not port.isdecimal() or not 1 <= int(port) <= 65535):
            self.nodeRedReady.emit(QUrl(), "Enter a valid Node-RED HTTP or HTTPS host and port.")
            return
        url.setPort(int(port))
        if (self._settings.get_setting("nr_launch_local", "true") != "true"
                or url.host().lower() not in {"localhost", "127.0.0.1", "::1"}):
            if not automatic:
                self._cancel_node_red_probe()
                self.nodeRedReady.emit(url, "")
            return
        if self._node_red_stopping:
            self.nodeRedReady.emit(url, "Node-RED is stopping. Connect again once it has stopped.")
            return
        if self._node_red_probe is not None:
            if self._node_red_probe_url == url:
                self._node_red_manual_request |= not automatic
                return
            self._cancel_node_red_probe()
        log_path = self._settings.database_path.with_name("node-red.log")
        probe = QTcpSocket(self)
        self._node_red_probe = probe
        self._node_red_probe_url = url
        self._node_red_manual_request = not automatic
        self.nodeRedProcessChanged.emit()
        timer = QTimer(probe)
        timer.setInterval(500)
        timer.setSingleShot(True)
        attempts = 0
        launched: QProcess | None = None

        def finish(error: str = "", install: bool = False) -> None:
            if self._node_red_probe is not probe:
                return
            manual = self._node_red_manual_request
            self._cancel_node_red_probe()
            self.nodeRedReady.emit(url, error)
            if error and not manual:
                LOGGER.warning("Node-RED startup: %s", error)
            if install and manual:
                self.nodeRedInstallNeeded.emit()

        def poll() -> None:
            if self._node_red_probe is not probe:
                return
            probe.abort()
            probe.connectToHost(url.host(), url.port())
            timer.start()

        def retry() -> None:
            nonlocal attempts, launched
            if self._node_red_probe is not probe:
                return
            attempts += 1
            if launched is not None and self._node_red_process is not launched:
                finish(f"Node-RED exited before opening its configured port. Check {log_path}.")
                return
            if self._node_red_process is None:
                if self._settings.get_setting("nr_launch_local", "true") != "true":
                    finish()
                    return
                program = shutil.which("node-red") if os.name != "nt" else None
                args = ["--port", str(url.port())]
                if os.name == "nt":
                    shim = shutil.which("node-red.cmd")
                    npm_dir = Path(shim).parent if shim else Path(os.environ.get("APPDATA", Path.home())) / "npm"
                    script = npm_dir / "node_modules" / "node-red" / "red.js"
                    if script.is_file():
                        program = shutil.which("node.exe")
                        args.insert(0, str(script))
                if not program:
                    finish("Node-RED or its Node.js runtime was not found.", install=True)
                    return
                process = QProcess(self)
                process.setProgram(program)
                process.setArguments(args)
                process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
                process.setStandardOutputFile(str(log_path), QIODevice.OpenModeFlag.Append)
                process.started.connect(lambda: self.nodeRedServiceChanged.emit(True))
                process.finished.connect(lambda *_: self._node_red_process_ended(process))

                def process_error(error: QProcess.ProcessError) -> None:
                    if error == QProcess.ProcessError.FailedToStart:
                        self._node_red_process_ended(process, started=False)
                        finish(f"Node-RED could not be started: {process.errorString()}")

                process.errorOccurred.connect(process_error)
                self._node_red_process = launched = process
                self._node_red_process_port = url.port()
                process.start()
            elif self._node_red_process_port != url.port():
                finish("Disconnect the Node-RED process started by SEAM before changing its port.")
                return
            if attempts >= 40:
                finish("Node-RED did not start listening on the configured port.")
                return
            poll()

        def connected() -> None:
            timer.stop()
            finish()
            self._ensure_connections()

        probe.connected.connect(connected)
        timer.timeout.connect(retry)
        poll()

    def _cancel_node_red_probe(self) -> None:
        probe = self._node_red_probe
        self._node_red_probe = None
        if probe is not None:
            probe.abort()
            probe.deleteLater()
            self.nodeRedProcessChanged.emit()

    def _node_red_process_ended(self, process: QProcess, *, started: bool = True) -> None:
        if self._node_red_process is process:
            self._node_red_process = None
            self._node_red_stopping = False
            self.nodeRedProcessChanged.emit()
            process.deleteLater()
            if started:
                self.nodeRedServiceChanged.emit(False)

    @Slot()
    def stopNodeRed(self) -> None:
        self.stopDaemon()
        process = self._node_red_process
        if process is None or self._node_red_stopping:
            return
        self._node_red_stopping = True
        if process.state() == QProcess.ProcessState.Starting:
            process.started.connect(process.terminate)
        process.terminate()
        QTimer.singleShot(5_000, lambda: self._kill_node_red(process))

    def _kill_node_red(self, process: QProcess) -> None:
        if self._node_red_process is process and process.state() != QProcess.ProcessState.NotRunning:
            process.kill()

    @Slot()
    def startDaemon(self) -> None:
        self.startCollection()

    @Slot()
    def stopDaemon(self) -> None:
        self._initial_collection.stop()
        self._collection_enabled = False
        self._cancel_node_red_probe()
        self._close_sockets()
        self._last_error = ""
        self._set_state("Stopped", running=False, connected=False)

    @Slot()
    def restartDaemon(self) -> None:
        self._close_sockets()
        self.startCollection()

    @Slot()
    def startCollection(self) -> None:
        self._initial_collection.stop()
        self._collection_enabled = True
        self._running = True
        self._state = "Connecting"
        self._last_error = ""
        self.stateChanged.emit()
        self._ensure_connections()

    @Slot()
    def pauseCollection(self) -> None:
        self._initial_collection.stop()
        self._collection_enabled = False
        self._close_sockets()
        self._set_state("Paused", running=True, connected=False)

    @Slot()
    def resumeCollection(self) -> None:
        self.startCollection()

    @Slot()
    def reloadSettings(self) -> None:
        if self._collection_enabled:
            self._ensure_connections()
        else:
            self.refreshStatus()

    @Slot()
    def refreshStatus(self) -> None:
        self.statusChanged.emit(self._status_snapshot())

    @property
    def owns_node_red_process(self) -> bool:
        process = self._node_red_process
        return process is not None and process.state() != QProcess.ProcessState.NotRunning

    def wait_for_node_red_exit(self) -> None:
        process = self._node_red_process
        if process is not None and not process.waitForFinished(5_000):
            self._kill_node_red(process)
            process.waitForFinished(2_000)

    def close(self) -> None:
        self.stopNodeRed()
        self.wait_for_node_red_exit()
        self.close_telemetry()

    def close_telemetry(self) -> None:
        self._writer.flush(timeout_seconds=5.0)
        self._writer.stop(timeout_seconds=5.0)
        self._repository.close()

    @Slot()
    def _ensure_connections(self) -> None:
        if not self._collection_enabled:
            return
        if not self._repository.configured:
            self._collection_enabled = False
            self._fail(INFLUX_SETUP_REQUIRED)
            return
        server_config = (
            self._settings.get_setting("nr_address", "127.0.0.1"),
            self._settings.get_setting("nr_port", "1880"),
        )
        if server_config != self._server_config:
            self._close_sockets()
            self._server_config = server_config
        streams = {
            path: binding for path, binding in self._settings.list_node_red_sensor_streams().items()
            if binding[0]
        }
        for endpoint in self._sockets.keys() - streams.keys():
            self._remove_socket(endpoint)
        for endpoint, binding in streams.items():
            if self._endpoint_streams.get(endpoint) != binding and endpoint in self._sockets:
                self._remove_socket(endpoint)
            if endpoint not in self._sockets:
                self._sockets[endpoint] = self._create_socket(endpoint)
        self._endpoint_streams = streams
        self._metric_units = self._settings.list_node_red_metric_units()
        if not streams:
            self._fail("No Node-RED WebSocket paths are configured")
            return
        for endpoint, socket in tuple(self._sockets.items()):
            if socket.state() != QAbstractSocket.SocketState.UnconnectedState:
                continue
            try:
                endpoint_url = self._endpoint_url(endpoint)
            except ValueError as exc:
                self._fail(f"Invalid Node-RED endpoint configuration: {exc}")
                return
            socket.open(endpoint_url)
        state = "Running" if self._connected_endpoints else "Connecting"
        if self._state != state:
            self._state = state
            self.stateChanged.emit()
        self.refreshStatus()

    def _create_socket(self, endpoint: str) -> QWebSocket:
        socket = QWebSocket("", QWebSocketProtocol.Version.VersionLatest, self)
        socket.connected.connect(partial(self._on_connected, endpoint))
        socket.disconnected.connect(partial(self._on_disconnected, endpoint))
        socket.textMessageReceived.connect(partial(self._on_text_message, endpoint))
        socket.binaryMessageReceived.connect(partial(self._on_binary_message, endpoint))
        socket.errorOccurred.connect(partial(self._on_socket_error, endpoint))
        return socket

    def _endpoint_url(self, endpoint: str) -> QUrl:
        raw_host = self._settings.get_setting("nr_address", "127.0.0.1").strip()
        port = self._settings.get_setting("nr_port", "1880").strip() or "1880"
        parsed = urlsplit(raw_host if "://" in raw_host else f"http://{raw_host}")
        scheme = "wss" if parsed.scheme in {"https", "wss"} else "ws"
        host = parsed.hostname or "127.0.0.1"
        configured_port = parsed.port or int(port)
        if not 1 <= configured_port <= 65_535:
            raise ValueError("port must be between 1 and 65535")
        base_path = parsed.path.strip("/")
        path = "/".join(part for part in (base_path, endpoint.strip("/")) if part)
        return QUrl(f"{scheme}://{host}:{configured_port}/{path}")

    def _on_connected(self, endpoint: str) -> None:
        self._connected_endpoints.add(endpoint)
        self._mqtt_connected = True
        self._running = True
        self._state = "Running"
        self._last_error = ""
        self.stateChanged.emit()
        self.refreshStatus()

    def _on_disconnected(self, endpoint: str) -> None:
        self._connected_endpoints.discard(endpoint)
        self._mqtt_connected = bool(self._connected_endpoints)
        if self._collection_enabled:
            self._state = "Running" if self._mqtt_connected else "Reconnecting"
        else:
            self._state = "Paused"
        self.stateChanged.emit()
        self.refreshStatus()

    def _on_text_message(self, endpoint: str, message: str) -> None:
        self._ingest_message(endpoint, message)

    def _on_binary_message(self, endpoint: str, message: object) -> None:
        self._ingest_message(endpoint, bytes(message))

    def _ingest_message(self, endpoint: str, message: str | bytes) -> None:
        binding = self._endpoint_streams.get(endpoint)
        if not self._collection_enabled or binding is None:
            return
        try:
            points = parse_node_red_payload(message, endpoint)
        except NodeRedPayloadError as exc:
            self._last_error = f"{endpoint}: {exc}"
            self.errorOccurred.emit(self._last_error)
            self.stateChanged.emit()
            return
        expected_device, allowed_metrics = binding
        if any(point.device_id != expected_device for point in points):
            self._last_error = f"{endpoint}: expected device_id {expected_device!r}"
        elif allowed_metrics and any(point.metric_name not in allowed_metrics for point in points):
            self._last_error = f"{endpoint}: expected metric_name in {sorted(allowed_metrics)!r}"
        else:
            unit = self._metric_units.get(endpoint)
            if unit:
                points = [replace(point, unit=unit) if not point.unit else point for point in points]
            if self._writer.submit(points):
                return
            self._last_error = "Telemetry writer queue is full; newest Node-RED batch was dropped"
        self.errorOccurred.emit(self._last_error)
        self.stateChanged.emit()

    def _on_batch_written(self, points: Sequence[TelemetryPoint]) -> None:
        self._batchCommitted.emit(_live_batch(points))

    @Slot(object)
    def _publish_committed_batch(self, raw_points: object) -> None:
        points = raw_points if isinstance(raw_points, tuple) else tuple()
        payload = {
            "points": [
                telemetry_point_to_dict(point)
                for point in points
                if isinstance(point, TelemetryPoint)
            ]
        }
        if payload["points"]:
            self.telemetryBatch.emit(payload)

    def _on_socket_error(self, endpoint: str, _error: object) -> None:
        socket = self._sockets.get(endpoint)
        detail = socket.errorString() if socket is not None else "WebSocket error"
        self._last_error = f"{endpoint}: {detail}"
        if self._collection_enabled and not self._connected_endpoints:
            self._state = "Reconnecting"
        self.errorOccurred.emit(self._last_error)
        self.stateChanged.emit()
        self.refreshStatus()

    def _remove_socket(self, endpoint: str) -> None:
        socket = self._sockets.pop(endpoint)
        socket.blockSignals(True)
        socket.abort()
        socket.deleteLater()
        self._connected_endpoints.discard(endpoint)
        self._mqtt_connected = bool(self._connected_endpoints)

    def _close_sockets(self) -> None:
        for endpoint in tuple(self._sockets):
            self._remove_socket(endpoint)

    def _fail(self, message: str) -> None:
        self._last_error = message
        self._state = "Failed"
        self._running = False
        self._mqtt_connected = False
        self.errorOccurred.emit(message)
        self.stateChanged.emit()
        self.refreshStatus()

    def _set_state(self, state: str, *, running: bool, connected: bool) -> None:
        self._state = state
        self._running = running
        self._mqtt_connected = connected
        self.stateChanged.emit()
        self.refreshStatus()

    def _status_snapshot(self) -> dict[str, object]:
        writer = self._writer.snapshot()
        configured_count = len(self._settings.list_node_red_sensor_endpoints())
        return {
            "daemon_state": self._state,
            "process_running": self._running,
            "collection_enabled": self._collection_enabled,
            "mqtt_connected": self._mqtt_connected,
            "node_red_connected": self._mqtt_connected,
            "node_red_endpoints_connected": len(self._connected_endpoints),
            "node_red_endpoints_configured": configured_count,
            "database_writer_healthy": writer.healthy,
            "queue_depth": writer.queue_depth,
            "points_written": writer.points_written,
            "last_error": self._last_error,
        }
