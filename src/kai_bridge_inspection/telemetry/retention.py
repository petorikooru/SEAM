"""Profile-aware telemetry freshness and historical-gap policies.

NEMOSENSE V26-2 documents 1 Hz updates for ACC temperature, roll and pitch,
100-sample batches for ACC X/Y/Z, and configurable GNSS publication intervals.
The supplied DA25009046 capture shows GNSS updates about every 10 s and the
VAR/DOUBLE + VAR/STRING diagnostic group about every 20 s. The 30 s and 60 s
thresholds below are conservative display/gap-detection tolerances based on
those observed intervals; they are not manufacturer-guaranteed cadences.
"""

from __future__ import annotations

DEFAULT_OUTAGE_THRESHOLD_SECONDS = 15.0
NEMOSENSE_GNSS_OUTAGE_THRESHOLD_SECONDS = 30.0
NEMOSENSE_DIAGNOSTIC_OUTAGE_THRESHOLD_SECONDS = 60.0

NEMOSENSE_FAST_METRICS = frozenset(
    {
        "ACC/X",
        "ACC/Y",
        "ACC/Z",
        "ACC/TEMPERATURE",
        "ACC/ROLL",
        "ACC/PITCH",
    }
)


def history_outage_threshold_seconds(sensor_profile: str, metric_name: str) -> float:
    """Return a metric-specific gap threshold without changing other profiles."""
    if sensor_profile != "nemosense":
        return DEFAULT_OUTAGE_THRESHOLD_SECONDS

    metric = metric_name.strip().upper()
    if metric in NEMOSENSE_FAST_METRICS:
        return DEFAULT_OUTAGE_THRESHOLD_SECONDS
    if metric.startswith("GNSS/") or metric.startswith("GNSS_"):
        return NEMOSENSE_GNSS_OUTAGE_THRESHOLD_SECONDS
    return NEMOSENSE_DIAGNOSTIC_OUTAGE_THRESHOLD_SECONDS
