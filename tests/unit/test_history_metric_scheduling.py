from pathlib import Path
from threading import Event

import pytest

from kai_bridge_inspection.telemetry.influx_repository import InfluxTelemetryRepository
from kai_bridge_inspection.telemetry.sqlite_repository import SQLiteTelemetryRepository


@pytest.mark.parametrize("archive", [False, True], ids=["influx", "archive"])
def test_metric_discovery_does_not_block_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archive: bool,
) -> None:
    pytest.importorskip("PySide6.QtCore")
    from PySide6.QtCore import QCoreApplication, QUrl
    from PySide6.QtTest import QTest

    from kai_bridge_inspection.application.bootstrap import bootstrap_desktop

    app = QCoreApplication.instance() or QCoreApplication([])
    assert app is not None
    monkeypatch.setenv("KAI_BRIDGE_DATA_DIR", str(tmp_path / "settings"))
    monkeypatch.setenv("SEAM_INFLUX_URL", "http://127.0.0.1:1")
    for key in ("ORG", "BUCKET", "TOKEN"):
        monkeypatch.setenv(f"SEAM_INFLUX_{key}", "test")
    discovery_started = Event()
    release_discovery = Event()

    def slow_metrics(_repository: object, _device_id: str) -> list[str]:
        discovery_started.set()
        assert release_discovery.wait(10)
        return ["ACC/X"]

    repository_type = SQLiteTelemetryRepository if archive else InfluxTelemetryRepository
    monkeypatch.setattr(repository_type, "list_metrics", slow_metrics)
    if not archive:
        monkeypatch.setattr(repository_type, "sample_history_group", lambda *_args: {})

    services = bootstrap_desktop()
    backend = services.backend_controller
    try:
        if archive:
            path = tmp_path / "telemetry.db"
            SQLiteTelemetryRepository(path).close()
            backend.setHistoryArchive(QUrl.fromLocalFile(str(path)).toString())

        charts = []
        backend.historyReady.connect(lambda request, rows: charts.append((request, rows)))
        monkeypatch.setenv("SEAM_INFLUX_HISTORY_SKIP_DISCOVERY", "1")
        if not archive:
            assert backend.requestHistoryMetrics("TEST") == 0
            assert not discovery_started.is_set()
            monkeypatch.delenv("SEAM_INFLUX_HISTORY_SKIP_DISCOVERY")
        assert backend.requestHistoryMetrics("TEST") > 0
        assert discovery_started.wait(2)
        expected = backend.requestHistoryHours("TEST", "ACC/X", 1)
        for _ in range(200):
            if charts:
                break
            QTest.qWait(5)
        assert charts and charts[0][0] == expected
        assert charts[0][1][0]["empty"] and not charts[0][1][0].get("error")
        assert backend._history_metrics_job is not None and not backend._history_metrics_job.done()
    finally:
        release_discovery.set()
        backend.stopServices()
