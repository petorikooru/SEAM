"""Small, authenticated SEAM endpoint. Listen on the selected private interface."""

from __future__ import annotations

import hmac
import math
import os
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtNetwork import QHostAddress
from PySide6.QtWebSockets import QWebSocket, QWebSocketServer

from kai_bridge_inspection.application.lan import challenge, private_host, seal, unseal
from kai_bridge_inspection.controllers.backend_controller import BackendController
from kai_bridge_inspection.domain.models import HistoricalQuery, LocationRecord, TelemetryPoint
from kai_bridge_inspection.settings.repository import SENSOR_PROFILES

MAX_BYTES = 2_000_000


class InvalidRequest(ValueError):
    pass


def token(key: str = "SEAM_ACCESS_TOKEN") -> str:
    value = os.environ.get(key, "")
    return value if valid_key(value) else ""


def valid_key(value: str) -> bool:
    return value.isascii() and 32 <= len(value) <= 256 and value.isalnum()


def authorize(request: dict[str, Any], editor: str, reader: str) -> None:
    supplied = request.get("token")
    if not isinstance(supplied, str) or not supplied.isascii() or not supplied:
        raise InvalidRequest("Access denied")
    if editor and editor != reader and hmac.compare_digest(supplied, editor):
        return
    if (
        reader
        and hmac.compare_digest(supplied, reader)
        and request.get("op") in ("catalog", "latest", "history")
    ):
        return
    raise InvalidRequest("Access denied or read-only key")


