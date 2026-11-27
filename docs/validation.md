# Validation procedure and current result

Run from the project root:

```bash
python -m compileall -q src tests main.py
pytest -q
node --check nodered/node-red-contrib-kai-sparkplug/nodes/kai-sparkplug-decode.js
python -m json.tool nodered/flows/spbv1.0-kai-bridge.json > /dev/null
```

## InfluxDB integration test

Point the four `SEAM_INFLUX_*` variables at a disposable InfluxDB 2.x bucket,
then run `SEAM_TEST_INFLUX=1 pytest -q tests/integration/test_influx_telemetry.py`.
This test writes synthetic telemetry using a local WebSocket, imports a
legacy SQLite snapshot, and checks history and exports. Use a dedicated test
bucket and remove it when finished.

## Desktop configuration smoke test

Start SEAM with a fresh local profile and with the four `SEAM_INFLUX_*`
variables cleared. Verify Welcome, dependency detection, the Node-RED
connection test, the InfluxDB dialog, and Finish. Verify the wizard can be
reopened from Settings. Confirm that History directs users to Settings when
no database is configured. Confirm the local data folder follows the platform
default when no override is set.

Export settings, import them into another profile, and verify sensor
routes, units and preferences. Try importing a conflicting sensor and
check that existing data stays intact. Import the same SQLite telemetry
file twice and verify that InfluxDB contains each original row once.

Open the SQLite archive picker in History and the data-folder picker in
Settings. On Linux, compare their dialog style with Node-RED’s file chooser.
Cancel each picker and confirm the current selection stays in place. Open
History from the sensor toolbar and verify the Battery card shows its reading
without a graph shortcut. Hover near a stored point and a live motion point,
then move into empty space or start dragging. Verify the callout shows the
correct series, value, and time and clears during drag.

## Integration smoke test

1. Configure a reachable MQTT broker and a disposable InfluxDB 2.x
   bucket with a scoped token. Set the four `SEAM_INFLUX_*` variables.
   Import a synthetic legacy SQLite snapshot twice with the same import ID
   and verify that matching rows appear once per original reading.
2. Publish NBIRTH/DBIRTH followed by NDATA/DDATA.
3. Confirm each configured `device_id` reaches only its dedicated WebSocket.
4. Confirm unmatched devices appear in the Node-RED Debug sidebar.
5. Register matching sensor mappings in the desktop.
6. Verify per-sensor connection status, charts, indicators, GNSS, persistence, reconnection, and history export. In a mixed NemoSense burst, confirm X/Y/Z and pitch/roll
   remain visible, including when one channel sends over 1,000 sequential readings.
   In History, drag a narrow range in Select mode, compare against the corresponding
   stored rows, and verify that Reset returns to the overview. Export from History
   to CSV, a single Excel workbook, and split Excel workbooks. Verify that the split
   ZIP includes the same rows and timestamps with at most 200,000 readings per workbook.
7. Deliberately route one device to another sensor endpoint and confirm the desktop rejects it.

Verify that Location shows only the matching BeanDevice motion chart for
Accelerometer and Inclinometer profiles. Add a Custom metric with a unit,
verify it after reopening Sensor Settings, and check the unit on a new
reading with no source unit. Use **Disconnect** on the Node-RED page and
verify the editor closes, sockets stop reconnecting, and reconnect works.

For automatic routing, add a BeanAir Streaming sensor and check that the
deployed listener, copied MQTT subscription, and saved sensor path use the
same uppercase MAC. Send a reading on its MQTT topic and confirm SEAM
receives only that sensor's stream. Repeat provisioning and check that only
one listener serves the path. Use the embedded editor to select a local
flow JSON file and download a flow to a chosen destination. Verify that a
custom metric displays its configured unit and uses the source unit when
one is provided.

In Add Sensor and Sensor Settings, pick a known BeanDevice auxiliary metric,
then use **Custom** for an unlisted metric. Save paths and units, reopen the
form, and verify both rows. Confirm the configured unit fills in a missing
payload unit and that a supplied unit takes precedence. Repeat with the
Custom sensor profile and an existing unlisted metric.
