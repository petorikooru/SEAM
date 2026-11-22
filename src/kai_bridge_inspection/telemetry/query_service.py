"""Historical telemetry query and export service."""

from __future__ import annotations

import csv
import re
from collections.abc import Callable, Iterator
from concurrent.futures import CancelledError
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from itertools import chain, islice
from math import ceil, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import Any
from zipfile import ZipFile

import xlsxwriter

from kai_bridge_inspection.domain.interfaces import TelemetryRepository
from kai_bridge_inspection.domain.models import HistoricalQuery, TelemetryPage

_EXPORT_COLUMNS = (
    "timestamp_ns",
    "received_timestamp_ns",
    "device_id",
    "metric_name",
    "value",
    "unit",
    "quality",
    "mqtt_topic",
    "mqtt_qos",
    "mqtt_retain",
    "protocol",
    "sparkplug_group_id",
    "sparkplug_edge_node_id",
    "sparkplug_device_id",
    "sparkplug_metric_alias",
    "sparkplug_sequence",
)
# Excel's analysis worksheets keep only fields needed for time-series work.
# Repeated transport/protocol metadata is written once per unique source/metric
# combination to the separate "Export Metadata" worksheet.
_XLSX_COLUMNS = (
    "timestamp_local",
    "timestamp_ns",
    "received_timestamp_ns",
    "device_id",
    "value",
    "unit",
    "quality",
    "sparkplug_sequence",
)
_METADATA_COLUMNS = (
    "device_id",
    "metric_name",
    "protocol",
    "mqtt_topic",
    "mqtt_qos",
    "mqtt_retain",
    "sparkplug_group_id",
    "sparkplug_edge_node_id",
    "sparkplug_device_id",
    "sparkplug_metric_alias",
)
_EXCEL_MAX_ROWS = 1_048_576
_EXCEL_DATA_ROWS = _EXCEL_MAX_ROWS - 1
_EXCEL_ARCHIVE_PART_ROWS = 200_000
_ExportProgress = Callable[[str, str, str, int], None]
_MAX_CHART_BUCKETS = 1_000
_INVALID_SHEET_CHARS = re.compile(r"[\[\]:*?/\\]")


def _check_cancelled(stop: Event | None) -> None:
    if stop is not None and stop.is_set():
        raise CancelledError


@contextmanager
def _export_destination(path: Path, stop: Event | None) -> Iterator[Path]:
    _check_cancelled(stop)
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".seam-export-", dir=path.parent) as directory:
        staged = Path(directory) / path.name
        yield staged
        _check_cancelled(stop)
        staged.replace(path)


@dataclass(slots=True)
class _MetricSheet:
    metric_name: str
    sheet: Any
    segment_number: int
    expected_rows: int
    chart_bucket_size: int
    rows_written: int = 0
    chart_buckets: dict[int, tuple[tuple[int, float], tuple[int, float]]] = field(default_factory=dict)
    first_chart_point: tuple[int, float] | None = None
    last_chart_point: tuple[int, float] | None = None
    unit: str = ""


