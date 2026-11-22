from __future__ import annotations

from concurrent.futures import CancelledError
from io import BytesIO
from pathlib import Path
from threading import Event
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest

from kai_bridge_inspection.domain.models import HistoricalQuery, TelemetryPoint
from kai_bridge_inspection.telemetry.query_service import TelemetryQueryService
from kai_bridge_inspection.telemetry.sqlite_repository import SQLiteTelemetryRepository

_NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _point(timestamp_ns: int, metric: str, value: object, *, unit: str = "", device: str = "sensor-01") -> TelemetryPoint:
    return TelemetryPoint(
        timestamp_ns=timestamp_ns,
        received_timestamp_ns=timestamp_ns + 123,
        device_id=device,
        metric_name=metric,
        value=value,  # type: ignore[arg-type]
        unit=unit or None,
        quality="good",
        tags={"site": "north"},
        mqtt_topic="factory/sensor-01",
        mqtt_qos=1,
        mqtt_retain=False,
        protocol="json",
    )


def _workbook_sheets(archive: ZipFile) -> list[tuple[str, str | None]]:
    root = ET.fromstring(archive.read("xl/workbook.xml"))
    sheets = root.find("x:sheets", _NS)
    assert sheets is not None
    return [(sheet.attrib["name"], sheet.attrib.get("state")) for sheet in sheets]


def _sheet_xml(archive: ZipFile, sheet_number: int) -> ET.Element:
    return ET.fromstring(archive.read(f"xl/worksheets/sheet{sheet_number}.xml"))


def test_xlsx_export_creates_parameter_sheets_and_native_charts(tmp_path: Path) -> None:
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    start_ns = 1_795_000_000_000_000_000
    points = []
    for index in range(2_505):
        timestamp = start_ns + index * 1_000_000_000
        points.append(_point(timestamp, "ACC/X", float(index % 17), unit="g"))
        if index < 4:
            points.append(_point(timestamp, "ACC/Y", float(index) / 10, unit="g"))
    points.extend(
        [
            _point(start_ns, "ACC/STATUS", "running"),
            _point(start_ns + 1_000_000_000, "ACC/STATUS", "idle"),
            _point(start_ns, "LARGE_COUNTER", 1_795_000_000_000_001),
        ]
    )
    assert repository.write_batch(points) == len(points)

    output = tmp_path / "sensor-export.xlsx"
    count = TelemetryQueryService(repository).export_xlsx(
        output,
        HistoricalQuery(device_id="sensor-01", start_timestamp_ns=start_ns),
    )
    assert count == len(points)

    with ZipFile(output) as archive:
        sheets = _workbook_sheets(archive)
        visible_names = {name for name, state in sheets if state != "hidden"}
        assert {"ACC X", "ACC Y", "ACC STATUS", "LARGE_COUNTER"}.issubset(visible_names)
        assert len([name for name, state in sheets if state == "hidden" and name.startswith("_SEAM_CHART_")]) == 2
        chart_files = [name for name in archive.namelist() if name.startswith("xl/charts/chart")]
        assert len(chart_files) == 2
        assert all(b"plotVisOnly" not in archive.read(name) for name in chart_files)

        worksheet_numbers = [
            int(name.rsplit("sheet", 1)[1].split(".", 1)[0])
            for name in archive.namelist()
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
        ]
        worksheet_xml = {
            number: _sheet_xml(archive, number) for number in worksheet_numbers
        }
        acc_x = next(
            root for root in worksheet_xml.values()
            if len(root.findall(".//x:sheetData/x:row", _NS)) == 2_506
        )
        rows = acc_x.findall(".//x:sheetData/x:row", _NS)
        assert len(rows) == 2_506
        dimension = acc_x.find("x:dimension", _NS)
        assert dimension is not None and dimension.attrib["ref"] == "A1:H2506"
        assert acc_x.find("x:autoFilter", _NS) is not None
        assert acc_x.find(".//x:pane[@ySplit='1']", _NS) is not None
        raw_xml = ET.tostring(acc_x, encoding="unicode")
        assert str(start_ns) in raw_xml
        assert any(
            "1795000000000001" in ET.tostring(root, encoding="unicode")
            for root in worksheet_xml.values()
        )


def test_xlsx_export_sanitizes_metric_names_and_keeps_csv_chronological(tmp_path: Path) -> None:
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    repository.write_batch(
        [
            _point(300, "ACC:X", 3.0),
            _point(100, "ACC/X", 1.0),
            _point(200, "ACC/X", 2.0),
        ]
    )
    service = TelemetryQueryService(repository)
    xlsx_path = tmp_path / "sheets.xlsx"
    assert service.export_xlsx(xlsx_path, HistoricalQuery(device_id="sensor-01")) == 3
    with ZipFile(xlsx_path) as archive:
        visible_names = [name for name, state in _workbook_sheets(archive) if state != "hidden"]
        assert visible_names == ["ACC X", "ACC X (2)", "Export Metadata"]

    csv_path = tmp_path / "chronological.csv"
    assert service.export_csv(csv_path, HistoricalQuery(device_id="sensor-01")) == 3
    lines = csv_path.read_text(encoding="utf-8").splitlines()
    assert [line.split(",", 1)[0] for line in lines[1:]] == ["100", "200", "300"]


