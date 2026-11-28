"""Use the Linux desktop keyring for remembered SEAM passwords."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path


def scan_password(
    settings_db: Path, broker: tuple[str, str, str, bool], password: str | None = None,
) -> tuple[str, bool]:
    return _keyring_password(settings_db, "mqtt-scan-broker", "SEAM MQTT scan password", broker, password)


def influx_web_password(
    settings_db: Path, endpoint: str, username: str, password: str | None = None,
) -> tuple[str, bool]:
    return _keyring_password(
        settings_db, "influx-web-user", "SEAM InfluxDB web password", (endpoint, username), password,
    )


def _keyring_password(
    settings_db: Path, attribute: str, label: str, identity_parts: tuple[str | bool, ...], password: str | None,
) -> tuple[str, bool]:
    """Read when password is None, otherwise set or clear it."""
    tool = shutil.which("secret-tool")
    if tool is None:
        return "", False
    identity = json.dumps([str(settings_db.resolve()), *identity_parts]).encode()
    key = hashlib.sha256(identity).hexdigest()
    attributes = ["application", "seam", attribute, key]
    if password is None:
        command = [tool, "lookup", *attributes]
    elif password:
        command = [tool, "store", f"--label={label}", *attributes]
    else:
        command = [tool, "clear", *attributes]
    try:
        result = subprocess.run(
            command, input=(password or "").encode("utf-8"), capture_output=True, timeout=3, check=False,
        )
        if result.returncode != 0:
            return "", not result.stderr and not password
        return result.stdout.decode("utf-8") if password is None else "", True
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return "", False
