"""Resolve historical time windows for devices with an unsynchronised clock."""

from __future__ import annotations

from collections.abc import Iterable
from statistics import median

_NANOSECONDS_PER_HOUR = 3_600_000_000_000


def resolve_nemosense_history_range(
    start_ns: int,
    end_ns: int,
    *,
    relative_hours: int | None = None,
    clock_samples: Iterable[tuple[int, int]] = (),
) -> tuple[int, int]:
    """Resolve a NemoSense range using its measurement clock.

    ``clock_samples`` contains (measurement_timestamp_ns, received_timestamp_ns)
    pairs from the selected metric(s). Relative ranges are anchored to the newest
    measurement timestamp. Explicit calendar ranges are shifted by the median
    observed device-to-host clock offset. Zero bounds retain their open-ended
    meaning.
    """
    samples = [
        (int(measured), int(received))
        for measured, received in clock_samples
        if int(measured) > 0 and int(received) > 0
    ]
    if relative_hours is not None and relative_hours > 0 and samples:
        newest_ns = max(measured for measured, _ in samples)
        return max(0, newest_ns - relative_hours * _NANOSECONDS_PER_HOUR), newest_ns

    if start_ns > 0 and end_ns > 0 and samples:
        offsets = [measured - received for measured, received in samples]
        offset_ns = int(median(offsets))
        return max(0, start_ns + offset_ns), max(0, end_ns + offset_ns)

    return start_ns, end_ns
