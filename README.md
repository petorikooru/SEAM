# SEAM

SEAM (Structure Evaluation and Acquisition Monitoring) is a PySide6/QML desktop dashboard whose telemetry boundary is Node-RED. Node-RED owns MQTT connectivity and Sparkplug B processing. The desktop receives validated `kai.telemetry.v1` JSON over WebSocket endpoints configured by sensor profile.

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

The desktop does not create an MQTT client, subscribe to MQTT topics, decode protobuf, or manage Sparkplug aliases/session state.

## Requirements

- Python 3.12 or newer
- PySide6 6.8 or newer, installed through the project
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
python -m kai_bridge_inspection
```

Linux/macOS:

```bash
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
python -m kai_bridge_inspection
```

On first launch with an unconfigured profile, SEAM guides you through
checking for Node.js, Node-RED and InfluxDB, configuring both services, and
reviewing the local data folder. Reopen the wizard from **Settings → Setup
and configuration → Run first setup**. To edit the database connection
directly, use **Settings → Database Configuration → Configure InfluxDB**.

On Linux, the default local data folder is
`~/.local/share/kai-bridge-inspection` (or `$XDG_DATA_HOME/kai-bridge-inspection`).
On Windows it is `%LOCALAPPDATA%\KAI Bridge Inspection`. This folder holds
local settings. InfluxDB manages where its own telemetry files reside.

**Settings → Setup and configuration** can import legacy SQLite telemetry
and export or import a portable SEAM configuration JSON. For file contents,
conflict handling, retry behavior, and environment overrides, see
[telemetry storage](docs/telemetry-storage.md). Sensor history retains its
CSV and Excel export commands.

For fast local browsing of an existing recording, select **Open SQLite
archive…** in History. The selected file supplies the chart and its exports.
Switch back with **Use InfluxDB**.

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

For manual routes, use the same case-sensitive `device_id` in the desktop and in Node-RED. Each path must be unique. The desktop trims leading and trailing slashes when storing paths and rejects an entire batch if the device or assigned metric does not match.

On startup, settings database schema v4 adds profiles and metric-specific routes. Existing sensors keep their IDs and paths under the NemoSense profile. Settings schema v5 adds optional units to custom metric routes. Back up the database files before upgrading if you need to roll back to a build that only supports settings schema v3.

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
- **Select** reloads stored readings for the dragged time interval. If a series exceeds 2,000 points, the dialog labels the sampled view and you can select a narrower interval. **Pan** moves within the loaded range and **Reset** restores the original overview. Scroll vertically to zoom under the pointer or swipe horizontally on a touchpad to pan. For motion metrics, **Full Y** shows ±8 g for acceleration or ±90° for inclination. **Auto Y** fits the visible readings.
- Gray bands mark detected **Data loss** between readings or **No recorded data** at either end of the selected range. Hover for the local-time interval.
- In **History**, **Export All Parameters** saves every stored reading for the sensor in the visible time range as **Split Excel workbooks (.zip)**, a single **Excel workbook (.xlsx)**, or **CSV**. For long, high-rate recordings, extract the ZIP and open its numbered workbooks individually. Each contains at most 200,000 readings. CSV is faster for large raw-data exports. Excel exports create one visible worksheet per metric, preserve exact UTC nanosecond timestamps as text, include a local-time column, and embed a native chart for numeric metrics. Charts are min/max-downsampled to keep workbooks responsive; the underlying worksheet retains every matching reading. Excel generation streams rows in constant-memory mode on the background export worker.
- Open **Notifications** beside the window controls to see the latest 50 notices from this session. Sensor disconnect and reconnect notices track live telemetry activity. The first reading establishes a silent baseline.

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

**Settings** groups appearance, language, and release updates on the left,
and Node-RED, database, export, and collection options on the right. Small
windows stack the groups vertically. The update check reads published stable
GitHub releases. Windows x64 can open a verified installer when the release
includes one.

When connecting to a local Node-RED instance from the editor or stream controls,
SEAM checks the configured port and starts the installed Node-RED command if
needed. If the command is missing, the app offers the official installation
guide. Node-RED uses its normal user directory and existing flows.

On the **Node-RED** page, **Disconnect** closes the editor and pauses the desktop’s telemetry connection. Use **Connect to Node-RED** to resume in the current session.
