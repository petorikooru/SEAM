import csv
import time
from pathlib import Path

import pytest

from kai_bridge_inspection.domain.models import TelemetryPoint
from kai_bridge_inspection.telemetry.sqlite_repository import SQLiteTelemetryRepository


def test_history_and_export_use_the_selected_read_only_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("PySide6.QtCore")
    from PySide6.QtCore import QCoreApplication, QUrl
    from PySide6.QtTest import QTest

    from kai_bridge_inspection.application.bootstrap import bootstrap_desktop

    monkeypatch.setenv("KAI_BRIDGE_DATA_DIR", str(tmp_path))
    for key in ("URL", "ORG", "BUCKET", "TOKEN"):
        monkeypatch.delenv(f"SEAM_INFLUX_{key}", raising=False)
    app = QCoreApplication.instance() or QCoreApplication([])
    assert app is not None

    path = tmp_path / "legacy archive.db"
    archive = SQLiteTelemetryRepository(path)
    start_ms = time.time_ns() // 1_000_000 - 50_000
    ts = start_ms * 1_000_000 + 123
    archive.write_batch([
        TelemetryPoint(ts, ts + i, "NEMO", "ACC/X", i, "g", "good", {}, "topic", 0, False, "node_red")
        for i in (1, 2)
    ])
    archive.close()
    before = path.read_bytes()
    services = bootstrap_desktop()
    backend = services.backend_controller

    def wait_for(events):
        for _ in range(200):
            if events:
                return
            QTest.qWait(5)
            time.sleep(0.005)
        pytest.fail("Backend did not send a result.")

    try:
        assert not backend.influxConfigured
        charts = []
        backend.historyReady.connect(lambda request, rows: charts.append((request, rows)))
        archive_url = QUrl.fromLocalFile(str(path)).toString()
        backend.setHistoryArchive(archive_url)
        assert backend.historyArchiveName == path.name
        request_id = backend.requestHistorySelection("NEMO", "ACC/X", start_ms, start_ms)
        wait_for(charts)
        assert charts[0][0] == request_id
        assert [row[1] for row in charts[0][1][0]["points"]] == [1, 2]
        assert not charts[0][1][0]["sampled"]

        completed = []
        backend.csvExportFinished.connect(completed.append)
        backend.setHistoryArchive("")
        # The file picker holds the displayed chart's source even if it changes
        # before the user confirms where to save the export.
        output = tmp_path / "archive-export.csv"
        assert backend.exportHistoryRange(str(output), "NEMO", start_ms, start_ms, "csv", 0, archive_url)
        wait_for(completed)
        assert completed == [""]
        with output.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert [row["timestamp_ns"] for row in rows] == [str(ts), str(ts)]
        assert path.read_bytes() == before
    finally:
        backend.stopServices()