class TelemetryQueryService:
    def __init__(self, repository: TelemetryRepository) -> None:
        self.repository = repository

    def query(self, query: HistoricalQuery) -> TelemetryPage:
        return self.repository.query(query)

    def export_csv(
        self, path: Path, query: HistoricalQuery, stop: Event | None = None,
        progress: _ExportProgress | None = None,
    ) -> int:
        count = 0
        with _export_destination(path, stop) as staged, staged.open(
            "w", newline="", encoding="utf-8"
        ) as handle:
            writer = csv.writer(handle)
            writer.writerow(_EXPORT_COLUMNS)
            for row in self._export_rows(query, stop):
                writer.writerow(row)
                count += 1
                if progress is not None and (count == 1 or count % 1024 == 0):
                    progress("rows", str(row[2]), str(row[3]), count)
            if progress is not None:
                progress("finalize", "", "", count)
        return count

    def export_xlsx(
        self, path: Path, query: HistoricalQuery, stop: Event | None = None,
        progress: _ExportProgress | None = None,
    ) -> int:
        """Stream every reading into a metric-specific sheet with native Excel charts.

        XlsxWriter constant-memory mode keeps worksheet row data bounded in memory.
        Chart data is separately min/max-downsampled; no source telemetry rows are
        removed from the visible parameter worksheets.
        """
        metric_counts = self.repository.export_metric_counts(query)
        with (
            _export_destination(path, stop) as staged,
            closing(self._export_rows(query, stop, group_by_metric=True)) as rows,
        ):
            return self._write_xlsx(staged, rows, metric_counts, stop, progress)

    def export_xlsx_archive(
        self, path: Path, query: HistoricalQuery, stop: Event | None = None,
        progress: _ExportProgress | None = None,
    ) -> int:
        """Package manageable Excel workbooks from one streaming read snapshot."""
        total = 0
        with (
            _export_destination(path, stop) as staged,
            ZipFile(staged, "w") as archive,
            closing(self._export_rows(query, stop, group_by_metric=True)) as rows,
        ):
            def report(stage: str, device: str, metric: str, count: int) -> None:
                if progress is not None:
                    progress(stage, device, metric, total + count)

            for part_number, first in enumerate(iter(lambda: next(rows, None), None), start=1):
                part = staged.parent / f"telemetry-{part_number:03}.xlsx"
                batch = chain((first,), islice(rows, _EXCEL_ARCHIVE_PART_ROWS - 1))
                total += self._write_xlsx(part, batch, {}, stop, report)
                _check_cancelled(stop)
                archive.write(part, part.name)
                part.unlink()
            if total == 0:
                part = staged.parent / "telemetry-001.xlsx"
                self._write_xlsx(part, iter(()), {}, stop, report)
                archive.write(part, part.name)
        return total

    def _write_xlsx(
        self, staged: Path, rows: Iterator[tuple[object, ...]],
        metric_counts: dict[str, int], stop: Event | None, progress: _ExportProgress | None,
    ) -> int:
        total_count = 0
        local_second = lru_cache(maxsize=32)(self._excel_local_second)

        def excel_serial(timestamp_ns: int) -> float:
            seconds, nanoseconds = divmod(timestamp_ns, 1_000_000_000)
            days, seconds_of_day = local_second(seconds)
            return days + (seconds_of_day + (nanoseconds // 1_000) / 1_000_000) / 86_400

        workbook = xlsxwriter.Workbook(
            str(staged),
            {
                "constant_memory": True,
                "tmpdir": str(staged.parent),
                "strings_to_formulas": False,
                "strings_to_urls": False,
            },
        )
        workbook.use_zip64()
        used_titles: set[str] = set()
        current_sheets: dict[str, _MetricSheet] = {}
        all_sheets: list[_MetricSheet] = []
        metadata_rows: set[tuple[object, ...]] = set()
        chart_sheet_number = 0

        header_format = workbook.add_format(
            {
                "bold": True,
                "font_color": "#FFFFFF",
                "bg_color": "#1F4E78",
                "align": "center",
                "valign": "vcenter",
                "border": 0,
            }
        )
        datetime_format = workbook.add_format({"num_format": "yyyy-mm-dd hh:mm:ss.000"})
        numeric_format = workbook.add_format({"num_format": "0.000000"})
        column_widths = (22, 22, 22, 22, 18, 14, 14, 18)

        def create_metric_sheet(metric_name: str, segment_number: int) -> _MetricSheet:
            title = self._sheet_title(metric_name, segment_number, used_titles)
            sheet = workbook.add_worksheet(title)
            sheet.hide_gridlines(2)
            sheet.freeze_panes(1, 0)
            sheet.repeat_rows(0)
            sheet.set_tab_color("#4472C4")
            for index, width in enumerate(column_widths):
                column_format = datetime_format if index == 0 else numeric_format if index == 4 else None
                sheet.set_column(index, index, width, column_format)
            sheet.write_row(0, 0, _XLSX_COLUMNS, header_format)
            remaining = max(
                0, metric_counts.get(metric_name, _EXCEL_ARCHIVE_PART_ROWS) - (segment_number - 1) * _EXCEL_DATA_ROWS
            )
            expected_rows = min(_EXCEL_DATA_ROWS, remaining)
            state = _MetricSheet(
                metric_name=metric_name,
                sheet=sheet,
                segment_number=segment_number,
                expected_rows=expected_rows,
                chart_bucket_size=max(1, ceil(expected_rows / _MAX_CHART_BUCKETS)),
            )
            all_sheets.append(state)
            return state

        try:
            for row in rows:
                _check_cancelled(stop)
                timestamp_ns = int(row[0])
                metric_name = str(row[3])
                state = current_sheets.get(metric_name)
                if state is None or state.rows_written >= _EXCEL_DATA_ROWS:
                    segment_number = 1 if state is None else state.segment_number + 1
                    state = create_metric_sheet(metric_name, segment_number)
                    current_sheets[metric_name] = state

                value = self._excel_value(row[4])
                output = (
                    excel_serial(timestamp_ns),
                    str(row[0]),
                    str(row[1]),
                    row[2],
                    value,
                    row[5],
                    row[6],
                    row[15],
                )
                metadata_key = (
                    row[2], row[3], row[10], row[7], row[8], row[9],
                    row[11], row[12], row[13], row[14],
                )
                metadata_rows.add(metadata_key)
                excel_row = state.rows_written + 1
                # One row write avoids 17 Python-to-XlsxWriter calls per record.
                # Column formats are set once on the worksheet above.
                state.sheet.write_row(excel_row, 0, output)

                local_index = state.rows_written
                state.rows_written += 1
                total_count += 1
                if progress is not None and (state.rows_written == 1 or total_count % 1024 == 0):
                    progress("rows", str(row[2]), metric_name, total_count)
                if not state.unit and row[5]:
                    state.unit = str(row[5])

                chart_value = self._chart_value(row[4])
                if chart_value is not None:
                    sample = (timestamp_ns, chart_value)
                    if state.first_chart_point is None:
                        state.first_chart_point = sample
                    state.last_chart_point = sample
                    bucket_index = local_index // state.chart_bucket_size
                    bucket = state.chart_buckets.get(bucket_index)
                    if bucket is None:
                        state.chart_buckets[bucket_index] = (sample, sample)
                    else:
                        minimum, maximum = bucket
                        state.chart_buckets[bucket_index] = (
                            sample if chart_value < minimum[1] else minimum,
                            sample if chart_value > maximum[1] else maximum,
                        )

            if progress is not None:
                progress("finalize", "", "", total_count)
            if not all_sheets:
                empty_sheet = workbook.add_worksheet("No Data")
                empty_sheet.write(0, 0, "No telemetry points matched the selected sensor and time range.")

            for state in all_sheets:
                _check_cancelled(stop)
                last_row = state.rows_written
                state.sheet.autofilter(0, 0, last_row, len(_XLSX_COLUMNS) - 1)
                if state.first_chart_point is None:
                    continue

                samples = self._chart_samples(state)
                chart_sheet_number += 1
                chart_title = f"_SEAM_CHART_{chart_sheet_number:03d}"
                while chart_title.casefold() in used_titles:
                    chart_sheet_number += 1
                    chart_title = f"_SEAM_CHART_{chart_sheet_number:03d}"
                used_titles.add(chart_title.casefold())
                chart_sheet = workbook.add_worksheet(chart_title)
                chart_sheet.hide()
                chart_sheet.write_row(0, 0, ["timestamp_local", "value"])
                chart_sheet.set_column(0, 0, 22, datetime_format)
                chart_sheet.set_column(1, 1, 18, numeric_format)
                for sample_index, (timestamp_ns, chart_value) in enumerate(samples, start=1):
                    chart_sheet.write_row(
                        sample_index, 0,
                        [excel_serial(timestamp_ns), chart_value],
                    )

                chart = workbook.add_chart({"type": "scatter", "subtype": "straight"})
                series_options: dict[str, object] = {
                    "name": state.metric_name,
                    "categories": [chart_sheet.name, 1, 0, len(samples), 0],
                    "values": [chart_sheet.name, 1, 1, len(samples), 1],
                }
                if len(samples) == 1:
                    series_options.update(
                        {
                            "line": {"none": True},
                            "marker": {
                                "type": "circle",
                                "size": 6,
                                "border": {"color": "#4472C4"},
                                "fill": {"color": "#4472C4"},
                            },
                        }
                    )
                else:
                    series_options.update(
                        {
                            "line": {"color": "#4472C4", "width": 1.5},
                            "marker": {"type": "none"},
                        }
                    )
                chart.add_series(series_options)
                chart.set_title({"name": state.metric_name})
                chart.set_x_axis(
                    {
                        "name": "Local time",
                        "date_axis": True,
                        "num_format": "yyyy-mm-dd hh:mm:ss",
                    }
                )
                chart.set_y_axis({"name": state.unit or "Value"})
                chart.set_legend({"none": True})
                chart.show_hidden_data()
                chart.set_size({"width": 720, "height": 360})
                state.sheet.insert_chart("I2", chart, {"x_offset": 8, "y_offset": 4})

            if metadata_rows:
                metadata_sheet = workbook.add_worksheet("Export Metadata")
                metadata_sheet.hide_gridlines(2)
                metadata_sheet.freeze_panes(1, 0)
                metadata_sheet.set_tab_color("#70AD47")
                metadata_sheet.set_column(0, 1, 24)
                metadata_sheet.set_column(2, 2, 16)
                metadata_sheet.set_column(3, 3, 42)
                metadata_sheet.set_column(4, 9, 24)
                metadata_sheet.write_row(0, 0, _METADATA_COLUMNS, header_format)
                for metadata_index, metadata_row in enumerate(
                    sorted(metadata_rows, key=lambda item: (str(item[0]), str(item[1]))),
                    start=1,
                ):
                    metadata_sheet.write_row(metadata_index, 0, metadata_row)

            _check_cancelled(stop)
        finally:
            workbook.close()
        return total_count

    def _export_rows(
        self, query: HistoricalQuery, stop: Event | None, *, group_by_metric: bool = False
    ) -> Iterator[tuple[object, ...]]:
        # Sensor-scoped exports can use the composite device/metric/time index.
        # For all-device exports, chronological ordering uses idx_telemetry_time
        # and avoids a costly full-table metric sort.
        use_metric_order = bool(query.device_id) and group_by_metric
        for row in self.repository.iter_export_rows(query, group_by_metric=use_metric_order):
            _check_cancelled(stop)
            yield row

    @staticmethod
    def _sheet_title(metric_name: str, segment_number: int, used: set[str]) -> str:
        base = _INVALID_SHEET_CHARS.sub(" ", metric_name).strip().strip("'")
        base = re.sub(r"\s+", " ", base) or "Parameter"
        suffix = f" ({segment_number})" if segment_number > 1 else ""
        base = base[: 31 - len(suffix)]
        candidate = f"{base}{suffix}"
        duplicate = 2
        while candidate.casefold() in used:
            extra = f" ({duplicate})"
            candidate = f"{base[:31 - len(extra)]}{extra}"
            duplicate += 1
        used.add(candidate.casefold())
        return candidate

    @staticmethod
    def _excel_column(index: int) -> str:
        result = ""
        while index:
            index, remainder = divmod(index - 1, 26)
            result = chr(65 + remainder) + result
        return result

    @staticmethod
    def _excel_local_second(seconds: int) -> tuple[int, int]:
        local = datetime.fromtimestamp(seconds)
        return local.toordinal() - 693_594, local.hour * 3_600 + local.minute * 60 + local.second

    @staticmethod
    def _excel_value(value: object) -> object:
        if isinstance(value, bytes):
            return "0x" + value.hex()
        if isinstance(value, int) and not isinstance(value, bool) and abs(value) >= 10**15:
            return str(value)
        if isinstance(value, float) and not isfinite(value):
            return str(value)
        return value

    @staticmethod
    def _chart_value(value: object) -> float | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        if isinstance(value, int) and abs(value) >= 10**15:
            return None
        numeric = float(value)
        return numeric if isfinite(numeric) else None

    @staticmethod
    def _chart_samples(state: _MetricSheet) -> list[tuple[int, float]]:
        samples: set[tuple[int, float]] = set()
        if state.first_chart_point is not None:
            samples.add(state.first_chart_point)
        if state.last_chart_point is not None:
            samples.add(state.last_chart_point)
        for minimum, maximum in state.chart_buckets.values():
            samples.add(minimum)
            samples.add(maximum)
        return sorted(samples, key=lambda point: (point[0], point[1]))
