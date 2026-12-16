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
After a successful drag selection, export uses the same inclusive range even if
the chart is subsequently zoomed. History results carry `clockOffsetMs`, which the dialog passes back to keep
selection and export aligned with the displayed interval.

Export notifications listen for `exportScope(sensor, format, filename)`,
`exportProgress(stage, device, metric, rows)`, and `exportRowCount(rows)`.
The existing start and finish signals still indicate when the worker is active.
The progress callback indicates the channel being written and the number of rows
processed so far, with a separate finalization stage.

Startup and `connectNodeRed(address, port)` probe the configured loopback
endpoint before launching a locally installed instance. An explicit connection emits
`nodeRedReady(endpoint, error)` and requests the installation dialog via
`nodeRedInstallNeeded()` when the local runtime is missing. Remote addresses
are opened directly. `nodeRedProcessActive` tracks a local probe or owned
process. `stopNodeRed()` closes the telemetry connection and terminates the
owned process. `stopDaemon()` disconnects telemetry streams.

`nodeRedLaunchLocally` and `influxLaunchLocally` expose separately persisted
workspace preferences with `serviceLaunchChanged` as their notify signal.
Set them with `saveSetting("nr_launch_local", value)` and
`saveSetting("influx_launch_local", value)`, using `"true"` or `"false"`.
With local launch disabled, Connect uses the endpoint directly and startup
skips the local launch, including for loopback addresses.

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

## BeanDevice discovery

`scanBeanDevices(host, port, username, password, tls, topicFilter, protocol)` starts an asynchronous
Paho MQTT discovery scan and returns an immediate error string or an empty
string. `beanDeviceScanReady(devices, error)` returns each observed MAC with its detected model and suggested profile, or an error. `cancelBeanDeviceScan()` cancels the temporary MQTT subscription.
`registeredBeanDevices()` maps configured MACs to sensor names for the
results list. Adding a result uses the existing BeanDevice provisioning and
sensor save slots.

The Settings launcher uses `influxExecutableDetails()` to display the
locally resolved executable and any saved override. `setInfluxExecutable(fileUrl)`
stores the selected executable or restores automatic detection for an empty
URL. `runInfluxDB()` checks the configured local port before starting a
managed process. The workspace uses `connectInfluxWorkspace(endpoint)` and
waits for `influxWorkspaceReady(endpoint, error)` before opening the web view.
`disconnectInfluxWorkspace(endpoint)` stops the managed service for that
local endpoint. `influxManagedPort` and `influxWorkspaceIsManaged(endpoint)`
inform the Disconnect button when startup has already launched a server.
`influxLauncherChanged` updates the path display and process state.
`stopInfluxDB()` stops the owned process from Settings, and
`influxLaunchFinished(status, detail)` reports launcher outcomes.

Automatic BeanAir provisioning returns the generated diagnostic routes as the
fifth argument of `beanAirRouteReady`. Add Sensor and Sensor Settings merge these
routes with the configured motion stream. `deleteSensor(name)` checks for managed
Node-RED nodes on standard BeanDevice Streaming paths and emits
`sensorDeleted(name)` after the catalogue removal succeeds.

`getLocationData(name)` includes `sensorCoordinates` for map markers, as well
as the existing sensor name list. The maps link each sensor's stored position to
its location group and use the group color on both markers and lines.

## Closing SEAM

`managedServicesForShutdown()` returns the names of live processes owned by
this SEAM session. When the list has entries, the window close handler opens
a modal progress dialog and calls `beginShutdown()` once. The dialog remains
open until `shutdownFinished()`. Background work drains before SEAM stops its
InfluxDB process. Independently started and remote services are outside this
shutdown path.

`nodeRedServiceChanged(running)` reports starts and stops of the local process
owned by SEAM. The sidebar records those events and managed InfluxDB lifecycle
changes in its local history.

Custom and auxiliary stream entries may include an optional `icon` value.
The value names a local Lucide icon. An empty or unavailable icon uses the chart symbol.

## Workstation

The entry point exposes `workstation`. Its `preferences()` map contains role,
detected addresses, listenHost, host, port, clientPort and tray preference.
`configure(role,host,port,background)` returns a
status message. The role is fixed for the session. `hideOnClose()` returns
whether to ignore close, and `endSharing()` closes the listener for shutdown.
RemoteClient sends one request at a time via `request(map)` and receives
`response(map)` with a catalog, rows and total, a saved operation or an error.
Python encrypts requests and replies. QML receives no access keys or database credentials.