def text(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not 0 < len(value.strip()) <= 255:
        raise InvalidRequest("Invalid " + key)
    return value.strip()


def execute(backend: BackendController, data: dict[str, Any], editor: str, reader: str) -> dict[str, Any]:
    """Run on the sharing worker. Never send configuration or credentials."""
    authorize(data, editor, reader)
    op = data.get("op")
    db = backend.settings
    if op == "catalog":
        return {
            "locations": [row.name for row in db.list_locations()],
            "sensors": [{"name": s.name, "location": s.location_name} for s in db.list_sensors()],
        }
    name = text(data, "name")
    if op == "location":
        lat, lon = float(data["lat"]), float(data["lon"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise InvalidRequest("Invalid coordinates")
        db.create_location(LocationRecord(name, "", lat, lon))
        return {"saved": "location"}
    if op == "sensor":
        location = text(data, "location")
        if not db.get_location(location):
            raise InvalidRequest("Refresh locations first")
        profile = text(data, "profile")
        if profile not in SENSOR_PROFILES:
            raise InvalidRequest("Unsupported profile")
        path = db.normalize_websocket_endpoint(text(data, "path"))
        metric = text(data, "metric") if profile == "custom" else ""
        mode = "streaming" if profile.startswith("beandevice_") else "periodic"
        if not backend.storeProfileSensor(
            name, "", text(data, "device"), location, profile, [{"metric": metric, "path": path}], mode
        ):
            raise InvalidRequest("Sensor could not be created")
        return {"saved": "sensor"}
    sensor = db.get_sensor(name)
    repo = backend.telemetry_repository
    if not sensor or not sensor.device_id.strip() or not repo.configured:
        raise InvalidRequest("Server sensor or InfluxDB unavailable")
    device = sensor.device_id
    if op == "latest":
        points = repo.latest_values(device, 200, timeout=10)
    elif op == "history":
        start, end = int(data["start"]), int(data["end"])
        if not 0 < start < end <= time.time_ns() // 1_000_000 + 60000 or end - start > 86400000:
            raise InvalidRequest("Choose a past range up to 24 hours")
        offset = int(data.get("offset", 0))
        if not 0 <= offset <= 100_000_000:
            raise InvalidRequest("Invalid history offset")
        query = HistoricalQuery(
            start_timestamp_ns=start * 1000000,
            end_timestamp_ns=end * 1000000 - 1,
            device_id=device,
            metric_name=text(data, "metric"),
            limit=500,
            offset=offset,
        )
        page = repo.query(query)
        points = page.points
    elif op == "reading":
        metric = text(data, "metric")
        value = float(data["value"])
        previous = repo.latest_values(device, 1, metrics=[metric], timeout=10)
        if not math.isfinite(value) or not previous or type(previous[0].value) not in (int, float):
            raise InvalidRequest("Choose an existing numeric metric and a finite value")
        now = time.time_ns()
        point = TelemetryPoint(
            now,
            now,
            device,
            metric,
            value,
            previous[0].unit,
            None,
            {"source": "manual"},
            "",
            0,
            False,
            "manual",
        )
        if repo.write_batch([point]) != 1:
            raise InvalidRequest("Reading not acknowledged")
        return {"saved": "reading"}
    else:
        raise InvalidRequest("Unsupported operation")
    return {
        "rows": [
            {
                "metric": p.metric_name,
                "value": str(p.value)[:512],
                "unit": p.unit or "",
                "time": p.timestamp_ns // 1000000,
                "manual": p.protocol == "manual",
            }
            for p in points
        ],
        "total": page.total_count if op == "history" else len(points),
    }


class SharingServer(QObject):
    completed = Signal(object, object)
    status = Signal(str)

    def __init__(self, backend: BackendController, access_key: str = "") -> None:
        super().__init__(backend)
        self.backend = backend
        self.access_key = access_key
        self.server = QWebSocketServer("SEAM", QWebSocketServer.SslMode.NonSecureMode, self)
        self.server.newConnection.connect(self.accept)
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="seam-share")
        self.challenges: dict[QWebSocket, str] = {}
        self.sessions: dict[QWebSocket, tuple[str, str]] = {}
        self.peers: set[QWebSocket] = set()
        self.jobs: dict[Future[dict[str, Any]], QWebSocket] = {}
        self.completed.connect(self.finish)

    def start(self, port: int, host: str = "127.0.0.1") -> None:
        if self.server.isListening():
            return
        editor, reader = self.access_key or token(), token("SEAM_VIEW_TOKEN")
        if editor and editor == reader:
            self.status.emit("Use different keys for viewer and editor access.")
        elif not (editor or reader):
            self.status.emit("Sharing disabled. Generate a key in Workstation settings and restart.")
        elif not private_host(host) or not self.server.listen(QHostAddress(host), port):
            self.status.emit("Cannot listen. Check the local IPv4 address and port.")
        else:
            self.status.emit(f"Sharing on {host}:{self.server.serverPort()}")

    @Slot()
    def accept(self) -> None:
        peer = self.server.nextPendingConnection()
        if not peer:
            return
        peer.disconnected.connect(peer.deleteLater)
        if len(self.peers) >= 16 or peer.origin() or not private_host(peer.peerAddress().toString()):
            peer.close()
            return
        self.peers.add(peer)
        peer.setMaxAllowedIncomingMessageSize(8192)
        peer.setMaxAllowedIncomingFrameSize(8192)

        def discard() -> None:
            self.peers.discard(peer)
            self.challenges.pop(peer, None)
            self.sessions.pop(peer, None)

        peer.disconnected.connect(discard)
        peer.textMessageReceived.connect(lambda msg: self.receive(peer, msg))
        self.challenges[peer] = challenge()
        peer.sendTextMessage(self.challenges[peer])
        QTimer.singleShot(30000, peer, peer.abort)

    def receive(self, peer: QWebSocket, msg: str) -> None:
        if peer not in self.peers or peer in self.jobs.values() or len(self.jobs) >= 8:
            peer.close()
            return
        nonce = self.challenges.pop(peer, "")
        if not nonce:
            peer.close()
            return
        editor, reader = self.access_key or token(), token("SEAM_VIEW_TOKEN")
        for key in (editor, reader):
            if not key:
                continue
            try:
                data = unseal(key, nonce, msg)
            except ValueError:
                continue
            # Derive permission from the successful decryption, never a client claim.
            data["token"] = key
            reply_id = data.pop("reply_id", None)
            if not isinstance(reply_id, str) or len(reply_id) != 64:
                peer.close()
                return
            self.sessions[peer] = (key, "reply/" + reply_id)
            break
        else:
            peer.close()
            return
        job = self.pool.submit(execute, self.backend, data, editor, reader)
        self.jobs[job] = peer
        job.add_done_callback(lambda done: self.completed.emit(done, peer))

    @Slot(object, object)
    def finish(self, job: Future[dict[str, Any]], peer: QWebSocket) -> None:
        self.jobs.pop(job, None)
        try:
            result = job.result()
        except InvalidRequest as exc:
            result = {"error": str(exc)}
        except Exception:
            result = {"error": "Request failed. Check duplicates, input and server database."}
        if result.get("saved") == "location":
            self.backend.locationAdded.emit()
        if result.get("saved") == "sensor":
            self.backend.refreshProfileSensors()
        if peer in self.peers:
            key, context = self.sessions.pop(peer)
            payload = seal(key, context, result)
            if len(payload) > MAX_BYTES:
                payload = seal(key, context, {"error": "Response too large"})
            peer.sendTextMessage(payload)
            peer.close()

    def stop(self) -> None:
        self.server.close()
        for peer in list(self.peers):
            peer.abort()
        for job in list(self.jobs):
            job.cancel()

    def shutdown(self) -> None:
        self.stop()
        self.pool.shutdown(wait=True, cancel_futures=True)
