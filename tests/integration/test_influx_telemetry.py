"""Run against a disposable InfluxDB 2.x bucket with SEAM_TEST_INFLUX=1."""

import csv
import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from kai_bridge_inspection.domain.models import HistoricalQuery, TelemetryPoint
from kai_bridge_inspection.telemetry.influx_repository import InfluxTelemetryRepository
from kai_bridge_inspection.telemetry.query_service import TelemetryQueryService
from kai_bridge_inspection.telemetry.sqlite_repository import SQLiteTelemetryRepository

pytestmark = pytest.mark.skipif(
    os.environ.get("SEAM_TEST_INFLUX") != "1", reason="requires a disposable InfluxDB 2.x bucket",
)


@pytest.fixture(scope="module")
def qt_event_loop():
    from PySide6.QtCore import QCoreApplication

    # Keep Qt alive between cases while queued worker notifications are cleaned up.
    return QCoreApplication.instance() or QCoreApplication([])


def test_legacy_import_history_and_exports(tmp_path: Path) -> None:
    device = uuid4().hex
    timestamp = time.time_ns() - 60_000_000_000
    point = TelemetryPoint(
        timestamp, timestamp + 1, device, "ACC/X", 42, "m/s²", "good", {"station": "test"},
        "test/topic", 0, False, "node_red",
    )
    later = timestamp + 30_000_000_000
    samples = [
        point,
        replace(point, value=43),
        replace(point, timestamp_ns=later, value=2.5),
        replace(point, metric_name="state", value='ready "\\ test,\r\nline'),
    ]
    source = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    source.write_batch(samples)
    source.close()
    backup_before = source.database_path.read_bytes()
    importer = Path(__file__).resolve().parents[2] / "tools" / "migrate_telemetry_to_influx.py"
    command = [sys.executable, str(importer), str(source.database_path), device]
    subprocess.run(command, check=True)
    subprocess.run(command, check=True)
    assert source.database_path.read_bytes() == backup_before

    repo = InfluxTelemetryRepository()
    query = HistoricalQuery(device_id=device)
    assert repo.export_metric_counts(query) == {"ACC/X": 3, "state": 1}
    assert repo.list_metrics(device) == ["ACC/X"]
    other_device = uuid4().hex
    old = timestamp - 45 * 86_400_000_000_000
    repo.write_batch([
        replace(point, device_id=other_device, metric_name="outside-device"),
        replace(point, device_id=other_device, timestamp_ns=old, received_timestamp_ns=old, metric_name="older-than-30-days"),
    ])
    assert repo.list_metrics(other_device) == ["older-than-30-days", "outside-device"]
    assert repo.list_metrics(device) == ["ACC/X"]
    assert device in repo.list_devices()
    exact = replace(
        query, metric_name="ACC/X", start_timestamp_ns=timestamp, end_timestamp_ns=timestamp,
        protocol="node_red", mqtt_topic="test/topic",
    )
    assert repo.query(exact).points == [samples[0], samples[1]]
    assert repo.latest_values(device)[0] == samples[2]
    assert list(repo.iter_points(replace(query, metric_name="state"))) == [samples[3]]
    assert repo.read_history_selection(exact) == [(timestamp, 42), (timestamp, 43)]
    gaps: list[tuple[int, int]] = []
    assert repo.sample_history(replace(query, metric_name="ACC/X"), gaps=gaps) == [
        (timestamp, 42), (later, 2.5),
    ]
    assert gaps == [(timestamp, later)]

    service = TelemetryQueryService(repo)
    output = tmp_path / "readings.csv"
    assert service.export_csv(output, query) == 4
    with output.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [int(row["timestamp_ns"]) for row in rows] == [timestamp] * 3 + [later]
    assert service.export_xlsx(tmp_path / "readings.xlsx", query) == 4
    assert service.export_xlsx_archive(tmp_path / "readings.zip", query) == 4


