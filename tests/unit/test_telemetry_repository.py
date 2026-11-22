from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path

from kai_bridge_inspection.controllers.daemon_controller import _live_batch
from kai_bridge_inspection.domain.models import HistoricalQuery, TelemetryPoint
from kai_bridge_inspection.telemetry.query_service import TelemetryQueryService
from kai_bridge_inspection.telemetry.retention import history_outage_threshold_seconds
from kai_bridge_inspection.telemetry.sqlite_repository import SQLiteTelemetryRepository


def point(timestamp_ns: int, metric: str, value: object) -> TelemetryPoint:
    return TelemetryPoint(
        timestamp_ns=timestamp_ns,
        received_timestamp_ns=timestamp_ns + 10,
        device_id="sensor-01",
        metric_name=metric,
        value=value,  # type: ignore[arg-type]
        unit=None,
        quality="good",
        tags={"site": "north"},
        mqtt_topic="factory/sensor-01",
        mqtt_qos=1,
        mqtt_retain=False,
        protocol="json",
    )


def test_write_query_latest_and_retention(tmp_path: Path) -> None:
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    assert repository.write_batch(
        [
            point(100, "temperature", 20.0),
            point(200, "temperature", 21.0),
            point(200, "online", True),
            point(300, "label", "ok"),
        ]
    ) == 4
    page = repository.query(
        HistoricalQuery(device_id="sensor-01", metric_name="temperature", limit=10)
    )
    assert [item.value for item in page.points] == [20.0, 21.0]
    latest = {item.metric_name: item.value for item in repository.latest_values("sensor-01")}
    assert latest["temperature"] == 21.0
    assert latest["online"] is True
    assert repository.purge_before(250) == 3
    assert repository.integrity_check() == "ok"


def test_csv_exports_all_sensor_metrics_beyond_history_limit(tmp_path: Path) -> None:
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    motion = point(100, "ACC/X", 1.0)
    auxiliary = point(100, "TEMPERATURE", 23.5)
    repository.write_batch([motion] * 50_000 + [
        auxiliary,
        replace(auxiliary, device_id="sensor-02"),
        replace(auxiliary, timestamp_ns=101),
    ])

    path = tmp_path / "sensor.csv"
    query = HistoricalQuery(device_id="sensor-01", end_timestamp_ns=100)
    assert TelemetryQueryService(repository).export_csv(path, query) == 50_001
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 50_001
    assert rows[0]["metric_name"] == "ACC/X"
    assert rows[-1]["metric_name"] == "TEMPERATURE"
    assert rows[-1]["value"] == "23.5"


def test_history_gap_threshold_is_configurable_for_sparse_nemosense_metrics(tmp_path: Path) -> None:
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    second = 1_000_000_000
    repository.write_batch(
        [
            point(0, "BAT_FUEL_GAUGE_AVGTA", 32.0),
            point(30 * second, "BAT_FUEL_GAUGE_AVGTA", 32.1),
            point(60 * second, "BAT_FUEL_GAUGE_AVGTA", 32.2),
        ]
    )
    query = HistoricalQuery(
        device_id="sensor-01",
        metric_name="BAT_FUEL_GAUGE_AVGTA",
        max_points=100,
    )

    default_gaps: list[tuple[int, int]] = []
    sparse_gaps: list[tuple[int, int]] = []

    repository.sample_history(query, gaps=default_gaps)
    repository.sample_history(
        query,
        gaps=sparse_gaps,
        outage_threshold_seconds=60.0,
    )

    # The existing 15-second default still flags 30-second intervals.
    assert len(default_gaps) == 2
    # A 60-second diagnostic grace period avoids false gaps for the observed ~20-second cadence.
    assert sparse_gaps == []


def test_extended_history_gap_threshold_still_detects_real_outages(tmp_path: Path) -> None:
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    second = 1_000_000_000
    repository.write_batch(
        [
            point(0, "BAT_FUEL_GAUGE_AVGTA", 32.0),
            point(30 * second, "BAT_FUEL_GAUGE_AVGTA", 32.1),
            point(200 * second, "BAT_FUEL_GAUGE_AVGTA", 32.2),
        ]
    )
    query = HistoricalQuery(
        device_id="sensor-01",
        metric_name="BAT_FUEL_GAUGE_AVGTA",
        max_points=100,
    )
    gaps: list[tuple[int, int]] = []

    repository.sample_history(
        query,
        gaps=gaps,
        outage_threshold_seconds=60.0,
    )

    assert gaps == [(30 * second, 200 * second)]


