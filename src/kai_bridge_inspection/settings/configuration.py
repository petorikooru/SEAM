"""Versioned interchange format for desktop preferences and sensor catalogues."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from kai_bridge_inspection.domain.errors import ConfigurationError
from kai_bridge_inspection.domain.models import LocationRecord, SensorRecord
from kai_bridge_inspection.settings.influx import InfluxConnection
from kai_bridge_inspection.settings.repository import (
    _PORTABLE_SENSOR_FIELDS,
    SENSOR_PROFILES,
    SettingsRepository,
)

_FORMAT = "seam.desktop-configuration.v1"
_MAX_BYTES = 4 * 1024 * 1024
_PREFERENCES = {
    "theme": {"system", "dark", "light"},
    "language": {"en", "id"},
    "debug_print": {"true", "false"},
    "data_gathering": {"true", "false"},
    "nr_address": None,
    "nr_port": None,
    "nr_launch_local": {"true", "false"},
    "influx_launch_local": {"true", "false"},
    "ui_refresh_ms": None,
    "influx_url_hint": None,
    "influx_org_hint": None,
    "influx_bucket_hint": None,
}


def validate_node_red(address: str, port: str) -> None:
    if address == "::1":
        address = "[::1]"
    try:
        url = urlsplit(address if "://" in address else f"http://{address}")
        if (
            url.scheme not in {"http", "https"} or not url.hostname
            or url.username is not None or url.password is not None
            or url.path not in {"", "/"} or url.query or url.fragment
            or any(character.isspace() for character in address)
            or not port.isascii() or not port.isdigit() or not 1 <= int(port) <= 65535
        ):
            raise ValueError
        _ = url.port
    except ValueError:
        raise ConfigurationError("Enter a valid Node-RED host and port without credentials.") from None


def export_configuration(
    settings: SettingsRepository, destination: Path, influx_target: dict[str, str] | None = None,
) -> None:
    preferences = {key: value for key in _PREFERENCES if (value := settings.get_setting(key))}
    preferences.setdefault("language", "en")
    if influx_target is not None:
        preferences.update({f"influx_{key}_hint": value for key, value in influx_target.items()})
    if "nr_address" in preferences:
        validate_node_red(preferences["nr_address"], preferences.get("nr_port", "1880"))
    sensors = []
    for sensor in settings.list_sensors():
        sensors.append({
            **{key: getattr(sensor, key) for key in _PORTABLE_SENSOR_FIELDS},
            "routes": settings.get_sensor_streams(sensor),
            "units": settings.get_sensor_metric_units(sensor.name),
            "icons": settings.get_sensor_metric_icons(sensor.name),
        })
    data = {
        "format": _FORMAT, "preferences": preferences,
        "locations": [asdict(location) for location in settings.list_locations()], "sensors": sensors,
    }
    encoded = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode()
    if len(encoded) > _MAX_BYTES:
        raise ConfigurationError("Configuration exceeds the 4 MiB file limit.")
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(encoded)
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _text(value: object) -> str:
    if not isinstance(value, str) or "\0" in value:
        raise ConfigurationError("Configuration contains an invalid text field.")
    return value


def _coordinate(value: object, limit: int) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not -limit <= value <= limit:
        raise ConfigurationError("Configuration contains invalid coordinates.")
    return float(value)


def _text_mapping(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ConfigurationError("Expected a key/value object in the configuration.")
    return {_text(key): _text(item) for key, item in value.items()}


def import_configuration(settings: SettingsRepository, source: Path) -> None:
    with source.open("rb") as stream:
        raw = stream.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise ConfigurationError("Configuration exceeds the 4 MiB file limit.")
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("format") != _FORMAT:
            raise ConfigurationError("Choose a supported SEAM configuration JSON file.")
        preferences = _text_mapping(data["preferences"])
        for key, value in preferences.items():
            allowed = _PREFERENCES.get(key)
            if key not in _PREFERENCES or (allowed is not None and value not in allowed):
                raise ConfigurationError("Configuration contains an unsupported preference.")
        if "nr_address" in preferences or "nr_port" in preferences:
            validate_node_red(
                preferences.get("nr_address", settings.get_setting("nr_address")),
                preferences.get("nr_port", settings.get_setting("nr_port")),
            )
        hints = [preferences.get(f"influx_{key}_hint", "") for key in ("url", "org", "bucket")]
        if any(hints):
            InfluxConnection(hints[0], hints[1], hints[2], "placeholder").validate()
        refresh = preferences.get("ui_refresh_ms", "100")
        if not refresh.isascii() or not refresh.isdigit() or not 50 <= int(refresh) < 2**31:
            raise ConfigurationError("Configuration contains an invalid refresh interval.")
        if not isinstance(data["locations"], list) or not isinstance(data["sensors"], list):
            raise ConfigurationError("The configuration must contain lists of locations and sensors.")
        locations = [
            LocationRecord(
                _text(row["name"]), _text(row["description"]),
                _coordinate(row["latitude"], 90), _coordinate(row["longitude"], 180),
            )
            for row in data["locations"]
        ]
        sensors = []
        for row in data["sensors"]:
            device = settings.validate_node_red_device_id(_text(row["device_id"]))
            profile = _text(row["profile"])
            rate = row["sample_rate"]
            if profile not in SENSOR_PROFILES or type(rate) is not int or not 0 <= rate < 2**63:
                raise ConfigurationError("Configuration contains an invalid sensor profile or sample rate.")
            sensor = SensorRecord(
                _text(row["name"]), _text(row["description"]), _text(row["location_name"]),
                None, "", 1883, f"nodered/{device}", "", "", device, _text(row["device_type"]),
                rate, _text(row["trigger_mode"]), _coordinate(row["latitude"], 90),
                _coordinate(row["longitude"], 180), profile=profile,
            )
            units = {key: value for key, value in _text_mapping(row["units"]).items() if value}
            icons = {key: value for key, value in _text_mapping(row["icons"]).items() if value} if "icons" in row else None
            sensors.append((sensor, _text_mapping(row["routes"]), units, icons))
        if len({record.name for record in locations}) != len(locations):
            raise ConfigurationError("Configuration contains duplicate location names.")
        if len({sensor.name for sensor, _, _, _ in sensors}) != len(sensors):
            raise ConfigurationError("Configuration contains duplicate sensor names.")
        settings.import_configuration(preferences, locations, sensors)
    except (KeyError, TypeError, ValueError, sqlite3.IntegrityError):
        raise ConfigurationError("The configuration file is invalid or references a missing location.") from None