def test_desktop_collects_custom_units_and_disconnects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qt_event_loop,
) -> None:
    from PySide6.QtNetwork import QHostAddress
    from PySide6.QtTest import QTest
    from PySide6.QtWebSockets import QWebSocketServer

    from kai_bridge_inspection.application.bootstrap import bootstrap_desktop
    from kai_bridge_inspection.domain.models import LocationRecord

    monkeypatch.setenv("KAI_BRIDGE_DATA_DIR", str(tmp_path))
    server = QWebSocketServer("test Node-RED", QWebSocketServer.SslMode.NonSecureMode)
    assert server.listen(QHostAddress("127.0.0.1"), 0)
    services = bootstrap_desktop()
    backend = services.backend_controller
    controller = services.daemon_controller
    try:
        services.settings_repository.save_location(LocationRecord("Bridge", "", 0, 0))
        device = uuid4().hex
        backend.saveNodeRedConfig("127.0.0.1", str(server.serverPort()))
        assert backend.saveProfileSensor(
            "Custom", "", device, "Bridge", "custom",
            [{"metric": "force", "path": "custom/force", "unit": "kN"}], "",
        )
        assert backend.getSensorData("Custom", False)["streams"][0]["unit"] == "kN"

        controller.startCollection()
        for _ in range(100):
            if server.hasPendingConnections():
                break
            QTest.qWait(20)
        assert server.hasPendingConnections()
        peer = server.nextPendingConnection()
        assert peer is not None
        timestamp = time.time_ns()
        peer.sendTextMessage(json.dumps({
            "schema": "kai.telemetry.v1",
            "device_id": device,
            "points": [
                {"metric_name": "force", "value": 8, "timestamp_ns": str(timestamp)},
                {"metric_name": "force", "value": 9, "unit": "N", "timestamp_ns": str(timestamp + 1)},
            ],
        }))
        query = HistoricalQuery(device_id=device)
        for _ in range(100):
            QTest.qWait(20)
            if list(backend.telemetry_repository.iter_points(query)):
                break
        points = list(backend.telemetry_repository.iter_points(query))
        assert [(p.timestamp_ns, p.value, p.unit) for p in points] == [
            (timestamp, 8, "kN"), (timestamp + 1, 9, "N"),
        ]

        controller.stopDaemon()
        assert not controller.collectionEnabled
        assert not controller.isEndpointConnected("custom/force")
        controller.reloadSettings()
        controller._ensure_connections()
        assert controller.state == "Stopped"
    finally:
        backend.stopServices()
        server.close()


def test_desktop_connection_setup_persists_and_empty_history_gives_guidance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qt_event_loop,
) -> None:
    from PySide6.QtTest import QTest

    from kai_bridge_inspection.application.bootstrap import bootstrap_desktop
    from kai_bridge_inspection.settings.influx import InfluxConnection

    connection = InfluxConnection.from_environment()
    assert connection is not None
    url, org, bucket, token = connection.url, connection.org, connection.bucket, connection.token
    monkeypatch.setenv("KAI_BRIDGE_DATA_DIR", str(tmp_path))
    for name in ("URL", "ORG", "BUCKET", "TOKEN"):
        monkeypatch.delenv(f"SEAM_INFLUX_{name}")

    services = bootstrap_desktop()
    backend = services.backend_controller
    try:
        assert not backend.influxConfigured
        assert backend.influxConnectionDetails()["hasToken"] is False

        history = []
        backend.historyReady.connect(lambda request, rows: history.extend(rows))
        backend.requestHistoryHours("Sensor", "force", 1)
        QTest.qWait(20)
        assert history and "Configure InfluxDB" in history[0]["hint"]
        assert backend.requestHistoryMetrics("Sensor") == 0

        results = []
        backend.influxTestFinished.connect(lambda request, ok, error: results.append((request, ok, error)))
        request = backend.testInfluxConnection(url, org, bucket, token)
        for _ in range(100):
            if results:
                break
            QTest.qWait(20)
        assert results == [(request["request"], True, "")]
        assert not services.paths.influx_config.exists()
        results.clear()
        request = backend.testInfluxConnection(url, org, bucket, "invalid-test-token")
        for _ in range(100):
            if results:
                break
            QTest.qWait(20)
        assert results and results[0][0] == request["request"] and not results[0][1]
        assert "invalid-test-token" not in results[0][2]

        assert backend.saveInfluxConnection(url, org, bucket, token) == ""
        assert backend.influxConfigured and not backend.influxRestartRequired
        assert backend.influxConnectionDetails()["hasToken"] is True
        assert "token" not in backend.influxConnectionDetails()
        if os.name != "nt":
            assert services.paths.influx_config.stat().st_mode & 0o777 == 0o600
        assert backend.saveInfluxConnection(url, org, "different-bucket", "") != ""
        assert backend.saveInfluxConnection(url, org, "different-bucket", token) == ""
        assert backend.influxRestartRequired
        assert backend.telemetry_repository.uses_connection(connection)
        assert backend.saveInfluxConnection(url, org, bucket, token) == ""
    finally:
        backend.stopServices()

    reopened = bootstrap_desktop()
    try:
        assert reopened.backend_controller.influxConfigured
        assert reopened.backend_controller.telemetry_repository.uses_connection(connection)
    finally:
        reopened.backend_controller.stopServices()


