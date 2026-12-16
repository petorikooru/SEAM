import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtPositioning

import "../"
import "../common"
import "../dialogs"
import "../components/sensor"

Item {
    id: page

    property string sensorName: I18n.t("sensor.unknown", "Unknown Sensor")
    property var sensorData: ({})
    property bool isEditing: false
    readonly property bool splitStreams: !!sensorData.profile && sensorData.profile !== "nemosense"
    readonly property var streamMetrics: sensorData.profile_metrics || []
    readonly property bool hasAcceleration: !splitStreams || ["ACC/X", "ACC/Y", "ACC/Z"].some(metric => streamMetrics.includes(metric))
    readonly property bool hasInclination: !splitStreams || ["ACC/ROLL", "ACC/PITCH"].some(metric => streamMetrics.includes(metric))

    property var locationGroup: null
    readonly property var groupMarkerCoordinates: {
        if (!locationGroup)
            return [];
        const points = locationGroup.sensorCoordinates.filter(point => point.name !== sensorName);
        if (Number.isFinite(mapLat) && Number.isFinite(mapLon))
            points.push({name: sensorName, lat: mapLat, lon: mapLon});
        return points;
    }

    property real mapLat: -6.917464
    property real mapLon: 107.619123

    property string liveTemp: "-- °C"
    property string liveBattery: "-- %"
    property string liveSampleRate: "-- Hz"
    property string liveRssi: "-- dBm"
    property string liveSignalLabel: "Not Available"
    property string liveChargerStatus: "Not Available"
    property string livePowerSource: "--"
    property string liveMqttDeviceStatus: "Not Available"
    property string liveNtpStatus: "Not Available"
    property string liveLostSamples: "--"
    property string liveDataLatency: "--"
    property string liveDeviceType: "Sensor"

    readonly property int liveExpiryMs: 15000
    readonly property int nemosenseGnssExpiryMs: 30000
    readonly property int nemosenseDiagnosticExpiryMs: 60000
    property var liveReadings: Object.create(null)

    function readingExpiryMs(metric) {
        if (sensorData.profile !== "nemosense")
            return liveExpiryMs;

        // Dewesoft V26-2: ACC temperature, roll and pitch update at 1 Hz.
        // ACC axes are high-rate batched measurements. Keep these on the
        // normal freshness window rather than treating them as diagnostics.
        const fastMetrics = ["ACC/X", "ACC/Y", "ACC/Z", "ACC/TEMPERATURE", "ACC/ROLL", "ACC/PITCH"];
        if (fastMetrics.includes(metric))
            return liveExpiryMs;

        // This capture shows GNSS at ~10 s; firmware 4.7.2+ allows
        // configuration from 1 s upwards, so allow 3x the observed cadence.
        if (metric.startsWith("GNSS/") || metric.startsWith("GNSS_"))
            return nemosenseGnssExpiryMs;

        // Other VAR/battery diagnostics in the supplied capture recur at
        // ~20 s; 60 s is a 3x display grace period, not a device guarantee.
        return nemosenseDiagnosticExpiryMs;
    }

    function expireReadings(now) {
        let expired = false;
        const current = Object.create(null);
        for (const key of Object.keys(liveReadings)) {
            const reading = liveReadings[key];
            if (now - reading.receivedAt >= readingExpiryMs(key)) {
                delete liveReadings[key];
                expired = true;
            } else {
                current[key] = reading.value;
            }
        }
        if (expired) {
            resetLiveMetrics();
            updateLiveMetrics(current, true);
        }
    }

    property double monitoringStartedAt: Date.now()
    property double accelReceivedAt: 0
    property double inclineReceivedAt: 0
    property double freshnessNow: Date.now()

    Timer {
        interval: 1000
        running: page.visible
        repeat: true
        onTriggered: {
            page.freshnessNow = Date.now();
            page.expireReadings(page.freshnessNow);
        }
    }

    property bool inclPanMode: true
    property bool accelPanMode: true
    property bool isFrozen: false

    onIsFrozenChanged: {
        if (typeof backend !== "undefined")
            backend.setLiveChartsPaused(isFrozen);
        accelChart.frozen = isFrozen;
        inclinoChart.frozen = isFrozen;
        if (isFrozen)
            freezeAdjustTimer.restart();
        else {
            accelChart.resetView();
            inclinoChart.resetView();
        }
    }

    Timer {
        id: freezeAdjustTimer
        interval: 10
        repeat: false
        onTriggered: {
            accelChart.adjustFrozenRange();
            inclinoChart.adjustFrozenRange();
        }
    }

    Connections {
        target: typeof backend !== "undefined" ? backend : null

        function onIndicatorsUpdated(data) {
            if (data["device_id"] !== page.sensorName)
                return;
            const receivedAt = Date.now();
            if (["ACC/X", "ACC/Y", "ACC/Z"].some(key => typeof data[key] === "number" && isFinite(data[key])))
                page.accelReceivedAt = receivedAt;
            if (["ACC/ROLL", "ACC/PITCH"].some(key => typeof data[key] === "number" && isFinite(data[key])))
                page.inclineReceivedAt = receivedAt;
            page.freshnessNow = receivedAt;
            for (const key of Object.keys(data))
                page.liveReadings[key] = {
                    value: data[key],
                    receivedAt: receivedAt
                };
            page.updateLiveMetrics(data, false);

            let mapNeedsUpdate = false;
            if (data["GNSS_LAT"] !== undefined) {
                page.mapLat = Number(data["GNSS_LAT"]);
                mapNeedsUpdate = true;
            }
            if (data["GNSS_LON"] !== undefined) {
                page.mapLon = Number(data["GNSS_LON"]);
                mapNeedsUpdate = true;
            }
            if (mapNeedsUpdate)
                sensorMapCard.map.center = QtPositioning.coordinate(page.mapLat, page.mapLon);
        }
    }

    Component.onCompleted: {
        if (typeof backend !== "undefined")
            backend.setLiveChartsPaused(false);
    }

    Component.onDestruction: {
        if (typeof backend !== "undefined") {
            backend.setHistoryVisible(false);
            backend.setLiveChartsPaused(false);
            if (page.sensorName !== "")
                backend.registerLiveCharts(page.sensorName, null, null, null, null, null);
        }
    }

    function metricValue(data, keys) {
        if (!data)
            return undefined;
        for (let i = 0; i < keys.length; ++i) {
            const value = data[keys[i]];
            if (value !== undefined && value !== null && value !== "")
                return value;
        }
        return undefined;
    }

    function formatMetric(value, decimals, suffix, fallback) {
        const numeric = Number(value);
        return isFinite(numeric) ? numeric.toFixed(decimals) + suffix : fallback;
    }

    function resetLiveMetrics() {
        liveTemp = "-- °C";
        liveBattery = "-- %";
        liveSampleRate = "-- Hz";
        liveRssi = "-- dBm";
        liveSignalLabel = "Not Available";
        liveChargerStatus = "Not Available";
        livePowerSource = "--";
        liveMqttDeviceStatus = "Not Available";
        liveNtpStatus = "Not Available";
        liveLostSamples = "--";
        liveDataLatency = "--";
    }

    function updateLiveMetrics(data, replaceMissing) {
        if (!data)
            return;
        if (auxiliaryGrid.visible && typeof backend !== "undefined" && backend)
            auxiliaryGrid.liveUnits = backend.liveMetricUnits(sensorName);
        auxiliaryGrid.updateValues(data, replaceMissing);
        const temp = metricValue(data, ["ACC/TEMPERATURE", "TEMPERATURE", "temp", "temperature"]);
        const battery = metricValue(data, ["BATTERY", "BAT_FUEL_GAUGE_REPSOC", "battery"]);
        const rssi = metricValue(data, ["CELLULAR_RSSI", "SIGNAL", "RSSI", "cellular_rssi"]);
        const sampleRate = metricValue(data, ["INFERRED_SAMPLE_RATE", "INFERED_SAMPLE_RATE", "inferred_sample_rate", "infered_sample_rate", "sample_rate"]);

        if (temp !== undefined)
            liveTemp = formatMetric(temp, 2, " °C", liveTemp);
        else if (replaceMissing)
            liveTemp = "-- °C";
        if (battery !== undefined)
            liveBattery = formatMetric(battery, 1, " %", liveBattery);
        else if (replaceMissing)
            liveBattery = "-- %";
        if (rssi !== undefined)
            liveRssi = formatMetric(rssi, 0, " dBm", liveRssi);
        else if (replaceMissing)
            liveRssi = "-- dBm";
        if (sampleRate !== undefined)
            liveSampleRate = formatMetric(sampleRate, 1, " Hz", liveSampleRate);
        else if (replaceMissing)
            liveSampleRate = "-- Hz";

        const signalLabel = metricValue(data, ["SIGNAL_STRENGTH_LABEL", "signal_strength_label"]);
        if (signalLabel !== undefined)
            liveSignalLabel = String(signalLabel);
        const charger = metricValue(data, ["BAT_CHARGER_STATUS_LABEL", "BATTERY_CHARGER_LABEL"]);
        if (charger !== undefined)
            liveChargerStatus = String(charger);
        const power = metricValue(data, ["POWER_SOURCE_LABEL"]);
        if (power !== undefined)
            livePowerSource = String(power);
        const mqtt = metricValue(data, ["MQTT_DEVICE_STATUS"]);
        if (mqtt !== undefined)
            liveMqttDeviceStatus = String(mqtt);
        else if (data["MQTT_IS_CONNECTION_OK"] !== undefined)
            liveMqttDeviceStatus = Number(data["MQTT_IS_CONNECTION_OK"]) === 1 ? "ok" : "down";
        const ntp = metricValue(data, ["NTP_STATUS"]);
        if (ntp !== undefined)
            liveNtpStatus = String(ntp);
        else if (data["NTP_IS_CONNECTION_OK"] !== undefined)
            liveNtpStatus = Number(data["NTP_IS_CONNECTION_OK"]) === 1 ? "ok" : "down";
        if (data["ACC_LOST_SAMPLES_COUNT"] !== undefined)
            liveLostSamples = formatMetric(data["ACC_LOST_SAMPLES_COUNT"], 0, "", liveLostSamples);
        if (data["DATA_LATENCY_SECONDS"] !== undefined && Number(data["DATA_LATENCY_SECONDS"]) >= 0) {
            const latency = Number(data["DATA_LATENCY_SECONDS"]);
            liveDataLatency = latency < 1 ? (latency * 1000).toFixed(0) + " ms" : latency.toFixed(2) + " s";
        }
        if (data["DEVICE_TYPE"] !== undefined && data["DEVICE_TYPE"] !== "")
            liveDeviceType = data["DEVICE_TYPE"];
    }

    function loadSensorMeta() {
        sensorData = typeof backend !== "undefined" ? (backend.getSensorData(sensorName, false) || ({})) : ({});
        mapLat = Number(sensorData.GNSS_LAT ?? sensorData.gnss_lat ?? -6.917464);
        mapLon = Number(sensorData.GNSS_LON ?? sensorData.gnss_lon ?? 107.619123);
        const location = sensorData.location_name && backend.getLocationData(sensorData.location_name);
        locationGroup = location && location.name ? {
            name: location.name, lat: Number(location.lat), lon: Number(location.lon),
            colorIndex: backend.getLocationNames().indexOf(location.name),
            sensorCoordinates: location.sensorCoordinates || []
        } : null;

        resetLiveMetrics();
        const current = Object.create(null);
        for (const key of Object.keys(liveReadings))
            current[key] = liveReadings[key].value;
        updateLiveMetrics(current, true);
        liveDeviceType = sensorData["DEVICE_TYPE"] || sensorData.device_type || liveDeviceType;
        sensorMapCard.recenter();
    }

    function registerCharts() {
        if (typeof backend === "undefined")
            return;
        backend.registerLiveCharts(sensorName, accelChart.seriesAt(0), accelChart.seriesAt(1), accelChart.seriesAt(2), inclinoChart.seriesAt(0), inclinoChart.seriesAt(1));
    }

    function loadData() {
        loadSensorMeta();
        renderTimer.restart();
    }

    Timer {
        id: renderTimer
        interval: 30
        repeat: false
        onTriggered: page.registerCharts()
    }

    Timer {
        id: lazyLoadTimer
        interval: 20
        running: true
        repeat: false
        onTriggered: page.loadData()
    }

    onSensorNameChanged: {
        liveReadings = Object.create(null);
        resetLiveMetrics();
        auxiliaryGrid.liveUnits = ({});
        auxiliaryGrid.updateValues({}, true);
        freshnessNow = Date.now();
        monitoringStartedAt = freshnessNow;
        accelReceivedAt = 0;
        inclineReceivedAt = 0;
        isFrozen = false;
        accelChart.clearSeries();
        inclinoChart.clearSeries();
        lazyLoadTimer.restart();
    }

    FadingScrollView {
        id: sensorScroll
        objectName: "sensorScroll"
        anchors.fill: parent
        anchors.margins: 24
        anchors.rightMargin: 0
        rightPadding: 24
        clip: true
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

        ColumnLayout {
            width: parent.width
            height: Math.max(implicitHeight, sensorScroll.availableHeight)
            spacing: 16

            GridLayout {
                id: sensorIdentityMapGrid
                objectName: "sensorIdentityMapGrid"
                Layout.fillWidth: true
                columns: width >= 960 ? 2 : 1
                columnSpacing: 16
                rowSpacing: 16

                SensorHeaderCard {
                    id: sensorHeaderCard
                    objectName: "sensorHeaderCardInstance"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumWidth: 340
                    Layout.minimumHeight: 320
                    Layout.alignment: Qt.AlignTop
                    sensorName: page.sensorName
                    sensorData: page.sensorData
                    editing: page.isEditing
                    onEditRequested: page.isEditing = true
                    onSettingsRequested: {
                        advancedSettingsDialog.sensorName = page.sensorName;
                        advancedSettingsDialog.loadSettings();
                        advancedSettingsDialog.open();
                    }
                    onHistoryRequested: historyChartDialog.openHistory(page.sensorName)
                    onDeleteRequested: {
                        if (typeof root !== "undefined")
                            root.confirmDeletion("sensor", page.sensorName);
                    }
                    onCancelRequested: {
                        page.isEditing = false;
                        page.loadSensorMeta();
                    }
                    onSaveRequested: (newName, newDescription) => {
                        if (typeof backend === "undefined")
                            return;
                        const success = backend.updateSensorMeta(page.sensorName, newName, newDescription);
                        if (success) {
                            page.sensorName = newName.trim();
                            if (typeof root !== "undefined")
                                root.activePage = "sensor_" + page.sensorName;
                            page.isEditing = false;
                            page.loadData();
                        }
                    }
                }

                SensorMapCard {
                    id: sensorMapCard
                    objectName: "sensorMapCardInstance"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumWidth: 340
                    Layout.minimumHeight: 320
                    sensorName: page.sensorName
                    latitude: page.mapLat
                    longitude: page.mapLon
                    groups: page.locationGroup ? [page.locationGroup] : []
                    markerGroups: page.locationGroup ? [Object.assign({}, page.locationGroup, {
                        sensorCoordinates: page.groupMarkerCoordinates
                    })] : []
                }
            }

            SensorMetricsGrid {
                id: sensorMetricsGrid
                visible: page.sensorData.profile !== "custom"
                objectName: "sensorMetricsGrid"
                Layout.fillWidth: true
                temperature: page.liveTemp
                battery: page.liveBattery
                sampleRate: page.liveSampleRate
                signalLabel: page.liveSignalLabel
                rssi: page.liveRssi
                chargerStatus: page.liveChargerStatus
                powerSource: page.livePowerSource
                mqttStatus: page.liveMqttDeviceStatus
                ntpStatus: page.liveNtpStatus
                lostSamples: page.liveLostSamples
                latency: page.liveDataLatency
            }

            AuxiliaryMetricsGrid {
                id: auxiliaryGrid
                streams: page.sensorData.streams || []
                showAllConfigured: page.sensorData.profile === "custom"
            }

            GridLayout {
                id: motionChartsGrid
                objectName: "motionChartsGrid"
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: page.hasAcceleration || page.hasInclination
                Layout.minimumHeight: columns === 2 || !page.hasAcceleration || !page.hasInclination ? 520 : 1056
                columns: width >= 980 ? 2 : 1
                columnSpacing: 16
                rowSpacing: 16

                MotionChartPanel {
                    id: accelPanel
                    staleSeconds: Math.max(0, Math.floor((page.freshnessNow - (page.accelReceivedAt || page.monitoringStartedAt)) / 1000))
                    hasLiveSamples: page.accelReceivedAt > 0
                    onHistoryRequested: historyChartDialog.openMotion(page.sensorName, "ACC/X,ACC/Y,ACC/Z")
                    visible: page.hasAcceleration
                    Layout.columnSpan: page.hasInclination ? 1 : motionChartsGrid.columns
                    objectName: "accelPanel"
                    titleText: I18n.t("sensor.accelerometer", "Accelerometer")
                    iconText: Icons.axis3d
                    iconColor: Theme.info
                    frozen: page.isFrozen
                    panMode: page.accelPanMode
                    seriesModel: [
                        {
                            "label": "X",
                            "color": Theme.axisX,
                            "visible": true
                        },
                        {
                            "label": "Y",
                            "color": Theme.axisY,
                            "visible": true
                        },
                        {
                            "label": "Z",
                            "color": Theme.axisZ,
                            "visible": true
                        }
                    ]
                    onFreezeToggled: page.isFrozen = !page.isFrozen
                    onPanModeToggled: page.accelPanMode = !page.accelPanMode
                    onResetRequested: accelChart.resetView()
                    onSeriesToggled: (index, checked) => accelChart.setSeriesVisible(index, checked)

                    MotionChart {
                        id: accelChart
                        autoScaleY: accelPanel.autoScaleY
                        anchors.fill: parent
                        frozen: page.isFrozen
                        panMode: page.accelPanMode
                        yAxisTitle: I18n.t("sensor.accelAxis", "Accel (g)")
                        defaultYMin: -accelPanel.yLimit
                        defaultYMax: accelPanel.yLimit
                        initialXMax: 60
                        seriesDefinitions: [
                            {
                                "name": "X Axis",
                                "color": Theme.axisX
                            },
                            {
                                "name": "Y Axis",
                                "color": Theme.axisY
                            },
                            {
                                "name": "Z Axis",
                                "color": Theme.axisZ
                            }
                        ]
                    }
                }

                MotionChartPanel {
                    id: inclinoPanel
                    inclination: true
                    staleSeconds: Math.max(0, Math.floor((page.freshnessNow - (page.inclineReceivedAt || page.monitoringStartedAt)) / 1000))
                    hasLiveSamples: page.inclineReceivedAt > 0
                    onHistoryRequested: historyChartDialog.openMotion(page.sensorName, "ACC/PITCH,ACC/ROLL")
                    visible: page.hasInclination
                    Layout.columnSpan: page.hasAcceleration ? 1 : motionChartsGrid.columns
                    objectName: "inclinoPanel"
                    titleText: I18n.t("sensor.inclinometer", "Inclinometer")
                    iconText: Icons.angle
                    iconColor: Theme.warning
                    frozen: page.isFrozen
                    panMode: page.inclPanMode
                    seriesModel: [
                        {
                            "label": "Pitch",
                            "color": Theme.pitch,
                            "visible": true
                        },
                        {
                            "label": "Roll",
                            "color": Theme.roll,
                            "visible": true
                        }
                    ]
                    onFreezeToggled: page.isFrozen = !page.isFrozen
                    onPanModeToggled: page.inclPanMode = !page.inclPanMode
                    onResetRequested: inclinoChart.resetView()
                    onSeriesToggled: (index, checked) => inclinoChart.setSeriesVisible(index, checked)

                    MotionChart {
                        id: inclinoChart
                        autoScaleY: inclinoPanel.autoScaleY
                        anchors.fill: parent
                        frozen: page.isFrozen
                        panMode: page.inclPanMode
                        yAxisTitle: I18n.t("sensor.angleAxis", "Angle (°)")
                        defaultYMin: -inclinoPanel.yLimit
                        defaultYMax: inclinoPanel.yLimit
                        initialXMax: 60
                        seriesDefinitions: [
                            {
                                "name": "Pitch",
                                "color": Theme.pitch
                            },
                            {
                                "name": "Roll",
                                "color": Theme.roll
                            }
                        ]
                    }
                }
            }

            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: 24
            }
        }
    }

    HistoryChartDialog {
        id: historyChartDialog
    }
    SensorSettings {
        id: advancedSettingsDialog
        objectName: "advancedSettingsDialog"
        onSettingsApplied: page.loadData()
    }
}
