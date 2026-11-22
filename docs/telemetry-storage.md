# Telemetry storage

`telemetry.db` stores only normalized `kai.telemetry.v1` points received from Node-RED. The desktop never stores raw MQTT packets or Sparkplug protobuf payloads.

SQLite runs in WAL mode with `synchronous=NORMAL`, a busy timeout, explicit batch transactions, and operation-scoped connections. The `telemetry_points` table preserves source and receive timestamps in UTC nanoseconds, device and metric identity, typed scalar values, units, quality, JSON tags, source-topic metadata, and Sparkplug identity fields retained by the canonical Node-RED envelope.

The active write path is:

```text
Node-RED WebSocket → JSON validation → bounded TelemetryBatchWriter → telemetry.db
```

The writer batches up to 1,000 points or approximately 350 ms. A bounded queue prevents unbounded memory growth; under sustained overload, the newest incoming batch is rejected and the desktop surfaces an error. After a successful commit, the desktop sends at most 1,000 readings to the live widgets, sharing that budget across device/metric channels. Every committed point remains available to history and export.

Primary indexes support device/metric history, retention ranges, source-topic diagnostics, protocol filtering, and Sparkplug entity lookup. Historical queries are parameterized, paginated, capped, and downsampled before chart rendering.

NemoSense, BeanDevice, and Custom history charts use indexed timestamp seeks
to select the first stored reading in each chart bucket. NemoSense no longer
scans every raw reading in the requested interval. The sampler checks for
outages between widely spaced chart points with bounded index seeks. It uses
stored timestamps to identify gaps that fall inside a chart bucket and
preserves the profile-specific outage thresholds.

Relative history ranges end at workstation time. For NemoSense, if the most
recent clock sample differs from its recorded receipt time by at least one
minute, the history chart applies a common offset and labels the result
**Estimated local time (aligned to receipt)**. This preserves sample spacing
but cannot distinguish clock skew from transport backlog or account for clock
changes earlier in the recording. The database and exports retain the original
source and receipt timestamps. The chart uses the same offset when querying a
selection and when resolving the visible export range.

Select mode queries the dragged interval with an indexed,
inclusive timestamp lookup. It uses every stored numeric reading when a series has
up to 2,000 points, including duplicate timestamps. Dense selections reload only the
selected interval and indicate that chart sampling still applies. Reset restores
the previous overview.

Retention deletes points older than the configured period and performs a passive WAL checkpoint. For a consistent backup, use SQLite's online backup mechanism or close the desktop application first; copying only the main database file while WAL is active may omit recent committed data.

InfluxDB remains an optional future backend for sustained high event rates, remote multi-client access, long retention, or server-side aggregation. The v5 application requires only local SQLite.


## History export

**Split Excel workbooks (.zip)** writes at most 200,000 readings per workbook
and packages the numbered files into a single ZIP. Extract the ZIP and open one
workbook at a time. Parts use the same metric worksheet, timestamp, and chart
format as a single Excel export. All parts are generated from one streamed read
snapshot, and cancellation leaves an existing destination intact. Splitting
reduces how much Excel needs to load per workbook. The archive still holds the
full recording.

Excel export uses XlsxWriter's constant-memory workbook mode and a projected SQLite cursor
that reads only the fields needed by the export. The query is streamed in bounded
batches; it does not build a list of `TelemetryPoint` objects or hold all worksheet
cells in memory. For sensor-specific exports, rows are ordered by metric and then
timestamp so each metric worksheet is written in chronological order and SQLite can
seek to the requested bounds in the device/metric/time index for each metric.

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

### Export performance

On a synthetic SQLite database with 752,000 readings, including three 250 Hz
acceleration axes and two 1 Hz inclination channels, a one-minute range returned
45,125 rows. CSV took roughly 0.3–0.8 seconds and Excel roughly 2.2–2.4 seconds in
local runs. The workbook pays for worksheet XML, charts, and ZIP packaging.
Per-metric timestamp seeks avoid reading unrelated history when opening a
sensor-specific export cursor. Exact timestamp text and all matching rows are
preserved. Benchmark on a representative recording before estimating an hour's
export time.

## Lossless storage options

Measure `telemetry.db` and `telemetry.db-wal` separately. Use the
[SQLite DBSTAT virtual table](https://www.sqlite.org/dbstat.html) to attribute
database pages, and check for long-lived readers if the WAL stays large. In the
synthetic test, five indexes accounted for about 57% of a 219 MB database.
[SQLite WAL documentation](https://www.sqlite.org/wal.html) explains how readers
can delay checkpoints.

For archived recordings, use a consistent [SQLite backup](https://www.sqlite.org/backup.html)
and compress the snapshot with [Zstandard](https://facebook.github.io/zstd/).
At level 3, the synthetic snapshot compressed from 218,894,336 bytes to
23,385,906 bytes (9.36×). Decompressing it produced the same SHA-256 as the
snapshot, preserving every stored timestamp, value, and metadata field.

To reduce the active database footprint, prototype versioned, time-indexed blocks
for X/Y/Z and pitch/roll. Store repeated metadata once per block or in a shared
lookup table. Encode the exact source and receipt timestamps as integer deltas,
preserve duplicate ordering and reading types, and compress the original
floating-point bits with Zstandard. History and export would seek overlapping
blocks and decode only those blocks. Validate bitwise round-trips and benchmark
ingest and export on actual sensor data before migrating existing databases.
The archive test did not compress the live SQLite store.
