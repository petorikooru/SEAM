# QML contract

Compatibility names containing `daemon` or `mqtt` now describe Node-RED WebSocket stream state; the desktop does not start an MQTT client or telemetry daemon.

## `daemonController`

Properties include `state`, `running`, `collectionEnabled`, `lastError`, `connectedEndpointCount`, and compatibility property `mqttConnected` meaning at least one Node-RED WebSocket is connected.

Relevant slots:

- `startCollection()`
- `pauseCollection()`
- `stopDaemon()` closes SEAM’s telemetry sockets and cancels the pending editor probe.
- `resumeCollection()`
- `reloadSettings()`
- `refreshStatus()`
- `isEndpointConnected(endpoint)`

## `backend`

Node-RED service configuration:

- `nodeRedAddress`
- `nodeRedPort`
- `saveNodeRedConfig(address, port)`

Sensor catalogue:

- `sensorProfiles()` returns the supported profiles and their required metric names.
- `saveProfileSensor(name, description, device_id, location_name, profile, streams, acquisition)`
- `updateProfileSensor(name, device_id, profile, streams, latitude, longitude, acquisition)`
- `getSensorData(name)` includes `profile` and `streams`. Each stream has `metric`, `path`, `unit`, and `connected`. The sensor save slots accept an optional `unit` on Custom and BeanDevice auxiliary routes. Shared streams use an empty `metric`. The snapshot provides `acquisition` and `profile_metrics` for the BeanDevice controls and charts.
- standard location, metadata, GNSS, deletion, chart, history, and export methods remain available

Legacy global widget-binding methods remain callable for database compatibility but are no longer presented in the current Node-RED page.

`chooseTelemetryPath(title, folder)` uses the system file picker for the data
folder and the SQLite history archive. It returns a local file URL or an
empty string on cancellation. Callers apply a selection through
`setDbFolder(folderUrl)` or `setHistoryArchive(fileUrl)`.

The history dialog calls `requestHistorySelection(sensorName, metrics, startMs, endMs, offsetMs)`
to reload the dragged display interval. Results use the existing request ID and
history signals. Each series reports whether chart sampling was needed.
`exportHistoryRange(fileUrl, sensorName, startMs, endMs, format, offsetMs)` exports all parameters
for the sensor in that visible interval. Formats are `csv`, `xlsx`, and `zip`
(numbered Excel workbooks). Both slots receive inclusive UTC epoch
milliseconds. Export includes every stored nanosecond in the final millisecond.
History results carry `clockOffsetMs`, which the dialog passes back to keep
selection and export aligned with the displayed interval.

Export notifications listen for `exportScope(sensor, format, filename)`,
`exportProgress(stage, device, metric, rows)`, and `exportRowCount(rows)`.
The existing start and finish signals still indicate when the worker is active.
The progress callback indicates the channel being written and the number of rows
processed so far, with a separate finalization stage.

On an explicit Node-RED connection, `connectNodeRed(address, port)` probes a
loopback endpoint before launching a locally installed instance. It emits
`nodeRedReady(endpoint, error)` and requests the installation dialog via
`nodeRedInstallNeeded()` when the local runtime is missing. Remote addresses
are opened directly.

## InfluxDB connection setup

The backend exposes `influxConfigured` and `influxRestartRequired`, with
`influxSettingsChanged` as their notification signal. `influxConnectionDetails()`
supplies the server URL, organization, bucket, whether a token is available,
and whether environment variables manage the connection. The returned
details omit the token. `testInfluxConnection(url, org, bucket, token)` starts
a read-only check and returns a request ID or a validation error. Results use
`influxTestFinished(request, success, error)`.
`saveInfluxConnection(url, org, bucket, token)` returns an error string or an
empty string on success.

## First-run wizard and data transfer

`shouldOpenFirstSetup()` checks whether the local profile needs first setup.
`finishFirstSetup()` records completion locally. `setupSoftware()` reports
which dependency executables are visible on PATH. `testSetupNodeRed()` checks
the entered HTTP endpoint asynchronously and sends the result through
`setupNodeRedTestFinished`. `configureSetupNodeRed()` validates and saves the
address and port.

`exportConfiguration(file)` and `importConfiguration(file)` accept local
file URLs and return an empty string on success or an error message.
`configurationImported` signals a successful import. `startLegacyImport(file)`
starts the background SQLite transfer. `legacyImportActive` and
`legacyImportStatus` report its progress and `legacyImportFilename` supplies
the displayed filename, with `legacyImportChanged` as their notification signal.
`legacyImportNotification(title, detail, tone)` posts start and outcome entries
to Notifications. `cancelLegacyImport()` requests cancellation.


## History archive source

`setHistoryArchive(fileUrl)` selects a local SQLite archive and remembers
its path on the current workstation. An empty string selects InfluxDB.
`historyArchiveUrl` and `historyArchiveName` update through
`historyArchiveChanged`. History requests capture the selected source when
queued. The optional final `archiveUrl` argument on `exportHistoryRange()`
captures the source shown when the save dialog opens.

## BeanAir routing and the embedded editor

`beanAirRoutePath(deviceId)` provides the suggested path for a recognized
BeanAir MAC in Streaming mode.
`provisionBeanAirRoute(deviceId, sensorName, editing, profile, streams)` returns
a request ID.
`beanAirRouteReady(request, deviceId, path, error)` reports completion.
Add Sensor and Sensor Settings save the normalized device ID and path after
the deployment reports success. `liveMetricUnits(sensorName)` provides
units for the latest Custom and BeanDevice readings.

The Node-RED page forwards WebEngine upload and download requests to the
application’s system file dialogs. Download selection includes the directory
and filename, and cancellation rejects the pending request.
