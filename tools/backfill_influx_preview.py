"""Build an opt-in SEAM chart preview from a closed InfluxDB recording."""

import argparse
from pathlib import Path

from kai_bridge_inspection.domain.errors import IoTDashboardError
from kai_bridge_inspection.domain.models import HistoricalQuery
from kai_bridge_inspection.telemetry.influx_repository import InfluxTelemetryRepository


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", help="The stored device ID.")
    parser.add_argument("start_ns", type=int, help="Inclusive UTC Unix nanoseconds.")
    parser.add_argument("end_ns", type=int, help="Inclusive UTC Unix nanoseconds.")
    parser.add_argument("manifest", type=Path, help="Local activation manifest to publish on success.")
    parser.add_argument("--closed-recording", action="store_true", help="Confirm the range will no longer receive writes.")
    args = parser.parse_args()
    if not args.closed_recording:
        parser.error("Confirm that the range is closed with --closed-recording.")
    repo = InfluxTelemetryRepository()
    try:
        query = HistoricalQuery(start_timestamp_ns=args.start_ns, end_timestamp_ns=args.end_ns, device_id=args.device)
        count = repo.backfill_history_preview(query, args.manifest)
    except (IoTDashboardError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"Verified {count:,} preview readings. Set SEAM_INFLUX_PREVIEW_MANIFEST to {args.manifest.resolve()}.")


if __name__ == "__main__":
    main()
