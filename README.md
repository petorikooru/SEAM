# SEAM

SEAM (Structure Evaluation and Acquisition Monitoring) is a PySide6/QML desktop dashboard whose telemetry boundary is Node-RED. Node-RED owns telemetry MQTT connectivity and Sparkplug B processing. Scan Device uses a temporary desktop MQTT subscription to discover BeanDevices. The desktop receives validated `kai.telemetry.v1` JSON over WebSocket endpoints configured by sensor profile.

## Runtime architecture

```text
Sparkplug B devices
        │ MQTT spBv1.0/#
        ▼
Node-RED
  MQTT In → KAI Sparkplug decoder → route by device_id
                                         ├─ /kai/sensors/nemosense-01
                                         ├─ /kai/sensors/nemosense-02
                                         └─ /kai/sensors/<another-sensor>
        ▼
Desktop application
  profile-based WebSockets → JSON validation → InfluxDB → widgets/charts
```

NemoSense uses one WebSocket for all metrics. BeanDevice Streaming uses one shared path for the selected channels. BeanDevice Periodic and Custom use separate paths for individual metrics. The application routes telemetry by `metric_name`.

The desktop receives ongoing telemetry through WebSockets. The temporary MQTT scan reads topic names and the BeanAir Streaming header for device identification.

## Requirements

- Python 3.12 or newer
- PySide6 6.9 or newer, installed through the project
- A reachable InfluxDB 2.x instance and telemetry bucket
- Node.js and Node-RED 3.x or newer
- An MQTT broker reachable from the Node-RED runtime

