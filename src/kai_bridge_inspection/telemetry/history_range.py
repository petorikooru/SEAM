"""Estimate when the NemoSense measurement clock differs from host time."""

from collections.abc import Iterable
from dataclasses import dataclass

_NANOSECONDS_PER_MILLISECOND = 1_000_000
_CLOCK_SKEW_THRESHOLD_MS = 60_000


def nemosense_clock_offset_ms(clock_samples: Iterable[tuple[int, int]]) -> int:
    """Align the newest received measurement to its host receipt time.

    A common offset preserves spacing within a batch. It is an estimate because
    the difference between the two clocks also includes delivery latency.
    """
    newest = max(
        ((received, measured) for measured, received in clock_samples if measured > 0 and received > 0),
        default=None,
    )
    if newest is None:
        return 0
    received, measured = newest
    offset_ms = (received - measured) // _NANOSECONDS_PER_MILLISECOND
    return offset_ms if abs(offset_ms) >= _CLOCK_SKEW_THRESHOLD_MS else 0


@dataclass(frozen=True, slots=True)
class HistoryPreview:
    points: list[tuple[int, float]]
    gaps: list[tuple[int, int]]
    clock_sample: tuple[int, int]