def test_settings_legacy_import_deduplicates_retries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qt_event_loop) -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtTest import QTest

    from kai_bridge_inspection.application.bootstrap import bootstrap_desktop

    monkeypatch.setenv("KAI_BRIDGE_DATA_DIR", str(tmp_path))
    services = bootstrap_desktop()
    backend = services.backend_controller
    try:
        notices = []
        backend.legacyImportNotification.connect(lambda title, detail, tone: notices.append((title, detail, tone)))
        assert not backend.shouldOpenFirstSetup()
        sensor_id = uuid4().hex
        timestamp = time.time_ns()
        reading = TelemetryPoint(
            timestamp, timestamp, sensor_id, "ACC/X", 1.2, "g", "good", {}, "topic", 0, False, "node_red",
        )
        legacy = SQLiteTelemetryRepository(tmp_path / "legacy.db")
        legacy.write_batch([reading, replace(reading, value=1.3)])
        url = QUrl.fromLocalFile(str(legacy.database_path)).toString()
        for _ in range(2):
            backend.startLegacyImport(url)
            assert backend.legacyImportFilename == "legacy.db"
            assert notices[-1] == ("SQLite import started", "legacy.db", "info")
            for _ in range(150):
                if not backend.legacyImportActive:
                    break
                QTest.qWait(20)
            assert "Import complete. 2" in backend.legacyImportStatus
            assert notices[-1][0] == "SQLite import complete" and notices[-1][2] == "success"
        points = list(backend.telemetry_repository.iter_points(HistoricalQuery(device_id=sensor_id)))
        assert len(points) == 2
        assert [point.timestamp_ns for point in points] == [timestamp, timestamp]
        assert sorted(point.value for point in points) == [1.2, 1.3]
    finally:
        backend.stopServices()


def test_bulk_import_reuses_previously_written_batch_ids(tmp_path: Path) -> None:
    from uuid import NAMESPACE_URL, uuid5

    from kai_bridge_inspection.telemetry.legacy_import import import_legacy_telemetry

    device = uuid4().hex
    stamp = time.time_ns() - 120_000_000_000
    reading = TelemetryPoint(
        stamp, stamp + 1, device, "ACC/X", 0, "g", "good", {},
        "test/topic", 0, False, "node_red",
    )
    before_gap = [replace(reading, timestamp_ns=stamp + i * 5_000_000, value=i) for i in range(1_000)]
    # The same timestamp straddles two legacy batch identities.
    after_gap = [
        replace(reading, timestamp_ns=before_gap[-1].timestamp_ns, value=1_000),
        replace(reading, timestamp_ns=stamp + 40_000_000_000, value=1_001),
        replace(reading, timestamp_ns=stamp + 40_005_000_000, value=1_002),
    ]
    sqlite = SQLiteTelemetryRepository(tmp_path / "legacy.db")
    sqlite.write_batch(before_gap + after_gap)
    target = InfluxTelemetryRepository()
    namespace = uuid5(NAMESPACE_URL, f"seam:sqlite:{device}")
    target.write_batch(before_gap, batch_id=uuid5(namespace, "0").hex)
    stages: list[str] = []
    assert import_legacy_telemetry(sqlite.database_path, target, import_id=device, status=stages.append) == 1_003
    assert any("Copying SQLite snapshot" in stage for stage in stages)
    assert "Writing telemetry to InfluxDB…" in stages
    query = HistoricalQuery(device_id=device, metric_name="ACC/X", max_points=3)
    assert target.export_metric_counts(query) == {"ACC/X": 1_003}
    stored = list(target.iter_points(query))
    assert sorted(p.value for p in stored if p.timestamp_ns == before_gap[-1].timestamp_ns) == [999, 1_000]
    gaps: list[tuple[int, int]] = []
    chart = target.sample_history(query, gaps=gaps)
    assert len(chart) <= 3
    assert chart[0][0] == stamp and chart[-1][0] == after_gap[-1].timestamp_ns
    assert gaps == [(before_gap[-1].timestamp_ns, after_gap[1].timestamp_ns)]


