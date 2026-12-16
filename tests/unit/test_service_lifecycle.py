"""Exercise app-owned and independently started services on loopback."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

SERVER = """
from http.server import BaseHTTPRequestHandler, HTTPServer
import sys

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"name":"influxdb"}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

port = int(sys.argv[2].split(":")[-1])
print("service started", flush=True)
HTTPServer(("127.0.0.1", port), Handler).serve_forever()
"""


@pytest.mark.skipif(sys.platform == "win32", reason="uses POSIX executable stubs")
@pytest.mark.parametrize(("external", "launch_locally"), [(False, True), (True, True), (False, False)])
def test_desktop_service_ownership(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, external: bool, launch_locally: bool,
) -> None:
    pytest.importorskip("PySide6.QtCharts")
    pytest.importorskip("paho.mqtt")
    from PySide6.QtCore import QCoreApplication

    from kai_bridge_inspection.application.bootstrap import bootstrap_desktop

    app = QCoreApplication.instance() or QCoreApplication([])

    def wait_for(condition: Callable[[], bool]) -> None:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            app.processEvents()
            if condition():
                return
            time.sleep(0.01)
        pytest.fail("Timed out waiting for the service lifecycle")

    def is_listening(port: int) -> bool:
        with socket.socket() as probe:
            probe.settimeout(0.1)
            return probe.connect_ex(("127.0.0.1", port)) == 0

    with socket.socket() as node_listener, socket.socket() as influx_listener:
        node_listener.bind(("127.0.0.1", 0))
        influx_listener.bind(("127.0.0.1", 0))
        node_port = node_listener.getsockname()[1]
        influx_port = influx_listener.getsockname()[1]

    for name in ("influxd", "node-red"):
        executable = tmp_path / name
        executable.write_text(f"#!{sys.executable}\n{SERVER}", encoding="utf-8")
        executable.chmod(0o755)

    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.setenv("KAI_BRIDGE_DATA_DIR", str(tmp_path / "data"))
    for name in ("URL", "ORG", "BUCKET", "TOKEN"):
        monkeypatch.delenv(f"SEAM_INFLUX_{name}", raising=False)
    services = bootstrap_desktop()
    daemon = services.daemon_controller
    backend = services.backend_controller
    endpoint = f"http://127.0.0.1:{influx_port}/"
    services.settings_repository.set_setting("nr_port", str(node_port))
    services.settings_repository.set_setting("influx_url_hint", endpoint)
    services.settings_repository.set_setting("influxd_executable", str(tmp_path / "influxd"))
    if not launch_locally:
        backend.saveSetting("nr_launch_local", "false")
        backend.saveSetting("influx_launch_local", "false")
    node_ready: list[str] = []
    influx_ready: list[tuple[str, str]] = []
    daemon.nodeRedReady.connect(lambda _endpoint, error: node_ready.append(error))
    backend.influxWorkspaceReady.connect(lambda address, error: influx_ready.append((address, error)))

    external_processes: list[subprocess.Popen[bytes]] = []
    try:
        if external:
            external_processes.append(subprocess.Popen([str(tmp_path / "node-red"), "--port", str(node_port)]))
            external_processes.append(subprocess.Popen([
                str(tmp_path / "influxd"), "--http-bind-address", f"127.0.0.1:{influx_port}",
            ]))
            wait_for(lambda: is_listening(node_port) and is_listening(influx_port))

        backend.startServices()
        if not launch_locally:
            backend.runInfluxDB()
            assert not daemon.nodeRedProcessActive and not backend.influxLaunchBusy
            daemon.connectNodeRed("127.0.0.1", str(node_port))
        backend.connectInfluxWorkspace(endpoint)
        wait_for(lambda: bool(node_ready and influx_ready))
        assert node_ready == [""]
        assert influx_ready == [(endpoint, "")]
        owns_services = launch_locally and not external
        assert daemon.nodeRedProcessActive == owns_services
        assert backend.influxProcessRunning == owns_services
        if owns_services:
            node_log = services.paths.data_dir / "node-red.log"
            assert "service started" in node_log.read_text(encoding="utf-8")

        backend.disconnectInfluxWorkspace(endpoint)
        daemon.stopNodeRed()
        wait_for(lambda: not (daemon.nodeRedProcessActive or backend.influxLaunchBusy))

        if owns_services:
            assert not is_listening(influx_port) and not is_listening(node_port)
            backend.connectInfluxWorkspace(endpoint)
            daemon.connectNodeRed("127.0.0.1", str(node_port))
            wait_for(lambda: len(node_ready) == 2 and len(influx_ready) == 2)
            assert node_ready[-1] == "" and influx_ready[-1] == (endpoint, "")

        assert backend.managedServicesForShutdown() == (["Node-RED", "InfluxDB"] if owns_services else [])
        shutdown_finished: list[bool] = []
        backend.shutdownFinished.connect(lambda: shutdown_finished.append(True))
        backend.beginShutdown()
        backend.beginShutdown()
        assert not shutdown_finished
        wait_for(lambda: bool(shutdown_finished))
        assert shutdown_finished == [True]
        assert is_listening(influx_port) == external
        assert is_listening(node_port) == external
    finally:
        backend.stopServices()
        for process in external_processes:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
