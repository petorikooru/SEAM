"""InfluxDB connection settings managed outside the application database."""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from kai_bridge_inspection.domain.errors import ConfigurationError

INFLUX_SETUP_REQUIRED = "Configure InfluxDB in Settings → Database Configuration first."


def resolve_influxd(override: str = "") -> Path | None:
    """Find the daemon using an explicit path, PATH, or common install locations."""
    if override:
        candidate = Path(override).expanduser()
        if candidate.is_absolute() and candidate.is_file() and os.access(candidate, os.X_OK):
            if os.name != "nt" or candidate.suffix.lower() == ".exe":
                return candidate
        return None

    executable = "influxd.exe" if os.name == "nt" else "influxd"
    discovered = shutil.which(executable)
    if discovered and Path(discovered).is_absolute():
        return Path(discovered)

    if os.name == "nt":
        roots = (
            Path(directory) / "InfluxData"
            for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)")
            if (directory := os.environ.get(key))
        )
        for root in roots:
            for candidate in (
                root / "influxdb" / executable,
                root / executable,
                *sorted(root.glob("influxdb2-*/influxd.exe"), reverse=True),
            ):
                if candidate.is_file():
                    return candidate
    else:
        for directory in ("/usr/bin", "/usr/local/bin", "/opt/homebrew/bin", "/opt/local/bin", "/snap/bin"):
            candidate = Path(directory) / executable
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return candidate
    return None


@dataclass(frozen=True, slots=True)
class InfluxConnection:
    url: str
    org: str
    bucket: str
    token: str = field(repr=False)

    @classmethod
    def from_environment(cls) -> InfluxConnection | None:
        values = [os.environ.get(f"SEAM_INFLUX_{name}", "").strip()
                  for name in ("URL", "ORG", "BUCKET", "TOKEN")]
        return cls(*values) if all(values) else None

    def validate(self) -> None:
        try:
            address = urlsplit(self.url)
            if (
                address.scheme not in {"http", "https"} or not address.hostname
                or address.username is not None or address.password is not None
                or address.query or address.fragment or address.port == 0
                or any(character.isspace() or ord(character) < 32 for character in self.url)
            ):
                raise ValueError
        except ValueError:
            raise ConfigurationError("Enter an HTTP or HTTPS server URL without credentials.") from None
        if not self.org or not self.bucket:
            raise ConfigurationError("Enter the organization and bucket names.")
        if not self.token or any(not 33 <= ord(character) <= 126 for character in self.token):
            raise ConfigurationError("Enter an API token without spaces.")


def load_influx_connection(path: Path) -> InfluxConnection | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        values = [payload[key] for key in ("url", "org", "bucket", "token")]
        if not all(isinstance(value, str) for value in values):
            raise ValueError
        config = InfluxConnection(*values)
        config.validate()
        return config
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, ConfigurationError):
        raise ConfigurationError("Could not read the saved InfluxDB settings. Enter the connection details again.") from None


def save_influx_connection(path: Path, config: InfluxConnection) -> None:
    config.validate()
    temporary: Path | None = None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # NamedTemporaryFile creates the file with owner-only permissions on Unix.
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(asdict(config), stream)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
