"""Platform-aware application data paths without third-party dependencies."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

APP_DIR_NAME: Final[str] = "KAI Bridge Inspection"
ENV_DATA_DIR: Final[str] = "KAI_BRIDGE_DATA_DIR"
_DATA_DIR_CONFIG_NAME: Final[str] = ".data-directory.json"
_DATABASE_FILES: Final[tuple[str, ...]] = ("settings.db", "telemetry.db")


@dataclass(frozen=True, slots=True)
class ApplicationPaths:
    data_dir: Path
    settings_db: Path
    telemetry_db: Path
    desktop_log: Path
    daemon_log: Path
    daemon_lock: Path
    data_dir_config: Path
    environment_override: bool = False

    @classmethod
    def resolve(cls) -> "ApplicationPaths":
        default_data_dir = cls._platform_default_data_dir().expanduser().resolve()
        config_file = default_data_dir / _DATA_DIR_CONFIG_NAME
        explicit = os.getenv(ENV_DATA_DIR, "").strip()
        environment_override = bool(explicit)

        if explicit:
            # An explicit environment setting remains the highest-priority override.
            data_dir = Path(explicit).expanduser().resolve()
        else:
            source_dir, requested_dir = cls._load_requested_data_dir(
                config_file, default_data_dir
            )
            data_dir = requested_dir or default_data_dir
            if requested_dir is not None:
                data_dir.mkdir(parents=True, exist_ok=True)
                cls._migrate_databases(source_dir, data_dir)
                # Record the new directory as the source for any future relocation.
                cls._write_data_dir_config(config_file, data_dir, data_dir)

        data_dir.mkdir(parents=True, exist_ok=True)
        try:
            data_dir.chmod(0o700)
        except OSError:
            pass

        return cls(
            data_dir=data_dir,
            settings_db=data_dir / "settings.db",
            telemetry_db=data_dir / "telemetry.db",
            desktop_log=data_dir / "desktop.log",
            daemon_log=data_dir / "daemon.log",
            daemon_lock=data_dir / "telemetry-daemon.lock",
            data_dir_config=config_file,
            environment_override=environment_override,
        )

    @property
    def influx_config(self) -> Path:
        directory = self.data_dir if self.environment_override else self.data_dir_config.parent
        return directory / "influx-connection.json"

    def save_requested_data_dir(self, requested_dir: Path) -> Path:
        """Persist a directory change for the next clean application startup."""
        target = requested_dir.expanduser().resolve()
        target.mkdir(parents=True, exist_ok=True)
        self._write_data_dir_config(self.data_dir_config, self.data_dir, target)
        return target

    @staticmethod
    def _platform_default_data_dir() -> Path:
        if sys.platform == "win32":
            return Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP_DIR_NAME
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
        return Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "kai-bridge-inspection"

    @classmethod
    def _load_requested_data_dir(
        cls, config_file: Path, default_data_dir: Path
    ) -> tuple[Path, Path | None]:
        if config_file.exists():
            try:
                payload = json.loads(config_file.read_text(encoding="utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("database directory configuration must be a JSON object")
                requested = str(payload.get("target", "")).strip()
                source_value = str(payload.get("source", default_data_dir)).strip()
                if not requested:
                    return default_data_dir, None
                source = Path(source_value).expanduser() if source_value else default_data_dir
                return source.resolve(), Path(requested).expanduser().resolve()
            except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
                raise RuntimeError(f"Unable to read database directory configuration: {exc}") from exc

        # Compatibility with versions that saved requested_data_dir only in settings.db.
        legacy_requested = cls._read_legacy_requested_data_dir(default_data_dir / "settings.db")
        if legacy_requested:
            return default_data_dir, Path(legacy_requested).expanduser().resolve()
        return default_data_dir, None

    @staticmethod
    def _read_legacy_requested_data_dir(settings_db: Path) -> str:
        if not settings_db.is_file():
            return ""
        try:
            with sqlite3.connect(f"{settings_db.resolve().as_uri()}?mode=ro", uri=True) as connection:
                row = connection.execute(
                    "SELECT value FROM settings WHERE key = ?", ("requested_data_dir",)
                ).fetchone()
            return str(row[0]).strip() if row and row[0] else ""
        except sqlite3.Error:
            return ""

    @staticmethod
    def _write_data_dir_config(config_file: Path, source_dir: Path, target_dir: Path) -> None:
        config_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = config_file.with_name(config_file.name + ".tmp")
        payload = {"source": str(source_dir.resolve()), "target": str(target_dir.resolve())}
        try:
            temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            try:
                temporary.chmod(0o600)
            except OSError:
                pass
            os.replace(temporary, config_file)
        finally:
            temporary.unlink(missing_ok=True)

    @classmethod
    def _migrate_databases(cls, source_dir: Path, target_dir: Path) -> None:
        source = source_dir.resolve()
        target = target_dir.resolve()
        if source == target:
            return
        target.mkdir(parents=True, exist_ok=True)
        for filename in _DATABASE_FILES:
            cls._backup_sqlite_if_missing(source / filename, target / filename)

    @staticmethod
    def _backup_sqlite_if_missing(source: Path, destination: Path) -> None:
        """Copy a committed SQLite snapshot, including WAL contents, without overwriting."""
        if not source.is_file() or destination.exists():
            return
        temporary = destination.with_name(destination.name + ".migrating")
        temporary.unlink(missing_ok=True)
        try:
            with sqlite3.connect(str(source), timeout=15.0) as source_connection:
                with sqlite3.connect(str(temporary), timeout=15.0) as target_connection:
                    source_connection.backup(target_connection)
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