def test_nemosense_history_thresholds_follow_documented_and_observed_cadence() -> None:
    # Dewesoft V26-2 documents 1 Hz updates for temperature, roll and pitch.
    for metric in ("ACC/TEMPERATURE", "ACC/ROLL", "ACC/PITCH", "ACC/X", "ACC/Y", "ACC/Z"):
        assert history_outage_threshold_seconds("nemosense", metric) == 15.0

    # Firmware 4.7.2+ allows GNSS cadence configuration; this device capture
    # shows approximately 10-second updates, so use a 30-second grace period.
    assert history_outage_threshold_seconds("nemosense", "GNSS/LATITUDE/GNSS_LATITUDE") == 30.0
    assert history_outage_threshold_seconds("nemosense", "GNSS_LONGITUDE") == 30.0

    # Diagnostic/battery values in the supplied capture recur at about 20 s.
    assert history_outage_threshold_seconds("nemosense", "BAT_FUEL_GAUGE_AVGTA") == 60.0
    assert history_outage_threshold_seconds("nemosense", "CELLULAR_RSSI") == 60.0


def test_other_sensor_profiles_keep_the_existing_history_threshold() -> None:
    assert history_outage_threshold_seconds("beandevice", "BATTERY") == 15.0
    assert history_outage_threshold_seconds("custom", "GNSS/LATITUDE") == 15.0



def test_nemosense_indexed_sampler_handles_dense_250hz_series(tmp_path: Path) -> None:
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    base_ns = 1_795_000_000_000_000_000
    interval_ns = 4_000_000
    dense_points = [
        point(base_ns + index * interval_ns, "ACC/X", (index % 101) / 100.0)
        for index in range(30_000)
    ]
    assert repository.write_batch(dense_points) == len(dense_points)
    query = HistoricalQuery(
        device_id="sensor-01",
        metric_name="ACC/X",
        start_timestamp_ns=base_ns,
        end_timestamp_ns=base_ns + (len(dense_points) - 1) * interval_ns,
        max_points=2_000,
    )
    gaps: list[tuple[int, int]] = []
    samples = repository.sample_history(query, gaps=gaps)
    assert samples[0] == (base_ns, 0.0)
    assert samples[-1][0] == base_ns + (len(dense_points) - 1) * interval_ns
    assert len(samples) <= query.max_points
    assert gaps == []


def test_nemosense_indexed_sampler_detects_real_gaps(tmp_path: Path) -> None:
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    second = 1_000_000_000
    repository.write_batch([
        point(0, "ACC/X", 1.0),
        point(second, "ACC/X", 2.0),
        point(30 * second, "ACC/X", 3.0),
        point(31 * second, "ACC/X", 4.0),
    ])
    gaps: list[tuple[int, int]] = []
    repository.sample_history(
        HistoricalQuery(device_id="sensor-01", metric_name="ACC/X", max_points=3),
        gaps=gaps,
        outage_threshold_seconds=15.0,
    )
    assert gaps == [(second, 30 * second)]

def test_live_batch_preserves_all_motion_channels_in_axis_ordered_burst() -> None:
    metrics = ("ACC/X", "ACC/Y", "ACC/Z", "ACC/PITCH", "ACC/ROLL")
    points = [point(index, metric, float(index)) for metric in metrics for index in range(1_100)]
    selected = _live_batch(points)
    assert len(selected) == 1_000
    assert [entry.metric_name for entry in selected[::200]] == list(metrics)
    assert all(entry.timestamp_ns == 1_099 for entry in selected[199::200])


def test_history_selection_keeps_duplicate_and_submillisecond_measurements(tmp_path: Path) -> None:
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    start = 1_795_000_000_000_000_000
    repository.write_batch([
        point(start - 1, "ACC/X", -1),
        point(start, "ACC/X", 2),
        point(start, "ACC/X", 3),
        point(start + 999_999, "ACC/X", 4),
        point(start + 1_000_000, "ACC/X", 5),
    ])
    query = HistoricalQuery(device_id="sensor-01", metric_name="ACC/X",
                            start_timestamp_ns=start, end_timestamp_ns=start + 999_999,
                            max_points=2)
    assert repository.read_history_selection(query) == [(start, 2), (start, 3), (start + 999_999, 4)]

def test_indexed_history_finds_outages_hidden_inside_one_chart_bucket(tmp_path: Path) -> None:
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    second = 1_000_000_000
    timestamps = (1, 2, 20, 21, 40, 41, 42)
    repository.write_batch([point(t * second, "ACC/X", 1.0) for t in timestamps])
    gaps: list[tuple[int, int]] = []
    query = HistoricalQuery(device_id="sensor-01", metric_name="ACC/X", max_points=2)
    assert repository.sample_history(query, gaps=gaps) == [(second, 1.0), (42 * second, 1.0)]
    assert gaps == [(2 * second, 20 * second), (21 * second, 40 * second)]
