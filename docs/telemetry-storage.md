# Telemetry storage

`telemetry.db` stores only normalized `kai.telemetry.v1` points received from Node-RED. The desktop never stores raw MQTT packets or Sparkplug protobuf payloads.

SQLite runs in WAL mode with `synchronous=NORMAL`, a busy timeout, explicit batch transactions, and operation-scoped connections. The `telemetry_points` table preserves source and receive timestamps in UTC nanoseconds, device and metric identity, typed scalar values, units, quality, JSON tags, source-topic metadata, and Sparkplug identity fields retained by the canonical Node-RED envelope.

The active write path is:

```text
Node-RED WebSocket → JSON validation → bounded TelemetryBatchWriter → telemetry.db
```

The writer batches up to 1,000 points or approximately 350 ms. A bounded queue prevents unbounded memory growth; under sustained overload, the newest incoming batch is rejected and the desktop surfaces an error. QML receives a batch only after the SQLite transaction succeeds.

Primary indexes support device/metric history, retention ranges, source-topic diagnostics, protocol filtering, and Sparkplug entity lookup. Historical queries are parameterized, paginated, capped, and downsampled before chart rendering.

For NemoSense historical charts, dense numeric series use a device/metric/time-indexed
streaming cursor. The repository seeks the first and last matching timestamps, then scans
the selected range once in bounded batches while retaining at most the configured chart
point limit. Outage detection is performed against adjacent stored timestamps during that
same scan. This avoids issuing one indexed lookup per chart bucket for high-rate
accelerometer channels. BeanDevice and Custom continue using the existing indexed bucket
sampling path.

Retention deletes points older than the configured period and performs a passive WAL checkpoint. For a consistent backup, use SQLite's online backup mechanism or close the desktop application first; copying only the main database file while WAL is active may omit recent committed data.

InfluxDB remains an optional future backend for sustained high event rates, remote multi-client access, long retention, or server-side aggregation. The v5 application requires only local SQLite.


## Excel export

Excel export uses XlsxWriter's constant-memory workbook mode and a projected SQLite cursor
that reads only the fields needed by the export. The query is streamed in bounded
batches; it does not build a list of `TelemetryPoint` objects or hold all worksheet
cells in memory. For sensor-specific exports, rows are ordered by metric and then
timestamp so each metric worksheet is written in chronological order and SQLite can
use the device/metric/time index.

Each metric receives its own visible worksheet. To reduce CPU time and workbook
size for high-volume BeanAir and Custom streams, parameter worksheets contain only
the time-series fields needed for analysis: local time, source/receive timestamps,
device ID, value, unit, quality, and per-point Sparkplug sequence. Repeated transport
metadata (protocol, MQTT topic/QoS/retain, Sparkplug group/edge/device identity, and
metric alias) is written once per unique device/metric metadata combination in a
separate `Export Metadata` worksheet. The CSV export remains the full-fidelity
row-oriented export with all source columns.

Numeric parameter worksheets receive an embedded Excel scatter chart. Chart data is
stored in hidden helper worksheets and reduced to at most approximately 2,000
min/max-preserving points per metric worksheet; this affects only the chart, never
the exported raw readings. Non-numeric parameters receive a worksheet without a
chart. If a metric exceeds Excel's row limit, it continues on numbered worksheets.
The exporter uses tuple-based SQLite cursor rows, bounded fetch batches, index-aware
ordering, compact row writes, and native Excel date serials to reduce per-record
Python and XML-generation overhead.

The CSV format remains a single chronological table and retains its existing columns.
Excel files are staged beside the destination and atomically moved into place only
after the workbook has been completed and cancellation has been checked.
