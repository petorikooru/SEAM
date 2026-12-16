# Telemetry storage

The desktop writes validated `kai.telemetry.v1` readings to an InfluxDB 2.x
bucket. Local SQLite still stores the application and sensor catalogue.
Node-RED owns MQTT and Sparkplug B processing.

## Setup

Create a bucket with the desired retention and create a token with read and
write permission for that bucket. The first-run wizard guides fresh profiles through Node-RED and InfluxDB.
Enter the connection directly in **Settings → Database Configuration** or
in the InfluxDB step of first setup. First setup links to the
[InfluxDB 2.x installation guide](https://docs.influxdata.com/influxdb/v2/install/).

1. Enter the server URL, organization, bucket, and API token.
2. **Test connection** checks that the token can read the bucket. This test
   sends no telemetry. The token also needs write permission for collection.
3. **Save** activates the initial connection. With background collection
   enabled, SEAM resumes collection. Restart SEAM to switch an active connection
   after saving changes.

SEAM stores the URL, organization, bucket and token in a local
`influx-connection.json` file in the per-user application directory. The file
uses owner-only permissions on Unix and the per-user directory permissions on
Windows. The token is stored in plaintext in that file and is masked in the
dialog. If you use `KAI_BRIDGE_DATA_DIR`, the file is stored there instead.
Keep that directory private. When changing the server, organization, or bucket,
provide a token for the new target.

For launches managed by scripts and for the legacy import command, supply these
variables. A complete set takes precedence over saved desktop settings.

| Variable | Value |
|---|---|
| `SEAM_INFLUX_URL` | Server URL, for example `http://127.0.0.1:8086` for local development |
| `SEAM_INFLUX_ORG` | InfluxDB organization |
| `SEAM_INFLUX_BUCKET` | Telemetry bucket name |
| `SEAM_INFLUX_TOKEN` | Bucket-scoped API token |

Use HTTPS when connecting over a network. Restart SEAM after changing the
environment variables. Configure retention on the bucket. You can dismiss
first setup and use the local catalogue while telemetry is unconfigured.

The writer sends up to 1,000 queued points per batch under typical load.
Large incoming envelopes can exceed that target. The measurement
`seam_telemetry_v1` indexes source UTC nanoseconds, device and metric. It stores
the original typed reading and metadata in a JSON field. Batch and occurrence
tags preserve readings that share a timestamp. Batch tags add series cardinality.
Measure cardinality and query latency for the intended ingest rate and retention.
Write failures raise a notification, and failed batches are not automatically
replayed. InfluxDB can report a partial write if the bucket rejects some points.

### Start a local InfluxDB server

In **Settings → Database Configuration**, click the play icon inside the
executable field to start InfluxDB. SEAM looks for `influxd` on PATH and in common installation folders. **Browse**
saves a machine-specific executable path, and **Use auto-detect** clears it.
The launcher checks whether a local service is already listening on the
default port, 8086. It starts the selected executable with its normal
configuration and writes startup output to `influxd.log` in the local app
data directory. The icon changes to a square while the process is running. Click it to stop
the process started by this SEAM session. Closing SEAM also stops the process started by this session after pending telemetry work is finished. A local instance started outside this SEAM session appears
as running in Settings and remains controlled by its original launcher.
Use **Test connection** in the connection form to verify that the server and
bucket are ready.

### Open the InfluxDB workspace

Select **InfluxDB** below **Node-RED** in the sidebar, or open it from the
dashboard connection card. The default local address is `127.0.0.1:8086`.
Press **Connect** to save the address and username and open the embedded
InfluxDB UI. **Sign in** uses the supplied username and password at that
endpoint. On Linux, the existing Secret Service keyring stores the web
password when `secret-tool` and an unlocked keyring are available. The InfluxDB
workspace login is separate from the API token used for telemetry.

## Transfer legacy SQLite recordings

1. Configure the destination InfluxDB bucket with enough retention to cover
   the recording’s oldest timestamp.
2. In **Settings → Setup and configuration**, choose **Import SQLite telemetry**
   and select the legacy `telemetry.db` or a compatible SQLite backup.
3. SEAM reads a consistent snapshot, including committed WAL data, and writes
   readings in gzip-compressed requests containing up to 5,000 readings
   under typical conditions. The importer prepares a batch while the previous
   one is sent on a reused HTTP connection. A dropped connection can replay
   the same request once. The original import identities let a retry use
   the same snapshot without creating duplicates. **Notifications** shows
   snapshot and checksum progress, acknowledged readings, throughput, and
   the final result. The selected SQLite file is opened read-only.
4. Verify timestamps, representative values, and units in History before
   retiring your backup. Retrying the same unchanged snapshot through the
   same UI targets the same records. Importing a different snapshot can
   repeat overlapping readings. Cancellation keeps acknowledged writes.

The command-line alternative is
`python tools/migrate_telemetry_to_influx.py /path/to/snapshot.db inspection-2026-01`.
Supply the four `SEAM_INFLUX_*` variables and reuse the same import ID and
snapshot when retrying that command.

## Portable configuration

Use **Export configuration** in **Settings → Setup and configuration** to
create a versioned JSON file. It contains display and collection preferences,
Node-RED connection settings, locations, sensor profiles, routes and units,
plus InfluxDB server, organization and bucket hints. Enter the API token
separately after import. Machine-specific paths, legacy MQTT credentials,
Node-RED flows, and telemetry are outside this file.

**Import configuration** applies preferences and merges the catalogue in one
transaction. Identical entries can be imported again. A differing existing
location or sensor with the same name, or an endpoint conflict, stops the
entire import. An active InfluxDB connection stays in use. Imported server
hints prefill setup for profiles without a connection.

## History

Preset ranges end at workstation time. A history overview requests all
selected axes together. InfluxDB returns the first reading per time window
and the final reading per metric. When the sampled spacing suggests an outage,
SEAM reuses the preview’s first readings and fetches only the last readings
for the suspected gap range in one bulk lookup. A timeout can trigger a split retry.
The chart breaks its trace across confirmed outages.
The graph keeps the original timestamps and a bounded number of points.
For a fixed range, SEAM sizes the windows directly from the selected times.
Only open-ended ranges need a separate lookup for the actual recording bounds.

NemoSense estimates clock alignment from recent committed readings already in
memory or from the chart results themselves. History makes no synchronous
clock lookup across the bucket before plotting. A prior estimate can align
subsequent ranges in the same session. For an archived clock offset that puts
every sample outside the selected range, open **All data** to establish the
estimate, then select a narrower interval. Database and export timestamps
retain the original source and receipt times.

Select mode first streams a short exact-read probe for the dragged time
range. A small series keeps every reading, including duplicate timestamps.
A series above 2,000 numeric readings, or one whose exact probe times out,
uses the grouped chart sampler. The probe stops reading a dense series
as soon as it crosses the point limit. A timed-out chart query retries
with two smaller, window-aligned ranges. If a selection still cannot be
loaded, the previous overview stays visible.

### Open a local SQLite archive

For older recordings you still have in SQLite, choose **Open SQLite archive…**
in the History dialog and select the original SEAM telemetry database or a
consistent SQLite backup with its indexes. SEAM reads the existing file in
read-only mode and remembers the selection on this workstation. The chart
shows the source name and opens with **All data** for the archive. You can
still set a custom range and drag to load exact readings from a smaller
selection. **Export All Parameters** uses the source displayed by the chart
when you open the export dialog. Choose **Close archive** to return to the
InfluxDB bucket, including readings collected after the archive was created.

SEAM opens the archive in place. If you need to copy a database that is
still in use, take a consistent SQLite backup so it includes committed
WAL data.

## History export

**Split Excel workbooks (.zip)** writes at most 200,000 readings per workbook
and packages the numbered files into a single ZIP. Extract the ZIP and open one
workbook at a time. Parts use the same metric worksheet, timestamp, and chart
format as a single Excel export. All parts are generated from one streamed read
snapshot, and cancellation leaves an existing destination intact. Splitting
reduces how much Excel needs to load per workbook. The archive still holds the
full recording.

Excel export uses XlsxWriter's constant-memory workbook mode and a streamed InfluxDB response
that reads only the fields needed by the export. The query is streamed in bounded
batches; it does not build a list of `TelemetryPoint` objects or hold all worksheet
cells in memory. For sensor-specific exports, rows are ordered by metric and then
timestamp so each metric worksheet is written in chronological order.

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
The exporter uses streamed rows, compact row writes, and native Excel date serials to reduce per-record
Python and XML-generation overhead.

The CSV format remains a single chronological table and retains its existing columns.
Excel files are staged beside the destination and atomically moved into place only
after the workbook has been completed and cancellation has been checked.

## Legacy archive

Keep consistent SQLite backups for rollback. To copy a database while its
writer is active, use SQLite’s online backup mechanism so the snapshot
includes committed WAL data.

### Diagnose slow InfluxDB history

Start SEAM from a terminal with profiling enabled. On Linux or macOS, run
`SEAM_INFLUX_HISTORY_DEBUG=1 seam`. In Windows PowerShell, run
`$env:SEAM_INFLUX_HISTORY_DEBUG = "1"` and then launch SEAM from that shell.
Reproduce one slow history load, then look for `Influx history` in
`desktop.log` in the app data folder. These entries are written even with
console debug logging disabled.

- `stage` identifies the bounds lookup, exact selection probe, preview
  windows, gap-edge lookup, or metric discovery. Multiple lines can belong
  to one history load. Discovery supplies the metric picker and uses a
  separate worker from chart requests.
- `headers_ms` and `first_row_ms` are elapsed times from the start of the HTTP
  request. `total_ms` includes response consumption and client processing.
  `rows` counts returned data rows, which may represent a sampled preview.
- `flux_ms` contains the durations reported by InfluxDB, including planning,
  queueing, and execution. A selection probe may close the stream as soon as
  it finds enough rows to switch to sampling. Such a probe has
  `status=closed_early` and may have no server timing summary.

The diagnostic logs omit credentials, server addresses, query text, and
telemetry values. Profiling adds overhead. Set the variable to `timing` for
client-side measurements without Flux profiling, or remove it and restart
to return to normal logging.

To measure whether metric discovery competes with chart queries, use the same
sensor, time interval, and axes on each run. For an active-discovery run,
restart SEAM and open History on a non-NemoSense sensor, then verify that
`stage=metric-discovery` appears. For an idle-discovery run, restart with
`SEAM_INFLUX_HISTORY_SKIP_DISCOVERY=1` as well as the same timing setting.
Configured and preset metrics stay available. Extra historical metrics are
omitted for that run. Compare `preview-windows` timings and repeat both
conditions to account for timing variation. Remove the skip variable and
restart to restore discovery.

For a deeper preview trace, use `SEAM_INFLUX_HISTORY_DEBUG=operators`.
Only preview-window queries receive Flux operator profiling. Other history
stages still log client timings. Each preview query adds a second line with
the same ID, server-reported scanned values and bytes, and the eight operators
with the highest cumulative durations and their call counts. Operator totals
can overlap. Compare them by rank, and use `total_ms` for wall-clock time.
The server can report zero scan counters even when the query returns readings.
The diagnostic omits operator labels and query plans.

### Experimental compact preview for a closed recording

The optional backfill creates a new measurement in the configured InfluxDB
bucket. It copies numeric readings in five-minute chunks and uses a stable
batch tag. Duplicate timestamps retain their storage order through numbered
slots. The utility publishes its local manifest only after verifying the raw
and compact numeric counts by metric. Backfill consumes extra storage and
requires bucket write access. Each attempt creates a separate measurement,
including attempts that stop before the manifest is published.

Use a recording whose device and timestamp range will receive no more writes,
including late uploads or imports. Run from the repo with the same connection
variables used by SEAM. Pass the device ID and exact inclusive UTC Unix
nanosecond bounds:

```bash
python tools/backfill_influx_preview.py DEVICE_ID START_NS END_NS preview.json --closed-recording
SEAM_INFLUX_PREVIEW_MANIFEST="$PWD/preview.json" seam
```

Only chart overviews with an explicit time range fully covered by the manifest
and using the same server, organization, bucket and device can use the compact
measurement. The range comparison uses source time after clock alignment.
**All data**, exact selections, and exports read the raw measurement. Remove
the environment variable and restart SEAM to disable the compact preview. If
the recording changes, disable the manifest and rebuild it from the closed
recording before enabling it again.

### Location and sensor deletion

SEAM asks for confirmation before removing catalogue entries. A location
deletion includes its registered sensors. When a registered sensor uses a
SEAM-managed BeanDevice Streaming route, SEAM checks and removes its owned
Node-RED nodes before removing the catalogue entry. Shared brokers and
unmanaged flows are retained. A failed route cleanup leaves the catalogue
entries available for retry. The notification sidebar records the outcome.

To recover an already deleted location, import a configuration export from
before the deletion, or recover the catalogue from a pre-deletion settings
backup. A restored catalogue can reconnect to telemetry and routes that
still exist. If you have no backup, recreate the location and sensors with
their previous device IDs, WebSocket paths and profiles. Check Node-RED for
the old route definitions. Existing readings can be viewed under the
recreated sensor when it uses the same device ID and data source.