def test_xlsx_export_handles_empty_and_single_point_metrics(tmp_path: Path) -> None:
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    service = TelemetryQueryService(repository)

    empty_path = tmp_path / "empty.xlsx"
    assert service.export_xlsx(empty_path, HistoricalQuery(device_id="sensor-01")) == 0
    with ZipFile(empty_path) as archive:
        assert [name for name, _ in _workbook_sheets(archive)] == ["No Data"]

    repository.write_batch([_point(1_795_000_000_000_000_000, "TEMPERATURE", 24.5, unit="°C")])
    single_path = tmp_path / "single.xlsx"
    assert service.export_xlsx(single_path, HistoricalQuery(device_id="sensor-01")) == 1
    with ZipFile(single_path) as archive:
        chart_xml = archive.read("xl/charts/chart1.xml").decode("utf-8")
        assert 'val="circle"' in chart_xml


def test_xlsx_export_groups_metrics_for_all_device_export(tmp_path: Path) -> None:
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    repository.write_batch(
        [
            _point(100, "ACC/X", 1.0, device="sensor-a"),
            _point(200, "TEMPERATURE", 22.0, device="sensor-b"),
            _point(300, "ACC/X", 2.0, device="sensor-b"),
            _point(400, "TEMPERATURE", 23.0, device="sensor-a"),
        ]
    )
    output = tmp_path / "all-devices.xlsx"
    count = TelemetryQueryService(repository).export_xlsx(output, HistoricalQuery())
    assert count == 4
    with ZipFile(output) as archive:
        visible_names = [name for name, state in _workbook_sheets(archive) if state != "hidden"]
        assert visible_names == ["ACC X", "TEMPERATURE", "Export Metadata"]
        acc_x = _sheet_xml(archive, 1)
        assert len(acc_x.findall(".//x:sheetData/x:row", _NS)) == 3
        metadata_sheet = _sheet_xml(archive, 5)
        metadata_rows = metadata_sheet.findall(".//x:sheetData/x:row", _NS)
        assert len(metadata_rows) == 5  # header + one metadata row per device/metric
        metadata_xml = ET.tostring(metadata_sheet, encoding="unicode")
        assert "mqtt_topic" in metadata_xml
        assert "factory/sensor-01" in metadata_xml
        assert "sensor-a" in metadata_xml and "sensor-b" in metadata_xml
        # The metric worksheet is deliberately compact: eight useful columns,
        # with transport metadata stored once in Export Metadata.
        assert "sparkplug_sequence" in ET.tostring(acc_x, encoding="unicode")


def test_export_progress_identifies_channel_and_final_row_count(tmp_path: Path) -> None:
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    repository.write_batch([_point(1, "ACC/PITCH", 1.0), _point(2, "ACC/ROLL", 2.0)])
    service = TelemetryQueryService(repository)
    query = HistoricalQuery(device_id="sensor-01")
    for extension, writer in (("csv", service.export_csv), ("xlsx", service.export_xlsx)):
        events: list[tuple[str, str, str, int]] = []

        def progress(stage: str, device: str, metric: str, rows: int) -> None:
            events.append((stage, device, metric, rows))

        assert writer(tmp_path / f"export.{extension}", query, progress=progress) == 2
        assert events[0] == ("rows", "sensor-01", "ACC/PITCH", 1)
        assert events[-1] == ("finalize", "", "", 2)

def test_split_excel_preserves_every_timestamp_across_workbooks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("kai_bridge_inspection.telemetry.query_service._EXCEL_ARCHIVE_PART_ROWS", 2)
    repository = SQLiteTelemetryRepository(tmp_path / "telemetry.db")
    timestamps = [1_795_000_000_000_000_001 + index for index in range(5)]
    repository.write_batch([_point(timestamp, "ACC/X", i) for i, timestamp in enumerate(timestamps)])
    path = tmp_path / "data.zip"
    query = HistoricalQuery(device_id="sensor-01")
    service = TelemetryQueryService(repository)
    assert service.export_xlsx_archive(path, query) == len(timestamps)

    actual = []
    with ZipFile(path) as archive:
        assert archive.namelist() == [f"telemetry-{i:03}.xlsx" for i in range(1, 4)]
        for name in archive.namelist():
            with ZipFile(BytesIO(archive.read(name))) as workbook:
                assert workbook.testzip() is None
                cells = _sheet_xml(workbook, 1).findall(".//x:c", _NS)
                actual.extend(
                    int(cell.findtext("x:is/x:t", namespaces=_NS) or "0")
                    for cell in cells if cell.get("r") in {"B2", "B3"}
                )
    assert actual == timestamps

    stop = Event()

    def cancel_after_first_workbook(stage: str, _device: str, _metric: str, rows: int) -> None:
        if stage == "finalize" and rows > 2:
            stop.set()

    saved = path.read_bytes()
    with pytest.raises(CancelledError):
        service.export_xlsx_archive(path, query, stop, cancel_after_first_workbook)
    assert path.read_bytes() == saved
