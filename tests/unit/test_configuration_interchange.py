import json
from pathlib import Path

import pytest

from kai_bridge_inspection.domain.errors import ConfigurationError
from kai_bridge_inspection.domain.models import LocationRecord, SensorRecord
from kai_bridge_inspection.settings.configuration import export_configuration, import_configuration
from kai_bridge_inspection.settings.repository import SettingsRepository


def test_configuration_round_trip_and_conflict_rollback(tmp_path: Path) -> None:
    original = SettingsRepository(tmp_path / "original.db")
    original.set_setting("theme", "light")
    original.set_setting("nr_address", "https://node-red.example.test")
    original.set_setting("private_setting", "secret-token-not-exported")
    original.save_location(LocationRecord("Bridge", "", 14, 30))
    sensor = SensorRecord(
        "Load", "", "Bridge", None, "", 1883, "nodered/LOAD", "", "private-secret-reference",
        "LOAD", "Custom", 0, "", 14, 30, profile="custom",
    )
    original.save_sensor(sensor, profile="custom", routes={"force": "load/force"}, units={"force": "kN"}, icons={"force": "gauge"})
    original_path = tmp_path / "config.json"
    export_configuration(
        original, original_path, {"url": "https://influx.example.test", "org": "org", "bucket": "bridge"},
    )
    contents = original_path.read_text()
    assert "secret-token-not-exported" not in contents and "private-secret-reference" not in contents
    recovered = SettingsRepository(tmp_path / "recovered.db")
    import_configuration(recovered, original_path)
    import_configuration(recovered, original_path)
    configured = recovered.get_sensor("Load")
    assert configured is not None and configured.profile == "custom"
    assert recovered.get_sensor_streams(configured) == {"force": "load/force"}
    assert recovered.get_sensor_metric_units("Load") == {"force": "kN"}
    assert recovered.get_sensor_metric_icons("Load") == {"force": "gauge"}
    assert recovered.get_setting("theme") == "light"
    assert recovered.get_setting("nr_address") == "https://node-red.example.test"
    assert recovered.get_setting("influx_bucket_hint") == "bridge"

    data = json.loads(contents)
    # Older exports omit the optional icons field and can still be imported.
    del data["sensors"][0]["icons"]
    original_path.write_text(json.dumps(data))
    import_configuration(recovered, original_path)
    assert recovered.get_sensor_metric_icons("Load") == {"force": "gauge"}

    data["preferences"]["theme"] = "dark"
    data["locations"].insert(0, {"name": "Additional", "description": "", "latitude": 1, "longitude": 1})
    data["sensors"][0]["device_id"] = "OTHER"
    original_path.write_text(json.dumps(data))
    with pytest.raises(ConfigurationError, match="Sensor already exists"):
        import_configuration(recovered, original_path)
    assert recovered.get_location("Additional") is None
    assert recovered.get_setting("theme") == "light"
