# QML contract

Compatibility names containing `daemon` or `mqtt` now describe Node-RED WebSocket stream state; the desktop does not start an MQTT client or telemetry daemon.

## `daemonController`

Properties include `state`, `running`, `collectionEnabled`, `lastError`, `connectedEndpointCount`, and compatibility property `mqttConnected` meaning at least one Node-RED WebSocket is connected.

Relevant slots:

- `startCollection()`
- `pauseCollection()`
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
- `getSensorData(name)` includes `profile` and `streams`. Each stream has `metric`, `path`, and `connected`. Shared streams use an empty `metric`. The snapshot provides `acquisition` and `profile_metrics` for the BeanDevice controls and charts.
- standard location, metadata, GNSS, deletion, chart, history, and export methods remain available

Legacy global widget-binding methods remain callable for database compatibility but are no longer presented in the current Node-RED page.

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