## Desktop installation

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
seam
```

Linux/macOS:

```bash
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
seam
```

On first launch with an unconfigured profile, SEAM guides you through
checking for Node.js, Node-RED and InfluxDB, configuring both services, and
reviewing the local data folder. Reopen the wizard from **Settings → Setup
and configuration → Run first setup**. To edit the database connection
directly, use the connection fields in **Settings → Database Configuration**.

If InfluxDB is installed locally, use the play icon in the executable field
under **Settings → Database Configuration** to start the server. Use **Browse**
to choose its executable or restore automatic discovery. The square icon
stops the process started by this SEAM session.

On Linux, the default local data folder is
`~/.local/share/kai-bridge-inspection` (or `$XDG_DATA_HOME/kai-bridge-inspection`).
On Windows it is `%LOCALAPPDATA%\KAI Bridge Inspection`. SEAM keeps these legacy directory names so upgrades reuse existing settings. This folder holds
local settings. InfluxDB manages where its own telemetry files reside.

**Settings → Setup and configuration** can import legacy SQLite telemetry
and export or import a portable SEAM configuration JSON. For file contents,
conflict handling, retry behavior, and environment overrides, see
[telemetry storage](docs/telemetry-storage.md). Sensor history retains its
CSV and Excel export commands.

For fast local browsing of an existing recording, select **Open SQLite
archive…** in History. The selected file supplies the chart and its exports.
Switch back with **Close archive**.

## Node-RED installation

The supplied assets are:

- Flow: `nodered/flows/spbv1.0-kai-bridge.json`
- Decoder package source: `nodered/node-red-contrib-kai-sparkplug/`
- Detailed guide: `nodered/README.md`

Install the decoder in the Node-RED user directory, restart Node-RED, import the flow, and configure **KAI Sparkplug Broker**. In SEAM’s embedded editor, **Import → select a file** and **Export → Download** open system file dialogs for flow JSON.

## Sensor configuration

Open **Add Sensor**, select a sensor card, and fill in the form. For BeanDevice, select both the channel group and acquisition mode. **Sensor Settings** can edit existing mappings.

| Profile | WebSocket paths |
|---|---|
| NemoSense | One path for all metrics, for example `kai/sensors/nemosense-01` |
| BeanDevice Accelerometer (Periodic) | One each for `ACC/X`, `ACC/Y`, and `ACC/Z` |
| BeanDevice Inclinometer (Periodic) | One each for `ACC/ROLL` and `ACC/PITCH` |
| BeanDevice Combo (Periodic) | Five paths covering both sets of metrics |
| BeanDevice Streaming (all channel selections) | One shared path, suggested as `<MAC-ID>/STREAMING` |
| Custom | One path for each metric name you add |

For either BeanDevice acquisition mode, use **Add auxiliary metric** in Add Sensor or Sensor Settings. Pick a known metric from the dropdown or choose **Custom** and enter the exact metric ID that Node-RED sends. Set its WebSocket path and optional **Unit**. Each path carries only its configured metric for the same sensor device ID.

For a BeanAir sensor, choose the **BeanDevice** profile and **Streaming**
acquisition. Enter its 16-digit MAC and keep **Create the WebSocket route in
Node-RED** selected. SEAM reuses an existing route or uses your deployed
BeanAir Streaming flow to create `/<MAC>/STREAMING` and save the matching
SEAM endpoint. See [Node-RED routing setup](nodered/README.md#automatic-beanair-streaming-routes-from-seam).

To discover active BeanDevice Streaming sensors, open **Scan Device** below
**Settings**, enter the MQTT broker settings, and click **Scan**. Select a
location and click **Add** beside a MAC to open a prefilled sensor setup.
The Node-RED workspace can start empty. Saving a newly discovered device
deploys the bundled BeanDevice Streaming flow when no matching flow exists.
See the [discovery setup](nodered/README.md#discover-active-beandevices-in-seam)
for broker access and Node-RED authentication requirements.

For manual routes, use the same case-sensitive `device_id` in the desktop and in Node-RED. Each path must be unique. The desktop trims leading and trailing slashes when storing paths and rejects an entire batch if the device or assigned metric does not match.

On startup, settings database schema v4 adds profiles and metric-specific routes. Existing sensors keep their IDs and paths under the NemoSense profile. Settings schema v5 adds optional units to custom metric routes. Schema v6 saves the icon selected for each custom or auxiliary metric. Back up the database files before upgrading if you need to roll back to a build that only supports settings schema v3.

See [Node-RED setup](nodered/README.md#configure-beandevice-and-custom-streams) for normalization and routing.

## Route custom device metrics with Node-RED

In **Add Sensor → Custom**, enter the device ID and add one row per metric.
Pick a known metric or choose **Custom** to enter its ID. Set an optional **Unit** on each row. You can edit it in Sensor Settings.
The configured unit supplies missing units on new readings. The live reading shows its unit. A unit included
in the Node-RED payload takes precedence.
For example, use device ID `CUSTOM-01` with these mappings:
| Metric name | SEAM path | Node-RED WebSocket listener |
|---|---|---|
| `TEMPERATURE` | `kai/custom/custom-01/temperature` | `/kai/custom/custom-01/temperature` |
| `BATTERY` | `kai/custom/custom-01/battery` | `/kai/custom/custom-01/battery` |
| `CELLULAR_RSSI` | `kai/custom/custom-01/rssi` | `/kai/custom/custom-01/rssi` |
| `SIGNAL_STRENGTH_LABEL` | `kai/custom/custom-01/signal-label` | `/kai/custom/custom-01/signal-label` |
| `INFERRED_SAMPLE_RATE` | `kai/custom/custom-01/sample-rate` | `/kai/custom/custom-01/sample-rate` |
| `BAT_CHARGER_STATUS_LABEL` | `kai/custom/custom-01/charger-status` | `/kai/custom/custom-01/charger-status` |
| `POWER_SOURCE_LABEL` | `kai/custom/custom-01/power-source` | `/kai/custom/custom-01/power-source` |
| `MQTT_DEVICE_STATUS` | `kai/custom/custom-01/mqtt-status` | `/kai/custom/custom-01/mqtt-status` |
| `NTP_STATUS` | `kai/custom/custom-01/ntp-status` | `/kai/custom/custom-01/ntp-status` |
| `ACC_LOST_SAMPLES_COUNT` | `kai/custom/custom-01/lost-samples` | `/kai/custom/custom-01/lost-samples` |
| `DATA_LATENCY_SECONDS` | `kai/custom/custom-01/latency` | `/kai/custom/custom-01/latency` |
| `ACC/X` | `kai/custom/custom-01/acc-x` | `/kai/custom/custom-01/acc-x` |
| `ACC/Y` | `kai/custom/custom-01/acc-y` | `/kai/custom/custom-01/acc-y` |
| `ACC/Z` | `kai/custom/custom-01/acc-z` | `/kai/custom/custom-01/acc-z` |
| `ACC/ROLL` | `kai/custom/custom-01/roll` | `/kai/custom/custom-01/roll` |
| `ACC/PITCH` | `kai/custom/custom-01/pitch` | `/kai/custom/custom-01/pitch` |

Use only the rows your device supplies. The Function example below wires
temperature and battery. For each additional metric, configure a matching
output and listener, and send the exact case-sensitive metric name and
device ID. Custom profiles also accept other metric names allowed by the
[telemetry contract](docs/nodered-contract.md). Those metrics are available
in Historical Telemetry when they contain stored numeric readings.
In Node-RED, connect your device decoder to a **Function** node with two
outputs. The decoder should place the sample timestamp in
`msg.payload.timestamp_ns` as a decimal string of UTC nanoseconds, the
temperature in `msg.payload.temperature` in °C, and the battery level in
`msg.payload.battery` as a percentage. Paste this into the Function node:

```javascript
const { timestamp_ns, temperature, battery } = msg.payload;
if (typeof timestamp_ns !== "string" || !/^[1-9][0-9]*$/.test(timestamp_ns)) {
    node.error("Expected a positive UTC nanosecond timestamp string", msg);
    return null;
}

