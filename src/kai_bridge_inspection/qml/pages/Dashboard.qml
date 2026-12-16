import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtLocation
import QtPositioning

import ".."
import "../common"
import "../components"

Page {
    id: page

    property var appBackend: typeof backend !== "undefined" ? backend : null
    property var daemonApi: typeof daemonController !== "undefined" ? daemonController : null
    property var locations: []
    property var filteredLocations: []
    property string viewMode: "grid"
    readonly property bool mapView: viewMode === "map"
    property int totalSensors: 0
    property int cardColumns: width >= 1180 ? 3 : (width >= 760 ? 2 : 1)
    property int metricColumns: width >= 1050 ? 4 : (width >= 650 ? 2 : 1)

    background: Rectangle {
        color: Theme.surface
    }

    function loadLocations() {
        const names = appBackend ? appBackend.getLocationNames() : [];
        const index = appBackend ? appBackend.getSidebarSearchIndex() : ({});
        let nextLocations = [];
        let sensorTotal = 0;
        for (let i = 0; i < names.length; ++i) {
            const raw = appBackend ? appBackend.getLocationData(names[i]) : ({});
            const sensors = raw.sensors || [];
            sensorTotal += sensors.length;
            nextLocations.push({
                "key": names[i],
                "name": raw.name || names[i],
                "description": raw.description || "No location description has been provided.",
                "lat": Number(raw.lat || 0),
                "lon": Number(raw.lon || 0),
                "sensors": sensors,
                "sensorCoordinates": raw.sensorCoordinates || [],
                "colorIndex": i,
                "searchText": index[names[i]] || names[i].toLowerCase()
            });
        }
        locations = nextLocations;
        totalSensors = sensorTotal;
        searchTimer.stop();
        filterLocations();
    }

    function filterLocations() {
        const term = searchField.text.toLowerCase().trim();
        if (term.length === 0) {
            filteredLocations = locations;
            return;
        }
        filteredLocations = locations.filter(location => location.searchText.includes(term));
    }

    function openLocation(locationKey) {
        if (typeof root !== "undefined" && root.navigateTo)
            root.navigateTo("loc_" + locationKey, "pages/Location.qml", {
                "locationName": locationKey
            });
    }

    function addLocation() {
        if (typeof root !== "undefined" && root.openAddLocation)
            root.openAddLocation();
    }

    function addSensor(locationKey) {
        if (typeof root !== "undefined" && root.openAddSensor)
            root.openAddSensor(locationKey);
    }

    Timer {
        id: searchTimer
        interval: 120
        onTriggered: page.filterLocations()
    }

    Component.onCompleted: loadLocations()

    Connections {
        target: page.appBackend
        function onLocationAdded() {
            page.loadLocations();
        }
        function onSensorAdded() {
            page.loadLocations();
        }
    }

    LocationGroupRegions {
        id: dashboardRegions
        groups: page.filteredLocations
    }

    onMapViewChanged: if (mapView) Qt.callLater(fitLocationMap)

    function fitLocationMap() {
        if (mapView && locationMap.mapReady && dashboardRegions.count)
            locationMap.fitViewportToVisibleMapItems();
    }

    LocationMapSensors {
        id: dashboardMapSensors
        groups: page.filteredLocations
    }

    Timer {
        interval: 8000
        running: page.visible && !!page.appBackend
        repeat: true
        triggeredOnStart: true
        onTriggered: page.appBackend.refreshInfluxConnectionStatus()
    }

    Plugin {
        id: osmPlugin
        name: "osm"
    }

    component ActionButton: Button {
        id: control
        property bool accent: false
        property bool danger: false
        property string iconText: ""

        implicitHeight: 38
        padding: 0
        hoverEnabled: true

        background: Rectangle {
            radius: 9
            color: !control.enabled ? Theme.controlDisabled : control.accent ? (control.down ? Theme.accentPressed : (control.hovered ? Theme.accentHover : Theme.accent)) : control.danger ? (control.down ? Theme.destructivePressed : control.hovered ? Theme.destructiveHover : Theme.destructiveFill) : control.down ? Theme.controlPressed : (control.hovered ? Theme.controlHover : Theme.controlBg)
            border.color: control.accent ? "transparent" : (control.danger ? Theme.danger : Theme.border)
            border.width: control.accent ? 0 : 1
        }

        contentItem: Item {
            implicitWidth: buttonContent.implicitWidth
            implicitHeight: buttonContent.implicitHeight
            Row {
                id: buttonContent
                anchors.centerIn: parent
                spacing: 8
                LucideIcon {
                    visible: control.iconText.length > 0
                    icon: control.iconText
                    size: Theme.iconSizeSmall
                    color: !control.enabled ? Theme.disabledText : control.accent ? Theme.accentText : control.danger ? "white" : Theme.text
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    visible: control.text.length > 0
                    text: control.text
                    color: !control.enabled ? Theme.disabledText : control.accent ? Theme.accentText : control.danger ? "white" : Theme.text
                    font.family: Theme.fontFamily
                    font.pixelSize: 12
                    font.bold: control.accent
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }
    }

    component LocationCard: Rectangle {
        id: card
        required property var location
        readonly property bool listMode: page.viewMode === "list"
        readonly property bool compactActions: listMode && width < 720

        Layout.fillWidth: true
        Layout.minimumWidth: 280
        Layout.preferredHeight: listMode ? Math.max(86, locationContent.implicitHeight + 32) : 238
        radius: 12
        color: Theme.card
        border.color: cardHover.containsMouse ? Theme.accent : Theme.border
        border.width: cardHover.containsMouse ? 2 : 1

        Behavior on border.color {
            ColorAnimation {
                duration: 140
            }
        }

        MouseArea {
            id: cardHover
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.NoButton
        }

        GridLayout {
            id: locationContent
            anchors.fill: parent
            anchors.margins: 16
            columns: card.listMode ? 2 : 1
            columnSpacing: 12
            rowSpacing: card.listMode ? 6 : 12

            RowLayout {
                Layout.row: 0
                Layout.column: 0
                Layout.fillWidth: true
                spacing: 11

                GridLayout {
                    Layout.fillWidth: true
                    columns: card.listMode ? 2 : 1
                    columnSpacing: 10
                    rowSpacing: 2
                    Text {
                        text: card.location.name
                        color: Theme.text
                        font.family: Theme.fontFamily
                        font.pixelSize: 17
                        font.bold: true
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                    }

                    RowLayout {
                        Layout.fillWidth: !card.listMode
                        spacing: 8
                        LucideIcon {
                            icon: Icons.mapPin
                            size: Theme.iconSizeSmall
                            color: Theme.mutedText
                        }
                        Text {
                            text: card.location.lat.toFixed(5) + ", " + card.location.lon.toFixed(5)
                            color: Theme.mutedText
                            font.family: Theme.fontFamily
                            font.pixelSize: 11
                            elide: Text.ElideRight
                        }
                        Text {
                            text: " - "
                            color: Theme.mutedText
                            font.family: Theme.fontFamily
                            font.pixelSize: 11
                            elide: Text.ElideRight
                        }
                        Text {
                            text: card.location.sensors.length + (card.location.sensors.length === 1 ? (card.listMode ? " sensor" : " configured sensor") : (card.listMode ? " sensors" : " configured sensors"))
                            color: Theme.subText
                            font.family: Theme.fontFamily
                            font.pixelSize: 11
                        }
                    }
                }
            }

            Rectangle {
                Layout.row: 1
                visible: !card.listMode
                Layout.fillWidth: true
                Layout.preferredHeight: 1
                color: Theme.border
            }

            Text {
                Layout.row: card.listMode ? 1 : 2
                Layout.column: 0
                Layout.columnSpan: card.listMode ? 2 : 1
                visible: text.length > 0
                text: card.location.description
                color: Theme.subText
                font.family: Theme.fontFamily
                font.pixelSize: 12
                wrapMode: Text.WordWrap
                maximumLineCount: page.viewMode === "list" ? 1 : 3
                elide: Text.ElideRight
                Layout.fillWidth: true
            }

            Item {
                Layout.row: 3
                visible: !card.listMode
                Layout.fillHeight: true
            }

            RowLayout {
                Layout.row: card.listMode ? 0 : 4
                Layout.column: card.listMode ? 1 : 0
                Layout.fillWidth: !card.listMode
                Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                spacing: 8

                ActionButton {
                    text: card.compactActions ? "" : I18n.t("common.open", "Open")
                    Accessible.name: I18n.t("common.open", "Open")
                    iconText: Icons.chevronRight
                    accent: true
                    Layout.preferredWidth: card.compactActions ? 38 : 96
                    onClicked: page.openLocation(card.location.key)
                }
                ActionButton {
                    text: card.compactActions ? "" : I18n.t("nav.addSensor", "Add sensor")
                    Accessible.name: I18n.t("nav.addSensor", "Add sensor")
                    iconText: Icons.add
                    Layout.preferredWidth: card.compactActions ? 38 : 112
                    onClicked: page.addSensor(card.location.key)
                }
                Item {
                    visible: !card.listMode
                    Layout.fillWidth: true
                }
                ActionButton {
                    text: "Delete"
                    iconText: Icons.trash
                    danger: true
                    Accessible.name: I18n.t("nav.deleteLocation", "Delete location")
                    Layout.preferredWidth: card.compactActions ? 38 : 96
                    onClicked: root.confirmDeletion("location", card.location.key)
                    ThemedToolTip {
                        visible: parent.hovered
                        text: I18n.t("nav.deleteLocation", "Delete location")
                    }
                }
            }
        }
    }

    FadingScrollView {
        id: scroller
        anchors.fill: parent
        clip: true
        contentWidth: availableWidth
        contentHeight: contentColumn.implicitHeight + pageMargin * 2
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        property int pageMargin: page.width < 720 ? 16 : 24

        ColumnLayout {
            id: contentColumn
            width: Math.max(0, scroller.availableWidth - scroller.pageMargin * 2)
            x: scroller.pageMargin
            y: scroller.pageMargin
            spacing: 20

            RowLayout {
                Layout.fillWidth: true
                spacing: 16

                SectionHeader {
                    title: "Structure Inspection Dashboard"
                    subtitle: "Operational overview of bridge locations, sensors, Node-RED streams, and inspection telemetry."
                    Layout.fillWidth: true
                }

                ActionButton {
                    visible: page.width >= 760
                    text: I18n.t("nav.addLocation", "Add location")
                    iconText: Icons.add
                    accent: true
                    Layout.preferredWidth: 128
                    onClicked: page.addLocation()
                }
            }

            GridLayout {
                Layout.fillWidth: true
                columns: page.metricColumns
                rowSpacing: 14
                columnSpacing: 14

                MetricTile {
                    label: "Structure locations"
                    artwork: Qt.resolvedUrl("../assets/structure-bridge.jpg")
                    value: String(page.locations.length)
                    iconText: Icons.location
                    accentColor: Theme.accent
                }
                MetricTile {
                    label: "Registered sensors"
                    artwork: Qt.resolvedUrl("../assets/sensors/nemosense.jpg")
                    value: String(page.totalSensors)
                    iconText: Icons.sensor
                    accentColor: Theme.info
                }
                MetricTile {
                    label: "Node-RED"
                    artwork: Qt.resolvedUrl("../assets/node-red.png")
                    openLabel: I18n.t("nodeRed.title", "Node-RED workspace")
                    onOpenRequested: if (typeof root !== "undefined") root.navigateTo("nodered", "pages/NodeRed.qml", {})
                    value: page.daemonApi ? page.daemonApi.state : "Unavailable"
                    iconText: Icons.sync
                    spinning: !!page.daemonApi && page.daemonApi.nodeRedConnecting
                    accentColor: page.daemonApi && page.daemonApi.running ? Theme.success : Theme.warning
                }
                MetricTile {
                    readonly property string connection: page.appBackend ? page.appBackend.influxConnectionStatus : "unconfigured"
                    label: I18n.t("influx.statusTitle", "InfluxDB connection")
                    artwork: Qt.resolvedUrl("../assets/influxdb.png")
                    value: {
                        switch (connection) {
                        case "connected": return I18n.t("common.connected", "Connected");
                        case "unreachable": return I18n.t("influx.unreachable", "Unavailable");
                        case "checking": return I18n.t("influx.testing", "Testing…");
                        default: return I18n.t("influx.notConfigured", "Not configured");
                        }
                    }
                    iconText: connection === "checking" ? Icons.sync : Icons.database
                    spinning: connection === "checking"
                    accentColor: connection === "connected" ? Theme.success
                        : connection === "unreachable" ? Theme.danger : Theme.mutedText
                    openLabel: I18n.t("influx.webTitle", "InfluxDB workspace")
                    onOpenRequested: if (typeof root !== "undefined") root.navigateTo("influxdb", "pages/InfluxDB.qml", {})
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: page.width < 650 ? 112 : 68
                radius: 12
                color: Theme.card
                border.color: Theme.border

                GridLayout {
                    anchors.fill: parent
                    anchors.margins: 12
                    columns: page.width < 650 ? 1 : 3
                    columnSpacing: 12
                    rowSpacing: 8

                    Rectangle {
                        Layout.preferredWidth: page.width < 650 ? -1 : 278
                        Layout.fillWidth: page.width < 650
                        Layout.preferredHeight: 40
                        radius: 10
                        color: Theme.controlBg
                        border.color: Theme.border

                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: 4
                            spacing: 4

                            WinButton {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                padding: 0
                                onClicked: page.viewMode = "grid"
                                background: Rectangle {
                                    radius: 7
                                    color: page.viewMode === "grid" ? Theme.accent : "transparent"
                                }
                                iconName: Icons.dashboard
                                text: "Grid"
                                isAccent: page.viewMode === "grid"
                            }

                            WinButton {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                padding: 0
                                onClicked: page.viewMode = "list"
                                background: Rectangle {
                                    radius: 7
                                    color: page.viewMode === "list" ? Theme.accent : "transparent"
                                }
                                iconName: "list"
                                text: I18n.t("locations.list", "List")
                                isAccent: page.viewMode === "list"
                            }

                            WinButton {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                padding: 0
                                onClicked: page.viewMode = "map"
                                background: Rectangle {
                                    radius: 7
                                    color: page.mapView ? Theme.accent : "transparent"
                                }
                                iconName: Icons.mapPin
                                text: "Map"
                                isAccent: page.mapView
                            }
                        }
                    }

                    Item {
                        visible: page.width >= 650
                        Layout.fillWidth: true
                    }

                    WinTextField {
                        id: searchField
                        Layout.fillWidth: page.width < 650
                        Layout.preferredWidth: page.width >= 650 ? Math.min(330, page.width * 0.32) : -1
                        Layout.preferredHeight: 40
                        placeholderText: I18n.t("nav.search", "Search locations or sensors...")
                        color: Theme.text
                        placeholderTextColor: Theme.mutedText
                        font.family: Theme.fontFamily
                        font.pixelSize: 12
                        leftPadding: 38
                        rightPadding: 12
                        onTextChanged: searchTimer.restart()

                        background: Rectangle {
                            radius: 9
                            color: searchField.activeFocus ? Theme.controlFocus : Theme.controlBg
                            border.color: searchField.activeFocus ? Theme.accent : Theme.border
                            border.width: searchField.activeFocus ? 2 : 1
                            LucideIcon {
                                anchors.left: parent.left
                                anchors.leftMargin: 13
                                anchors.verticalCenter: parent.verticalCenter
                                icon: Icons.search
                                size: Theme.iconSizeSmall
                                color: searchField.activeFocus ? Theme.accent : Theme.mutedText
                            }
                        }
                    }
                }
            }

            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: 310
                visible: page.filteredLocations.length === 0

                ColumnLayout {
                    anchors.centerIn: parent
                    spacing: 12
                    LucideIcon {
                        icon: page.locations.length === 0 ? Icons.location : Icons.search
                        size: 54
                        color: Theme.mutedText
                        opacity: 0.55
                        Layout.alignment: Qt.AlignHCenter
                    }
                    Text {
                        text: page.locations.length === 0 ? "No bridge locations have been configured." : "No locations match the current search."
                        color: Theme.subText
                        font.family: Theme.fontFamily
                        font.pixelSize: 14
                        Layout.alignment: Qt.AlignHCenter
                    }
                    ActionButton {
                        visible: page.locations.length === 0
                        text: I18n.t("nav.addLocation", "Add location")
                        iconText: Icons.add
                        accent: true
                        Layout.preferredWidth: 150
                        Layout.alignment: Qt.AlignHCenter
                        onClicked: page.addLocation()
                    }
                }
            }

            GridLayout {
                visible: !page.mapView && page.filteredLocations.length > 0
                Layout.fillWidth: true
                columns: page.viewMode === "list" ? 1 : page.cardColumns
                columnSpacing: 16
                rowSpacing: 16

                Repeater {
                    model: page.filteredLocations
                    LocationCard {
                        required property var modelData
                        location: modelData
                    }
                }
            }

            Rectangle {
                visible: page.mapView && page.filteredLocations.length > 0
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(450, page.height - 330)
                radius: 12
                color: Theme.card
                border.color: Theme.border
                clip: true

                Map {
                    id: locationMap
                    anchors.fill: parent
                    anchors.margins: 1
                    plugin: osmPlugin
                    zoomLevel: 5
                    minimumZoomLevel: 2
                    maximumZoomLevel: 20
                    center: page.filteredLocations.length > 0 ? QtPositioning.coordinate(page.filteredLocations[0].lat, page.filteredLocations[0].lon) : QtPositioning.coordinate(-2.5, 118.0)

                    onMapReadyChanged: if (mapReady) Qt.callLater(page.fitLocationMap)

                    LocationGroupAreas {
                        model: dashboardRegions
                    }

                    LocationSensorMapItems {
                        model: dashboardMapSensors
                        onSensorSelected: function (sensorName) {
                            if (typeof root !== "undefined" && root.navigateTo)
                                root.navigateTo("sensor_" + sensorName, "pages/Sensor.qml", {"sensorName": sensorName});
                        }
                    }

                    MapItemView {
                        model: dashboardRegions
                        delegate: MapQuickItem {
                            id: groupLabel
                            required property string groupKey
                            required property string groupName
                            required property int colorIndex
                            required property real centerLat
                            required property real centerLon

                            z: 3
                            coordinate: QtPositioning.coordinate(centerLat, centerLon)
                            anchorPoint.x: groupButton.width / 2
                            anchorPoint.y: groupButton.height + 16

                            sourceItem: Button {
                                id: groupButton
                                text: groupLabel.groupName
                                padding: 6
                                hoverEnabled: true
                                onClicked: page.openLocation(groupLabel.groupKey)
                                background: Rectangle {
                                    radius: 5
                                    color: Theme.card
                                    border.color: Theme.locationGroupColor(groupLabel.colorIndex)
                                }
                                contentItem: Text {
                                    text: groupButton.text
                                    color: Theme.text
                                    font.pixelSize: 12
                                    font.bold: true
                                }
                            }
                        }
                    }

                    WheelHandler {
                        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                        onWheel: function (event) {
                            locationMap.zoomLevel = Math.max(locationMap.minimumZoomLevel, Math.min(locationMap.maximumZoomLevel, locationMap.zoomLevel + (event.angleDelta.y > 0 ? 0.75 : -0.75)));
                        }
                    }

                    DragHandler {
                        id: dashboardMapDrag
                        target: null
                        acceptedButtons: Qt.LeftButton
                        property real lastX: 0
                        property real lastY: 0
                        onActiveChanged: {
                            if (active) {
                                lastX = translation.x;
                                lastY = translation.y;
                            }
                        }
                        onTranslationChanged: {
                            if (!active)
                                return;
                            const dx = translation.x - lastX;
                            const dy = translation.y - lastY;
                            locationMap.pan(Math.round(-dx), Math.round(-dy));
                            lastX = translation.x;
                            lastY = translation.y;
                        }
                    }

                    PinchHandler {
                        target: null
                        property real startZoom: 0
                        onActiveChanged: if (active)
                            startZoom = locationMap.zoomLevel
                        onScaleChanged: {
                            if (active)
                                locationMap.zoomLevel = Math.max(locationMap.minimumZoomLevel, Math.min(locationMap.maximumZoomLevel, startZoom + Math.log(scale) / Math.log(2)));
                        }
                    }

                    TapHandler {
                        acceptedButtons: Qt.LeftButton
                        onDoubleTapped: function (eventPoint) {
                            locationMap.center = locationMap.toCoordinate(eventPoint.position);
                            locationMap.zoomLevel = Math.min(locationMap.maximumZoomLevel, locationMap.zoomLevel + 1);
                        }
                    }
                }

                Rectangle {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.margins: 14
                    width: mapCaptionRow.implicitWidth + 24
                    height: 42
                    radius: 10
                    color: Theme.card
                    border.color: Theme.border

                    Row {
                        id: mapCaptionRow
                        anchors.centerIn: parent
                        spacing: 8
                        LucideIcon {
                            icon: Icons.location
                            color: Theme.accent
                            size: Theme.iconSizeSmall
                        }
                        Text {
                            text: page.filteredLocations.length === 1
                                ? I18n.t("locations.mapCountOne", "%1 Location Group").arg(page.filteredLocations.length)
                                : I18n.t("locations.mapCountMany", "%1 Location Groups").arg(page.filteredLocations.length)
                            color: Theme.text
                            font.family: Theme.fontFamily
                            font.pixelSize: 12
                            font.bold: true
                        }
                    }
                }

                Column {
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 14
                    spacing: 6

                    Repeater {
                        model: [
                            {
                                "icon": Icons.plus,
                                "tip": "Zoom in",
                                "action": "in"
                            },
                            {
                                "icon": Icons.minus,
                                "tip": "Zoom out",
                                "action": "out"
                            },
                            {
                                "icon": Icons.pinPoint,
                                "tip": "Reset map",
                                "action": "reset"
                            }
                        ]
                        delegate: Button {
                            required property var modelData
                            width: 40
                            height: 40
                            padding: 0
                            hoverEnabled: true
                            background: Rectangle {
                                radius: 9
                                color: parent.down ? Theme.controlPressed : (parent.hovered ? Theme.controlHover : Theme.card)
                                border.color: Theme.border
                            }
                            contentItem: LucideIcon {
                                icon: modelData.icon
                                size: Theme.iconSizeSmall
                                color: Theme.text
                            }
                            ThemedToolTip {
                                visible: parent.hovered
                                text: modelData.tip
                                delay: 300
                            }
                            onClicked: {
                                if (modelData.action === "in")
                                    locationMap.zoomLevel = Math.min(locationMap.maximumZoomLevel, locationMap.zoomLevel + 1);
                                else if (modelData.action === "out")
                                    locationMap.zoomLevel = Math.max(locationMap.minimumZoomLevel, locationMap.zoomLevel - 1);
                                else
                                    page.fitLocationMap();
                            }
                        }
                    }
                }

                Rectangle {
                    anchors.left: parent.left
                    anchors.bottom: parent.bottom
                    anchors.margins: 14
                    width: mapHelp.implicitWidth + 22
                    height: 34
                    radius: 8
                    color: Theme.card
                    border.color: Theme.border
                    Text {
                        id: mapHelp
                        anchors.centerIn: parent
                        text: I18n.t("map.help", "Drag to pan · Scroll or pinch to zoom · Double-click to focus")
                        color: Theme.subText
                        font.pixelSize: 11
                    }
                }
            }

            Item {
                Layout.preferredHeight: 4
            }
        }
    }
}
