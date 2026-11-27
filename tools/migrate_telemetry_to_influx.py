"""Copy a consistent legacy SQLite telemetry snapshot into InfluxDB 2.x."""

from __future__ import annotations

import argparse
from pathlib import Path

from kai_bridge_inspection.domain.errors import IoTDashboardError
from kai_bridge_inspection.telemetry.influx_repository import InfluxTelemetryRepository
from kai_bridge_inspection.telemetry.legacy_import import import_legacy_telemetry


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="A consistent copy of the original telemetry.db.")
    parser.add_argument("import_id", help="A unique ID for this snapshot. Reuse it on retries.")
    args = parser.parse_args()
    target = InfluxTelemetryRepository()
    if not target.configured:
        parser.exit(1, "Configure the SEAM_INFLUX environment variables first.\n")
    try:
        imported = import_legacy_telemetry(args.snapshot, target, import_id=args.import_id)
    except IoTDashboardError as exc:
        parser.exit(1, f"{exc}\n")
    print(f"InfluxDB acknowledged {imported:,} rows from {args.snapshot.name}.")


if __name__ == "__main__":
    main()