function point(metric_name, value, unit) {
    if (!Number.isFinite(value)) return null;
    return {
        payload: JSON.stringify({
            schema: "kai.telemetry.v1",
            device_id: "CUSTOM-01",
            points: [{ metric_name, value, unit, timestamp_ns }]
        })
    };
}

return [point("TEMPERATURE", temperature, "°C"), point("BATTERY", battery, "%")];
```

Wire output 1 to a **WebSocket Out** node listening on the temperature
path and output 2 to another listening on the battery path. Configure both
nodes to send the payload only, then deploy. Set the Node-RED host and port
on the SEAM **Node-RED** page. SEAM automatically connects to the saved paths
and Node-RED routes each new sample to its configured listener. To add another
metric, add a Function output, a WebSocket listener, and a matching SEAM row.

## History, exports, and notifications

- Hover near a plotted point in a live or historical chart to see its series, value, and time.
- Open **History** on a sensor to view stored numeric readings. Choose **1 hour** (the default), **24 hour**, **1 week**, **All data**, or **Custom**. Set a custom range with the local-time calendar and hour/minute controls, then click **Apply**. The end minute is included.
- **Select** reloads stored readings for the dragged time interval. If a series exceeds 2,000 points, the dialog labels the sampled view and you can select a narrower interval. **Pan** moves within the loaded range and **Reset** restores the original overview. Scroll vertically to zoom under the pointer or swipe horizontally on a touchpad to pan. Choose **Acceleration** or **Inclination** and use the X/Y/Z or Pitch/Roll checkboxes to show or hide traces. This only changes the display, leaving exports intact.
- On live and historical charts, use the range beside the checkboxes to select ±2, ±3 (default), ±4 or ±8 g, or ±45° (default) or ±90°. **Autoscale Y** fits visible readings within the selected limits. Picking a range switches back to fixed scale.
- Dashboard, location and sensor maps show a shaded line linking nearby sensor positions in each group. This illustrates grouping, not a surveyed bridge path or a physical coverage radius.
- History opens to acceleration for accelerometer and combo profiles, or inclination for inclinometer profiles.
- Chart traces break across detected outages. Gray bands mark detected **Data loss** between readings or **No recorded data** at either end of the selected range. Hover for the local-time interval.
- In **History**, **Export All Parameters** saves every stored reading for the sensor in the selected time range when using **Select**, or in the visible range otherwise, as **Split Excel workbooks (.zip)**, a single **Excel workbook (.xlsx)**, or **CSV**. For long, high-rate recordings, extract the ZIP and open its numbered workbooks individually. Each contains at most 200,000 readings. CSV is faster for large raw-data exports. Excel exports create one visible worksheet per metric, preserve exact UTC nanosecond timestamps as text, include a local-time column, and embed a native chart for numeric metrics. Charts are min/max-downsampled to keep workbooks responsive; the underlying worksheet retains every matching reading. Excel generation streams rows in constant-memory mode on the background export worker.
- Open **Notifications** beside the window controls to see the latest 500 notices in the right sidebar. Notices, including local service starts and stops, are saved on this workstation. Filter by the last hour, day, or week. Sensor disconnect and reconnect notices track live telemetry activity. The first reading establishes a silent baseline.

See [telemetry storage](docs/telemetry-storage.md) for sampling, export format, and history performance troubleshooting.

## MQTT connection error

This status:

```text
Connection failed to broker: nodered-kai-bridge@mqtt://127.0.0.1:1883
```

means Node-RED cannot reach an MQTT broker at its own loopback address. `127.0.0.1` is valid only when the broker runs on the same machine and, for containers, the same network namespace as Node-RED. Otherwise edit the broker node and use the broker's LAN address, DNS name, or container service name. See `docs/mqtt-broker-troubleshooting.md`.

## Canonical JSON

```json
{
  "schema": "kai.telemetry.v1",
  "device_id": "NEMOSENSE-01",
  "source_topic": "spBv1.0/group/DDATA/node/NEMOSENSE-01",
  "points": [
    {
      "metric_name": "ACC/X",
      "value": 0.018,
      "timestamp_ns": "1785146400123000000",
      "quality": "good"
    }
  ]
}
```

See `docs/nodered-contract.md` for the complete contract.

## Validation

```bash
python -m compileall -q src tests main.py
pytest -q
node --check nodered/node-red-contrib-kai-sparkplug/nodes/kai-sparkplug-decode.js
python -m json.tool nodered/flows/spbv1.0-kai-bridge.json > /dev/null
```

## Documentation

- [Documentation index](docs/README.md)
- [Telemetry storage](docs/telemetry-storage.md)
- [Architecture](docs/architecture.md)
- [Node-RED Migration](docs/nodered-migration.md)
- [Node-RED Contract](docs/nodered-contract.md)
- [MQTT Broker troubleshooting](docs/mqtt-broker-troubleshooting.md)
- [Sparkplug-b](docs/sparkplug-b.md)
- [Node-RED README](nodered/README.md)

**Settings** groups Node-RED, database, export, and collection options on the
left, with appearance, language, and release updates on the right. Small
windows stack the groups vertically. The update check reads published stable
GitHub releases. Windows x64 can open a verified installer when the release
includes one.

On startup, SEAM checks its configured local Node-RED and InfluxDB addresses
and starts any missing service whose executable it can find. Node-RED uses its
normal user directory and existing flows. For InfluxDB, startup uses the
telemetry URL first and falls back to the workspace address (port 8086 by
default). SEAM launches InfluxDB for direct loopback HTTP addresses using the
configured port and the executable from **Settings → Database Configuration**.

**Connect** in the InfluxDB workspace starts the local server if needed and
opens the workspace once it responds. **Connect to Node-RED** similarly opens
the flow editor and resumes the desktop telemetry connection. **Disconnect**
in either workspace stops its SEAM-launched process. When SEAM owns a running service, closing the window shows progress while it stops its local processes and finishes background work. Services already running independently and remote
services continue running.

For an existing server, enter its host and port in the Node-RED or InfluxDB
workspace, clear **Start local server when needed**, and connect. The two
preferences are saved separately and also apply to loopback addresses used by
local services or SSH tunnels. For a remote InfluxDB used to store telemetry,
also save its URL, organization, bucket, and API token under **Settings →
Database Configuration**.

**Enable Console Debug Logs** takes effect immediately. With it off, SEAM keeps
application logs in `desktop.log` in the application data folder. Locally
launched Node-RED and InfluxDB write to `node-red.log` and `influxd.log`.

## Notifications and background operation

Use the bell to search message text or local timestamps. For example, enter
`2026-12-16`, `14:30` or `2026-12-16 14:30`. The time preset still applies.
**Clear all** asks for confirmation and clears saved notices, including hidden
matches. It leaves telemetry, running exports and imports alone.

In **Settings → Workstation**, enable background operation and save. Closing
the window now hides it if a tray is available. Right-click the SEAM icon
for **Show SEAM**, **Start server**, **Stop server** and **Exit SEAM**.
Stop disconnects collection and client access, and stops only local Node-RED
and InfluxDB processes owned by SEAM. Wait for them to stop before restarting.
External processes remain under their owner's control. Exit uses the regular
shutdown path. Without a tray, closing exits. Background mode is a logged-in
desktop feature and does not install a boot service.

## Choosing a workstation role

The default **Standalone** role preserves existing settings and starts no
sharing listener. **Server** runs the same desktop with authenticated sharing.
**Client** opens a separate reader and data entry window with no local
collector, Node-RED, InfluxDB or local telemetry writes. Its tray can show
or exit that client. Use **Workstation** in the client to change roles.
Restart SEAM after changing the role, endpoint, port or environment keys.
Use Exit SEAM if background mode is enabled.

### Connect two computers on a private LAN

Update both installations together. Run `uv sync --frozen` in each source
checkout or rebuild both installers. The new encrypted protocol requires
`cryptography` and does not accept the older plaintext client.

1. In **Settings → Workstation → Server**, select **Generate** and **Copy**.
   Save the settings, then restart SEAM. Paste the key into the client's
   Workstation dialog alongside the server IP and port. Save and restart the
   client. The app-generated key gives editor access. Generate and save a new
   key, then restart the server to replace the old one. Use **Copy** without
   generating to retrieve the saved key. Both installations store their keys
   in local app settings. Existing environment keys remain available for
   legacy setups and viewer access.
2. In **Settings → Workstation → Server** choose the collector’s private
   IPv4 address from the detected addresses or type it, for example
   `192.168.1.20`. Choose a TCP port (default `8765`, range 1024–65535).
   Save and restart. Check the listening address in Settings. An old server
   configuration still listens locally until you explicitly save a LAN IP.
   Use `127.0.0.1` for local access only.
3. On the other PC choose **Workstation → Client**. Enter the same server
   address and port, save and restart. Use Exit SEAM if the app is in the
   tray. No SSH tunnel, reverse proxy or direct database connection is needed.
   Existing WSS URLs remain supported when both endpoints are upgraded.
4. If the catalog does not load, check the server status, matching access keys,
   subnet connectivity and firewall. Allow only the chosen port from trusted
   clients on the private network. Keep Node-RED and InfluxDB private.
   If DHCP changes the address, update both workstations.

Direct mode supports private IPv4 ranges 10/8, 172.16/12 and 192.168/16.
The server binds only the selected interface. The WebSocket handshake and
packet sizes are visible. Requests and replies use Fernet authenticated
encryption with a fresh server challenge and client reply identifier per
connection. Access keys are never sent. There is no forward secrecy or
individual user attribution. Restrict access to trusted networks and operators.

### Client workflow and limits

Refresh the catalog and choose a sensor. Latest shows up to 200 metrics with
optional five-second refresh. Click a row to select its metric. History reads
a local start time and up to 24 hours, in pages of 500 readings. The server
desktop retains the full charts, export and provisioning tools.

Editors can add locations, sensors and numeric readings. Provide a unique
device ID and an existing Node-RED path. This registers a sensor in the
server catalog without deploying a flow. Remote creation supports NemoSense,
BeanDevice Streaming and one-metric custom sensors. Configure periodic or
multi-path devices on the server. Manual readings require an existing numeric
metric, use its unit and server time, and are tagged manual in InfluxDB.
They appear alongside collected data and can affect analytics. After a lost
acknowledgment, check the server before resubmitting. There is no offline queue.

These access keys are shared by role, with visibility across the whole catalog.
Use only with trusted operators. Rotate a key by replacing it on the server
and authorized clients, then restarting them. Switching roles does not migrate
or merge pre-existing workstation data.
