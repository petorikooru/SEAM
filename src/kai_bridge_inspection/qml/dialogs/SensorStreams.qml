import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../"
import "../common"

ColumnLayout {
    id: form

    property var profiles: ({})
    property string deviceId: ""
    property string originalDeviceId: ""
    property bool automaticRequested: true
    readonly property var appBackend: typeof backend !== "undefined" ? backend : null
    readonly property string managedPath: beanDevice && acquisition === "streaming" && appBackend
        ? appBackend.beanAirRoutePath(deviceId) : ""
    readonly property bool provisionRoute: !!managedPath && automaticRequested
    onDeviceIdChanged: automaticRequested = deviceId.trim() !== originalDeviceId.trim()
    property bool separateMetrics: false
    property bool familyEditable: true
    readonly property bool beanDevice: family.currentIndex === 1
    readonly property string acquisition: beanDevice ? acquisitionMode.currentValue : ""
    readonly property string profile: family.currentIndex === 1 ? "beandevice_" + mode.currentValue : family.currentValue
    readonly property bool custom: profile === "custom"
    readonly property string basePath: "kai/sensors/" + deviceId.trim().toLowerCase()
    property bool loading: false
    readonly property int motionStreamCount: acquisition === "streaming" ? 1 : (profiles[profile] || []).length

    // Presets use the exact, case-sensitive IDs sent by Node-RED.
    readonly property var diagnosticMetrics: [
        "ACC/TEMPERATURE", "ACC_LOST_SAMPLES_COUNT", "BATTERY", "BATTERY_VOLTAGE",
        "BAT_CHARGER_STATUS", "BAT_CHARGER_STATUS_LABEL", "BAT_FUEL_GAUGE_AVGVCELL",
        "BAT_FUEL_GAUGE_AVGTA", "BAT_FUEL_GAUGE_REPSOC", "CELLULAR_RSSI",
        "DATA_LATENCY_SECONDS", "HUMIDITY", "INFERRED_SAMPLE_RATE", "LOAD_POWER",
        "MQTT_DEVICE_STATUS", "MQTT_IS_CONNECTION_OK", "NTP_IS_CONNECTION_OK", "NTP_STATUS",
        "POWER_SOURCE_LABEL", "PWR_5V_POE_V", "PWR_VBUS_V", "PV_POWER", "PV_VOLTAGE",
        "SIGNAL_STRENGTH_LABEL", "TEMPERATURE"
    ]
    readonly property var metricOptions: {
        const motion = form.custom ? ["ACC/X", "ACC/Y", "ACC/Z", "ACC/ROLL", "ACC/PITCH"] : [];
        const known = diagnosticMetrics.concat(motion).sort();
        return [{label: I18n.t("sensorStreams.custom", "Custom"), value: ""}]
            .concat(known.map(metric => ({label: metric, value: metric})));
    }

    readonly property var iconOptions: [
        {label: I18n.t("sensorStreams.iconDefault", "Chart (default)"), value: Icons.chart},
        {label: I18n.t("sensor.temperature", "Temperature"), value: Icons.temp},
        {label: I18n.t("sensor.battery", "Battery"), value: Icons.battery},
        {label: I18n.t("sensor.signal", "Signal"), value: Icons.signal},
        {label: I18n.t("sensor.sampleRate", "Sample rate"), value: Icons.sampleRate},
        {label: I18n.t("sensor.accelerometer", "Accelerometer"), value: Icons.axis3d},
        {label: I18n.t("sensor.inclinometer", "Inclinometer"), value: Icons.angle},
        {label: I18n.t("sensor.gnss", "Location"), value: Icons.location},
        {label: I18n.t("sensor.deviceLink", "Device link"), value: Icons.connection},
        {label: I18n.t("sensor.charger", "Power"), value: Icons.plug},
        {label: I18n.t("common.warning", "Warning"), value: Icons.warning}
    ]

    function presetFor(metric) {
        return metricOptions.some(option => option.value === metric) ? metric : "";
    }

    function load(profile, streams, acquisition) {
        loading = true;
        family.currentIndex = profile.indexOf("beandevice_") === 0 ? 1 : profile === "custom" ? 2 : 0;
        mode.currentIndex = profile === "beandevice_inclinometer" ? 1 : profile === "beandevice_combo" ? 2 : 0;
        acquisitionMode.currentIndex = acquisition === "streaming" ? 1 : 0;
        loading = false;
        setStreams(streams);
    }

    function resetMotionStreams() {
        const auxiliary = [];
        if (beanDevice) {
            for (let i = 0; i < rows.count; ++i) {
                const row = rows.get(i);
                if (row.auxiliary)
                    auxiliary.push({
                        metric: row.metric,
                        preset: row.preset,
                        unit: row.unit,
                        metricIcon: row.metricIcon,
                        path: row.path,
                        edited: row.edited,
                        auxiliary: true
                    });
            }
        }
        setStreams([]);
        for (const stream of auxiliary)
            rows.append(stream);
    }

    function setStreams(streams) {
        rows.clear();
        if (streams && streams.length) {
            const auxiliary = [];
            for (const stream of streams) {
                const isAuxiliary = beanDevice && stream.metric !== "" && !(profiles[profile] || []).includes(stream.metric);
                const row = {
                    metric: stream.metric,
                    preset: form.presetFor(stream.metric),
                    unit: stream.unit || "",
                    metricIcon: stream.icon || "",
                    path: stream.path,
                    edited: true,
                    auxiliary: isAuxiliary
                };
                if (isAuxiliary)
                    auxiliary.push(row);
                else
                    rows.append(row);
            }
            for (const row of auxiliary)
                rows.append(row);
        } else {
            const metrics = custom || acquisition === "streaming" ? [""] : (profiles[profile] || []);
            for (const metric of metrics)
                rows.append({
                    metric: metric,
                    preset: "",
                    unit: "",
                    metricIcon: "",
                    path: "",
                    edited: false,
                    auxiliary: false
                });
        }
    }

    function values(managedRoute) {
        const streams = [];
        for (let i = 0; i < rows.count; ++i) {
            const editor = editors.itemAt(i);
            streams.push({
                metric: editor.metricValue,
                unit: editor.metricEditable ? editor.unit.trim() : "",
                icon: editor.metricEditable ? editor.metricIcon : "",
                path: managedRoute && !editor.auxiliary ? managedRoute : editor.pathValue
            });
        }
        return streams;
    }

    onAcquisitionChanged: {
        if (!loading && beanDevice && profiles[profile] !== undefined) {
            resetMotionStreams();
            if (acquisition === "streaming")
                automaticRequested = true;
        }
    }
    onProfileChanged: if (!loading && profiles[profile] !== undefined)
        resetMotionStreams()
    onProfilesChanged: if (!rows.count && profiles[profile] !== undefined)
        setStreams([])

    ListModel {
        id: rows
    }

    FieldLabel {
        visible: form.familyEditable
        labelText: I18n.t("sensorStreams.family", "Sensor type")
    }
    WinComboBox {
        id: family
        visible: form.familyEditable
        Layout.fillWidth: true
        textRole: "text"
        valueRole: "value"
        model: [
            {
                text: "NemoSense",
                value: "nemosense"
            },
            {
                text: "BeanDevice",
                value: "beandevice"
            },
            {
                text: I18n.t("sensorStreams.custom", "Custom"),
                value: "custom"
            }
        ]
    }

    FieldLabel {
        visible: family.currentIndex === 1
        labelText: I18n.t("sensorStreams.mode", "BeanDevice channels")
    }
    WinComboBox {
        id: mode
        visible: family.currentIndex === 1
        Layout.fillWidth: true
        textRole: "text"
        valueRole: "value"
        model: [
            {
                text: I18n.t("sensorStreams.accelerometer", "Accelerometer"),
                value: "accelerometer"
            },
            {
                text: I18n.t("sensorStreams.inclinometer", "Inclinometer"),
                value: "inclinometer"
            },
            {
                text: I18n.t("sensorStreams.combo", "Combo"),
                value: "combo"
            }
        ]
    }

    FieldLabel {
        visible: form.beanDevice
        labelText: I18n.t("sensorStreams.acquisition", "Acquisition mode")
    }

    WinComboBox {
        id: acquisitionMode
        visible: form.beanDevice
        Layout.fillWidth: true
        textRole: "text"
        valueRole: "value"
        model: [
            {
                text: I18n.t("sensorStreams.periodic", "Periodic (Low Duty Cycle)"),
                value: "periodic"
            },
            {
                text: I18n.t("sensorStreams.streaming", "Streaming"),
                value: "streaming"
            }
        ]
    }

    FieldLabel {
        labelText: I18n.t("sensorStreams.paths", "Node-RED WebSocket paths")
    }

    WinCheckBox {
        visible: !!form.managedPath
        checked: form.automaticRequested
        text: I18n.t("sensorStreams.provisionRoute", "Create the WebSocket route in Node-RED")
        onToggled: form.automaticRequested = checked
    }

    Repeater {
        id: editors
        model: rows

        ColumnLayout {
            id: editor
            required property int index
            required property string metric
            required property string preset
            required property string unit
            required property string metricIcon
            required property string path
            required property bool edited
            required property bool auxiliary
            readonly property bool metricEditable: form.custom || auxiliary
            readonly property string metricValue: metricEditable ? (preset || metric.trim()) : metric
            readonly property string suggestedPath: metricEditable || !form.deviceId.trim() ? "" : form.acquisition === "streaming" ? form.deviceId.trim() + "/STREAMING" : form.beanDevice ? form.deviceId.trim() + "/SENSOR/" + channelIds[metric] : form.basePath
            readonly property var channelIds: ({
                    "ACC/Z": 0,
                    "ACC/X": 1,
                    "ACC/Y": 2,
                    "ACC/ROLL": 3,
                    "ACC/PITCH": 4
                })
            readonly property string pathValue: pathField.text.trim()
            Layout.fillWidth: true

            Rectangle {
                visible: form.separateMetrics && editor.index > 0
                Layout.fillWidth: true
                Layout.preferredHeight: 1
                Layout.topMargin: Theme.mediumSpacing
                Layout.bottomMargin: Theme.smallSpacing
                color: Theme.border
            }

            FieldLabel {
                visible: editor.auxiliary && editor.index === form.motionStreamCount
                Layout.topMargin: 10
                labelText: I18n.t("sensorStreams.auxiliaryPaths", "Auxiliary WebSocket paths")
            }

            FieldLabel {
                visible: !editor.metricEditable && (editor.metric !== "" || form.acquisition === "streaming")
                labelText: editor.metric || I18n.t("sensorStreams.shared", "Shared channel stream")
            }

            function focusMetric() {
                metricPicker.forceActiveFocus(Qt.TabFocusReason);
            }

            WinComboBox {
                id: metricPicker
                objectName: "metricPicker"
                visible: editor.metricEditable
                Layout.fillWidth: true
                Accessible.name: I18n.t("sensorStreams.metric", "Metric name")
                textRole: "label"
                valueRole: "value"
                model: form.metricOptions
                currentIndex: Math.max(0, form.metricOptions.findIndex(option => option.value === editor.preset))
                onActivated: {
                    rows.setProperty(editor.index, "preset", currentValue);
                    if (!currentValue)
                        metricField.forceActiveFocus(Qt.TabFocusReason);
                }
            }

            WinTextField {
                id: metricField
                objectName: "customMetricName"
                visible: editor.metricEditable && !editor.preset
                Layout.fillWidth: true
                Accessible.name: placeholderText
                placeholderText: I18n.t("sensorStreams.metric", "Metric name")
                text: editor.metric
                onTextEdited: rows.setProperty(editor.index, "metric", text)
            }

            WinComboBox {
                objectName: "metricIconPicker"
                visible: editor.metricEditable
                Layout.fillWidth: true
                Accessible.name: I18n.t("sensorStreams.metricIcon", "Metric icon")
                textRole: "label"
                valueRole: "value"
                showValueIcon: true
                model: form.iconOptions
                currentIndex: Math.max(0, form.iconOptions.findIndex(option => option.value === editor.metricIcon))
                onActivated: rows.setProperty(editor.index, "metricIcon", currentIndex === 0 ? "" : currentValue)
            }

            GridLayout {
                Layout.fillWidth: true
                columns: 3

                WinTextField {
                    objectName: "metricUnit"
                    visible: editor.metricEditable
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.preferredWidth: 100
                    maximumLength: 64
                    Accessible.name: I18n.t("sensorStreams.unit", "Unit (optional)")
                    placeholderText: I18n.t("sensorStreams.unit", "Unit (optional)")
                    text: editor.unit
                    onTextEdited: rows.setProperty(editor.index, "unit", text)
                }

                WinTextField {
                    id: pathField
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Accessible.name: I18n.t("sensorStreams.paths", "Node-RED WebSocket paths")
                    placeholderText: "kai/sensors/device/metric"
                    readOnly: form.provisionRoute && !editor.auxiliary
                    text: readOnly ? form.managedPath : editor.edited ? editor.path : editor.suggestedPath
                    onTextEdited: {
                        rows.setProperty(editor.index, "path", text);
                        rows.setProperty(editor.index, "edited", true);
                    }
                }

                WinButton {
                    visible: editor.auxiliary || (form.custom && rows.count > 1)
                    iconName: Icons.trash
                    isDanger: true
                    text: I18n.t("common.delete", "Delete")
                    Accessible.name: editor.metricValue ? text + " " + editor.metricValue : text
                    onClicked: {
                        addMetricButton.forceActiveFocus(Qt.TabFocusReason);
                        rows.remove(editor.index);
                    }
                }
            }
        }
    }

    WinButton {
        id: addMetricButton
        visible: form.custom || form.beanDevice
        iconName: Icons.add
        text: form.beanDevice ? I18n.t("sensorStreams.addAuxiliary", "Add auxiliary metric") : I18n.t("sensorStreams.addMetric", "Add metric")
        onClicked: {
            rows.append({
                metric: "",
                preset: "",
                unit: "",
                metricIcon: "",
                path: "",
                edited: false,
                auxiliary: form.beanDevice
            });
            const editor = editors.itemAt(rows.count - 1);
            if (editor)
                editor.focusMetric();
        }
    }
}
