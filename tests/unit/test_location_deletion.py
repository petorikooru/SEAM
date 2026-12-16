from pathlib import Path

import pytest


def test_location_deletion_cleans_managed_routes_before_removing_catalogue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QCoreApplication, QUrl

    from kai_bridge_inspection.application.bootstrap import bootstrap_desktop
    from kai_bridge_inspection.controllers import backend_controller
    from kai_bridge_inspection.domain.models import LocationRecord
    from kai_bridge_inspection.nodered.beanair_routes import beanair_route_path

    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setenv("KAI_BRIDGE_DATA_DIR", str(tmp_path))
    services = bootstrap_desktop()
    backend = services.backend_controller
    settings = services.settings_repository
    assert app is not None
    outcomes = []
    backend.deletionFinished.connect(lambda *args: outcomes.append(args))
    mac = "0011223344556677"
    try:
        settings.save_location(LocationRecord("Bridge", "", 0, 0))
        assert backend.saveProfileSensor(
            "Sensor", "", mac, "Bridge", "beandevice_accelerometer",
            [{"metric": "", "path": beanair_route_path(mac)}], "streaming",
        )
        monkeypatch.setattr(backend, "_node_red_admin_endpoint", lambda _: (QUrl(), ""))
        pending = []
        monkeypatch.setattr(backend, "_update_node_red_flows", lambda *args: pending.append(args))
        seen = []
        monkeypatch.setattr(backend_controller, "remove_beanair_flow", lambda flows, device: seen.append(device) or flows[1:])

        backend.deleteLocation("Bridge")
        assert settings.get_sensor("Sensor") is not None
        pending.pop()[3]("Node-RED unavailable")
        assert settings.get_location("Bridge") is not None
        assert outcomes[-1] == ("location", "Bridge", "Node-RED unavailable")

        backend.deleteLocation("Bridge")
        _, _, transform, finish = pending.pop()
        assert transform([{"id": "managed"}, {"id": "manual"}]) == [{"id": "manual"}]
        assert seen == [mac]
        finish("")
        assert settings.get_location("Bridge") is None
        assert settings.get_sensor("Sensor") is None
        assert outcomes[-1] == ("location", "Bridge", "")
    finally:
        backend.stopServices()
