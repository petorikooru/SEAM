"""Import existing SQLite telemetry using a consistent, read-only snapshot."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from concurrent.futures import CancelledError
from contextlib import closing
from hashlib import sha256
from itertools import batched
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

from kai_bridge_inspection.domain.errors import IoTDashboardError, TelemetryStorageError
from kai_bridge_inspection.domain.models import HistoricalQuery, TelemetryPoint
from kai_bridge_inspection.telemetry.influx_repository import InfluxTelemetryRepository
from kai_bridge_inspection.telemetry.sqlite_repository import SQLiteTelemetryRepository


def import_legacy_telemetry(
    source: Path, target: InfluxTelemetryRepository, *,
    import_id: str = "", progress: Callable[[int], None] | None = None,
    status: Callable[[str], None] | None = None,
    cancelled: Callable[[], bool] = lambda: False,
) -> int:
    def check() -> None:
        if cancelled():
            raise CancelledError

    last_report = float("-inf")

    def report(message: str, *, force: bool = False) -> None:
        nonlocal last_report
        now = monotonic()
        if status is not None and (force or now - last_report >= 0.5):
            status(message)
            last_report = now

    def snapshot_progress(_: int, remaining: int, total: int) -> None:
        check()
        if total:
            report(f"Copying SQLite snapshot… {100 * (total - remaining) // total}%")

    imported = 0
    check()
    try:
        with TemporaryDirectory(prefix="seam-sqlite-import-") as directory:
            snapshot = Path(directory) / "snapshot.db"
            with (
                closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as original,
                closing(sqlite3.connect(snapshot)) as copy,
            ):
                original.backup(copy, pages=512, progress=snapshot_progress)
            check()
            if not import_id:
                digest = sha256()
                size = snapshot.stat().st_size
                hashed = 0
                report("Checking snapshot for a previous import…", force=True)
                with snapshot.open("rb") as stream:
                    while chunk := stream.read(1024 * 1024):
                        check()
                        digest.update(chunk)
                        hashed += len(chunk)
                        report(f"Checking for a previous import… {100 * hashed // size}%")
                import_id = digest.hexdigest()
            namespace = uuid5(NAMESPACE_URL, f"seam:sqlite:{import_id}")
            legacy = SQLiteTelemetryRepository(snapshot, read_only=True)
            started = monotonic()
            report("Writing telemetry to InfluxDB…", force=True)

            def acknowledge(count: int) -> None:
                nonlocal imported
                imported += count
                if progress is not None:
                    progress(imported)
                elapsed = max(0.001, monotonic() - started)
                report(f"{imported:,} readings acknowledged · {imported / elapsed:,.0f} readings/s")
                check()

            with closing(legacy.iter_points(HistoricalQuery())) as readings:
                # Keep the original 1,000-row identities so an import started
                # with an older SEAM version can resume without duplicate rows.
                def batches() -> Iterator[tuple[str, tuple[TelemetryPoint, ...]]]:
                    for index, batch in enumerate(batched(readings, 1_000)):
                        check()
                        yield uuid5(namespace, str(index)).hex, batch

                target.write_legacy_batches(batches(), acknowledge)
    except (sqlite3.Error, IoTDashboardError, OSError) as exc:
        raise TelemetryStorageError(f"Import stopped after {imported:,} acknowledged readings: {exc}") from None
    return imported
