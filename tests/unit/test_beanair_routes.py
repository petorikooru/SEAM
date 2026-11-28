import json
import os
import subprocess
import sys
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

from kai_bridge_inspection.domain.errors import ConfigurationError
from kai_bridge_inspection.nodered.beanair_routes import (
    beanair_diagnostic_streams,
    provision_beanair_flow,
    remove_beanair_flow,
)

_SOURCE = "0200000000000001"
_TARGET = "0200000000000002"


def _flows():
    return [
        {"id": "source-tab", "type": "tab", "label": "BeanDevice", "env": [
            {"name": "DEVICE_ID", "value": _SOURCE, "type": "str"},
            {"name": "MQTT_TOPIC", "value": f"{_SOURCE}/STREAMING", "type": "str"},
        ]},
        {"id": "broker", "type": "mqtt-broker", "broker": "127.0.0.1"},
        {"id": "mqtt", "z": "source-tab", "type": "mqtt in", "broker": "broker",
         "topic": "${MQTT_TOPIC}", "wires": [["parser", "other"]]},
        {"id": "parser", "z": "source-tab", "type": "function", "func": "return msg;",
         "wires": [["builder"]]},
        {"id": "builder", "z": "source-tab", "type": "function", "name": "Build WebSocket telemetry payload",
         "func": 'msg.payload = JSON.stringify({device_id: env.get("DEVICE_ID")}); return msg;',
         "wires": [["old-out"]]},
        {"id": "other", "z": "source-tab", "type": "debug", "wires": []},
        {"id": "old-out", "z": "source-tab", "type": "websocket out", "server": "old-listener", "wires": []},
        {"id": "old-listener", "type": "websocket-listener", "path": f"{_SOURCE}/STREAMING", "wholemsg": "false"},
    ]


def test_beanair_route_copies_only_the_required_streaming_pipeline() -> None:
    flows = _flows()
    originals = deepcopy(flows)
    updated = provision_beanair_flow(flows, "02:00:00:00:00:00:00:02")
    assert updated is not None
    assert flows == originals == updated[:len(flows)]
    tab, mqtt, parser, builder, sender, listener = updated[len(flows):len(flows) + 6]
    assert {entry["name"]: entry["value"] for entry in tab["env"]} == {
        "DEVICE_ID": _TARGET, "MQTT_TOPIC": f"{_TARGET}/STREAMING",
    }
    assert all(node["z"] == tab["id"] for node in (mqtt, parser, builder, sender))
    assert mqtt["broker"] == "broker" and mqtt["topic"] == "${MQTT_TOPIC}"
    diagnostics = next(node for node in updated if node.get("name") == "BeanDevice stream diagnostics")
    assert mqtt["wires"] == [[parser["id"], diagnostics["id"]]]
    assert len(beanair_diagnostic_streams(updated, _TARGET)) == 5
    assert parser["wires"] == [[builder["id"]]]
    assert builder["wires"] == [[sender["id"]]]
    assert sender["server"] == listener["id"]
    assert listener["path"] == f"/{_TARGET}/STREAMING"
    assert provision_beanair_flow(updated, _TARGET) is None
    assert provision_beanair_flow(updated, "0200000000000003") is not None
    assert remove_beanair_flow(updated, _TARGET) == originals
    assert remove_beanair_flow(updated, _SOURCE) is None
    changed = [*updated, {"id": "custom", "z": tab["id"], "type": "debug"}]
    with pytest.raises(ConfigurationError, match="additional nodes"):
        remove_beanair_flow(changed, _TARGET)


def test_beanair_route_reuses_a_matching_listener_and_rejects_conflicts() -> None:
    flows = _flows()
    assert provision_beanair_flow(flows, _SOURCE) is None
    conflicting = deepcopy(flows)
    conflicting[-1]["path"] = f"/{_TARGET}/STREAMING"
    with pytest.raises(ConfigurationError, match="in use"):
        provision_beanair_flow(conflicting, _TARGET)
    with pytest.raises(ConfigurationError, match="Streaming template"):
        provision_beanair_flow(flows[-2:], _TARGET)

    without_listener = flows[:-2]
    without_listener[-2]["wires"] = [[]]
    updated = provision_beanair_flow(without_listener, _SOURCE)
    assert updated is not None
    assert updated[-2]["z"] == "source-tab"
    assert len(updated) == len(without_listener) + 2


def test_beanair_provisioning_retries_a_revision_conflict(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    flows = _flows()
    post_requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            assert self.path == "/editor/flows"
            assert self.headers.get("Authorization") == "Bearer fixture-token"
            response = json.dumps({"rev": str(len(post_requests)), "flows": flows}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(response)

        def do_POST(self):
            assert self.path == "/editor/flows"
            assert self.headers.get("Node-RED-Deployment-Type") == "nodes"
            assert self.headers.get("Node-RED-API-Version") == "v2"
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            post_requests.append(request)
            if len(post_requests) == 1:
                # Another editor deployed an unrelated change.
                flows.append({"id": "extra-tab", "type": "tab", "label": "Other editor"})
                self.send_response(409)
            else:
                self.send_response(204)
            self.end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            # Run Qt networking in a fresh process so earlier tests' queued
            # callbacks cannot outlive their Qt application.
            script = """
import sys
import time

from PySide6.QtCore import QCoreApplication
from kai_bridge_inspection.application.bootstrap import bootstrap_desktop

app = QCoreApplication([])
services = bootstrap_desktop()
backend = services.backend_controller
try:
    backend.saveNodeRedConfig("http://127.0.0.1/editor", sys.argv[1])
    responses = []
    backend.beanAirRouteReady.connect(lambda *event: responses.append(event))
    request = backend.provisionBeanAirRoute("02-00-00-00-00-00-00-02", "BeanAir", False, "beandevice_combo", [])
    for _ in range(300):
        app.processEvents()
        if responses:
            break
        time.sleep(0.01)
    assert len(responses) == 1, responses
    assert responses[0][:4] == (request, "0200000000000002", "0200000000000002/STREAMING", ""), responses
    assert len(responses[0][4]) == 5, responses
finally:
    backend.stopServices()
"""
            environment = os.environ.copy()
            environment["KAI_BRIDGE_DATA_DIR"] = str(tmp_path)
            environment["SEAM_NODE_RED_ADMIN_TOKEN"] = "fixture-token"
            root = Path(__file__).resolve().parents[2]
            environment["PYTHONPATH"] = str(root / "src")
            subprocess.run(
                [sys.executable, "-c", script, str(server.server_port)],
                env=environment, check=True, timeout=15,
            )
            assert [request["rev"] for request in post_requests] == ["0", "1"]
            assert any(node["id"] == "extra-tab" for node in post_requests[-1]["flows"])
        finally:
            server.shutdown()
            thread.join()
