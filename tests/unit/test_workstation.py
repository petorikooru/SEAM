"""Run QML and WebSocket checks in a dedicated Qt application."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest


def test_remote_workstation(tmp_path: Path) -> None:
    pytest.importorskip("PySide6.QtWebSockets")
    env = dict(
        os.environ,
        KAI_BRIDGE_DATA_DIR=str(tmp_path),
        QT_QPA_PLATFORM="offscreen",
        QT_QUICK_BACKEND="software",
        XDG_CONFIG_HOME=str(tmp_path),
        PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src"),
    )
    for key in list(env):
        if key.startswith("SEAM_"):
            del env[key]
    subprocess.run([sys.executable, str(Path(__file__).resolve())], env=env, check=True, timeout=40)


def test_encrypted_packets_are_bound_to_one_request() -> None:
    from kai_bridge_inspection.application.lan import challenge, seal, unseal

    key = "a" * 64
    nonce = challenge()
    packet = seal(key, nonce, {"name": "Bridge A"})
    assert "Bridge A" not in packet and key not in packet
    assert unseal(key, nonce, packet)["name"] == "Bridge A"
    with pytest.raises(ValueError):
        unseal(key, challenge(), packet)
    with pytest.raises(ValueError):
        unseal(key, nonce, packet[:20] + "!" + packet[21:])


if __name__ == "__main__":
    import time
    from typing import Any, ClassVar

    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtWidgets import QApplication

    from kai_bridge_inspection.application.bootstrap import bootstrap_desktop
    from kai_bridge_inspection.application.sharing import SharingServer
    from kai_bridge_inspection.application.workstation import Workstation, valid_endpoint
    from kai_bridge_inspection.domain.models import TelemetryPage, TelemetryPoint

    assert valid_endpoint(QUrl("ws://192.168.1.21:8765"))
    assert not valid_endpoint(QUrl("ws://192.0.2.1:8765"))
    assert valid_endpoint(QUrl("wss://seam.example.org"))
    app = QApplication([])
    services = bootstrap_desktop()
    backend = services.backend_controller

    class Repository:
        configured = True
        points: ClassVar[list[TelemetryPoint]] = [
            TelemetryPoint(
                time.time_ns(), time.time_ns(), "dev", "ACC/X", 1.5, "g", None, {}, "", 0, False, "node_red"
            )
        ]

        def latest_values(self, *args: Any, **kwargs: Any) -> list[TelemetryPoint]:
            return self.points[-1:]

        def write_batch(self, points: list[TelemetryPoint]) -> int:
            self.points.extend(points)
            return len(points)

        def query(self, query: Any) -> TelemetryPage:
            return TelemetryPage(self.points, len(self.points), 500, 0)

    backend.telemetry_repository = Repository()
    os.environ["SEAM_ACCESS_TOKEN"] = "a" * 64
    os.environ["SEAM_VIEW_TOKEN"] = "b" * 64
    server = SharingServer(backend)

    server.start(0)
    assert server.server.isListening()
    client = Workstation(app)
    assert not client.tray.isVisible()
    from PySide6.QtCore import QSettings

    client.config = QSettings(
        os.path.join(os.environ["KAI_BRIDGE_DATA_DIR"], "test.ini"), QSettings.Format.IniFormat
    )
    client.configure("Server", "192.168.1.21", "8765", False)
    client.configure("Client", "192.168.1.22", "9000", False)
    assert client.config.value("listenHost") == "192.168.1.21"
    assert client.config.value("url") == "ws://192.168.1.22:9000"
    assert client.config.value("port") == "8765"
    client.role = "Client"
    client.url = QUrl(f"ws://127.0.0.1:{server.server.serverPort()}")

    def ask(op: str, **data: Any) -> dict[str, Any]:
        loop = QEventLoop()
        result = []

        def ready(value: dict[str, Any]) -> None:
            result.append(value)
            loop.quit()

        client.response.connect(ready)
        QTimer.singleShot(3000, loop, loop.quit)
        client.request(dict(op=op, **data))
        if not result:
            loop.exec()
        client.response.disconnect(ready)
        assert result, op

        return result[0]

    assert ask("location", name="Bridge", lat="1", lon="2")["saved"] == "location"
    assert "error" in ask("location", name="Bridge", lat="5", lon="6")
    assert (
        ask("sensor", name="Test", location="Bridge", profile="beandevice_combo", path="test", device="dev")[
            "saved"
        ]
        == "sensor"
    )
    assert ask("catalog")["sensors"][0]["name"] == "Test"
    assert ask("latest", name="Test")["rows"][0]["value"] == "1.5"
    assert ask("reading", name="Test", metric="ACC/X", value="2")["saved"] == "reading"
    assert (
        ask(
            "history",
            name="Test",
            metric="ACC/X",
            start=int(time.time() * 1000) - 10000,
            end=int(time.time() * 1000) + 1,
        )["total"]
        == 2
    )
    del os.environ["SEAM_ACCESS_TOKEN"]
    assert "error" in ask("location", name="other", lat=0, lon=0)
    assert ask("catalog")["locations"] == ["Bridge"]
    # Use a wrong key on the wire without changing the server environment.
    from unittest.mock import patch

    with patch("kai_bridge_inspection.application.workstation.token", return_value="d" * 64):
        assert "error" in ask("catalog")
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtTest import QTest

    from kai_bridge_inspection.application.main import PACKAGE_DIR

    engine = QQmlApplicationEngine()
    engine.addImportPath(str(PACKAGE_DIR))
    engine.rootContext().setContextProperty("workstation", client)
    engine.loadFromModule("qml", "RemoteClient")
    window = engine.rootObjects()[0]
    client.attach(window, None)
    for _ in range(40):
        QTest.qWait(50)
        if not window.property("pending"):
            break

    assert window.property("rows")[0]["manual"]
    # Configure both roles using an app-generated key with no environment keys.
    del os.environ["SEAM_VIEW_TOKEN"]
    generated = client.generateAccessKey()
    client.configure("Server", "127.0.0.1", "8765", False, generated)
    client.configure("Client", "127.0.0.1", str(server.server.serverPort()), False, generated)
    server.access_key = str(client.config.value("serverAccessKey"))
    assert ask("catalog")["locations"] == ["Bridge"]
    assert ask("location", name="Second", lat=0, lon=0)["saved"] == "location"
    client.show()
    window.close()
    server.stop()
    assert not server.server.isListening()
    server.start(0)
    assert server.server.isListening()
    server.shutdown()
    backend.stopServices()
