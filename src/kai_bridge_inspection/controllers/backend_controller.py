"""Compatibility QML controller backed by modular settings, daemon, and query services.

The supplied QML calls this stable facade. Node-RED owns MQTT, Sparkplug B
parsing, alias/state handling, normalization, and routing. This class performs
catalog operations, endpoint binding, read-only queries, and chart rendering.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import time
from collections import defaultdict, deque
from collections.abc import Callable
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from statistics import median
from threading import Event, Thread
from typing import Final
from uuid import uuid4

from PySide6.QtCharts import QXYSeries
from PySide6.QtCore import (
    Property,
    QIODevice,
    QObject,
    QPointF,
    QSaveFile,
    QStandardPaths,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest, QTcpSocket
from PySide6.QtWidgets import QFileDialog

from kai_bridge_inspection.application.paths import ApplicationPaths
from kai_bridge_inspection.domain.errors import ConfigurationError, MqttConnectionError, TelemetryStorageError
from kai_bridge_inspection.domain.models import HistoricalQuery, LocationRecord, SensorRecord
from kai_bridge_inspection.logging.configuration import set_console_debug
from kai_bridge_inspection.mqtt.discovery import (
    MQTT_PROTOCOLS,
    BeanDeviceDetection,
    discover_beandevices,
    discovery_subscription,
)
from kai_bridge_inspection.nodered.beanair_routes import (
    BeanAirBroker,
    beanair_diagnostic_streams,
    beanair_mac,
    beanair_route_path,
    provision_beanair_flow,
    remove_beanair_flow,
)
from kai_bridge_inspection.settings.configuration import (
    export_configuration,
    import_configuration,
    validate_node_red,
)
from kai_bridge_inspection.settings.influx import (
    INFLUX_SETUP_REQUIRED,
    InfluxConnection,
    load_influx_connection,
    resolve_influxd,
    save_influx_connection,
)
from kai_bridge_inspection.settings.repository import (
    SENSOR_PROFILES,
    SettingsRepository,
    sensor_acquisition_mode,
)
from kai_bridge_inspection.settings.scan_credentials import influx_web_password, scan_password
from kai_bridge_inspection.telemetry.history_range import HistoryPreview, nemosense_clock_offset_ms
from kai_bridge_inspection.telemetry.influx_repository import InfluxTelemetryRepository
from kai_bridge_inspection.telemetry.legacy_import import import_legacy_telemetry
from kai_bridge_inspection.telemetry.query_service import TelemetryQueryService
from kai_bridge_inspection.telemetry.retention import history_outage_threshold_seconds
from kai_bridge_inspection.telemetry.sqlite_repository import SQLiteTelemetryRepository

from .daemon_controller import DaemonController

LOGGER = logging.getLogger(__name__)
_CHART_METRICS: Final[tuple[str, ...]] = ("ACC/X", "ACC/Y", "ACC/Z", "ACC/PITCH", "ACC/ROLL")
_LIVE_WINDOW_SECONDS: Final[float] = 60.0
_LIVE_POINT_LIMIT: Final[int] = 1_000
_HISTORY_POINT_LIMIT: Final[int] = 2_000
_DEFAULT_LAT: Final[float] = -6.917464
_DEFAULT_LON: Final[float] = 107.619123


def _live_plot_points(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if len(points) <= _LIVE_POINT_LIMIT:
        return points
    interior = points[1:-1]
    buckets = (_LIVE_POINT_LIMIT - 2) // 2
    width = (len(interior) + buckets - 1) // buckets
    result = [points[0]]
    for start in range(0, len(interior), width):
        bucket = interior[start:start + width]
        low = min(range(len(bucket)), key=lambda index: bucket[index][1])
        high = max(range(len(bucket)), key=lambda index: bucket[index][1])
        result.extend(bucket[index] for index in sorted({low, high}))
    result.append(points[-1])
    return result


class BackendController(QObject):
    """Stable bridge for the supplied QML while core services remain replaceable."""

    shutdownFinished = Signal()
    _shutdownInfluxFinished = Signal()
    configurationImported = Signal()
    setupNodeRedTestFinished = Signal(bool, str)
    legacyImportChanged = Signal()
    _legacyImportProgress = Signal(str)
    _legacyImportFinished = Signal(str, str)
    legacyImportNotification = Signal(str, str, str)
    influxSettingsChanged = Signal()
    influxLauncherChanged = Signal()
    influxLaunchFinished = Signal(str, str)
    influxWorkspaceReady = Signal(str, str)
    influxTestFinished = Signal(int, bool, str)
    influxConnectionStatusChanged = Signal()
    _influxStatusFinished = Signal(str)
    influxWebPasswordLoaded = Signal(str, str, str, bool)
    influxWebPasswordSaved = Signal(str, str, bool)
    historyMetricsReady = Signal(int, "QVariantList")
    _historyMetricsCompleted = Signal(int, "QVariantList")
    historyProgress = Signal(int, int)
    _historyProgress = Signal(int, int)
    historyArchiveChanged = Signal()
    historyReady = Signal(int, "QVariantList")
    _historyCompleted = Signal(int, "QVariantList")
    beanDeviceScanReady = Signal("QVariantList", str)
    _beanScanCompleted = Signal(object, object, str)
    beanScanPasswordLoaded = Signal(str, str, str, bool, str, bool)
    beanScanPasswordSaved = Signal(bool)
    beanAirRouteReady = Signal(int, str, str, str, "QVariantList")
    sensorDeleted = Signal(str)
    locationDeleted = Signal(str)
    deletionFinished = Signal(str, str, str)
    nodeRedConfigChanged = Signal()
    serviceLaunchChanged = Signal()
    nodeRedBindingsChanged = Signal()
    mqttConfigChanged = Signal()
    mqttBrokersChanged = Signal()
    locationAdded = Signal()
    sensorAdded = Signal()
    indicatorsUpdated = Signal("QVariant")
    mqttHealthUpdated = Signal("QVariant")
    sensorConnectionChanged = Signal(str, bool)
    notificationRaised = Signal(str, str)
    csvExportStarted = Signal()
    exportScope = Signal(str, str, str)
    exportProgress = Signal(str, str, str, int)
    exportRowCount = Signal(int)
    csvExportFinished = Signal(str)

    def __init__(
        self,
        paths: ApplicationPaths,
        settings: SettingsRepository,
        daemon_controller: DaemonController,
        telemetry_repository: InfluxTelemetryRepository,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._otac_network = QNetworkAccessManager(self)
        self._influx_launch_busy = False
        self._influx_external_running = False
        self._influx_health_pending = False
        self._influx_process: subprocess.Popen[bytes] | None = None
        self._influx_process_port = 0
        self._influx_start_target: QUrl | None = None
        self._influx_stop_deadline: float | None = None
        self._services_stopping = False
        self._shutdown_thread: Thread | None = None
        self._shutdown_complete = False
        self._shutdownInfluxFinished.connect(self._check_shutdown_complete)
        self._influx_monitor = QTimer(self, interval=350)
        self._influx_monitor.timeout.connect(self._check_influx_process)
        self._beanair_route_request = 0
        self._sensor_deletions: set[str] = set()
        self._location_deletions: set[str] = set()
        self._credential_store_closed = False
        self._credential_store = ThreadPoolExecutor(max_workers=1, thread_name_prefix="seam-keyring")
        self._bean_scan_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="seam-bean-scan")
        self._bean_scan_job: tuple[Event, BeanAirBroker] | None = None
        self._bean_scan_result: tuple[dict[str, BeanDeviceDetection], BeanAirBroker] | None = None
        self._beanScanCompleted.connect(self._finish_bean_device_scan, Qt.ConnectionType.QueuedConnection)
        self.paths = paths
        self.settings = settings
        self.daemon_controller = daemon_controller
        self.telemetry_repository = telemetry_repository
        self.query_service = TelemetryQueryService(self.telemetry_repository)
        self._influx_environment = InfluxConnection.from_environment()
        self._influx_test_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="seam-influx-test")
        self._influx_test: Future[None] | None = None
        self._influx_test_request = 0
        self._influx_connection_status = "unconfigured"
        self._influx_status_pending = False
        self._influxStatusFinished.connect(self._set_influx_connection_status, Qt.ConnectionType.QueuedConnection)
        self._influx_restart_required = False
        self._legacy_import_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="seam-legacy-import")
        self._legacy_import_cancel = Event()
        self._legacy_import_active = False
        self._legacy_import_status = ""
        self._legacy_import_filename = ""
        self._legacyImportProgress.connect(self._update_legacy_import, Qt.ConnectionType.QueuedConnection)
        self._legacyImportFinished.connect(self._finish_legacy_import, Qt.ConnectionType.QueuedConnection)
        self._broker_ids: list[int] = []
        self._charts_paused = False
        self._history_visible = False
        self._history_metrics_request = 0
        self._history_metrics_job: Future[list[str]] | None = None
        self._history_metrics_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="seam-history-metrics")
        self._history_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="seam-history")
        self._archive_history_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="seam-archive-history")
        self._history_archive_path = self.settings.get_setting("history_archive_path")
        self._history_job: Future[list[dict[str, object]]] | None = None
        self._history_request = 0
        self._history_cancel = Event()
        self._export_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="seam-export")
        self._stop_export = Event()
        self._export_job: Future[int | None] | None = None
        self.csvExportFinished.connect(self._finish_export, Qt.ConnectionType.QueuedConnection)
        self._historyMetricsCompleted.connect(self.historyMetricsReady.emit, Qt.ConnectionType.QueuedConnection)
        self._historyProgress.connect(self.historyProgress.emit, Qt.ConnectionType.QueuedConnection)
        self._historyCompleted.connect(self.historyReady.emit, Qt.ConnectionType.QueuedConnection)
        self._pending_indicators: dict[str, dict[str, object]] = defaultdict(dict)
        self._render_keys: dict[tuple[str, str], tuple[float, float, int, float]] = {}
        self._chart_series: dict[str, dict[str, QXYSeries | None]] = {}
        self._buffers: dict[str, dict[str, deque[tuple[float, float]]]] = {}
        self._live_clock_samples: dict[str, tuple[int, int]] = {}
        self._history_clock_offsets: dict[str, int] = {}
        self._latest_values: dict[str, dict[str, object]] = defaultdict(dict)
        self._live_metric_units: dict[str, dict[str, str]] = defaultdict(dict)
        self._device_to_sensor: dict[str, str] = {}
        self._sensor_to_device: dict[str, str] = {}
        self._sensor_profiles: dict[str, str] = {}
        self._sensor_activity: dict[str, tuple[float, bool]] = {}
        self._refresh_sensor_mapping()
        self._sensor_watch = QTimer(self, interval=1000)
        self._sensor_watch.timeout.connect(self._check_sensor_activity)
        self._sensor_watch.start()
        self.daemon_controller.telemetryBatch.connect(self._on_telemetry_batch)
        self.daemon_controller.statusChanged.connect(self._on_daemon_status)
        self.daemon_controller.storageError.connect(self._on_storage_error)
        self._render_timer = QTimer(self)
        self._render_timer.setInterval(max(50, int(self.settings.get_setting("ui_refresh_ms", "100"))))
        self._render_timer.timeout.connect(self._flush_indicators)
        self._render_timer.timeout.connect(self._render_charts)
        self._render_timer.start()

    @Slot(result=bool)
    def shouldOpenFirstSetup(self) -> bool:
        return (
            not self.telemetry_repository.configured
            and self.settings.get_setting("setup_completed") != "true"
            and self.settings.get_setting("nr_address") == "127.0.0.1"
            and self.settings.get_setting("nr_port") == "1880"
            and not self.settings.list_locations()
        )

    @Slot()
    def finishFirstSetup(self) -> None:
        self.settings.set_setting("setup_completed", "true")

    @Slot(result="QVariantMap")
    def setupSoftware(self) -> dict[str, bool | str]:
        node = shutil.which("node")
        node_red = shutil.which("node-red")
        influx = resolve_influxd(self.settings.get_setting("influxd_executable"))
        return {
            "node": node is not None, "nodePath": node or "",
            "nodeRed": node_red is not None, "nodeRedPath": node_red or "",
            "influx": influx is not None, "influxPath": str(influx) if influx else "",
        }

    @Slot(result=str)
    def actualDataPath(self) -> str:
        return str(self.paths.data_dir)

    @Slot(str, str, result=str)
    def configureSetupNodeRed(self, address: str, port: str) -> str:
        address, port = address.strip(), port.strip()
        try:
            validate_node_red(address, port)
        except ConfigurationError as exc:
            return str(exc)
        self.saveNodeRedConfig(address, port)
        return ""

    @Slot(str, str, result=str)
    def testSetupNodeRed(self, address: str, port: str) -> str:
        address, port = address.strip(), port.strip()
        try:
            validate_node_red(address, port)
        except ConfigurationError as exc:
            return str(exc)
        if address == "::1":
            address = "[::1]"
        url = QUrl(address if "://" in address else f"http://{address}")
        url.setPort(int(port))
        request = QNetworkRequest(url)
        request.setTransferTimeout(5_000)
        reply = self._otac_network.head(request)

        def finish() -> None:
            code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            if code is None or code >= 500:
                self.setupNodeRedTestFinished.emit(False, "Could not reach the Node-RED editor at this address.")
            elif code in (401, 403):
                self.setupNodeRedTestFinished.emit(True, "The server is reachable and requires sign-in.")
            elif 200 <= code < 400:
                self.setupNodeRedTestFinished.emit(True, "The Node-RED editor address responded.")
            else:
                self.setupNodeRedTestFinished.emit(False, f"The editor address returned HTTP {code}.")
            reply.deleteLater()

        reply.finished.connect(finish)
        return ""

    @Slot(str, result=str)
    def exportConfiguration(self, url: str) -> str:
        try:
            destination = Path(self._normalise_path(url))
            if destination.suffix.lower() != ".json" or destination.resolve() == self.paths.influx_config.resolve():
                return "Choose a separate .json file for the exported configuration."
            details = self.influxConnectionDetails()
            target = {key: str(details[key]) for key in ("url", "org", "bucket")}
            export_configuration(
                self.settings, destination, target if all(target.values()) else None,
            )
        except (ConfigurationError, OSError, ValueError) as exc:
            return str(exc)
        return ""

    @Slot(str, result=str)
    def importConfiguration(self, url: str) -> str:
        try:
            import_configuration(self.settings, Path(self._normalise_path(url)))
        except (ConfigurationError, OSError, sqlite3.Error) as exc:
            return str(exc)
        self._refresh_sensor_mapping()
        self._render_timer.setInterval(max(50, int(self.settings.get_setting("ui_refresh_ms", "100"))))
        set_console_debug(self.getDebugPrint())
        self.nodeRedConfigChanged.emit()
        self.serviceLaunchChanged.emit()
        self.locationAdded.emit()
        self.sensorAdded.emit()
        self.configurationImported.emit()
        if self.settings.get_setting("data_gathering", "true") == "true" and self.influxConfigured:
            self.daemon_controller.startCollection()
        else:
            self.daemon_controller.pauseCollection()
        return ""

    @Property(bool, notify=legacyImportChanged)
    def legacyImportActive(self) -> bool:
        return self._legacy_import_active

    @Property(str, notify=legacyImportChanged)
    def legacyImportStatus(self) -> str:
        return self._legacy_import_status

    @Property(str, notify=legacyImportChanged)
    def legacyImportFilename(self) -> str:
        return self._legacy_import_filename

    @Slot(str)
    def startLegacyImport(self, url: str) -> None:
        if self._legacy_import_active or self._influx_restart_required or not self.telemetry_repository.configured:
            return
        source = Path(self._normalise_path(url))
        self._legacy_import_cancel.clear()
        self._legacy_import_active = True
        self._legacy_import_filename = source.name
        self._legacy_import_status = "Preparing the SQLite snapshot…"
        self.legacyImportChanged.emit()
        self.legacyImportNotification.emit("SQLite import started", source.name, "info")
        job = self._legacy_import_executor.submit(
            import_legacy_telemetry, source, self.telemetry_repository,
            status=self._legacyImportProgress.emit,
            cancelled=self._legacy_import_cancel.is_set,
        )

        def finished(result: Future[int]) -> None:
            try:
                imported = result.result()
            except CancelledError:
                self._legacyImportFinished.emit("Import cancelled. You can retry with the same snapshot.", "cancelled")
            except TelemetryStorageError as exc:
                self._legacyImportFinished.emit(str(exc), "error")
            except Exception:
                LOGGER.exception("Legacy telemetry import failed")
                self._legacyImportFinished.emit("Could not import this SQLite telemetry file.", "error")
            else:
                self._legacyImportFinished.emit(
                    f"Import complete. {imported:,} readings acknowledged by InfluxDB.", "success",
                )

        job.add_done_callback(finished)

    @Slot()
    def cancelLegacyImport(self) -> None:
        self._legacy_import_cancel.set()

    @Slot(str)
    def _update_legacy_import(self, status: str) -> None:
        self._legacy_import_status = status
        self.legacyImportChanged.emit()

    @Slot(str, str)
    def _finish_legacy_import(self, status: str, outcome: str) -> None:
        self._legacy_import_active = False
        self._legacy_import_status = status
        self.legacyImportChanged.emit()
        title, tone = {
            "success": ("SQLite import complete", "success"),
            "cancelled": ("SQLite import cancelled", "info"),
            "error": ("SQLite import failed", "error"),
        }[outcome]
        self.legacyImportNotification.emit(title, f"{self._legacy_import_filename}\n{status}", tone)

    @Slot(result=str)
    def getDbPath(self) -> str:
        if not self.paths.environment_override:
            requested = self.settings.get_setting("requested_data_dir", "").strip()
            if requested:
                return str(Path(requested).expanduser())
        return str(self.paths.data_dir)

    @Property(bool, notify=influxLauncherChanged)
    def influxLaunchBusy(self) -> bool:
        return self._influx_launch_busy

    @Property(bool, notify=influxLauncherChanged)
    def influxProcessRunning(self) -> bool:
        return self._influx_process is not None and self._influx_process.poll() is None

    @Property(bool, notify=influxLauncherChanged)
    def influxExternalRunning(self) -> bool:
        return self._influx_external_running and not self.influxProcessRunning

    @Property(int, notify=influxLauncherChanged)
    def influxManagedPort(self) -> int:
        if self.influxProcessRunning:
            return self._influx_process_port
        return self._influx_start_target.port() if self._influx_start_target is not None else 0

    @staticmethod
    def _local_influx_port(url: QUrl) -> int:
        if (url.isValid() and url.scheme() == "http" and url.path() in {"", "/"}
                and url.host().lower() in {"localhost", "127.0.0.1", "::1"}
                and not url.userInfo() and not url.hasQuery() and not url.hasFragment()):
            return url.port(80)
        return 0

    def _preferred_influx_endpoint(self) -> QUrl:
        url = str(self.influxConnectionDetails()["url"]) or self.influxWebPreferences().get("endpoint", "")
        return QUrl(url)

    def _probe_influx_health(self, target: QUrl, finished: Callable[[bool], None]) -> None:
        health_url = QUrl(target)
        health_url.setPath("/health")
        request = QNetworkRequest(health_url)
        request.setTransferTimeout(1000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        reply = self._otac_network.get(request)

        def received() -> None:
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            payload = bytes(reply.readAll())
            reply.deleteLater()
            try:
                health = json.loads(payload) if len(payload) < 16384 else None
            except (ValueError, UnicodeError):
                health = None
            finished(status in (200, 503) and isinstance(health, dict) and health.get("name") == "influxdb")

        reply.finished.connect(received)

    @Slot()
    def refreshInfluxProcessStatus(self) -> None:
        if self._influx_health_pending or self._influx_launch_busy or self.influxProcessRunning:
            return
        self._influx_health_pending = True

        def finished(running: bool) -> None:
            self._influx_health_pending = False
            if not self._influx_launch_busy and not self.influxProcessRunning and self._influx_external_running != running:
                self._influx_external_running = running
                self.influxLauncherChanged.emit()

        self._probe_influx_health(self._influx_launcher_endpoint(), finished)

    def _check_influx_process(self) -> None:
        process = self._influx_process
        if process is None:
            self._influx_monitor.stop()
            return
        stopped = process.poll() is not None
        deadline = self._influx_stop_deadline
        if stopped:
            self._influx_monitor.stop()
            self._influx_process = None
            self._influx_process_port = 0
            if self._influx_start_target is not None:
                self._finish_influx_start(self._influx_start_target, "failed", str(self.paths.data_dir / "influxd.log"))
                return
        elif deadline is None or time.monotonic() < deadline:
            return
        self._influx_stop_deadline = None
        self._influx_launch_busy = False
        self.influxLauncherChanged.emit()
        status = ("stopped" if deadline is not None else "exited") if stopped else "stopTimeout"
        self.influxLaunchFinished.emit(status, str(self.paths.data_dir / "influxd.log"))

    @Slot()
    def stopInfluxDB(self) -> None:
        if self._influx_start_target is not None:
            self._finish_influx_start(self._influx_start_target, "cancelled")
        process = self._influx_process
        if process is None or process.poll() is not None or self._influx_stop_deadline is not None:
            return
        try:
            process.terminate()
        except OSError:
            self.influxLaunchFinished.emit("stopFailed", "")
            self._check_influx_process()
            return
        self._influx_stop_deadline = time.monotonic() + 10.0
        self._influx_launch_busy = True
        self.influxLauncherChanged.emit()

    @Slot(result="QVariantMap")
    def influxExecutableDetails(self) -> dict[str, str]:
        override = self.settings.get_setting("influxd_executable")
        executable = resolve_influxd(override)
        return {"override": override, "resolved": str(executable) if executable else ""}

    @Slot(str, result=str)
    def setInfluxExecutable(self, file_url: str) -> str:
        path = QUrl(file_url).toLocalFile() if file_url else ""
        if file_url and (not path or resolve_influxd(path) is None):
            return "Choose a local InfluxDB server executable (influxd)."
        self.settings.set_setting("influxd_executable", path)
        self.influxLauncherChanged.emit()
        return ""

    def _influx_launcher_endpoint(self) -> QUrl:
        target = self._preferred_influx_endpoint()
        return target if self._local_influx_port(target) else QUrl("http://127.0.0.1:8086/")

    @Slot()
    def runInfluxDB(self) -> None:
        if self.influxLaunchLocally and not self._influx_launch_busy and not self.influxProcessRunning:
            self._ensure_local_influx(self._influx_launcher_endpoint())

    @Slot(str, result=bool)
    def influxWorkspaceIsManaged(self, endpoint: str) -> bool:
        port = self._local_influx_port(QUrl(endpoint))
        return bool(port and port == self.influxManagedPort)

    @Slot(str)
    def connectInfluxWorkspace(self, endpoint: str) -> None:
        target = QUrl(endpoint)
        if not self.influxLaunchLocally or not self._local_influx_port(target):
            self.influxWorkspaceReady.emit(endpoint, "")
            return
        self._ensure_local_influx(target)

    @Slot(str)
    def disconnectInfluxWorkspace(self, endpoint: str) -> None:
        if self.influxWorkspaceIsManaged(endpoint):
            self.stopInfluxDB()

    def _finish_influx_start(self, target: QUrl, status: str, detail: str = "") -> None:
        self._influx_start_target = None
        self._influx_launch_busy = False
        self.influxLauncherChanged.emit()
        self.influxLaunchFinished.emit(status, detail)
        error = {
            "cancelled": "InfluxDB connection cancelled.",
            "missing": "Could not find influxd. Choose the executable in Settings.",
            "inUse": f"Another service is already using port {detail}.",
            "differentPort": "Stop the InfluxDB process started by SEAM before changing its port.",
            "failed": f"Could not start InfluxDB. Check the log: {detail}",
            "timeout": f"InfluxDB did not become ready. Check the log: {detail}",
        }.get(status, "")
        if error and status != "cancelled":
            LOGGER.warning("%s", error)
        self.influxWorkspaceReady.emit(bytes(target.toEncoded()).decode("ascii"), error)
        if status in {"started", "externalRunning"}:
            self.refreshInfluxConnectionStatus()

    def _ensure_local_influx(self, target: QUrl) -> None:
        if self._services_stopping:
            return
        prior = self._influx_start_target
        port = self._local_influx_port(target)
        target.setPort(port)
        target.setPath("/")
        if self._influx_launch_busy:
            if prior == target:
                return
            self.influxWorkspaceReady.emit(bytes(target.toEncoded()).decode("ascii"),
                                          "InfluxDB is starting or stopping. Try again shortly.")
            return

        self._influx_start_target = target
        self._influx_launch_busy = True
        self.influxLauncherChanged.emit()
        log_path = self.paths.data_dir / "influxd.log"
        deadline = time.monotonic() + 20.0

        def finish(status: str, detail: str = "") -> None:
            if self._influx_start_target is target:
                self._finish_influx_start(target, status, detail)

        def poll() -> None:
            if self._influx_start_target is target:
                self._probe_influx_health(target, ready)

        def ready(running: bool) -> None:
            if self._influx_start_target is not target:
                return
            if running:
                finish("started", str(log_path))
            elif time.monotonic() >= deadline:
                finish("timeout", str(log_path))
            else:
                QTimer.singleShot(350, self, poll)

        def launch() -> None:
            if self._influx_start_target is not target:
                return
            if not self.influxLaunchLocally:
                finish("cancelled")
                return
            executable = resolve_influxd(self.settings.get_setting("influxd_executable"))
            if executable is None:
                finish("missing")
                return
            bind_host = "[::1]" if target.host() == "::1" else "127.0.0.1"
            try:
                with log_path.open("ab") as log:
                    process = subprocess.Popen(
                        [str(executable), "--http-bind-address", f"{bind_host}:{port}"], cwd=executable.parent,
                        stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                        start_new_session=os.name != "nt",
                        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
                    )
            except OSError:
                finish("failed", str(log_path))
                return
            self._influx_process = process
            self._influx_process_port = port
            self._influx_monitor.start()
            poll()

        def after_health_check(running: bool) -> None:
            if self._influx_start_target is not target:
                return
            self._influx_external_running = running and not self.influxProcessRunning
            if running:
                finish("externalRunning" if self._influx_external_running else "started", str(log_path))
                return
            if self.influxProcessRunning:
                if port == self._influx_process_port:
                    poll()
                else:
                    finish("differentPort")
                return
            probe = QTcpSocket(self)
            timer = QTimer(probe, interval=500, singleShot=True)

            def port_checked(occupied: bool) -> None:
                timer.stop()
                probe.blockSignals(True)
                probe.abort()
                probe.deleteLater()
                if occupied:
                    finish("inUse", str(port))
                else:
                    launch()

            probe.connected.connect(lambda: port_checked(True))
            timer.timeout.connect(lambda: port_checked(False))
            timer.start()
            probe.connectToHost(target.host(), port)

        self._probe_influx_health(target, after_health_check)

    @Property(str, notify=influxConnectionStatusChanged)
    def influxConnectionStatus(self) -> str:
        return self._influx_connection_status

    @Slot(str)
    def _set_influx_connection_status(self, status: str) -> None:
        self._influx_status_pending = False
        if self._influx_connection_status != status:
            self._influx_connection_status = status
            self.influxConnectionStatusChanged.emit()

    @Slot()
    def refreshInfluxConnectionStatus(self) -> None:
        if not self.influxConfigured or self._influx_status_pending:
            return
        if self._influx_test is not None and not self._influx_test.done():
            return
        if self._influx_connection_status == "unconfigured":
            self._set_influx_connection_status("checking")
        self._influx_status_pending = True
        future = self._influx_test_executor.submit(self.telemetry_repository.test_connection)

        def finished(result: Future[None]) -> None:
            if result.cancelled():
                return
            self._influxStatusFinished.emit("connected" if result.exception() is None else "unreachable")

        future.add_done_callback(finished)

    @Slot(result="QVariantMap")
    def influxWebPreferences(self) -> dict[str, str]:
        try:
            stored = json.loads(self.settings.get_setting("influx_web_preferences", "{}"))
        except ValueError:
            stored = {}
        if not isinstance(stored, dict):
            stored = {}
        host = str(stored.get("host", "127.0.0.1"))
        port = str(stored.get("port", "8086"))
        username = str(stored.get("username", ""))
        return {"host": host, "port": port, "username": username, **self.influxWebEndpoint(host, port)}

    @Slot(str, str, result="QVariantMap")
    def influxWebEndpoint(self, host: str, port: str) -> dict[str, str]:
        host, port = host.strip(), port.strip()
        if host == "::1":
            host = "[::1]"
        url = QUrl(host if "://" in host else f"http://{host}")
        if (not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535
                or not url.isValid() or not url.host() or url.scheme() not in {"http", "https"}
                or url.userInfo() or url.hasQuery() or url.hasFragment()):
            return {"error": "Enter a valid InfluxDB HTTP or HTTPS host and port."}
        url.setPort(int(port))
        url.setPath(url.path().rstrip("/") + "/")
        return {"endpoint": bytes(url.toEncoded()).decode("ascii")}

    @Slot(str, str, str, result="QVariantMap")
    def saveInfluxWebPreferences(self, host: str, port: str, username: str) -> dict[str, str]:
        result = self.influxWebEndpoint(host, port)
        if "endpoint" in result:
            self.settings.set_setting("influx_web_preferences", json.dumps({
                "host": host.strip(), "port": port.strip(), "username": username.strip(),
            }))
        return result

    @Slot(str, str)
    def loadInfluxWebPassword(self, endpoint: str, username: str) -> None:
        if self._credential_store_closed or not endpoint or not username:
            return
        future = self._credential_store.submit(influx_web_password, self.paths.settings_db, endpoint, username)
        future.add_done_callback(lambda result: self.influxWebPasswordLoaded.emit(endpoint, username, *result.result()))

    @Slot(str, str, str)
    def saveInfluxWebPassword(self, endpoint: str, username: str, password: str) -> None:
        if self._credential_store_closed or not endpoint or not username:
            return
        future = self._credential_store.submit(influx_web_password, self.paths.settings_db, endpoint, username, password)
        future.add_done_callback(lambda result: self.influxWebPasswordSaved.emit(endpoint, username, result.result()[1]))

    @Property(bool, notify=influxSettingsChanged)
    def influxConfigured(self) -> bool:
        return self.telemetry_repository.configured

    @Property(bool, notify=influxSettingsChanged)
    def influxRestartRequired(self) -> bool:
        return self._influx_restart_required

    @Slot(result="QVariantMap")
    def influxConnectionDetails(self) -> dict[str, object]:
        config = self._influx_environment
        error = ""
        try:
            if config is None:
                config = load_influx_connection(self.paths.influx_config)
            if config is not None:
                config.validate()
        except ConfigurationError as exc:
            config, error = None, str(exc)
        return {
            "url": config.url if config else self.settings.get_setting("influx_url_hint"),
            "org": config.org if config else self.settings.get_setting("influx_org_hint"),
            "bucket": config.bucket if config else self.settings.get_setting("influx_bucket_hint"),
            "hasToken": config is not None,
            "managed": self._influx_environment is not None,
            "error": error,
        }

    def _proposed_influx_connection(self, url: str, org: str, bucket: str, token: str) -> InfluxConnection:
        if self._influx_environment is not None:
            # A complete environment configuration stays authoritative.
            return self._influx_environment
        url, org, bucket, token = (value.strip() for value in (url, org, bucket, token))
        if not token:
            prior = load_influx_connection(self.paths.influx_config)
            if prior is not None and (url, org, bucket) == (prior.url, prior.org, prior.bucket):
                token = prior.token
        config = InfluxConnection(url, org, bucket, token)
        config.validate()
        return config

    @Slot(str, str, str, str, result="QVariantMap")
    def testInfluxConnection(self, url: str, org: str, bucket: str, token: str) -> dict[str, object]:
        if self._influx_test is not None and not self._influx_test.done():
            return {"error": "A connection test is already running."}
        try:
            candidate = self._proposed_influx_connection(url, org, bucket, token)
        except ConfigurationError as exc:
            return {"error": str(exc)}

        self._influx_test_request += 1
        request = self._influx_test_request
        self._influx_test = self._influx_test_executor.submit(
            InfluxTelemetryRepository(candidate).test_connection
        )

        def finished(job: Future[None]) -> None:
            if job.cancelled():
                return
            try:
                job.result()
            except (ConfigurationError, TelemetryStorageError) as exc:
                self.influxTestFinished.emit(request, False, str(exc))
            except Exception:
                self.influxTestFinished.emit(request, False, "Could not test the InfluxDB connection.")
            else:
                self.influxTestFinished.emit(request, True, "")

        self._influx_test.add_done_callback(finished)
        return {"request": request}

    @Slot(str, str, str, str, result=str)
    def saveInfluxConnection(self, url: str, org: str, bucket: str, token: str) -> str:
        if self._influx_environment is not None:
            return "The SEAM_INFLUX environment variables manage this connection."
        try:
            candidate = self._proposed_influx_connection(url, org, bucket, token)
            save_influx_connection(self.paths.influx_config, candidate)
        except ConfigurationError as exc:
            return str(exc)
        except OSError:
            return "Could not save the InfluxDB settings in the application data directory."

        if not self.telemetry_repository.configured:
            self.telemetry_repository.configure_initial_connection(candidate)
            if self.settings.get_setting("data_gathering", "true") == "true":
                self.daemon_controller.startCollection()
        self._influx_restart_required = not self.telemetry_repository.uses_connection(candidate)
        self.influxSettingsChanged.emit()
        self.refreshInfluxConnectionStatus()
        return ""

    @Slot()
    def openDbFolder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.getDbPath()))

    @Slot(str, bool, result=str)
    def chooseTelemetryPath(self, title: str, folder: bool) -> str:
        from PySide6.QtWidgets import QFileDialog

        if folder:
            selected = QFileDialog.getExistingDirectory(None, title, self.getDbPath())
        else:
            selected, _ = QFileDialog.getOpenFileName(
                None, title, self._history_archive_path or self.getDbPath(),
                self.tr("SQLite databases (*.db *.sqlite *.sqlite3);;All files (*)"),
            )
        return QUrl.fromLocalFile(selected).toString() if selected else ""

    @Slot(str)
    def setDbFolder(self, folder_url: str) -> None:
        raw_path = self._normalise_path(folder_url).strip()
        if not raw_path:
            self.notificationRaised.emit("Database error", "Choose a valid database folder.")
            return
        path = Path(raw_path).expanduser()
        try:
            path = self.paths.save_requested_data_dir(path)
            self.settings.set_setting("requested_data_dir", str(path))
            if self.paths.environment_override:
                message = (
                    "The folder preference was saved, but KAI_BRIDGE_DATA_DIR currently overrides it. "
                    "Remove that environment variable for the selected folder to take effect."
                )
            else:
                message = (
                    "The new database folder is saved. Restart SEAM to activate it; "
                    "the settings database and any legacy telemetry file will be copied safely if needed."
                )
            self.notificationRaised.emit("Database location", message)
        except (OSError, RuntimeError, ValueError) as exc:
            self.notificationRaised.emit("Database error", str(exc))

    @Slot()
    def startServices(self) -> None:
        if self._services_stopping:
            return
        self.daemon_controller.start_local_node_red(self.nodeRedAddress, self.nodeRedPort)
        target = self._preferred_influx_endpoint()
        if self.influxLaunchLocally and self._local_influx_port(target):
            self._ensure_local_influx(target)

    @Slot(result="QStringList")
    def managedServicesForShutdown(self) -> list[str]:
        services = []
        if self.daemon_controller.owns_node_red_process:
            services.append("Node-RED")
        if self.influxProcessRunning:
            services.append("InfluxDB")
        return services

    def _prepare_shutdown(self) -> None:
        self._services_stopping = True
        self._sensor_watch.stop()
        self._render_timer.stop()
        self._influx_start_target = None
        self._influx_monitor.stop()
        self.daemon_controller.stopNodeRed()
        self.cancelBeanDeviceScan()
        self._bean_scan_executor.shutdown(wait=False, cancel_futures=True)
        self._credential_store_closed = True
        self._credential_store.shutdown(wait=False)
        self._history_cancel.set()
        self._stop_export.set()
        self._legacy_import_cancel.set()

    def _drain_shutdown_workers(self) -> None:
        self._legacy_import_executor.shutdown(wait=True, cancel_futures=True)
        self._influx_test_executor.shutdown(wait=True, cancel_futures=True)
        self._history_executor.shutdown(wait=True, cancel_futures=True)
        self._archive_history_executor.shutdown(wait=True, cancel_futures=True)
        self._history_metrics_executor.shutdown(wait=True, cancel_futures=True)
        self._export_executor.shutdown(wait=True, cancel_futures=True)
        self.daemon_controller.close_telemetry()

    def _stop_owned_influx(self) -> None:
        process = self._influx_process
        if process is None or process.poll() is not None:
            return
        try:
            if self._influx_stop_deadline is None:
                process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
            self.influxLaunchFinished.emit("stopped", "")
        except (OSError, subprocess.TimeoutExpired):
            LOGGER.exception("Could not stop the InfluxDB process started by SEAM")

    def _finish_shutdown_in_background(self) -> None:
        try:
            self._drain_shutdown_workers()
        except Exception:
            LOGGER.exception("Could not drain all SEAM workers during shutdown")
        finally:
            try:
                self._stop_owned_influx()
            finally:
                self._shutdownInfluxFinished.emit()

    @Slot()
    def beginShutdown(self) -> None:
        if self._services_stopping:
            return
        self._prepare_shutdown()
        self._shutdown_thread = Thread(target=self._finish_shutdown_in_background, name="seam-shutdown")
        self._shutdown_thread.start()

    @Slot()
    def _check_shutdown_complete(self) -> None:
        if self.daemon_controller.owns_node_red_process:
            QTimer.singleShot(100, self, self._check_shutdown_complete)
            return
        self._shutdown_complete = True
        self.shutdownFinished.emit()

    @Slot()
    def stopServices(self) -> None:
        if self._shutdown_complete:
            return
        if self._services_stopping:
            if self._shutdown_thread is not None:
                self._shutdown_thread.join()
            self.daemon_controller.wait_for_node_red_exit()
            self._stop_owned_influx()
            self._shutdown_complete = True
            return
        self._prepare_shutdown()
        try:
            self.daemon_controller.wait_for_node_red_exit()
            self._drain_shutdown_workers()
        finally:
            self._stop_owned_influx()
            self._shutdown_complete = True

    @Slot(str, str, result=str)
    def getSetting(self, key: str, default_val: str = "") -> str:
        return self.settings.get_setting(key, default_val)

    @Property(bool, notify=serviceLaunchChanged)
    def nodeRedLaunchLocally(self) -> bool:
        return self.settings.get_setting("nr_launch_local", "true") == "true"

    @Property(bool, notify=serviceLaunchChanged)
    def influxLaunchLocally(self) -> bool:
        return self.settings.get_setting("influx_launch_local", "true") == "true"

    @Slot(str, str)
    def saveSetting(self, key: str, value: str) -> None:
        allowed = {
            "theme",
            "language",
            "debug_print",
            "data_gathering",
            "retention_days",
            "nr_address",
            "nr_port",
            "nr_launch_local",
            "influx_launch_local",
            "daemon_autostart",
            "daemon_stop_with_app",
            "ui_refresh_ms",
            "notification_history",
        }
        if key not in allowed:
            return
        self.settings.set_setting(key, value)
        if key == "data_gathering":
            if value == "true":
                self.daemon_controller.startCollection()
            else:
                self.daemon_controller.pauseCollection()
        elif key in {"retention_days", "debug_print"}:
            if key == "debug_print":
                set_console_debug(value == "true")
            self.daemon_controller.reloadSettings()
        elif key in {"nr_launch_local", "influx_launch_local"}:
            self.serviceLaunchChanged.emit()

    @Slot(result="QVariant")
    def getMqttBrokers(self) -> list[dict[str, object]]:
        brokers = self.settings.list_brokers()
        self._broker_ids = [broker.broker_id for broker in brokers]
        result: list[dict[str, object]] = []
        for broker in brokers:
            sensor_names = self.settings.sensor_names_for_broker(broker.broker_id)
            result.append(
                {
                    "id": broker.broker_id,
                    "name": broker.name,
                    "server": broker.host,
                    "port": str(broker.port),
                    "user": broker.username,
                    "pwd": "",
                    "password_env": broker.password_env,
                    "tls_enabled": broker.tls_enabled,
                    "enabled": broker.enabled,
                    "sensor_count": len(sensor_names),
                    "sensor_names": sensor_names,
                }
            )
        return result

    @Slot(str, str, str, str, str)
    def addMqttBroker(self, name: str, server: str, port: str, user: str, pwd: str) -> None:
        try:
            broker_id = self.settings.add_broker(
                name=name,
                host=server,
                port=int(port or "1883"),
                username=user,
                password_env=self._secret_reference(pwd, name or server),
            )
            self.settings.replace_subscription(broker_id, "spBv1.0/#", 0)
            self.mqttBrokersChanged.emit()
            self.daemon_controller.reloadSettings()
        except Exception as exc:
            self.notificationRaised.emit("MQTT broker error", str(exc))

    @Slot(int, result="QVariant")
    def deleteMqttBroker(self, index: int) -> dict[str, object]:
        broker_id = self._broker_id_for_index(index)
        if broker_id is None:
            return {"ok": False, "reason": "not_found", "sensors": []}

        sensor_names = self.settings.sensor_names_for_broker(broker_id)
        if sensor_names:
            return {
                "ok": False,
                "reason": "in_use",
                "sensors": sensor_names,
                "sensor_count": len(sensor_names),
            }

        try:
            self.settings.delete_broker(broker_id)
        except Exception as exc:
            self.notificationRaised.emit("MQTT broker error", str(exc))
            return {"ok": False, "reason": "error", "message": str(exc), "sensors": []}

        self.mqttBrokersChanged.emit()
        self.sensorAdded.emit()
        self.daemon_controller.reloadSettings()
        return {"ok": True, "reason": "deleted", "sensors": []}

    @Slot(int, str, str, str, str, str)
    def updateMqttBroker(
        self,
        index: int,
        name: str,
        server: str,
        port: str,
        user: str,
        pwd: str,
    ) -> None:
        broker_id = self._broker_id_for_index(index)
        if broker_id is None:
            return
        current = next((item for item in self.settings.list_brokers() if item.broker_id == broker_id), None)
        password_env = current.password_env if current is not None and not pwd else self._secret_reference(pwd, name)
        try:
            self.settings.update_broker(
                broker_id,
                name=name,
                host=server,
                port=int(port or "1883"),
                username=user,
                password_env=password_env,
            )
            self.mqttBrokersChanged.emit()
            self.daemon_controller.reloadSettings()
        except Exception as exc:
            self.notificationRaised.emit("MQTT broker error", str(exc))

    @Slot(bool)
    def setDebugPrint(self, enabled: bool) -> None:
        self.saveSetting("debug_print", "true" if enabled else "false")

    @Slot(result=bool)
    def getDebugPrint(self) -> bool:
        return self.settings.get_setting("debug_print", "false") == "true"

    @Slot(bool)
    def setLiveChartsPaused(self, paused: bool) -> None:
        # Capture one final frame before freezing, and render immediately when
        # resuming.  Previously the paused flag was set first, so the attempted
        # final render returned early and a stale global pause could survive page
        # navigation until the view was reopened.
        if paused and not self._charts_paused:
            self._render_charts()
        self._charts_paused = paused
        if not paused:
            self._render_charts()

    @Property(str, notify=nodeRedConfigChanged)
    def nodeRedAddress(self) -> str:
        return self.settings.get_setting("nr_address", "127.0.0.1")

    @Property(str, notify=nodeRedConfigChanged)
    def nodeRedPort(self) -> str:
        return self.settings.get_setting("nr_port", "1880")

    beanCommandFinished = Signal(str, str)

    beanRatesLoaded = Signal(str, "QVariantList")
    beanDownloadProgress = Signal(str, int)
    beanDownloadFinished = Signal(str, bool, str)

    def _bean_request(self) -> QNetworkRequest | None:
        address = self.nodeRedAddress
        url = QUrl(address if "://" in address else "http://" + address)
        if url.scheme() == "wss":
            url.setScheme("https")
        elif url.scheme() == "ws":
            url.setScheme("http")
        if url.scheme() not in {"http", "https"} or not url.host() or not self.nodeRedPort.isdecimal():
            return None
        port = int(self.nodeRedPort)
        if not 1 <= port <= 65535:
            return None
        url.setPort(port)
        url.setPath("/kai/beandevice/streaming")
        url.setQuery("")
        url.setFragment("")
        request = QNetworkRequest(url)
        request.setTransferTimeout(5000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        return request

    @Slot(str)
    def loadBeanRates(self, name: str) -> None:
        sensor = self.settings.get_sensor(name)
        request = self._bean_request()
        if sensor is None or request is None or not re.fullmatch(r"[0-9A-Fa-f]{16}", sensor.device_id):
            self.beanRatesLoaded.emit(name, [])
            return
        url = request.url()
        url.setQuery("device_id=" + sensor.device_id.upper())
        request.setUrl(url)
        reply = self._otac_network.get(request)

        def finish() -> None:
            rates: list[int] = []
            if reply.error() == QNetworkReply.NetworkError.NoError:
                try:
                    body = json.loads(bytes(reply.readAll().data()))
                    values = body.get("rates") if isinstance(body, dict) else None
                    if isinstance(values, list):
                        rates = sorted({rate for rate in values if type(rate) is int and 1 <= rate <= 65535})
                except (ValueError, TypeError):
                    pass
            self.beanRatesLoaded.emit(name, rates)
            reply.deleteLater()

        reply.finished.connect(finish)

    @Slot(str, int, QUrl, result=bool)
    def downloadBeanRecording(self, name: str, index: int, destination: QUrl) -> bool:
        sensor = self.settings.get_sensor(name)
        request = self._bean_request()
        if (sensor is None or request is None or not destination.isLocalFile()
                or not sensor.profile.startswith("beandevice_")
                or not re.fullmatch(r"[0-9A-Fa-f]{16}", sensor.device_id)
                or not 0 <= index <= 65535):
            return False
        url = request.url()
        url.setPath("/kai/beandevice/recording")
        request.setUrl(url)
        request.setTransferTimeout(125000)
        token = uuid4().hex
        reply = self._otac_network.post(request, json.dumps({
            "device_id": sensor.device_id.upper(), "file_index": index, "token": token,
        }).encode())
        progress_request = self._bean_request()
        assert progress_request is not None
        url.setQuery("token=" + token)
        progress_request.setUrl(url)
        poll = QTimer(reply)
        poll.setInterval(1000)
        in_flight = False
        finished = False

        def poll_progress() -> None:
            nonlocal in_flight
            if in_flight:
                return
            in_flight = True
            response = self._otac_network.get(progress_request)

            def read_progress() -> None:
                nonlocal in_flight
                in_flight = False
                if not finished and response.error() == QNetworkReply.NetworkError.NoError:
                    try:
                        value = json.loads(bytes(response.readAll().data())).get("percent")
                        if type(value) is int and 0 <= value < 100:
                            self.beanDownloadProgress.emit(name, value)
                    except (ValueError, TypeError, AttributeError):
                        pass
                response.deleteLater()

            response.finished.connect(read_progress)

        poll.timeout.connect(poll_progress)
        poll.start()

        def finish() -> None:
            nonlocal finished
            finished = True
            poll.stop()
            saved = False
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            data = reply.readAll()
            error = ""
            if status != 200 or reply.error() != QNetworkReply.NetworkError.NoError:
                detail = bytes(data.data()[:300]).decode("utf-8", errors="replace").strip()
                if detail.startswith("<"):
                    detail = ""
                reason = detail or reply.errorString()
                error = f"HTTP {status}: {reason}" if status is not None else reason
            elif bytes(reply.rawHeader(b"Content-Type").data()).split(b";", 1)[0].strip().lower() != b"application/octet-stream":
                error = "Node-RED returned an unexpected recording format."
            elif not 0 < data.size() <= 32 * 1024 * 1024:
                error = "The recording was empty or exceeded 32 MiB."
            else:
                output = QSaveFile(destination.toLocalFile())
                if output.open(QIODevice.OpenModeFlag.WriteOnly):
                    saved = output.write(data.data()) == data.size() and output.commit()
                if not saved:
                    error = output.errorString()
            self.beanDownloadFinished.emit(name, saved, error)
            reply.deleteLater()

        deadline = QTimer(reply)
        deadline.setSingleShot(True)
        deadline.timeout.connect(reply.abort)
        deadline.start(130000)
        reply.finished.connect(finish)
        return True

    @Slot(str, int, str, bool, int, int, str, result=bool)
    def applyBeanStreaming(self, name: str, rate: int, mode: str, store_forward: bool, cycle: int, duration: int, pattern: str) -> bool:
        sensor = self.settings.get_sensor(name)
        if sensor is None or sensor_acquisition_mode(sensor.profile, sensor.trigger_mode) != "streaming":
            return False
        if not re.fullmatch(r"[0-9A-Fa-f]{16}", sensor.device_id) or not 1 <= rate <= 65535:
            return False
        request = self._bean_request()
        if request is None:
            return False
        reply = self._otac_network.post(request, json.dumps({
            "device_id": sensor.device_id.upper(), "sample_rate": rate,
            "mode": mode, "store_forward": store_forward,
            "cycle": cycle, "duration": duration, "pattern": pattern,
        }).encode())

        def finish() -> None:
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            outcome = "queued" if status == 202 and reply.error() == QNetworkReply.NetworkError.NoError else "unconfirmed"
            self.beanCommandFinished.emit(name, outcome)
            reply.deleteLater()

        reply.finished.connect(finish)
        return True

    @Slot(str, str)
    def saveNodeRedConfig(self, address: str, port: str) -> None:
        self.settings.set_setting("nr_address", address.strip() or "127.0.0.1")
        self.settings.set_setting("nr_port", port.strip() or "1880")
        self.nodeRedConfigChanged.emit()
        self.daemon_controller.reloadSettings()

    @Slot(result="QVariant")
    def getNodeRedBindings(self) -> dict[str, str]:
        return self.settings.get_node_red_bindings()

    @Slot(str, str)
    def saveNodeRedBinding(self, widget_key: str, endpoint_name: str) -> None:
        try:
            self.settings.set_node_red_binding(widget_key, endpoint_name)
            self.nodeRedBindingsChanged.emit()
            self.daemon_controller.reloadSettings()
        except Exception as exc:
            self.notificationRaised.emit("Node-RED binding error", str(exc))

    @Slot(str, str, str, str, result=bool)
    def saveNodeRedBindings(
        self,
        accelerometer: str,
        inclinometer: str,
        indicators: str,
        location: str,
    ) -> bool:
        try:
            self.settings.set_node_red_bindings(
                {
                    "accelerometer": accelerometer,
                    "inclinometer": inclinometer,
                    "indicators": indicators,
                    "location": location,
                }
            )
            self.nodeRedBindingsChanged.emit()
            self.daemon_controller.reloadSettings()
            return True
        except Exception as exc:
            self.notificationRaised.emit("Node-RED binding error", str(exc))
            return False

    @Property(str, notify=mqttConfigChanged)
    def mqttAddress(self) -> str:
        brokers = self.settings.list_brokers()
        return brokers[0].host if brokers else ""

    @Property(str, notify=mqttConfigChanged)
    def mqttPort(self) -> str:
        brokers = self.settings.list_brokers()
        return str(brokers[0].port) if brokers else ""

    @Slot(str, str)
    def saveMqttConfig(self, address: str, port: str) -> None:
        brokers = self.settings.list_brokers()
        if brokers:
            first = brokers[0]
            self.settings.update_broker(
                first.broker_id,
                first.name,
                address,
                int(port or "1883"),
                first.username,
                first.password_env,
            )
        else:
            self.settings.add_broker(address, address, int(port or "1883"))
        self.mqttConfigChanged.emit()
        self.mqttBrokersChanged.emit()
        self.daemon_controller.reloadSettings()

    @Slot(str, result="QVariant")
    def getLocationData(self, name: str) -> dict[str, object]:
        location = self.settings.get_location(name)
        if location is None:
            return {}
        sensors = self.settings.list_sensors(location.name)
        return {
            "name": location.name,
            "description": location.description,
            "lat": location.latitude,
            "lon": location.longitude,
            "sensors": [sensor.name for sensor in sensors],
            "sensorCoordinates": [
                {"name": sensor.name, "lat": sensor.latitude, "lon": sensor.longitude}
                for sensor in sensors
            ],
        }

    @Slot(result="QVariantMap")
    def getSidebarSearchIndex(self) -> dict[str, str]:
        terms = {
            location.name: [location.name, location.description]
            for location in self.settings.list_locations()
        }
        for sensor in self.settings.list_sensors():
            if sensor.location_name in terms:
                terms[sensor.location_name].extend((sensor.name, sensor.description))
        return {name: " ".join(parts).lower() for name, parts in terms.items()}

    @Slot(result="QVariantList")
    def navigationCatalogue(self) -> list[dict[str, str]]:
        locations = [
            {"kind": "location", "name": row.name, "keywords": row.description}
            for row in self.settings.list_locations()
        ]
        sensors = [
            {"kind": "sensor", "name": row.name, "location": row.location_name,
             "keywords": f"{row.device_id} {row.description}"}
            for row in self.settings.list_sensors()
        ]
        return [*locations, *sensors]

    @Slot(result=list)
    def getLocationNames(self) -> list[str]:
        return [location.name for location in self.settings.list_locations()]

    @Slot(str, str, float, float)
    def saveNewLocation(self, name: str, description: str, lat: float, lon: float) -> None:
        try:
            self.settings.save_location(LocationRecord(name.strip(), description.strip(), lat, lon))
            self.locationAdded.emit()
        except Exception as exc:
            self.notificationRaised.emit("Location error", str(exc))

    @Slot(str, str, str, float, float)
    def updateLocationMeta(
        self,
        old_name: str,
        new_name: str,
        new_desc: str,
        lat: float,
        lon: float,
    ) -> None:
        try:
            self.settings.save_location(
                LocationRecord(new_name.strip(), new_desc.strip(), lat, lon), old_name=old_name
            )
            self.locationAdded.emit()
            self.sensorAdded.emit()
        except Exception as exc:
            self.notificationRaised.emit("Location error", str(exc))

    @Slot(str)
    def deleteLocation(self, name: str) -> None:
        location = self.settings.get_location(name)
        if location is None or name in self._location_deletions:
            return
        sensors = self.settings.list_sensors(name)
        sensor_names = {sensor.name for sensor in sensors}
        if self._sensor_deletions.intersection(sensor_names):
            self.deletionFinished.emit("location", name, "Wait for the current sensor deletion to finish.")
            return
        devices = [sensor.device_id for sensor in sensors if self._has_managed_route(sensor)]
        self._location_deletions.add(name)
        self._sensor_deletions.update(sensor_names)

        def finish(error: str = "") -> None:
            self._location_deletions.discard(name)
            self._sensor_deletions.difference_update(sensor_names)
            if not error:
                try:
                    if self.settings.get_location(name) != location or self.settings.list_sensors(name) != sensors:
                        raise ConfigurationError("The location or its sensors changed during deletion.")
                    self.settings.delete_location(name)
                except (ConfigurationError, sqlite3.Error) as exc:
                    error = str(exc)
            if not error:
                for sensor_name in sensor_names:
                    self._live_metric_units.pop(sensor_name, None)
                self._refresh_sensor_mapping()
                self.locationAdded.emit()
                self.sensorAdded.emit()
                self.locationDeleted.emit(name)
                for sensor_name in sensor_names:
                    self.sensorDeleted.emit(sensor_name)
                self.daemon_controller.reloadSettings()
            self.deletionFinished.emit("location", name, error)

        if not devices:
            finish()
            return
        try:
            url, token = self._node_red_admin_endpoint("/flows")
        except ConfigurationError as exc:
            finish(str(exc))
            return

        def remove_routes(flows: list[dict[str, object]]) -> list[dict[str, object]] | None:
            remaining = flows
            for device in devices:
                removed = remove_beanair_flow(remaining, device)
                if removed is not None:
                    remaining = removed
            return remaining if remaining is not flows else None

        self._update_node_red_flows(url, token, remove_routes, finish)

    @staticmethod
    def _has_managed_route(sensor: SensorRecord) -> bool:
        if sensor_acquisition_mode(sensor.profile, sensor.trigger_mode) != "streaming":
            return False
        try:
            return sensor.websocket_endpoint.strip("/") == beanair_route_path(sensor.device_id)
        except ConfigurationError:
            return False

    @Slot(str, str, str, str, str, result=bool)
    def saveNewNodeRedSensor(
        self,
        name: str,
        description: str,
        device_id: str,
        websocket_endpoint: str,
        location_name: str,
    ) -> bool:
        return self.saveProfileSensor(name, description, device_id, location_name, "nemosense", [
            {"metric": "", "path": websocket_endpoint},
        ])

    @Slot(str, result="QStringList")
    def chooseNodeRedUpload(self, mode: str) -> list[str]:
        if mode == "multiple":
            paths, _ = QFileDialog.getOpenFileNames(None, "Choose files for Node-RED", "", "All files (*)")
            return paths
        if mode == "folder":
            path = QFileDialog.getExistingDirectory(None, "Choose a folder for Node-RED")
        elif mode == "save":
            path, _ = QFileDialog.getSaveFileName(None, "Save file from Node-RED")
        else:
            path, _ = QFileDialog.getOpenFileName(None, "Choose a file for Node-RED", "", "All files (*)")
        return [path] if path else []

    @Slot(str, result="QVariantMap")
    def chooseNodeRedDownload(self, suggested_name: str) -> dict[str, str]:
        directory = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        name = Path(suggested_name.replace("\\", "/")).name or "flows.json"
        default_path = str((Path(directory) if directory else Path.home()) / name)
        selected, _ = QFileDialog.getSaveFileName(None, "Save file from Node-RED", default_path)
        if not selected:
            return {}
        path = Path(selected)
        return {"directory": str(path.parent), "name": path.name}

    def _node_red_admin_endpoint(self, path: str) -> tuple[QUrl, str]:
        address = self.settings.get_setting("nr_address", "127.0.0.1")
        if address == "::1":
            address = "[::1]"
        url = QUrl(address if "://" in address else f"http://{address}")
        if url.scheme() in {"ws", "wss"}:
            url.setScheme("https" if url.scheme() == "wss" else "http")
        port_text = self.settings.get_setting("nr_port", "1880")
        port = int(port_text) if re.fullmatch(r"[0-9]{1,5}", port_text) else 0
        if (
            not url.isValid() or not url.host() or url.userInfo()
            or url.scheme() not in {"http", "https"} or not 1 <= port <= 65535
        ):
            raise ConfigurationError("Configure the Node-RED editor address first.")
        endpoint = QUrl()
        endpoint.setScheme(url.scheme())
        endpoint.setHost(url.host())
        endpoint.setPort(port)
        endpoint.setPath(url.path().rstrip("/") + path)
        url = endpoint
        token = os.environ.get("SEAM_NODE_RED_ADMIN_TOKEN", "").strip()
        if token and url.scheme() != "https" and url.host().lower() not in {"localhost", "127.0.0.1", "::1"}:
            raise ConfigurationError("Use HTTPS for a remote Node-RED editor when sending an Admin API token.")
        if any(not 33 <= ord(char) <= 126 for char in token):
            raise ConfigurationError("The Node-RED Admin API token has invalid characters.")
        return url, token

    @Slot(result="QVariantMap")
    def beanScanPreferences(self) -> dict[str, object]:
        try:
            stored = json.loads(self.settings.get_setting("bean_scan_preferences", "{}"))
        except ValueError:
            return {}
        return stored if isinstance(stored, dict) else {}

    @Slot(str, str, str, bool, str, str)
    def saveBeanScanPreferences(
        self, host: str, port: str, username: str, tls: bool, topic: str, protocol: str,
    ) -> None:
        value = json.dumps({
            "host": host, "port": port, "username": username, "tls": tls, "topic": topic, "protocol": protocol,
        })
        if value != self.settings.get_setting("bean_scan_preferences"):
            self.settings.set_setting("bean_scan_preferences", value)

    @Slot(str, str, str, bool)
    def loadBeanScanPassword(self, host: str, port: str, username: str, tls: bool) -> None:
        if self._credential_store_closed or not host or not username:
            return
        identity = (host.strip(), port, username, tls)
        future = self._credential_store.submit(scan_password, self.paths.settings_db, identity)
        future.add_done_callback(lambda result: self.beanScanPasswordLoaded.emit(*identity, *result.result()))

    @Slot(str, str, str, bool, str)
    def saveBeanScanPassword(self, host: str, port: str, username: str, tls: bool, password: str) -> None:
        if self._credential_store_closed or not host or not username:
            return
        identity = (host.strip(), port, username, tls)
        future = self._credential_store.submit(scan_password, self.paths.settings_db, identity, password)
        future.add_done_callback(lambda result: self.beanScanPasswordSaved.emit(result.result()[1]))

    @Slot(str, int, str, str, bool, str, str, result=str)
    def scanBeanDevices(
        self, host: str, port: int, username: str, password: str, tls: bool, topic_filter: str, protocol: str,
    ) -> str:
        host = host.strip().removeprefix("[").removesuffix("]")
        if not re.fullmatch(r"[a-zA-Z0-9.:-]{1,253}", host) or not 1 <= port <= 65535:
            return "Enter a broker hostname or IP address and a port between 1 and 65535."
        if password and not username:
            return "Enter the broker username for this password."
        if protocol not in MQTT_PROTOCOLS:
            return "Choose a supported MQTT protocol version."
        if self._bean_scan_job is not None:
            return "A device scan is already running."
        try:
            discovery_subscription(topic_filter)
        except ValueError as exc:
            return str(exc)

        self._bean_scan_result = None
        broker: BeanAirBroker = {
            "host": host, "port": port, "username": username, "password": password, "tls": tls, "protocol": protocol,
        }
        cancelled = Event()
        self._bean_scan_job = (cancelled, broker)
        future = self._bean_scan_executor.submit(discover_beandevices, broker, topic_filter, cancelled)

        def completed(result: Future[dict[str, BeanDeviceDetection]]) -> None:
            if cancelled.is_set():
                return
            try:
                devices = result.result()
            except MqttConnectionError as exc:
                self._beanScanCompleted.emit(cancelled, {}, str(exc))
            except Exception:
                self._beanScanCompleted.emit(cancelled, {}, "Could not complete the MQTT scan.")
            else:
                self._beanScanCompleted.emit(cancelled, devices, "")

        future.add_done_callback(completed)
        return ""

    @Slot(object, object, str)
    def _finish_bean_device_scan(
        self, cancelled: Event, devices: dict[str, BeanDeviceDetection], error: str,
    ) -> None:
        job = self._bean_scan_job
        if job is None or job[0] is not cancelled:
            return
        self._bean_scan_job = None
        if devices:
            self._bean_scan_result = (devices, job[1])
        self.beanDeviceScanReady.emit([
            {"mac": mac, "model": detection.model, "profile": detection.profile}
            for mac, detection in sorted(devices.items())
        ], error)

    @Slot(result="QVariantMap")
    def registeredBeanDevices(self) -> dict[str, str]:
        return {sensor.device_id.upper(): sensor.name for sensor in self.settings.list_sensors()}

    @Slot()
    def cancelBeanDeviceScan(self) -> None:
        self._bean_scan_result = None
        if self._bean_scan_job is not None:
            self._bean_scan_job[0].set()
            self._bean_scan_job = None

    @Slot(str, result=str)
    def beanAirRoutePath(self, address: str) -> str:
        try:
            return beanair_route_path(address)
        except ConfigurationError:
            return ""

    @Slot(str, str, bool, str, "QVariantList", result=int)
    @Slot(str, str, bool, str, "QVariantList", bool, result=int)
    def provisionBeanAirRoute(
        self, device_id: str, sensor_name: str, editing: bool, profile: str,
        streams: list[dict[str, str]], discovered: bool = False,
    ) -> int:
        self._beanair_route_request += 1
        request_id = self._beanair_route_request
        try:
            if sensor_name in self._sensor_deletions:
                raise ConfigurationError("Wait for sensor deletion to finish.")
            device = beanair_mac(device_id)
            self.settings._validate_identifier(sensor_name, "sensor name")
            path = beanair_route_path(device)
            existing = self.settings.get_sensor(sensor_name)
            if (existing is not None) != editing:
                raise ConfigurationError("Check the sensor name before creating its route.")
            if self._bean_acquisition(profile, "streaming") != "streaming":
                raise ConfigurationError("Choose a BeanDevice Streaming profile to create a route.")
            routes = self._sensor_routes(streams)
            routes[""] = path
            self.settings.validate_sensor_routes(sensor_name, profile, routes, "streaming")
            for sensor in self.settings.list_sensors():
                if sensor.name == sensor_name:
                    continue
                try:
                    other_device = beanair_mac(sensor.device_id)
                except ConfigurationError:
                    other_device = sensor.device_id
                if other_device == device:
                    raise ConfigurationError("This MAC address is already assigned to another sensor.")

            url, token = self._node_red_admin_endpoint("/flows")
            discovered_broker = None
            discovered_topic = None
            if discovered:
                scan = self._bean_scan_result
                if scan is None or device not in scan[0]:
                    raise ConfigurationError("Scan this device again before creating its route.")
                discovered_topic = scan[0][device].topic
                discovered_broker = scan[1]
                if discovered_broker["username"] and url.scheme() != "https" and url.host().lower() not in {
                    "localhost", "127.0.0.1", "::1",
                }:
                    raise ConfigurationError("Use HTTPS for remote Node-RED when sending broker credentials.")
        except (ConfigurationError, ValueError) as exc:
            message = str(exc)
            QTimer.singleShot(0, lambda: self.beanAirRouteReady.emit(request_id, "", "", message, []))
            return request_id

        diagnostics: list[dict[str, str]] = []

        def transform(flows: list[dict[str, object]]) -> list[dict[str, object]] | None:
            updated = provision_beanair_flow(flows, device, discovered_broker, discovered_topic)
            diagnostics[:] = [
                stream for stream in beanair_diagnostic_streams(flows if updated is None else updated, device)
                if stream["metric"] not in routes
            ]
            self.settings.validate_sensor_routes(
                sensor_name, profile, {**routes, **{item["metric"]: item["path"] for item in diagnostics}}, "streaming",
            )
            return updated

        def finish(message: str = "") -> None:
            self.beanAirRouteReady.emit(request_id, device, path, message, [] if message else diagnostics)

        self._update_node_red_flows(url, token, transform, finish)
        return request_id

    def _update_node_red_flows(
        self, url: QUrl, token: str,
        transform: Callable[[list[dict[str, object]]], list[dict[str, object]] | None],
        finish: Callable[[str], None],
    ) -> None:
        request = QNetworkRequest(url)
        request.setRawHeader(b"Node-RED-API-Version", b"v2")
        request.setRawHeader(b"Node-RED-Deployment-Type", b"nodes")
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        request.setTransferTimeout(8_000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        if token:
            request.setRawHeader(b"Authorization", f"Bearer {token}".encode("ascii"))

        def status_error(code: object) -> str:
            if code in (401, 403):
                return "Node-RED denied Admin API access. Set SEAM_NODE_RED_ADMIN_TOKEN with flows.read and flows.write."
            if code is None:
                return "Could not connect to the configured Node-RED Admin API."
            return f"Node-RED Admin API returned HTTP {code}."

        def read_flows(retry: bool) -> None:
            reply = self._otac_network.get(request)

            def loaded() -> None:
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                body = bytes(reply.readAll().data())
                reply.deleteLater()
                if status != 200:
                    finish(status_error(status))
                    return
                try:
                    data = json.loads(body)
                    if (
                        not isinstance(data, dict) or not isinstance(data.get("rev"), str) or not data["rev"]
                        or not isinstance(data.get("flows"), list)
                        or not all(isinstance(node, dict) for node in data["flows"])
                    ):
                        raise ConfigurationError("Node-RED did not return a versioned flow configuration.")
                    updated = transform(data["flows"])
                except ConfigurationError as exc:
                    finish(str(exc))
                    return
                except OSError:
                    finish("Could not load SEAM's bundled BeanDevice Streaming template.")
                    return
                except (ValueError, TypeError, KeyError, AttributeError):
                    finish("Node-RED did not return a valid flow configuration.")
                    return
                if updated is None:
                    finish("")
                    return
                deployment = self._otac_network.post(
                    request, json.dumps({"rev": data["rev"], "flows": updated}).encode(),
                )

                def deployed() -> None:
                    code = deployment.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                    deployment.deleteLater()
                    if code in (200, 204):
                        finish("")
                    elif code == 409 and retry:
                        read_flows(False)
                    elif code == 409:
                        finish("The Node-RED flows changed during the operation. Try again after the other deployment completes.")
                    else:
                        finish(status_error(code))

                deployment.finished.connect(deployed)

            reply.finished.connect(loaded)

        read_flows(True)

    @Slot(result="QVariantMap")
    def sensorProfiles(self) -> dict[str, object]:
        return {profile: list(metrics) for profile, (_, metrics) in SENSOR_PROFILES.items()}

    @staticmethod
    def _bean_acquisition(profile: str, acquisition: str) -> str:
        if not profile.startswith("beandevice_"):
            return ""
        if acquisition not in {"periodic", "streaming"}:
            raise ValueError("Choose Periodic or Streaming for BeanDevice")
        return acquisition

    @staticmethod
    def _sensor_routes(streams: list[dict[str, str]]) -> dict[str, str]:
        routes: dict[str, str] = {}
        for stream in streams:
            metric = stream["metric"].strip()
            if metric in routes:
                raise ValueError(f"Duplicate metric name: {metric!r}")
            routes[metric] = stream["path"]
        return routes

    @staticmethod
    def _sensor_units(streams: list[dict[str, str]]) -> dict[str, str] | None:
        units = {stream["metric"].strip(): stream["unit"].strip() for stream in streams if "unit" in stream}
        return units or None

    @staticmethod
    def _sensor_icons(streams: list[dict[str, str]]) -> dict[str, str] | None:
        icons = {stream["metric"].strip(): stream["icon"].strip() for stream in streams if "icon" in stream}
        return icons or None

    @Slot(str, str, str, str, str, "QVariantList", result=bool)
    @Slot(str, str, str, str, str, "QVariantList", str, result=bool)
    def saveProfileSensor(
        self, name: str, description: str, device_id: str, location_name: str,
        profile: str, streams: list[dict[str, str]], acquisition: str = "periodic",
    ) -> bool:
        try:
            success = self.storeProfileSensor(name, description, device_id, location_name, profile, streams, acquisition)
            self.refreshProfileSensors()
            return success
        except Exception as exc:
            self.notificationRaised.emit("Sensor error", str(exc))
            return False

    def refreshProfileSensors(self) -> None:
        self._refresh_sensor_mapping()
        self.sensorAdded.emit()
        self.daemon_controller.reloadSettings()

    def storeProfileSensor(
        self, name: str, description: str, device_id: str, location_name: str,
        profile: str, streams: list[dict[str, str]], acquisition: str = "periodic",
    ) -> bool:
        normalized_device = self.settings.validate_node_red_device_id(device_id)
        label = SENSOR_PROFILES[profile][0]
        routes = self._sensor_routes(streams)
        record = SensorRecord(
            name=name.strip(),
            description=description.strip(),
            location_name=location_name,
            broker_id=None,
            mqtt_server="",
            mqtt_port=1883,
            mqtt_topic=f"nodered/{normalized_device}",
            mqtt_username="",
            password_env="",
            device_id=normalized_device,
            device_type=label,
            sample_rate=250 if profile == "nemosense" else 0,
            trigger_mode="Continuous" if profile == "nemosense" else self._bean_acquisition(profile, acquisition),
            latitude=_DEFAULT_LAT,
            longitude=_DEFAULT_LON,
        )
        success = self.settings.save_sensor(
            record, profile=profile, routes=routes,
            units=self._sensor_units(streams), icons=self._sensor_icons(streams),
            create_only=True,
        )
        return success

    @Slot(str, str, str, str, str, str, str, str, result=bool)
    def saveNewSensor(
        self,
        name: str,
        description: str,
        server: str,
        port: str,
        user: str,
        pwd: str,
        topic: str,
        location_name: str,
    ) -> bool:
        try:
            if self.settings.get_sensor(name) is not None:
                return False
            broker_id = self._find_broker_id(server, int(port or "1883"), user)
            if broker_id is None and server:
                broker_id = self.settings.add_broker(server, server, int(port or "1883"), user, self._secret_reference(pwd, name))
                self.mqttBrokersChanged.emit()
            if broker_id is not None:
                self.settings.replace_subscription(broker_id, topic or "spBv1.0/#", 0)
            legacy_device_id = self._device_id_from_topic(topic, name)
            record = SensorRecord(
                name=name.strip(),
                description=description.strip(),
                location_name=location_name,
                broker_id=broker_id,
                mqtt_server=server,
                mqtt_port=int(port or "1883"),
                mqtt_topic=topic or "spBv1.0/#",
                mqtt_username=user,
                password_env=self._secret_reference(pwd, name),
                device_id=legacy_device_id,
                device_type="Dewesoft Nemosense",
                sample_rate=250,
                trigger_mode="Continuous",
                latitude=_DEFAULT_LAT,
                longitude=_DEFAULT_LON,
                websocket_endpoint=f"kai/sensors/{legacy_device_id}",
            )
            success = self.settings.save_sensor(record)
            self._refresh_sensor_mapping()
            self.sensorAdded.emit()
            self.daemon_controller.reloadSettings()
            return success
        except Exception as exc:
            self.notificationRaised.emit("Sensor error", str(exc))
            return False

    @Slot(str, str, str, result=bool)
    def updateSensorMeta(self, old_name: str, new_name: str, new_desc: str) -> bool:
        if old_name in self._sensor_deletions:
            return False
        existing = self.settings.get_sensor(old_name)
        if existing is None:
            return False
        updated = SensorRecord(
            name=new_name.strip(),
            description=new_desc.strip(),
            location_name=existing.location_name,
            broker_id=existing.broker_id,
            mqtt_server=existing.mqtt_server,
            mqtt_port=existing.mqtt_port,
            mqtt_topic=existing.mqtt_topic,
            mqtt_username=existing.mqtt_username,
            password_env=existing.password_env,
            device_id=existing.device_id,
            device_type=existing.device_type,
            sample_rate=existing.sample_rate,
            trigger_mode=existing.trigger_mode,
            latitude=existing.latitude,
            longitude=existing.longitude,
            websocket_endpoint=existing.websocket_endpoint,
        )
        success = self.settings.save_sensor(updated, old_name=old_name)
        self._refresh_sensor_mapping()
        self.sensorAdded.emit()
        return success

    @Slot(str, str, str, str, str, str)
    def updateSensorSettings(
        self,
        name: str,
        server: str,
        port: str,
        topic: str,
        user: str,
        pwd: str,
    ) -> None:
        broker_id = self._find_broker_id(server, int(port or "1883"), user)
        if broker_id is None and server:
            broker_id = self.settings.add_broker(server, server, int(port or "1883"), user, self._secret_reference(pwd, name))
            self.mqttBrokersChanged.emit()
        self.settings.set_sensor_connection(
            name,
            broker_id,
            server,
            int(port or "1883"),
            topic or "spBv1.0/#",
            user,
            self._secret_reference(pwd, name),
        )
        if broker_id is not None:
            self.settings.replace_subscription(broker_id, topic or "spBv1.0/#", 0)
        self._refresh_sensor_mapping()
        self.sensorAdded.emit()
        self.daemon_controller.reloadSettings()

    @Slot(str, str, str, float, float, result=bool)
    def updateNodeRedSensorSettings(
        self,
        name: str,
        device_id: str,
        websocket_endpoint: str,
        lat: float,
        lon: float,
    ) -> bool:
        sensor = self.settings.get_sensor(name)
        if sensor is None:
            return False
        routes = {"": websocket_endpoint} if sensor.profile == "nemosense" else self.settings.get_sensor_streams(sensor)
        return self.updateProfileSensor(name, device_id, sensor.profile, [
            {"metric": metric, "path": path} for metric, path in routes.items()
        ], lat, lon)

    @Slot(str, str, str, "QVariantList", float, float, result=bool)
    @Slot(str, str, str, "QVariantList", float, float, str, result=bool)
    def updateProfileSensor(
        self, name: str, device_id: str, profile: str,
        streams: list[dict[str, str]], lat: float, lon: float, acquisition: str | None = None,
    ) -> bool:
        try:
            if name in self._sensor_deletions:
                raise ConfigurationError("Wait for sensor deletion to finish.")
            sensor = self.settings.get_sensor(name)
            if sensor is None:
                return False
            device_id = self.settings.validate_node_red_device_id(device_id)
            label = SENSOR_PROFILES[profile][0]
            if acquisition is None:
                acquisition = sensor_acquisition_mode(sensor.profile, sensor.trigger_mode) or "periodic"
            trigger_mode = self._bean_acquisition(profile, acquisition)
            if profile == "nemosense":
                trigger_mode = sensor.trigger_mode if sensor.profile == profile else "Continuous"
            success = self.settings.save_sensor(
                replace(sensor, device_id=device_id, device_type=label, mqtt_topic=f"nodered/{device_id}",
                        latitude=lat, longitude=lon,
                        sample_rate=sensor.sample_rate if profile == sensor.profile else (250 if profile == "nemosense" else 0),
                        trigger_mode=trigger_mode),
                old_name=name, profile=profile, routes=self._sensor_routes(streams),
                units=self._sensor_units(streams), icons=self._sensor_icons(streams),
            )
            if not success:
                return False
            if sensor.device_id != device_id:
                self._latest_values.pop(name, None)
                self._live_metric_units.pop(name, None)
            self._refresh_sensor_mapping()
            self.sensorAdded.emit()
            self.daemon_controller.reloadSettings()
            return True
        except Exception as exc:
            self.notificationRaised.emit("Sensor settings error", str(exc))
            return False

    @Slot(str, float, float, result=bool)
    def updateSensorGnss(self, name: str, lat: float, lon: float) -> bool:
        try:
            self.settings.set_sensor_gnss(name, lat, lon)
            self.sensorAdded.emit()
            return True
        except Exception as exc:
            self.notificationRaised.emit("GNSS error", str(exc))
            return False

    @Slot(str, result="QVariant")
    @Slot(str, bool, result="QVariant")
    def getSensorData(self, name: str, include_history: bool = True) -> dict[str, object]:
        sensor = self.settings.get_sensor(name)
        if sensor is None:
            return {}
        data: dict[str, object] = {
            "name": sensor.name,
            "description": sensor.description,
            "location_name": sensor.location_name,
            "mqtt_server": sensor.mqtt_server,
            "mqtt_port": str(sensor.mqtt_port),
            "mqtt_topic": sensor.mqtt_topic,
            "mqtt_user": sensor.mqtt_username,
            "mqtt_pwd": "",
            "device_id": sensor.device_id,
            "websocket_endpoint": sensor.websocket_endpoint,
            "device_type": sensor.device_type,
            "sample_rate": sensor.sample_rate,
            "trigger_mode": sensor.trigger_mode,
            "gnss_lat": sensor.latitude,
            "gnss_lon": sensor.longitude,
        }
        include_history = include_history and self.telemetry_repository.configured
        latest = self.telemetry_repository.latest_values(sensor.device_id, 500) if include_history else ()
        values = {point.metric_name: point.value for point in latest}
        values.update(self._latest_values.get(name, {}))
        data.update({metric: value for metric, value in values.items() if metric not in data})
        if "ACC/TEMPERATURE" in data:
            data["temp"] = data["ACC/TEMPERATURE"]
        if "BATTERY" in data:
            data["battery"] = data["BATTERY"]
        if "ACC/PITCH" in data:
            data["pitch"] = data["ACC/PITCH"]
        if "ACC/ROLL" in data:
            data["roll"] = data["ACC/ROLL"]
        data["active_metrics"] = list(self.telemetry_repository.list_metrics(sensor.device_id)) if include_history else []
        routes = self.settings.get_sensor_streams(sensor)
        units = self.settings.get_sensor_metric_units(sensor.name)
        icons = self.settings.get_sensor_metric_icons(sensor.name)
        streams = [
            {
                "metric": metric,
                "path": path,
                "unit": units.get(metric, ""),
                "icon": icons.get(metric, ""),
                "connected": self.daemon_controller.isEndpointConnected(path),
                "value": values.get(metric),
            }
            for metric, path in routes.items()
        ]
        acquisition = sensor_acquisition_mode(sensor.profile, sensor.trigger_mode)
        data["acquisition"] = acquisition
        data["profile_metrics"] = (
            [*SENSOR_PROFILES[sensor.profile][1], *(metric for metric in routes if metric)]
            if acquisition == "streaming" else list(routes)
        )
        data["profile"] = sensor.profile
        data["streams"] = streams
        connected_count = sum(1 for stream in streams if stream["connected"])
        endpoint_connected = bool(streams) and connected_count == len(streams)
        stream_health = {
            "connected": endpoint_connected,
            "status": "RUNNING" if endpoint_connected else ("PARTIAL" if connected_count else "OFFLINE"),
            "endpoint": sensor.websocket_endpoint,
            "last_error": self.daemon_controller.lastError,
        }
        data["stream_health"] = stream_health
        data["mqtt_health"] = stream_health  # legacy QML compatibility
        return data

    @Slot(str)
    def deleteSensor(self, name: str) -> None:
        if name in self._sensor_deletions:
            return
        sensor = self.settings.get_sensor(name)
        if sensor is None:
            return

        def finish(error: str = "") -> None:
            self._sensor_deletions.discard(name)
            if error:
                self.deletionFinished.emit("sensor", name, error)
                return
            current = self.settings.get_sensor(name)
            if current is None:
                return
            if current.device_id != sensor.device_id or current.websocket_endpoint != sensor.websocket_endpoint:
                self.deletionFinished.emit("sensor", name, "The sensor changed during deletion.")
                return
            try:
                self.settings.delete_sensor(name)
            except sqlite3.Error as exc:
                self.deletionFinished.emit("sensor", name, str(exc))
                return
            self._live_metric_units.pop(name, None)
            self._refresh_sensor_mapping()
            self.sensorAdded.emit()
            self.sensorDeleted.emit(name)
            self.daemon_controller.reloadSettings()
            self.deletionFinished.emit("sensor", name, "")

        if not self._has_managed_route(sensor):
            finish()
            return
        try:
            url, token = self._node_red_admin_endpoint("/flows")
        except ConfigurationError as exc:
            finish(str(exc))
            return
        self._sensor_deletions.add(name)
        self._update_node_red_flows(
            url, token, lambda flows: remove_beanair_flow(flows, sensor.device_id), finish,
        )

    @Slot(str, float, float, result=bool)
    def exportData(self, filepath: str, start_time: float, end_time: float) -> bool:
        return self._export(filepath, None, start_time, end_time)

    @Slot(str, str, float, float, result=bool)
    @Slot(str, str, float, float, str, result=bool)
    def exportSensorData(
        self,
        filepath: str,
        sensor_name: str,
        start_time: float,
        end_time: float,
        file_format: str = "",
    ) -> bool:
        return self._export(
            filepath, self._sensor_to_device.get(sensor_name, sensor_name),
            start_time, end_time, file_format or "csv", include_end_second=bool(file_format), sensor_name=sensor_name,
        )

    @Slot(result="QVariant")
    def getMqttHealth(self) -> list[dict[str, object]]:
        return [
            {
                "connected": self.daemon_controller.mqttConnected,
                "status": self.daemon_controller.state,
                "last_error": self.daemon_controller.lastError,
                "sensors": [sensor.name for sensor in self.settings.list_sensors()],
            }
        ]

    @Slot(str, str, int, result="QVariant")
    def getDataLossAnalysis(
        self,
        sensor_name: str,
        metric: str = "ACC/X",
        days: int = 1,
    ) -> dict[str, object]:
        device_id = self._sensor_to_device.get(sensor_name, sensor_name)
        end_ns = time.time_ns()
        start_ns = end_ns - max(0, days) * 86_400 * 1_000_000_000 if days > 0 else 0
        page = self.telemetry_repository.query(
            HistoricalQuery(
                start_timestamp_ns=start_ns,
                end_timestamp_ns=end_ns if days > 0 else 0,
                device_id=device_id,
                metric_name=metric,
                limit=50_000,
                max_points=50_000,
            )
        )
        timestamps = [point.timestamp_ns for point in page.points]
        if len(timestamps) < 2:
            return {"samples": len(timestamps), "missing_samples": 0, "loss_percent": 0.0}
        intervals = [b - a for a, b in pairwise(timestamps) if b > a]
        expected_interval = int(median(intervals)) if intervals else 0
        if expected_interval <= 0:
            return {"samples": len(timestamps), "missing_samples": 0, "loss_percent": 0.0}
        expected = max(1, round((timestamps[-1] - timestamps[0]) / expected_interval) + 1)
        missing = max(0, expected - len(timestamps))
        return {
            "samples": len(timestamps),
            "expected_samples": expected,
            "missing_samples": missing,
            "loss_percent": round((missing / expected) * 100.0, 4),
            "expected_interval_seconds": expected_interval / 1_000_000_000,
        }

    @Slot(str, QXYSeries, QXYSeries, QXYSeries, QXYSeries, QXYSeries)
    def registerLiveCharts(
        self,
        sensor_name: str,
        series_x: QXYSeries | None,
        series_y: QXYSeries | None,
        series_z: QXYSeries | None,
        series_pitch: QXYSeries | None,
        series_roll: QXYSeries | None,
    ) -> None:
        for metric in _CHART_METRICS:
            self._render_keys.pop((sensor_name, metric), None)
        if not any((series_x, series_y, series_z, series_pitch, series_roll)):
            self._chart_series.pop(sensor_name, None)
            return
        self._chart_series[sensor_name] = {
            "ACC/X": series_x,
            "ACC/Y": series_y,
            "ACC/Z": series_z,
            "ACC/PITCH": series_pitch,
            "ACC/ROLL": series_roll,
        }
        self._render_charts()

    @Slot(bool)
    def setHistoryVisible(self, visible: bool) -> None:
        self._history_visible = visible
        if not visible:
            self._history_cancel.set()
            if self._history_metrics_job is not None:
                self._history_metrics_job.cancel()
            self._render_charts()

    @Property(str, notify=historyArchiveChanged)
    def historyArchiveUrl(self) -> str:
        return QUrl.fromLocalFile(self._history_archive_path).toString() if self._history_archive_path else ""

    @Property(str, notify=historyArchiveChanged)
    def historyArchiveName(self) -> str:
        return Path(self._history_archive_path).name if self._history_archive_path else ""

    @Slot(str)
    def setHistoryArchive(self, url: str) -> None:
        if url and not QUrl(url).isLocalFile():
            return
        path = QUrl(url).toLocalFile() if url else ""
        if path != self._history_archive_path:
            self.settings.set_setting("history_archive_path", path)
            self._history_archive_path = path
            self._history_cancel.set()
            if self._history_metrics_job is not None:
                self._history_metrics_job.cancel()
            self.historyArchiveChanged.emit()

    def _history_source(self) -> InfluxTelemetryRepository | SQLiteTelemetryRepository:
        if self._history_archive_path:
            return SQLiteTelemetryRepository(Path(self._history_archive_path), read_only=True)
        return self.telemetry_repository

    @Slot(str, result=int)
    def requestHistoryMetrics(self, sensor_name: str) -> int:
        if self._services_stopping:
            return 0
        repository = self._history_source()
        if isinstance(repository, InfluxTelemetryRepository) and (
            not repository.configured or os.getenv("SEAM_INFLUX_HISTORY_SKIP_DISCOVERY") == "1"
        ):
            return 0
        self._history_metrics_request += 1
        request = self._history_metrics_request
        if self._history_metrics_job is not None:
            self._history_metrics_job.cancel()
        device_id = self._sensor_to_device.get(sensor_name, sensor_name)
        # Discovery may scan the full recording while the user changes the range.
        # Keep that work off both chart executors.
        self._history_metrics_job = self._history_metrics_executor.submit(
            lambda: list(repository.list_metrics(device_id))
        )

        def finished(job: Future[list[str]]) -> None:
            if job.cancelled():
                return
            try:
                metrics = job.result()
            except Exception:
                LOGGER.exception("History metric lookup failed")
                return
            self._historyMetricsCompleted.emit(request, metrics)

        self._history_metrics_job.add_done_callback(finished)
        return request

    @Slot(str, str, int, result=int)
    def requestHistory(self, sensor_name: str, metrics: str, days: int) -> int:
        hours = days * 24
        return self.requestHistoryHours(sensor_name, metrics, hours)

    @Slot(str, str, int, result=int)
    def requestHistoryHours(self, sensor_name: str, metrics: str, hours: int) -> int:
        end_ns = time.time_ns()
        start_ns = end_ns - hours * 3600 * 1_000_000_000 if hours > 0 else 0
        return self._request_history(sensor_name, metrics, start_ns, end_ns if hours > 0 else 0)

    @Slot(str, str, float, float, result=int)
    def requestHistoryRange(self, sensor_name: str, metrics: str, start: float, end: float) -> int:
        return self._request_history(
            sensor_name, metrics, int(start) * 1_000_000_000, int(end) * 1_000_000_000 + 999_999_999
        )

    @Slot(str, str, float, float, result=int)
    @Slot(str, str, float, float, float, result=int)
    def requestHistorySelection(
        self, sensor_name: str, metrics: str, start_ms: float, end_ms: float, offset_ms: float = 0,
    ) -> int:
        return self._request_history(
            sensor_name, metrics, int(start_ms) * 1_000_000, int(end_ms) * 1_000_000 + 999_999,
            selection=True, offset_ms=int(offset_ms),
        )

    @Slot(str, str, float, float, str, result=bool)
    @Slot(str, str, float, float, str, float, result=bool)
    @Slot(str, str, float, float, str, float, str, result=bool)
    def exportHistoryRange(
        self, filepath: str, sensor_name: str, start_ms: float, end_ms: float, file_format: str,
        offset_ms: float = 0, archive_url: str = "",
    ) -> bool:
        archive_path = QUrl(archive_url).toLocalFile() if archive_url else ""
        if archive_url and not archive_path:
            return False
        archive = SQLiteTelemetryRepository(Path(archive_path), read_only=True) if archive_path else None
        return self._export(
            filepath, self._sensor_to_device.get(sensor_name, sensor_name), 0, 0, file_format,
            bounds_ns=((int(start_ms) - int(offset_ms)) * 1_000_000,
                       (int(end_ms) - int(offset_ms)) * 1_000_000 + 999_999),
            sensor_name=sensor_name, archive=archive,
        )

    def _request_history(
        self, sensor_name: str, metrics: str, start_ns: int, end_ns: int,
        *, selection: bool = False, offset_ms: int = 0,
    ) -> int:
        self._history_cancel.set()
        cancel = self._history_cancel = Event()
        self._history_request += 1
        request = self._history_request
        if self._history_job is not None:
            self._history_job.cancel()
        repository = self._history_source()
        archive = repository if isinstance(repository, SQLiteTelemetryRepository) else None
        if archive is None and not self.telemetry_repository.configured:
            self._historyCompleted.emit(request, [{"empty": True, "error": True, "hint": INFLUX_SETUP_REQUIRED}])
            return request
        device_id = self._sensor_to_device.get(sensor_name, sensor_name)
        sensor = self.settings.get_sensor(sensor_name)
        sensor_profile = sensor.profile if sensor is not None else ""
        selected = metrics.split(",")[:3]
        queued_at = time.perf_counter()
        live_clock = self._live_clock_samples.get(device_id) if sensor_profile == "nemosense" else None

        def load() -> list[dict[str, object]]:
            started_at = time.perf_counter()

            def progress(percent: int) -> None:
                if not cancel.is_set():
                    self._historyProgress.emit(request, percent)

            if archive is not None:
                archive.validate_history_archive()
            archive_clock = live_clock
            if archive is not None and not selection and sensor_profile == "nemosense":
                candidates = {alias for metric in selected for alias in self._history_aliases(metric)}
                readings = archive.latest_values(device_id)
                matching = [point for point in readings if point.metric_name in candidates] or readings
                newest = max(matching, key=lambda point: (point.received_timestamp_ns, point.timestamp_ns), default=None)
                archive_clock = (newest.timestamp_ns, newest.received_timestamp_ns) if newest else (0, 0)
            display_offset_ms = offset_ms
            if selection:
                shift_ns = offset_ms * 1_000_000
                results = self._history_selection(
                    repository, device_id, selected, max(1, start_ns - shift_ns), max(1, end_ns - shift_ns),
                    cancel, sensor_profile, offset_ms, progress,
                )
            else:
                display_offset_ms, results = self._history_overview(
                    repository, device_id, sensor_profile, selected, start_ns, end_ns, archive_clock, cancel, progress,
                )
            for result in results:
                result.update({
                    "rangeStartMs": start_ns // 1_000_000 if start_ns else None,
                    "rangeEndMs": end_ns // 1_000_000 if end_ns else None,
                    "clockOffsetMs": display_offset_ms,
                })
            LOGGER.debug(
                "History request %s waited %.3fs and loaded %d series in %.3fs",
                request, started_at - queued_at, len(results), time.perf_counter() - started_at,
            )
            return results

        executor = self._archive_history_executor if archive is not None else self._history_executor
        self._history_job = executor.submit(load)

        def finished(job: Future[list[dict[str, object]]]) -> None:
            if job.cancelled():
                return
            try:
                result = job.result()
            except CancelledError:
                return
            except TelemetryStorageError as exc:
                if cancel.is_set():
                    return
                LOGGER.warning("History query failed: %s", exc)
                result = [{"empty": True, "error": True, "hint": str(exc)}]
            except sqlite3.Error:
                if cancel.is_set():
                    return
                result = [{"empty": True, "error": True, "hint": "Could not read this SQLite telemetry archive."}]
            except Exception:
                LOGGER.exception("History query failed")
                result = [{"empty": True, "error": True, "hint": "History could not be loaded."}]
            if not cancel.is_set():
                self._historyCompleted.emit(request, result)

        self._history_job.add_done_callback(finished)
        return request

    @Slot(QXYSeries, "QVariantList")
    def setHistoryPoints(self, series: QXYSeries, points: list[list[float]]) -> None:
        series.replace([QPointF(x, y) for x, y in points])

    @staticmethod
    def _history_aliases(metric: str) -> tuple[str, ...]:
        return {
            "BATTERY": ("BATTERY", "BAT_FUEL_GAUGE_REPSOC"),
            "CELLULAR_RSSI": ("CELLULAR_RSSI", "SIGNAL", "RSSI"),
        }.get(metric, (metric,))

    def _history_overview(
        self, repository: InfluxTelemetryRepository | SQLiteTelemetryRepository, device_id: str,
        sensor_profile: str, selected: list[str], start_ns: int, end_ns: int,
        live_clock: tuple[int, int] | None, cancel: Event, progress: Callable[[int], None],
    ) -> tuple[int, list[dict[str, object]]]:
        thresholds = {
            alias: history_outage_threshold_seconds(sensor_profile, metric)
            for metric in selected for alias in self._history_aliases(metric)
        }

        load_overview = (repository.sample_history_overview
                         if isinstance(repository, InfluxTelemetryRepository) else repository.sample_history_group)

        def fetch(offset: int) -> dict[str, HistoryPreview]:
            shift = offset * 1_000_000
            query = HistoricalQuery(
                start_timestamp_ns=max(1, start_ns - shift) if start_ns else 0,
                end_timestamp_ns=max(1, end_ns - shift) if end_ns else 0,
                device_id=device_id, max_points=_HISTORY_POINT_LIMIT,
            )
            return load_overview(
                query, tuple(thresholds), thresholds, cancel, progress,
            )

        offset = 0
        if sensor_profile == "nemosense":
            if live_clock is not None:
                offset = nemosense_clock_offset_ms((live_clock,))
            else:
                offset = self._history_clock_offsets.get(device_id, 0)
        previews = fetch(offset)
        if sensor_profile == "nemosense" and live_clock is None and previews and not offset:
            estimate = nemosense_clock_offset_ms(preview.clock_sample for preview in previews.values())
            if estimate:
                self._history_clock_offsets[device_id] = estimate
                if start_ns or end_ns:
                    previews = fetch(estimate)
                offset = estimate

        results = []
        for metric in selected:
            actual = next((alias for alias in self._history_aliases(metric) if alias in previews), metric)
            preview = previews.get(actual)
            results.append(self._format_history_series(
                metric, actual, preview.points if preview else [], preview.gaps if preview else [], True, offset,
            ))
        return offset, results

    def _history_selection(
        self, repository: InfluxTelemetryRepository | SQLiteTelemetryRepository, device_id: str,
        selected: list[str], start_ns: int, end_ns: int,
        cancel: Event, sensor_profile: str, offset_ms: int, progress: Callable[[int], None],
    ) -> list[dict[str, object]]:
        thresholds = {
            alias: history_outage_threshold_seconds(sensor_profile, metric)
            for metric in selected for alias in self._history_aliases(metric)
        }
        query = HistoricalQuery(
            start_timestamp_ns=start_ns, end_timestamp_ns=end_ns, device_id=device_id,
            max_points=_HISTORY_POINT_LIMIT,
        )
        exact = repository.read_history_selection_group(query, tuple(thresholds), cancel)
        to_sample = {metric: thresholds[metric] for metric, points in exact.items() if points is None}
        previews = (
            repository.sample_history_group(query, tuple(to_sample), to_sample, cancel, progress)
            if to_sample else {}
        )

        results = []
        for metric in selected:
            for candidate in self._history_aliases(metric):
                preview = previews.get(candidate)
                if preview is not None:
                    results.append(self._format_history_series(
                        metric, candidate, preview.points, preview.gaps, True, offset_ms,
                    ))
                    break
                points = exact.get(candidate)
                if points:
                    threshold_ns = int(thresholds[candidate] * 1_000_000_000)
                    gaps = [(left[0], right[0]) for left, right in pairwise(points)
                            if right[0] - left[0] >= threshold_ns]
                    results.append(self._format_history_series(metric, candidate, points, gaps, False, offset_ms))
                    break
            else:
                results.append(self._format_history_series(metric, metric, [], [], False, offset_ms))
        return results

    @staticmethod
    def _format_history_series(
        metric: str, actual_metric: str, points: list[tuple[int, float]],
        gaps: list[tuple[int, int]], sampled: bool, offset_ms: int,
    ) -> dict[str, object]:
        if not points:
            return {
                "count": 0,
                "metric": metric,
                "empty": True,
                "hint": f"No stored numeric points found for {metric}.",
            }
        qpoints = [(timestamp / 1_000_000 + offset_ms, float(value)) for timestamp, value in points]
        values = [point[1] for point in qpoints]
        return {
            "count": len(qpoints),
            "sampled": sampled,
            "metric": actual_metric,
            "requestedMetric": metric,
            "empty": False,
            "minX": qpoints[0][0],
            "maxX": qpoints[-1][0],
            "points": [list(point) for point in qpoints],
            "gaps": [[left / 1_000_000 + offset_ms, right / 1_000_000 + offset_ms] for left, right in gaps],
            "minY": min(values),
            "maxY": max(values),
        }

    @Slot(str, result="QVariantMap")
    def liveMetricUnits(self, sensor_name: str) -> dict[str, str]:
        return dict(self._live_metric_units.get(sensor_name, {}))

    @Slot("QVariant")
    def _on_telemetry_batch(self, payload: object) -> None:
        if not isinstance(payload, dict):
            return
        raw_points = payload.get("points")
        if not isinstance(raw_points, list):
            return
        indicator_batches: dict[str, dict[str, object]] = defaultdict(dict)
        seen_devices: set[str] = set()
        for raw in raw_points:
            if not isinstance(raw, dict):
                continue
            device_id = str(raw.get("device_id", ""))
            sensor_name = self._device_to_sensor.get(device_id, device_id)
            seen_devices.add(device_id)
            metric = str(raw.get("metric_name", ""))
            value = raw.get("value")
            timestamp_ns = int(raw.get("timestamp_ns", time.time_ns()))
            received = raw.get("received_timestamp_ns")
            if isinstance(received, int) and self._sensor_profiles.get(sensor_name) == "nemosense":
                previous = self._live_clock_samples.get(device_id, (0, 0))
                if (received, timestamp_ns) > (previous[1], previous[0]):
                    self._live_clock_samples[device_id] = (timestamp_ns, received)
            indicator_batches[sensor_name][metric] = value
            if self._sensor_profiles.get(sensor_name) not in {None, "nemosense"}:
                self._live_metric_units[sensor_name][metric] = str(raw.get("unit") or "")
            if metric in _CHART_METRICS and isinstance(value, (int, float)) and not isinstance(value, bool):
                buffers = self._buffers.get(sensor_name)
                if buffers is None:
                    buffers = {name: deque(maxlen=20_000) for name in _CHART_METRICS}
                    self._buffers[sensor_name] = buffers
                buffers[metric].append((timestamp_ns / 1_000_000_000, float(value)))
        now = time.monotonic()
        for sensor_name, indicators in indicator_batches.items():
            if self._sensor_to_device.get(sensor_name) in seen_devices:
                previous = self._sensor_activity.get(sensor_name)
                self._sensor_activity[sensor_name] = (now, True)
                if previous is not None and not previous[1]:
                    self.sensorConnectionChanged.emit(sensor_name, True)
            indicators["device_id"] = sensor_name
            self._decorate_indicators(indicators)
            self._latest_values[sensor_name].update(indicators)
            self._pending_indicators[sensor_name].update(indicators)

    @Slot()
    def _check_sensor_activity(self) -> None:
        now = time.monotonic()
        for name, (last_seen, online) in self._sensor_activity.items():
            if online and now - last_seen >= 15:
                self._sensor_activity[name] = (last_seen, False)
                self.sensorConnectionChanged.emit(name, False)

    @Slot()
    def _flush_indicators(self) -> None:
        pending, self._pending_indicators = self._pending_indicators, defaultdict(dict)
        for indicators in pending.values():
            self.indicatorsUpdated.emit(indicators)

    @Slot(str)
    def _on_storage_error(self, message: str) -> None:
        self.notificationRaised.emit("Telemetry storage", message)

    @Slot("QVariant")
    def _on_daemon_status(self, status: object) -> None:
        self.mqttHealthUpdated.emit([status] if isinstance(status, dict) else [])

    @Slot()
    def _render_charts(self) -> None:
        if self._charts_paused or self._history_visible:
            return
        now = time.time()
        for sensor_name, series_map in tuple(self._chart_series.items()):
            buffers = self._buffers.get(sensor_name)
            if not buffers:
                continue
            # A shared, stable origin keeps channels aligned even if one starts later.
            newest = max((buffer[-1][0] for buffer in buffers.values() if buffer), default=now)
            # NemoSense device timestamps can lag behind the workstation clock when
            # device NTP is unavailable. Its live chart must follow the newest
            # sensor sample, not wall-clock time, or every point is filtered out.
            if self._sensor_profiles.get(sensor_name) == "nemosense" and newest > 0:
                window_end = newest
            else:
                # Preserve the existing BeanDevice/custom chart behaviour.
                window_end = max(now, newest)
            origin = window_end - _LIVE_WINDOW_SECONDS
            for metric, series in series_map.items():
                if series is None:
                    continue
                key = (sensor_name, metric)
                buffer = buffers[metric]
                if not buffer:
                    if self._render_keys.pop(key, None) is not None:
                        series.clear()
                    continue
                signature = (*buffer[-1], len(buffer), origin)
                if self._render_keys.get(key) == signature:
                    continue
                self._render_keys[key] = signature
                points = [point for point in buffer if point[0] >= origin]
                if not points:
                    if series.count():
                        series.clear()
                    continue
                if any(left[0] > right[0] for left, right in pairwise(points)):
                    points.sort(key=lambda point: point[0])
                points = _live_plot_points(points)
                series.replace([QPointF(timestamp - origin, value) for timestamp, value in points])

    def _refresh_sensor_mapping(self) -> None:
        previous = self._sensor_to_device.copy()
        self._device_to_sensor.clear()
        self._sensor_to_device.clear()
        self._sensor_profiles.clear()
        for sensor in self.settings.list_sensors():
            self._device_to_sensor[sensor.device_id] = sensor.name
            self._device_to_sensor[sensor.name] = sensor.name
            self._sensor_to_device[sensor.name] = sensor.device_id
            self._sensor_profiles[sensor.name] = sensor.profile
        for name in tuple(self._sensor_activity):
            if self._sensor_to_device.get(name) != previous.get(name):
                del self._sensor_activity[name]

    def _find_broker_id(self, host: str, port: int, username: str) -> int | None:
        for broker in self.settings.list_brokers():
            if broker.host == host and broker.port == port and broker.username == username:
                return broker.broker_id
        return None

    def _broker_id_for_index(self, index: int) -> int | None:
        if not self._broker_ids:
            self.getMqttBrokers()
        return self._broker_ids[index] if 0 <= index < len(self._broker_ids) else None

    def _export(
        self, filepath: str, device_id: str | None, start_time: float, end_time: float,
        file_format: str = "csv", *, include_end_second: bool = False,
        bounds_ns: tuple[int, int] | None = None,
        sensor_name: str = "", archive: SQLiteTelemetryRepository | None = None,
    ) -> bool:
        if archive is None and not self.telemetry_repository.configured:
            self.notificationRaised.emit("Telemetry storage", INFLUX_SETUP_REQUIRED)
            return False
        service = TelemetryQueryService(archive) if archive is not None else self.query_service
        writers = {
            "csv": service.export_csv,
            "xlsx": service.export_xlsx,
            "zip": service.export_xlsx_archive,
        }
        if self._stop_export.is_set() or self._export_job is not None or file_format not in writers:
            return False
        local_path = self._normalise_path(filepath)
        if not local_path or not Path(local_path).name:
            return False
        path = Path(local_path)
        suffix = "." + file_format
        if path.suffix.lower() != suffix:
            path = path.with_name(path.name + suffix)
        if archive is not None and path.resolve() == archive.database_path.resolve():
            self.notificationRaised.emit("Export error", "Choose a destination separate from the SQLite archive.")
            return False
        start_ns = int(start_time * 1_000_000_000) if start_time > 0 else 0
        end_ns = int(end_time * 1_000_000_000) if end_time > 0 else 0
        if include_end_second:
            start_ns = int(start_time) * 1_000_000_000
            end_ns = int(end_time) * 1_000_000_000 + 999_999_999
        if bounds_ns is not None:
            start_ns, end_ns = bounds_ns
            if end_ns < start_ns:
                return False
        query = HistoricalQuery(
            start_timestamp_ns=start_ns,
            end_timestamp_ns=end_ns,
            device_id=device_id,
        )
        self.exportScope.emit(sensor_name or device_id or "", file_format.upper(), path.name)
        self.csvExportStarted.emit()
        writer = writers[file_format]
        last_update = 0.0

        def progress(stage: str, device: str, metric: str, count: int) -> None:
            nonlocal last_update
            now = time.monotonic()
            if stage != "rows" or now - last_update >= 0.25:
                last_update = now
                self.exportProgress.emit(stage, device, metric, count)

        self._export_job = self._export_executor.submit(writer, path, query, self._stop_export, progress)
        self._export_job.add_done_callback(self._publish_export_result)
        return True

    def _publish_export_result(self, job: Future[int | None]) -> None:
        if self._stop_export.is_set():
            return
        try:
            count = job.result()
        except Exception as exc:
            self.csvExportFinished.emit(str(exc) or type(exc).__name__)
        else:
            self.exportRowCount.emit(count or 0)
            self.csvExportFinished.emit("")

    @Slot(str)
    def _finish_export(self, _error: str) -> None:
        self._export_job = None

    @staticmethod
    def _decorate_indicators(indicators: dict[str, object]) -> None:
        rssi_metric = next(
            (key for key in ("CELLULAR_RSSI", "SIGNAL", "RSSI", "cellular_rssi") if key in indicators), None
        )
        if rssi_metric and not (indicators.get("SIGNAL_STRENGTH_LABEL") or indicators.get("signal_strength_label")):
            try:
                rssi = float(indicators[rssi_metric])
                indicators["SIGNAL_STRENGTH_LABEL"] = (
                    "excellent" if rssi >= -65 else "good" if rssi >= -75 else "fair" if rssi >= -85 else "bad"
                )
            except (TypeError, ValueError):
                indicators["SIGNAL_STRENGTH_LABEL"] = "lost"
        if "BAT_CHARGER_STATUS" in indicators:
            labels = {0: "Not Charged", 1: "Unknown (?)", 2: "Charged"}
            try:
                label = labels.get(int(indicators["BAT_CHARGER_STATUS"]), "unknown")
            except (TypeError, ValueError):
                label = "unknown"
            indicators["BAT_CHARGER_STATUS_LABEL"] = label
            indicators["BATTERY_CHARGER_LABEL"] = label
        for source, target in (
            ("MQTT_IS_CONNECTION_OK", "MQTT_DEVICE_STATUS"),
            ("NTP_IS_CONNECTION_OK", "NTP_STATUS"),
        ):
            if source in indicators:
                try:
                    indicators[target] = "ok" if int(indicators[source]) == 1 else "down"
                except (TypeError, ValueError):
                    indicators[target] = "unknown"
        indicators["DEVICE_DATA_AGE_SECONDS"] = 0.0
        try:
            if float(indicators.get("PWR_5V_POE_V", 0.0)) > 1.0:
                indicators["POWER_SOURCE_LABEL"] = "PoE"
            elif float(indicators.get("PWR_VBUS_V", 0.0)) > 1.0:
                indicators["POWER_SOURCE_LABEL"] = "VBUS / battery module"
        except (TypeError, ValueError):
            pass

    @staticmethod
    def _device_id_from_topic(topic: str, fallback_name: str) -> str:
        levels = [level for level in topic.split("/") if level and level not in {"#", "+"}]
        if topic.startswith("spBv1.0/") and len(levels) >= 5:
            return levels[-1]
        slug = re.sub(r"[^A-Za-z0-9_.:-]", "-", fallback_name.strip())
        return slug[:128] or "unknown-device"

    @staticmethod
    def _secret_reference(value: str, label: str) -> str:
        candidate = value.strip()
        if not candidate:
            return ""
        if candidate.startswith("env:"):
            return candidate[4:].strip()
        if re.fullmatch(r"[A-Z_][A-Z0-9_]{1,127}", candidate):
            return candidate
        safe = re.sub(r"[^A-Za-z0-9]", "_", label).upper().strip("_") or "BROKER"
        return f"KAI_MQTT_{safe}_PASSWORD"

    @staticmethod
    def _normalise_path(path: str) -> str:
        return QUrl(path).toLocalFile() if path.startswith("file:") else path
