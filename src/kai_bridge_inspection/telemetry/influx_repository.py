"""InfluxDB 2.x telemetry storage for the desktop."""

from __future__ import annotations

import csv
import io
import json
from base64 import b64decode, b64encode
from collections.abc import Callable, Generator, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import fields, replace
from functools import lru_cache
from gzip import compress
from hashlib import sha256
from http.client import HTTPConnection, HTTPException, HTTPResponse, HTTPSConnection
from threading import Event
from time import monotonic
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

from kai_bridge_inspection.domain.errors import ConfigurationError, TelemetryStorageError
from kai_bridge_inspection.domain.models import HistoricalQuery, TelemetryPage, TelemetryPoint
from kai_bridge_inspection.settings.influx import INFLUX_SETUP_REQUIRED, InfluxConnection
from kai_bridge_inspection.telemetry.history_range import HistoryPreview

_MEASUREMENT = "seam_telemetry_v1"
_MAX_TIMESTAMP_NS = 2**63 - 2
_POINT_FIELDS = tuple(field.name for field in fields(TelemetryPoint))
_IMPORT_BODY_LIMIT = 8 * 1024 * 1024
_POINT_JSON = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _flux_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False).replace("${", r"\${")


@lru_cache(maxsize=512)
def _tag(value: str) -> str:
    return value.replace("\\", "\\\\").replace(" ", "\\ ").replace(",", "\\,").replace("=", "\\=")


@lru_cache(maxsize=512)
def _tag_digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


class InfluxQueryTimeout(TelemetryStorageError):
    """InfluxDB stopped responding to a history read."""


class _InfluxConnectionLost(TelemetryStorageError):
    """The peer closed a connection during an HTTP operation."""


# Timestamp and storage order precede the value and receipt time.
_HistoryReading = tuple[int, str, str, float, int]


