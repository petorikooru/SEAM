from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from kai_bridge_inspection.application import paths as paths_module
from kai_bridge_inspection.application.paths import ApplicationPaths


def _use_isolated_linux_data_dir(monkeypatch, tmp_path: Path) -> Path:
    monkeypatch.setattr(paths_module.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.delenv("KAI_BRIDGE_DATA_DIR", raising=False)
    return tmp_path / "xdg" / "kai-bridge-inspection"


def _create_database(path: Path, table: str, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute(f"CREATE TABLE {table} (value TEXT NOT NULL)")
        connection.execute(f"INSERT INTO {table}(value) VALUES (?)", (value,))


def _read_value(path: Path, table: str) -> str:
    with sqlite3.connect(path) as connection:
        row = connection.execute(f"SELECT value FROM {table}").fetchone()
    return str(row[0])


def test_requested_data_dir_is_used_and_databases_are_migrated(monkeypatch, tmp_path: Path) -> None:
    default_dir = _use_isolated_linux_data_dir(monkeypatch, tmp_path)
    initial = ApplicationPaths.resolve()
    _create_database(initial.settings_db, "settings_test", "preserve-settings")
    _create_database(initial.telemetry_db, "telemetry_test", "preserve-telemetry")

    target = tmp_path / "custom-data"
    initial.save_requested_data_dir(target)

    resolved = ApplicationPaths.resolve()

    assert resolved.data_dir == target.resolve()
    assert _read_value(resolved.settings_db, "settings_test") == "preserve-settings"
    assert _read_value(resolved.telemetry_db, "telemetry_test") == "preserve-telemetry"
    config = json.loads((default_dir / ".data-directory.json").read_text(encoding="utf-8"))
    assert Path(config["source"]) == target.resolve()
    assert Path(config["target"]) == target.resolve()


def test_second_relocation_uses_current_directory_as_migration_source(monkeypatch, tmp_path: Path) -> None:
    _use_isolated_linux_data_dir(monkeypatch, tmp_path)
    first = ApplicationPaths.resolve()
    first_target = tmp_path / "first-location"
    first.save_requested_data_dir(first_target)
    active_first = ApplicationPaths.resolve()
    _create_database(active_first.telemetry_db, "points", "written-in-first-location")

    second_target = tmp_path / "second-location"
    active_first.save_requested_data_dir(second_target)
    active_second = ApplicationPaths.resolve()

    assert active_second.data_dir == second_target.resolve()
    assert _read_value(active_second.telemetry_db, "points") == "written-in-first-location"


def test_legacy_requested_data_dir_setting_is_honoured(monkeypatch, tmp_path: Path) -> None:
    default_dir = _use_isolated_linux_data_dir(monkeypatch, tmp_path)
    default_dir.mkdir(parents=True)
    target = tmp_path / "legacy-selected-location"
    with sqlite3.connect(default_dir / "settings.db") as connection:
        connection.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        connection.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?)",
            ("requested_data_dir", str(target)),
        )

    resolved = ApplicationPaths.resolve()

    assert resolved.data_dir == target.resolve()
    assert resolved.settings_db.is_file()
    assert (default_dir / ".data-directory.json").is_file()


def test_environment_override_remains_higher_priority(monkeypatch, tmp_path: Path) -> None:
    _use_isolated_linux_data_dir(monkeypatch, tmp_path)
    default = ApplicationPaths.resolve()
    selected = tmp_path / "saved-location"
    default.save_requested_data_dir(selected)
    override = tmp_path / "environment-override"
    monkeypatch.setenv("KAI_BRIDGE_DATA_DIR", str(override))

    resolved = ApplicationPaths.resolve()

    assert resolved.data_dir == override.resolve()
    assert resolved.environment_override is True