def test_history_groups_axes_without_a_clock_probe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qt_event_loop) -> None:
    from PySide6.QtTest import QTest

    from kai_bridge_inspection.application.bootstrap import bootstrap_desktop
    from kai_bridge_inspection.domain.models import LocationRecord

    monkeypatch.setenv("KAI_BRIDGE_DATA_DIR", str(tmp_path))
    services = bootstrap_desktop()
    backend = services.backend_controller
    repo = backend.telemetry_repository
    try:
        device = uuid4().hex
        services.settings_repository.save_location(LocationRecord("Bridge", "", 0, 0))
        assert backend.saveProfileSensor(
            "Nemo", "", device, "Bridge", "nemosense", [{"metric": "", "path": "nemo/chart"}],
        )
        t = time.time_ns() - 120_000_000_000
        metrics = ("ACC/X", "ACC/Y", "ACC/Z")
        stamps = [t, t + 2_000_000_000, t + 32_000_000_000, t + 34_000_000_000]
        repo.write_batch([
            TelemetryPoint(stamp, stamp + 123, device, metric, i, "g", "good", {}, "topic", 0, False, "node_red")
            for metric in metrics for i, stamp in enumerate(stamps)
        ])

        def unexpected_clock_query(*args: object, **kwargs: object) -> None:
            pytest.fail("The chart must not run a blocking latest-values query.")

        monkeypatch.setattr(repo, "latest_values", unexpected_clock_query)
        original = repo.sample_history_group
        chart_queries: list[tuple[str, ...]] = []

        def grouped(query, names, thresholds, cancel=None, progress=None):
            chart_queries.append(tuple(names))
            return original(query, names, thresholds, cancel, progress)

        monkeypatch.setattr(repo, "sample_history_group", grouped)

        received = []
        backend.historyReady.connect(lambda request, rows: received.append((request, rows)))
        request = backend.requestHistoryHours("Nemo", ",".join(metrics), 1)
        for _ in range(150):
            if received:
                break
            QTest.qWait(20)
        assert received and received[0][0] == request
        rows = received[0][1]
        assert [row["metric"] for row in rows] == list(metrics)
        assert all(row["count"] == 4 and len(row["gaps"]) == 1 for row in rows)
        for row in rows:
            assert row["gaps"][0] == pytest.approx([stamps[1] / 1_000_000, stamps[2] / 1_000_000], abs=0.001, rel=0)
        assert chart_queries == [metrics]
        received.clear()
        request = backend.requestHistoryHours("Nemo", "missing", 1)
        for _ in range(150):
            if received:
                break
            QTest.qWait(20)
        assert received and received[0][0] == request and received[0][1][0]["empty"]
    finally:
        backend.stopServices()