class InfluxTelemetryRepository:
    """Store source time in the index and preserve original scalar types in the row."""

    def __init__(self, connection: InfluxConnection | None = None) -> None:
        # The desktop accepts 4 MiB envelopes; escaped JSON can expand in storage.
        csv.field_size_limit(max(csv.field_size_limit(), 32 * 1024 * 1024))
        self._config = connection if connection is not None else InfluxConnection.from_environment()

    @property
    def configured(self) -> bool:
        return self._config is not None

    def uses_connection(self, connection: InfluxConnection) -> bool:
        return self._config == connection

    def configure_initial_connection(self, connection: InfluxConnection) -> None:
        if self._config is not None:
            raise RuntimeError("An active InfluxDB connection is already configured.")
        self._config = connection

    @property
    def _connection(self) -> InfluxConnection:
        if self._config is None:
            raise ConfigurationError(INFLUX_SETUP_REQUIRED)
        return self._config

    def test_connection(self) -> None:
        """Check that the organization and token can read the named bucket."""
        script = f"from(bucket: {_flux_string(self._connection.bucket)}) |> range(start: -1m) |> limit(n: 1)"
        with closing(self._rows(script, timeout=8)) as rows:
            for _ in rows:
                pass

    def _new_http_connection(self, timeout: float) -> HTTPConnection:
        address = urlsplit(self._connection.url)
        connection_type = HTTPSConnection if address.scheme == "https" else HTTPConnection
        return connection_type(address.hostname or "", address.port, timeout=min(5, timeout))

    @contextmanager
    def _post(
        self, path: str, parameters: dict[str, str], body: bytes,
        content_type: str, accept: str, *, timeout: float = 30, compressed: bool = False,
        transport: HTTPConnection | None = None,
    ) -> Iterator[HTTPResponse]:
        config = self._connection
        config.validate()
        address = urlsplit(config.url)
        connection = transport if transport is not None else self._new_http_connection(timeout)
        headers = {"Authorization": f"Token {config.token}", "Content-Type": content_type, "Accept": accept}
        if compressed:
            headers["Content-Encoding"] = "gzip"
        operation = "query" if path == "/api/v2/query" else "write"
        try:
            if connection.sock is None:
                connection.connect()
            if connection.sock is not None:
                connection.sock.settimeout(timeout)
            connection.request("POST", f"{address.path.rstrip('/')}{path}?{urlencode(parameters)}", body, headers)
            with connection.getresponse() as response:
                if not 200 <= response.status < 300:
                    raise TelemetryStorageError(f"InfluxDB {operation} returned HTTP {response.status}.")
                yield response
        except TimeoutError:
            if path == "/api/v2/query":
                raise InfluxQueryTimeout("InfluxDB query timed out.") from None
            raise TelemetryStorageError("InfluxDB write timed out.") from None
        except (ConnectionResetError, BrokenPipeError):
            connection.close()
            raise _InfluxConnectionLost(f"InfluxDB {operation} connection failed.") from None
        except (OSError, HTTPException):
            raise TelemetryStorageError(f"InfluxDB {operation} connection failed.") from None
        finally:
            if transport is None:
                connection.close()

    @staticmethod
    def _line(point: TelemetryPoint, batch_id: str, occurrence: int) -> str:
        payload = {name: getattr(point, name) for name in _POINT_FIELDS}
        if not isinstance(point.tags, dict):
            payload["tags"] = dict(point.tags)
        if isinstance(point.value, bytes):
            payload["value"] = {"base64": b64encode(point.value).decode("ascii")}
        field = "numeric" if type(point.value) in (int, float) else "scalar"
        # The JSON encoder already escapes control characters. Line protocol
        # string fields require escaping the remaining quotes and backslashes.
        encoded = _POINT_JSON.encode(payload).replace("\\", "\\\\").replace('"', r'\"')
        tags = (
            f"batch={batch_id},device={_tag(point.device_id)},metric={_tag(point.metric_name)},"
            f"occurrence={occurrence:08d},protocol={_tag_digest(point.protocol)},"
            f"topic={_tag_digest(point.mqtt_topic)}"
        )
        return f'{_MEASUREMENT},{tags} {field}="{encoded}" {point.timestamp_ns}'

    def write_batch(self, points: Sequence[TelemetryPoint], *, batch_id: str | None = None) -> int:
        if not points:
            return 0
        self._write_body(self._encode_batch(points, batch_id or uuid4().hex))
        return len(points)

    def write_legacy_batches(
        self, batches: Iterable[tuple[str, Sequence[TelemetryPoint]]],
        acknowledged: Callable[[int], None],
    ) -> None:
        """Prepare the next body while a single writer sends the previous one."""
        self._connection.validate()
        with (
            closing(self._new_http_connection(30)) as transport,
            ThreadPoolExecutor(max_workers=1, thread_name_prefix="seam-influx-write") as writer,
        ):
            pending: Future[None] | None = None
            pending_count = 0

            def finish_pending() -> None:
                nonlocal pending
                if pending is not None:
                    job, pending = pending, None
                    job.result()
                    acknowledged(pending_count)

            try:
                for body, count in self._legacy_bodies(batches):
                    finish_pending()
                    pending = writer.submit(self._write_legacy_body, body, transport)
                    pending_count = count
            finally:
                # Count any request already sent even if preparing the next
                # body failed or the user cancelled the import.
                finish_pending()

    def _legacy_bodies(
        self, batches: Iterable[tuple[str, Sequence[TelemetryPoint]]],
    ) -> Iterator[tuple[bytes, int]]:
        bodies: list[bytes] = []
        size = count = 0
        for batch_id, points in batches:
            body = self._encode_batch(points, batch_id)
            if bodies and (len(bodies) >= 5 or size + len(body) + 1 > _IMPORT_BODY_LIMIT):
                yield b"\n".join(bodies), count
                bodies.clear()
                size = count = 0
            bodies.append(body)
            size += len(body) + 1
            count += len(points)
        if bodies:
            yield b"\n".join(bodies), count

    def _write_legacy_body(self, body: bytes, transport: HTTPConnection) -> None:
        try:
            self._write_body(body, compressed=True, transport=transport)
        except _InfluxConnectionLost:
            # The same body carries the same point identities, so it is safe
            # to resend once when the peer closes an idle/reused connection.
            self._write_body(body, compressed=True, transport=transport)

    def _encode_batch(self, points: Sequence[TelemetryPoint], batch_id: str) -> bytes:
        occurrences: dict[tuple[str, str, int], int] = {}
        lines = []
        for point in points:
            if not 0 < point.timestamp_ns <= _MAX_TIMESTAMP_NS:
                raise TelemetryStorageError("Telemetry timestamp is outside the InfluxDB range.")
            key = (point.device_id, point.metric_name, point.timestamp_ns)
            occurrence = occurrences.get(key, 0)
            occurrences[key] = occurrence + 1
            lines.append(self._line(point, batch_id, occurrence))
        return "\n".join(lines).encode()

    def _write_body(
        self, body: bytes, *, compressed: bool = False, transport: HTTPConnection | None = None,
    ) -> None:
        with self._post(
            "/api/v2/write", {"org": self._connection.org, "bucket": self._connection.bucket, "precision": "ns"},
            compress(body, compresslevel=1) if compressed else body,
            "text/plain; charset=utf-8", "application/json", compressed=compressed, transport=transport,
        ) as response:
            response.read()

    def _source(
        self, query: HistoricalQuery, *, numeric: bool = False, metrics: Sequence[str] = (),
    ) -> str:
        start = query.start_timestamp_ns or 0
        stop = min(query.end_timestamp_ns or _MAX_TIMESTAMP_NS, _MAX_TIMESTAMP_NS) + 1
        if start >= stop:
            start = stop - 1
            predicate = "false"
        else:
            filters = [f'r._measurement == "{_MEASUREMENT}"']
            if numeric:
                filters.append('r._field == "numeric"')
            for column, value in (("device", query.device_id), ("metric", query.metric_name)):
                if value:
                    filters.append(f"r.{column} == {_flux_string(value)}")
            for column, value in (("topic", query.mqtt_topic), ("protocol", query.protocol)):
                if value:
                    filters.append(f'r.{column} == "{_tag_digest(value)}"')
            if metrics:
                names = " or ".join(f"r.metric == {_flux_string(metric)}" for metric in metrics)
                filters.append(f"({names})")
            predicate = " and ".join(filters)
        return (
            f"from(bucket: {_flux_string(self._connection.bucket)})"
            f" |> range(start: time(v: {start}), stop: time(v: {stop}))"
            f" |> filter(fn: (r) => {predicate})"
        )

    def _rows(self, script: str, *, timeout: float = 30) -> Generator[dict[str, str], None, None]:
        body = json.dumps({"query": script, "dialect": {"annotations": []}}).encode()
        with (
            self._post(
                "/api/v2/query", {"org": self._connection.org}, body, "application/json", "text/csv", timeout=timeout,
            ) as response,
            io.TextIOWrapper(response, encoding="utf-8", newline="") as stream,
        ):
            header: list[str] = []
            for row in csv.reader(stream):
                if not row:
                    header = []
                elif row[0].startswith("#"):
                    continue
                elif not header:
                    header = row
                else:
                    record = dict(zip(header, row, strict=True))
                    if record.get("error"):
                        raise TelemetryStorageError("InfluxDB failed while returning query results.")
                    yield record

    @staticmethod
    def _point(row: dict[str, str]) -> TelemetryPoint:
        payload = json.loads(row["_value"])
        value = payload["value"]
        if isinstance(value, dict):
            payload["value"] = b64decode(value["base64"])
        return TelemetryPoint(**payload)

    def _ordered(self, query: HistoricalQuery, *, numeric: bool = False, by_metric: bool = False) -> str:
        columns = '"metric", "_time", "batch", "occurrence"' if by_metric else '"_time", "batch", "occurrence"'
        return self._source(query, numeric=numeric) + f" |> group() |> sort(columns: [{columns}])"

    def iter_points(self, query: HistoricalQuery) -> Iterator[TelemetryPoint]:
        with closing(self._rows(self._ordered(query))) as rows:
            for row in rows:
                yield self._point(row)

    def query(self, query: HistoricalQuery) -> TelemetryPage:
        limit = max(1, min(50_000, query.limit))
        offset = max(0, query.offset)
        total = sum(self.export_metric_counts(query).values())
        script = self._ordered(query) + f" |> limit(n: {limit}, offset: {offset})"
        with closing(self._rows(script)) as rows:
            points = [self._point(row) for row in rows]
        max_points = max(1, min(query.max_points, limit))
        if len(points) > max_points:
            points = [points[index * len(points) // max_points] for index in range(max_points)]
        return TelemetryPage(points, total, limit, offset)

    def export_metric_counts(self, query: HistoricalQuery) -> dict[str, int]:
        script = self._source(query) + ' |> group(columns: ["metric"]) |> count()'
        return {row["metric"]: int(row["_value"]) for row in self._rows(script)}

    def iter_export_rows(
        self, query: HistoricalQuery, *, group_by_metric: bool = False,
    ) -> Iterator[tuple[object, ...]]:
        with closing(self._rows(self._ordered(query, by_metric=group_by_metric))) as rows:
            for row in rows:
                point = self._point(row)
                yield (
                    point.timestamp_ns, point.received_timestamp_ns, point.device_id, point.metric_name,
                    point.value, point.unit or "", point.quality or "", point.mqtt_topic, point.mqtt_qos,
                    point.mqtt_retain, point.protocol, point.sparkplug_group_id or "",
                    point.sparkplug_edge_node_id or "", point.sparkplug_device_id or "",
                    point.sparkplug_metric_alias if point.sparkplug_metric_alias is not None else "",
                    point.sparkplug_sequence if point.sparkplug_sequence is not None else "",
                )

    def latest_values(
        self, device_id: str, limit: int = 200, *,
        metrics: Sequence[str] = (), start_timestamp_ns: int = 0, timeout: int = 30,
    ) -> Sequence[TelemetryPoint]:
        source = self._source(HistoricalQuery(device_id=device_id, start_timestamp_ns=start_timestamp_ns))
        if metrics:
            predicates = " or ".join(f"r.metric == {_flux_string(metric)}" for metric in metrics)
            source += f" |> filter(fn: (r) => {predicates})"
        script = source + (
            ' |> last() |> group(columns: ["metric"])'
            ' |> sort(columns: ["_time", "batch", "occurrence"], desc: true) |> limit(n: 1)'
            ' |> group() |> sort(columns: ["_time"], desc: true)'
            f" |> limit(n: {max(1, limit)})"
        )
        return [self._point(row) for row in self._rows(script, timeout=timeout)]

    def list_devices(self) -> Sequence[str]:
        script = self._source(HistoricalQuery()) + ' |> group() |> distinct(column: "device")'
        return sorted(row["_value"] for row in self._rows(script))

    def list_metrics(self, device_id: str) -> Sequence[str]:
        script = self._source(HistoricalQuery(device_id=device_id), numeric=True)
        return sorted(row["_value"] for row in self._rows(
            script + ' |> first() |> keep(columns: ["metric"]) |> group() |> distinct(column: "metric")'
        ))

    def purge_before(self, timestamp_ns: int) -> int:
        raise ConfigurationError("Manage telemetry retention through the InfluxDB bucket.")

    def close(self) -> None:
        # Each operation owns its HTTP connection and closes it on exit.
        pass

    def read_history_selection(
        self, query: HistoricalQuery, cancel: Event | None = None,
    ) -> list[tuple[int, float]] | None:
        return self.read_history_selection_group(
            query, (query.metric_name or "",), cancel,
        ).get(query.metric_name or "", [])

    def read_history_selection_group(
        self, query: HistoricalQuery, metrics: Sequence[str], cancel: Event | None = None,
    ) -> dict[str, list[tuple[int, float]] | None]:
        """Return complete readings for small selections and None for metrics to sample."""
        results: dict[str, list[tuple[int, float]] | None] = {}
        pending = list(dict.fromkeys(metrics))
        unscoped = pending == [""]
        deadline = monotonic() + 3
        while pending:
            if cancel is not None and cancel.is_set():
                raise CancelledError
            source = self._source(query, numeric=True, metrics=() if unscoped else pending)
            script = source + (
                f' |> limit(n: {query.max_points + 1})'
                ' |> keep(columns: ["metric", "batch", "occurrence", "_value"])'
            )
            values: dict[str, list[tuple[int, str, str, float]]] = {metric: [] for metric in pending}
            try:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise InfluxQueryTimeout("Selection probe timed out.")
                with closing(self._rows(script, timeout=remaining)) as rows:
                    for row in rows:
                        if cancel is not None and cancel.is_set():
                            raise CancelledError
                        if monotonic() >= deadline:
                            raise InfluxQueryTimeout("Selection probe timed out.")
                        metric = "" if unscoped else row["metric"]
                        bucket = values[metric]
                        if len(bucket) >= query.max_points:
                            # Closing the stream skips the rest of this dense
                            # metric. Retry the other metrics without it.
                            results[metric] = None
                            pending.remove(metric)
                            break
                        payload = json.loads(row["_value"])
                        bucket.append((
                            payload["timestamp_ns"], row["batch"], row["occurrence"], float(payload["value"]),
                        ))
                    else:
                        for metric, readings in values.items():
                            results[metric] = [(stamp, value) for stamp, _, _, value in sorted(readings)]
                        return results
            except InfluxQueryTimeout:
                # A slow exact probe should not exhaust the chart's query budget.
                results.update(dict.fromkeys(pending))
                return results
        return results

    def sample_history(
        self, query: HistoricalQuery, cancel: Event | None = None,
        progress: Callable[[int], None] | None = None,
        gaps: list[tuple[int, int]] | None = None,
        outage_threshold_seconds: float = 15.0,
    ) -> list[tuple[int, float]]:
        metrics = (query.metric_name,) if query.metric_name else ()
        thresholds = {metric: outage_threshold_seconds for metric in metrics} if gaps is not None else {}
        previews = self.sample_history_group(query, metrics, thresholds, cancel, progress)
        if not previews:
            return []
        if query.metric_name:
            preview = previews.get(query.metric_name)
            if preview is None:
                return []
            if gaps is not None:
                gaps.extend(preview.gaps)
            return preview.points
        # Unscoped consumers receive a bounded timeline in timestamp order.
        points = sorted(point for series in previews.values() for point in series.points)
        return points[:max(1, query.max_points)]

    def sample_history_group(
        self, query: HistoricalQuery, metrics: Sequence[str],
        outage_thresholds: Mapping[str, float], cancel: Event | None = None,
        progress: Callable[[int], None] | None = None,
    ) -> dict[str, HistoryPreview]:
        if cancel is not None and cancel.is_set():
            raise CancelledError
        start, end = query.start_timestamp_ns, query.end_timestamp_ns
        source = self._source(query, numeric=True, metrics=metrics)
        if not start or not end:
            # Open-ended ranges need actual boundaries before sizing chart windows.
            first = f'{source} |> first() |> keep(columns: ["_time"]) |> group() |> sort(columns: ["_time"]) |> limit(n: 1)'
            last = f'{source} |> last() |> keep(columns: ["_time"]) |> group() |> sort(columns: ["_time"], desc: true) |> limit(n: 1)'
            script = (
                f'union(tables: [{first}, {last}]) |> group() |> sort(columns: ["_time"])'
                ' |> map(fn: (r) => ({stamp: int(v: r._time)}))'
            )
            bounds = [int(row["stamp"]) for row in self._rows(script)]
            if not bounds:
                return {}
            start, end = start or bounds[0], end or bounds[-1]
            query = replace(query, start_timestamp_ns=start, end_timestamp_ns=end)
        if cancel is not None and cancel.is_set():
            raise CancelledError
        if start > end:
            return {}
        # Leave room for a partial window and the last exact source timestamp.
        chart_width = max(1, (end - start) // max(1, query.max_points - 2) + 1)
        thresholds_ns = {
            metric: max(1, int(seconds * 1_000_000_000))
            for metric, seconds in outage_thresholds.items() if seconds > 0
        }
        shortest = min(thresholds_ns.values(), default=chart_width + 1)
        # Shorter windows preserve gap detection. Use a divisor of the chart
        # width so each chart boundary is also an aggregation boundary.
        width = min(chart_width, max(1, shortest - 1))
        chart_width = ((chart_width + width - 1) // width) * width
        series = self._history_windows(query, metrics, width, cancel, exact_gaps=False)
        if progress is not None:
            progress(70)
        results = {}
        gap_ranges: dict[str, tuple[int, int]] = {}
        for metric, windows in series.items():
            chart: list[tuple[int, float]] = []
            threshold = thresholds_ns.get(metric)
            previous: _HistoryReading | None = None
            newest: _HistoryReading | None = None
            chart_bin = -1
            for _, (first_point, last_point) in sorted(windows.items()):
                current = first_point[0] // chart_width
                if current != chart_bin:
                    chart.append((first_point[0], first_point[3]))
                    chart_bin = current
                if threshold is not None and previous is not None and first_point[0] - previous[0] >= threshold:
                    earliest = gap_ranges.get(metric, (previous[0], 0))[0]
                    gap_ranges[metric] = (earliest, first_point[0])
                previous = first_point
                for reading in (first_point, last_point):
                    if newest is None or (reading[4], reading[0]) > (newest[4], newest[0]):
                        newest = reading
            assert newest is not None
            if chart[-1][0] < last_point[0]:
                chart.append((last_point[0], last_point[3]))
            if query.max_points <= 2:
                chart = chart[:1] if query.max_points <= 1 else [chart[0], chart[-1]][:len(chart)]
            results[metric] = HistoryPreview(chart, [], (newest[0], newest[4]))
        if gap_ranges:
            start = min(bounds[0] for bounds in gap_ranges.values())
            end = max(bounds[1] for bounds in gap_ranges.values())
            bounded = replace(query, start_timestamp_ns=start, end_timestamp_ns=end)
            edges = self._history_windows(bounded, tuple(gap_ranges), width, cancel, exact_gaps=True)
            for metric, windows in edges.items():
                previous = None
                for _, (first_point, last_point) in sorted(windows.items()):
                    if previous is not None and first_point[0] - previous[0] >= thresholds_ns[metric]:
                        results[metric].gaps.append((previous[0], first_point[0]))
                        if len(results[metric].gaps) >= query.max_points:
                            break
                    previous = last_point
        if progress is not None:
            progress(90)
        return results

    def _history_windows(
        self, query: HistoricalQuery, metrics: Sequence[str], width: int,
        cancel: Event | None, *, exact_gaps: bool, splits_remaining: int = 1,
    ) -> dict[str, dict[int, tuple[_HistoryReading, _HistoryReading]]]:
        source = self._source(query, numeric=True, metrics=metrics)
        try:
            return self._history_window_edges(source, width, cancel, exact_gaps=exact_gaps)
        except InfluxQueryTimeout:
            first = query.start_timestamp_ns // width
            last = query.end_timestamp_ns // width
            if not splits_remaining or first >= last:
                raise
            # Keep global bin alignment and the inclusive endpoints intact.
            split = (first + (last - first + 1) // 2) * width
            left = self._history_windows(
                replace(query, end_timestamp_ns=split - 1), metrics, width, cancel,
                exact_gaps=exact_gaps, splits_remaining=splits_remaining - 1,
            )
            right = self._history_windows(
                replace(query, start_timestamp_ns=split), metrics, width, cancel,
                exact_gaps=exact_gaps, splits_remaining=splits_remaining - 1,
            )
            for metric, windows in right.items():
                left.setdefault(metric, {}).update(windows)
            return left

    def _history_window_edges(
        self, source: str, width: int, cancel: Event | None, *, exact_gaps: bool,
    ) -> dict[str, dict[int, tuple[_HistoryReading, _HistoryReading]]]:
        if cancel is not None and cancel.is_set():
            raise CancelledError
        first_query = f'{source} |> aggregateWindow(every: duration(v: {width}), fn: first, createEmpty: false)'
        if exact_gaps:
            last_query = f'{source} |> aggregateWindow(every: duration(v: {width}), fn: last, createEmpty: false)'
        else:
            # Selections without a possible outage need only the final reading
            # per metric in addition to the first reading in each chart window.
            last_query = (
                f'{source} |> last() |> group(columns: ["metric"])'
                ' |> sort(columns: ["_time", "batch", "occurrence"], desc: true) |> limit(n: 1)'
                ' |> group(columns: ["metric", "batch", "occurrence"])'
            )
        keep = ' |> keep(columns: ["metric", "batch", "occurrence", "_value"])'
        script = f'union(tables: [{first_query}{keep}, {last_query}{keep}])'
        windows: dict[str, dict[int, tuple[_HistoryReading, _HistoryReading]]] = {}
        with closing(self._rows(script)) as rows:
            for row in rows:
                if cancel is not None and cancel.is_set():
                    raise CancelledError
                payload = json.loads(row["_value"])
                reading: _HistoryReading = (
                    payload["timestamp_ns"], row["batch"], row["occurrence"],
                    float(payload["value"]), payload["received_timestamp_ns"],
                )
                series = windows.setdefault(row["metric"], {})
                bucket = reading[0] // width
                first, last = series.get(bucket, (reading, reading))
                series[bucket] = min(first, reading), max(last, reading)
        return windows
