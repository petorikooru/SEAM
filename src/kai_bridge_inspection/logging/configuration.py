"""Standard-library logging configuration for desktop and daemon processes."""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path

_CONSOLE_HANDLER = "seam-console"


class UtcFormatter(logging.Formatter):
    converter = __import__("time").gmtime


def configure_logging(
    log_path: Path, process_name: str, debug: bool = False, *, console_enabled: bool = True,
) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    level = logging.DEBUG if debug else logging.INFO
    formatter = UtcFormatter(
        fmt=f"%(asctime)sZ {process_name} %(processName)s %(threadName)s %(name)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()
    console = logging.StreamHandler()
    console.set_name(_CONSOLE_HANDLER)
    console.setLevel(logging.NOTSET if console_enabled else logging.CRITICAL + 1)
    console.setFormatter(formatter)
    root.addHandler(console)
    rotating = logging.handlers.RotatingFileHandler(
        log_path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    rotating.setFormatter(formatter)
    root.addHandler(rotating)


def set_console_debug(enabled: bool) -> None:
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if enabled else logging.INFO)
    for handler in root.handlers:
        if handler.name == _CONSOLE_HANDLER:
            handler.setLevel(logging.NOTSET if enabled else logging.CRITICAL + 1)
