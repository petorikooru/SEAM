from datetime import UTC, datetime, timedelta, timezone

from kai_bridge_inspection.telemetry.history_range import nemosense_clock_offset_ms


def test_skewed_nemosense_clock_aligns_with_latest_host_receipt() -> None:
    jakarta = timezone(timedelta(hours=7))
    observed = datetime(2026, 11, 22, 13, 26, tzinfo=jakarta)
    reported = datetime(2026, 11, 19, 7, 47, 1, tzinfo=jakarta)
    received_ns = int(observed.timestamp()) * 1_000_000_000
    measured_ns = int(reported.timestamp()) * 1_000_000_000
    offset_ms = nemosense_clock_offset_ms([
        (measured_ns + 1_000_000_000, received_ns - 1_000_000_000),
        (measured_ns, received_ns),
    ])
    display_time = datetime.fromtimestamp((measured_ns // 1_000_000 + offset_ms) / 1000, UTC)
    assert display_time == observed


def test_ordinary_delivery_latency_does_not_shift_the_chart() -> None:
    observed = 1_795_000_000_000_000_000
    assert nemosense_clock_offset_ms([(observed - 2_000_000_000, observed)]) == 0


def test_missing_clock_evidence_does_not_shift_the_chart() -> None:
    assert nemosense_clock_offset_ms([(0, 100), (100, 0)]) == 0