def test_drag_selection_samples_dense_axes_and_preserves_sparse_duplicates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qt_event_loop,
) -> None:
    from PySide6.QtTest import QTest

    from kai_bridge_inspection.application.bootstrap import bootstrap_desktop
    from kai_bridge_inspection.telemetry.influx_repository import InfluxQueryTimeout

    monkeypatch.setenv("KAI_BRIDGE_DATA_DIR", str(tmp_path))
    services = bootstrap_desktop()
    backend = services.backend_controller
    repo = backend.telemetry_repository
    try:
        device = uuid4().hex
        start_ms = time.time_ns() // 1_000_000 - 90_000
        start_ns = start_ms * 1_000_000
        sample = TelemetryPoint(
            start_ns, start_ns + 123, device, "ACC/X", 0, "g", "good", {}, "topic", 0, False, "node_red",
        )
        for batch_start in range(0, 2_100, 300):
            repo.write_batch([
                replace(sample, timestamp_ns=start_ns + i * 5_000_000, metric_name=axis, value=i)
                for i in range(batch_start, batch_start + 300) for axis in ("ACC/X", "ACC/Z")
            ])
        repo.write_batch([replace(sample, metric_name="ACC/Y", value=1), replace(sample, metric_name="ACC/Y", value=2)])
        end_ms = start_ms + 10_500
        query = HistoricalQuery(
            device_id=device, start_timestamp_ns=start_ns, end_timestamp_ns=end_ms * 1_000_000,
        )
        assert repo.read_history_selection_group(query, ("ACC/X", "ACC/Y", "ACC/Z", "missing")) == {
            "ACC/X": None, "ACC/Y": [(start_ns, 1), (start_ns, 2)], "ACC/Z": None, "missing": [],
        }

        reports = []
        backend.historyReady.connect(lambda request, rows: reports.append((request, rows)))

        def select():
            request = backend.requestHistorySelection(device, "ACC/X,ACC/Y,ACC/Z", start_ms, end_ms)
            for _ in range(600):
                if reports:
                    break
                QTest.qWait(10)
                time.sleep(0.01)
            assert reports and reports[0][0] == request
            return reports.pop(0)[1]

        rows = select()
        assert [row["sampled"] for row in rows] == [True, False, True]
        assert [pair[1] for pair in rows[1]["points"]] == [1, 2]
        assert all(row["rangeStartMs"] == start_ms and row["rangeEndMs"] == end_ms for row in rows)
        for axis in (rows[0], rows[2]):
            assert 0 < axis["count"] <= 2_000
            assert axis["points"][0][1] == 0 and axis["points"][-1][1] == 2_099
        original_rows = repo._rows
        original_windows = repo._history_window_edges
        chart_attempts = 0

        def rows_with_slow_probe(script, *, timeout=30):
            if timeout <= 3:
                raise InfluxQueryTimeout("InfluxDB query timed out.")
            return original_rows(script, timeout=timeout)

        def windows_with_slow_full_range(source, width, cancel, *, exact_gaps):
            nonlocal chart_attempts
            chart_attempts += 1
            if chart_attempts == 1:
                raise InfluxQueryTimeout("InfluxDB query timed out.")
            return original_windows(source, width, cancel, exact_gaps=exact_gaps)

        monkeypatch.setattr(repo, "_rows", rows_with_slow_probe)
        monkeypatch.setattr(repo, "_history_window_edges", windows_with_slow_full_range)
        rows = select()
        assert chart_attempts == 3
        assert all(row["sampled"] and row["count"] > 0 for row in rows)
        for axis in (rows[0], rows[2]):
            assert axis["points"][0][1] == 0 and axis["points"][-1][1] == 2_099
    finally:
        backend.stopServices()


def test_compact_preview_preserves_duplicate_order_and_raw_exports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = InfluxTelemetryRepository()
    device = uuid4().hex
    start = time.time_ns() - 60_000_000_000
    end = start + 40_000_000_000
    point = TelemetryPoint(
        start, start + 1, device, "ACC/X", 10, "g", "good", {}, "test/topic", 0, False, "node_red",
    )
    later = replace(point, timestamp_ns=end, received_timestamp_ns=end + 1, value=30)
    repo.write_batch([point, later, replace(point, metric_name="state", value="ready")], batch_id="a")
    repo.write_batch([replace(point, value=20), replace(later, value=40)], batch_id="b")
    query = HistoricalQuery(start_timestamp_ns=start, end_timestamp_ns=end, device_id=device, max_points=4)
    metrics, thresholds = ("ACC/X",), {"ACC/X": 15.0}
    expected = repo.sample_history_group(query, metrics, thresholds)
    assert expected["ACC/X"].points == [(start, 10), (end, 30)]
    assert expected["ACC/X"].gaps == [(start, end)]
    manifest = tmp_path / "preview.json"
    assert repo.backfill_history_preview(query, manifest) == 4
    monkeypatch.setenv("SEAM_INFLUX_PREVIEW_MANIFEST", str(manifest))

    raw_queries = []
    raw_overview = repo.sample_history_group

    def track_raw(query, *args):
        raw_queries.append(query)
        return raw_overview(query, *args)

    monkeypatch.setattr(repo, "sample_history_group", track_raw)
    assert repo.sample_history_overview(query, metrics, thresholds) == expected
    assert raw_queries == []
    wider = replace(query, end_timestamp_ns=end + 1)
    assert repo.sample_history_overview(wider, metrics, thresholds) == expected
    assert raw_queries == [wider]
    assert repo.read_history_selection(replace(query, metric_name="ACC/X", max_points=10)) == [
        (start, 10), (start, 20), (end, 30), (end, 40),
    ]
    assert TelemetryQueryService(repo).export_csv(tmp_path / "raw.csv", query) == 5
