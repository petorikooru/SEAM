from __future__ import annotations

from kai_bridge_inspection.telemetry.history_range import resolve_nemosense_history_range

_NANOSECONDS_PER_HOUR = 3_600_000_000_000


def test_relative_history_window_anchors_to_latest_device_timestamp() -> None:
    newest = 1_795_000_000_000_000_000
    result = resolve_nemosense_history_range(
        0,
        0,
        relative_hours=1,
        clock_samples=[
            (newest - 2_000_000_000, newest - 1_900_000_000),
            (newest, newest + 100_000_000),
        ],
    )
    assert result == (newest - _NANOSECONDS_PER_HOUR, newest)


def test_custom_history_window_shifts_by_median_device_clock_offset() -> None:
    offset = -3_600_000_000_000
    start = 1_795_000_000_000_000_000
    end = start + _NANOSECONDS_PER_HOUR
    result = resolve_nemosense_history_range(
        start,
        end,
        clock_samples=[
            (start + offset, start),
            (start + 1_000_000_000 + offset, start + 1_000_000_000),
            (start + 2_000_000_000 + offset, start + 2_000_000_000),
        ],
    )
    assert result == (start + offset, end + offset)


def test_unbounded_history_range_is_preserved_without_samples() -> None:
    assert resolve_nemosense_history_range(0, 0, clock_samples=[]) == (0, 0)
