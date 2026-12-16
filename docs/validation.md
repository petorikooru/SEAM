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

With local Node-RED and InfluxDB installed and stopped, launch SEAM. Check that
both start and that **Connect** in the InfluxDB workspace opens the web UI.
Disconnect each workspace and verify its managed process exits. Reconnect and
close SEAM, verify the progress dialog names both processes and remains visible during shutdown, then verify both processes exit. Repeat with each server started
outside SEAM and check that Disconnect and closing SEAM leave them running.
Clear **Start local server when needed** on both workspace pages. Reopen SEAM
with both loopback ports free and verify that it leaves them free. Start the
services outside SEAM, connect to each host and port, and verify the workspaces
load. Toggle **Enable Console Debug Logs** off and on while running and verify
that SEAM logs continue to reach `desktop.log` in both states.

On a Location page, open Edit at both wide and narrow window sizes. Check that
the name field aligns with Cancel and Save, all four metrics fit in Location
overview, and the overview and map cards share the same height when side by side.

Start SEAM with a fresh local profile and with the four `SEAM_INFLUX_*`
variables cleared. Verify Welcome, dependency detection, the Node-RED
connection test, the inline InfluxDB connection form, and Finish. Verify the wizard can be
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

For Scan Device, publish a fresh message to an uppercase BeanDevice
`<MAC>/STREAMING` topic during the scan. Verify repeated publications produce
one row and retained-only or unrelated topics produce none. Check that a
wrong broker password reports an error and that a second scan can proceed.
Select a location, add the discovered MAC through the prefilled dialog,
and verify it appears on the Dashboard and is marked Added in the results.

Scan with Node-RED stopped. Then start a stock Node-RED instance with an
empty workspace and save a discovered device using a broker that requires login. Verify
that Node-RED creates the MQTT input, decoder and dedicated WebSocket and
that the dashboard receives readings. Confirm that an exported Node-RED
flow excludes the broker login and a repeat scan marks the device Added.

In Settings, verify the About buttons stack vertically at narrow and wide
window sizes. In Database Configuration, check that automatic discovery shows
an installed `influxd`. Browse to an executable, reopen Settings to check
persistence, and reset the override. With the default local port free, use
the play icon and check the startup log and connection test. Stop the process
with the square icon and confirm the play icon reappears. With an independently
running service on port 8086, click play and confirm SEAM reports the occupied
port.

On the Dashboard map, verify that sensors in two locations inherit their own
group color and connect to their assigned group. Click a sensor marker to open
that sensor. Open a Location page and verify that clicking a marker selects
the sensor in that location.

Open Settings with a separate local InfluxDB instance running. Verify the
launcher shows the running state without starting a second process. Stop
the external instance from its original launcher and verify the play icon
returns. Enter a server, organization, bucket, and token in the Settings
form, test and save, then reopen first setup and check the same values load
with the token masked. Open Scan Remote Device and confirm its table headers
stay visible before scanning, during a scan, and after a failed scan.


Check the toolbar at the default and minimum window widths. The search stays
centered when the notifications sidebar opens. Verify that the window buttons
minimize, maximize, restore, and close the app. On both light and dark themes,
right-click text in a search field and a multiline editor. Verify the icons,
selection commands, and disabled states. Scroll a page through both ends and
check that its fades disappear at the corresponding boundaries.

Open the same sensor through both the Location and Sensor pages. Check that
their maps show the same group shading and sensor markers.

On Dashboard, switch among Grid, List and Map while a search filter is active.
Narrow a live motion panel and verify its series toggles stay on the title row.
Open history from each BeanDevice profile and select an outage on the time
axis. Check that the trace breaks, and compare the exported endpoints with the
selected range. Start and stop both local services, then restart SEAM and
verify that the notices are still present and that the time filter works.

In Add Sensor or Sensor Settings, choose an icon for a custom metric. Reopen
the form and verify that the icon is retained. Confirm both the Sensor and
Location cards use it. Switch between two sensors with distinct coordinates
and confirm that the Location map highlights and centers the selected sensor.

## Motion and map controls

- Check both live pages with a combo sensor. Switch acceleration between ±2, ±3, ±4 and ±8 g and inclination between ±45° and ±90°. Repeat while frozen and with Autoscale Y enabled. Selecting a fixed range should preserve the time window.
- Open Historical Telemetry. Verify that Acceleration and Inclination each appear once, with no individual axis menu entries. Hide a trace, zoom and reset. Only checked traces should affect autoscaling. Verify that export still includes hidden readings.
- On dashboard, location and sensor maps, check a single position, overlapping markers and a curved sequence of positions. Zoom and pan to verify the shaded line follows the pins and markers remain selectable.

## Workstation modes

- Search two saved notifications by local day, minute and message. Cancel clear,
  then confirm while filtered. Reopen to verify old entries stay deleted.
- On a tray desktop close and restore the window. Stop and restart collection
  and verify owned services stop while external services stay up. Exit from
  the tray. Repeat on a desktop without a tray and verify close exits.
- Follow the README with disposable data. Verify an incorrect key fails,
  a viewer can read but cannot add, and an editor can register a location
  and streaming sensor. Add a numeric reading for an existing metric and
  compare the history, unit and manual source from a second client.

## Direct LAN and desktop themes

- Install matching builds on two machines. Bind to the server LAN address
  and use the same IP and port on the client. Check a viewer, an editor, and
  an invalid key. Stop and restart from the tray and refresh the catalog.
- In light and dark themes open the workstation settings, toggle background
  mode and check the notification delete prompt. Test Cancel and Delete all.
- In history, check the motion controls immediately above the plot. Verify
  one set of axis labels, functional toggles and range selection. Select
  the power metrics and verify the regular legend remains.
