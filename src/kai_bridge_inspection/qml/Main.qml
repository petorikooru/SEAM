import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

import "./common"
import "./dialogs"
import "./components"

ApplicationWindow {
    id: root

    width: 1320
    height: 820
    minimumWidth: 920
    minimumHeight: 640
    visible: true
    title: I18n.t("app.title", "SEAM")
    flags: Qt.Window | Qt.FramelessWindowHint
    color: "transparent"
    font.family: Theme.fontFamily

    onClosing: {
        const current = mainStack.currentItem;
        if (activePage === "scanDevice" && current && current.savePassword)
            current.savePassword();
    }

    property string activePage: "dashboard"
    property var pendingNavigation: null
    property var sidebarLocations: []
    property int sidebarDataRevision: 0
    property var appBackend: typeof backend !== "undefined" ? backend : null
    property var daemonApi: typeof daemonController !== "undefined" ? daemonController : null
    readonly property var navigationCatalogue: {
        sidebarDataRevision;
        return appBackend ? appBackend.navigationCatalogue() : [];
    }

    readonly property var searchEntries: {
        const pageLabel = I18n.t("search.page", "Page");
        const pages = [
            {id: "dashboard", name: I18n.t("nav.dashboard", "Dashboard"), file: "Dashboard", icon: Icons.dashboard},
            {id: "nodered", name: "Node-RED", file: "NodeRed", icon: Icons.nodeRed},
            {id: "influxdb", name: "InfluxDB", file: "InfluxDB", icon: Icons.database},
            {id: "scanDevice", name: I18n.t("scan.title", "Scan Remote Device"), file: "ScanDevice", icon: Icons.search},
            {id: "settings", name: I18n.t("nav.settings", "Settings"), file: "Settings", icon: Icons.settings}
        ].map(page => ({
            id: page.id, name: page.name, file: page.file, icon: page.icon,
            kind: "page", detail: pageLabel, properties: {}
        }));
        return pages.concat(Array.from(navigationCatalogue).map(entry => {
            if (entry.kind === "sensor")
                return {
                    kind: "sensor", name: entry.name, keywords: entry.keywords, detail: entry.location,
                    id: "sensor_" + entry.name, file: "Sensor", icon: Icons.sensor,
                    properties: {sensorName: entry.name}
                };
            return {
                kind: "location", name: entry.name, keywords: entry.keywords,
                detail: I18n.t("search.location", "Location group"),
                id: "loc_" + entry.name, file: "Location", icon: Icons.location,
                properties: {locationName: entry.name}
            };
        }));
    }

    Shortcut {
        sequence: "Ctrl+K"
        onActivated: universalSearch.activate()
    }

    property bool sidebarCollapsed: false
    property bool compactUi: width < 1080

    readonly property int expandedSidebarWidth: Math.max(250, Math.min(310, width * 0.235))
    readonly property int collapsedSidebarWidth: 76
    readonly property int activeSidebarWidth: sidebarCollapsed ? collapsedSidebarWidth : expandedSidebarWidth
    readonly property int windowRadius: 16

    function refreshSidebar() {
        const names = appBackend ? appBackend.getLocationNames() : [];
        sidebarLocations = names;
        sidebarDataRevision += 1;
    }

    function navigateTo(pageId, qmlFile, properties) {
        if (pageId === activePage) {
            pendingNavigation = null;
            return;
        }
        if (mainStack.busy) {
            pendingNavigation = [pageId, qmlFile, properties];
            return;
        }
        pendingNavigation = null;
        if (pageId === "nodered" || pageId === "influxdb") {
            const target = pageId === "nodered" ? nodeRedPage : influxPage;
            target.active = true;
            mainStack.replaceCurrentItem(target, {}, StackView.ReplaceTransition);
            activePage = pageId;
            return;
        }

        let nextProperties = properties || {};
        if (pageId === "settings") {
            nextProperties = {openFirstSetup: () => firstSetup.start()};
        } else if (pageId === "scanDevice") {
            nextProperties = {
                openDiscoveredSensor: (mac, location, profile) => {
                    sensorDialog.targetLocation = location;
                    sensorDialog.selectedProfile = profile || "beandevice_combo";
                    sensorDialog.prepareDiscoveredSensor(mac);
                    sensorDialog.open();
                },
                locationNames: Qt.binding(() => root.sidebarLocations)
            };
        }
        mainStack.replaceCurrentItem(Qt.resolvedUrl(qmlFile), nextProperties, StackView.ReplaceTransition);
        activePage = pageId;
    }

    function openAddLocation() {
        locationDialog.open();
    }

    function openAddSensor(locationKey) {
        sensorPicker.targetLocation = locationKey || "";
        sensorPicker.open();
    }

    function toggleMaximized() {
        if (visibility === Window.Maximized)
            showNormal();
        else
            showMaximized();
    }

    function activeTitle() {
        if (activePage === "dashboard")
            return I18n.t("app.bridgeOperations", "Bridge Operations");
        if (activePage === "settings")
            return I18n.t("nav.settings", "Settings");
        if (activePage === "scanDevice")
            return I18n.t("scan.title", "Scan Remote Device");
        if (activePage === "nodered")
            return "Node-RED";
        if (activePage === "influxdb")
            return "InfluxDB";
        if (activePage.indexOf("loc_") === 0)
            return I18n.t("app.locationOverview", "Location Overview") + " : " + activePage.slice(4);
        if (activePage.indexOf("sensor_") === 0) {
            const name = activePage.slice(7);
            const sensor = Array.from(navigationCatalogue).find(entry => entry.kind === "sensor" && entry.name === name);
            return sensor && sensor.location ? sensor.location + " : " + name : name;
        }
        return I18n.t("app.title", "KAI Bridge Inspection");
    }

    Component.onCompleted: {
        if (appBackend) {
            Theme.applyTheme(appBackend.getSetting("theme", "dark"));
            I18n.setLanguage(appBackend.getSetting("language", "en"));
        }
        refreshSidebar();
        if (appBackend && appBackend.shouldOpenFirstSetup())
            Qt.callLater(firstSetup.start);
    }

    property bool exportInProgress: false
    property string exportTarget: ""
    property string exportStatus: ""
    property int exportRows: 0
    property bool exportToastDismissed: false
    property int unreadNotifications: 0
    property var latestNotification: null

    function notify(title, message, tone) {
        const entry = {
            heading: title,
            detail: message,
            tone: tone,
            stamp: Qt.formatTime(new Date(), "HH:mm:ss")
        };
        notificationHistory.insert(0, entry);
        if (notificationHistory.count > 50)
            notificationHistory.remove(50);
        if (!notificationPanel.visible)
            unreadNotifications++;
        latestNotification = entry;
        toastTimer.restart();
    }

    ListModel {
        id: notificationHistory
    }
    Timer {
        id: toastTimer
        interval: 5500
        onTriggered: root.latestNotification = null
    }

    Connections {
        target: root.appBackend
        function onNotificationRaised(title, message) {
            root.notify(title, message, "info");
        }
        function onLegacyImportNotification(title, message, tone) {
            root.notify(title, message, tone);
        }
        function onSensorConnectionChanged(name, online) {
            root.notify(online ? I18n.t("notifications.sensorConnected", "Sensor connected") : I18n.t("notifications.sensorDisconnected", "Sensor disconnected"), name, online ? "success" : "error");
        }
        function onExportScope(sensor, format, filename) {
            root.exportTarget = (sensor || qsTr("All sensors")) + " · " + format + " · " + filename;
            root.exportStatus = qsTr("Preparing export…");
            root.exportRows = 0;
        }
        function onExportProgress(stage, device, metric, rows) {
            root.exportStatus = stage === "finalize" ? qsTr("Finalizing file · %L1 rows").arg(rows) : qsTr("%1 / %2 · %L3 rows written").arg(device).arg(metric).arg(rows);
        }
        function onExportRowCount(rows) {
            root.exportRows = rows;
        }
        function onCsvExportStarted() {
            root.latestNotification = null;
            toastTimer.stop();
            root.exportToastDismissed = false;
            root.exportInProgress = true;
        }
        function onCsvExportFinished(error) {
            root.exportInProgress = false;
            root.notify(error ? I18n.t("notifications.exportFailed", "Export failed") : I18n.t("notifications.exportDone", "Export complete"), root.exportTarget + "\n" + (error || qsTr("%L1 rows exported").arg(root.exportRows)), error ? "error" : "success");
        }
        function onConfigurationImported() {
            Theme.applyTheme(root.appBackend.getSetting("theme", "dark"));
            I18n.setLanguage(root.appBackend.getSetting("language", "en"));
        }
        function onLocationAdded() {
            root.refreshSidebar();
        }
        function onSensorAdded() {
            root.refreshSidebar();
        }
        function onSensorDeleted(name) {
            if (root.activePage === "sensor_" + name)
                root.navigateTo("dashboard", "pages/Dashboard.qml", {});
        }
    }

    Connections {
        target: typeof daemonController !== "undefined" ? daemonController : null
        function onNodeRedInstallNeeded() {
            nodeRedInstall.open();
        }
    }

    Dialog {
        id: nodeRedInstall
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(440, parent.width - 32)
        modal: true
        dim: true
        Overlay.modal: ModalShade {}
        transformOrigin: Popup.Center
        enter: DialogMotion {}
        exit: DialogMotion { opening: false }
        title: qsTr("Install Node-RED")
        standardButtons: Dialog.Cancel
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: qsTr("Install Node.js and Node-RED, then retry the connection. The installation guide includes instructions for your platform.")
            }
            WinButton {
                text: qsTr("Open installation guide")
                onClicked: {
                    Qt.openUrlExternally("https://nodered.org/docs/getting-started/local");
                    nodeRedInstall.close();
                }
            }
        }
    }

    component WindowControl: Button {
        id: control
        property string iconText: ""
        property bool danger: false

        implicitWidth: 32
        implicitHeight: 32
        padding: 0
        hoverEnabled: true

        background: Rectangle {
            radius: 7
            color: control.danger && control.hovered ? Theme.danger : control.down ? Theme.controlPressed : control.hovered ? Theme.controlHover : "transparent"
        }

        contentItem: LucideIcon {
            icon: control.iconText
            size: Theme.iconSizeSmall
            color: control.danger && control.hovered ? "white" : Theme.text
        }
    }

    Rectangle {
        id: appContainer
        anchors.fill: parent
        color: Theme.sidebarBg
        radius: root.visibility === Window.Maximized ? 0 : root.windowRadius
        border.color: root.visibility === Window.Maximized ? "transparent" : Theme.border
        border.width: root.visibility === Window.Maximized ? 0 : 1
        clip: true

        Sidebar {
            id: appSidebar
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.bottom: parent.bottom
            width: root.activeSidebarWidth
            activePage: root.activePage
            sidebarLocations: root.sidebarLocations
            dataRevision: root.sidebarDataRevision
            appBackend: root.appBackend
            collapsed: root.sidebarCollapsed
            z: 20

            onToggleCollapsedRequested: root.sidebarCollapsed = !root.sidebarCollapsed
            onNavigateRequested: function (pageId, qmlFile, properties) {
                root.navigateTo(pageId, qmlFile, properties);
            }
            onAddLocationRequested: root.openAddLocation()
            onAddSensorRequested: function (locationKey) {
                root.openAddSensor(locationKey);
            }

            Behavior on width {
                NumberAnimation {
                    duration: 210
                    easing.type: Easing.OutCubic
                }
            }
        }

        Rectangle {
            id: topBar
            anchors.top: parent.top
            anchors.left: appSidebar.right
            anchors.right: parent.right
            height: root.compactUi ? 44 : 48
            color: Theme.sidebarBg
            z: 25

            Text {
                anchors.left: parent.left
                anchors.leftMargin: 18
                anchors.verticalCenter: parent.verticalCenter
                width: Math.max(0, universalSearch.x - topBar.x - x - 12)
                text: root.activeTitle()
                color: Theme.text
                font.family: Theme.fontFamily
                font.pixelSize: 13
                font.bold: true
                elide: Text.ElideRight

                DragHandler {
                    target: null
                    acceptedDevices: PointerDevice.Mouse
                    onActiveChanged: if (active)
                        root.startSystemMove()
                }

                TapHandler {
                    acceptedButtons: Qt.LeftButton
                    onDoubleTapped: root.toggleMaximized()
                }
            }
        }

        UniversalSearch {
            id: universalSearch
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.verticalCenter: topBar.verticalCenter
            width: {
                const center = parent.width / 2;
                const titleWidth = root.compactUi ? 98 : 140;
                const leftRoom = center - appSidebar.width - 18 - titleWidth - 12;
                const rightRoom = windowControls.x - center - 12;
                return Math.max(0, Math.min(440, 2 * leftRoom, 2 * rightRoom));
            }
            z: topBar.z + 1
            entries: root.searchEntries
            onResultSelected: entry => root.navigateTo(entry.id, "pages/" + entry.file + ".qml", entry.properties)
        }

        Rectangle {
            anchors.top: topBar.bottom
            anchors.left: appSidebar.right
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.rightMargin: 8
            anchors.bottomMargin: 8
            color: Theme.surface
            radius: root.visibility === Window.Maximized ? 0 : 12
            border.color: Theme.border
            border.width: 1
            clip: true

            Item {
                visible: false

                Loader {
                    id: nodeRedPage
                    active: false
                    source: "pages/NodeRed.qml"
                }

                Loader {
                    id: influxPage
                    active: false
                    source: "pages/InfluxDB.qml"
                }
            }

            StackView {
                id: mainStack
                anchors.fill: parent
                clip: true
                initialItem: "pages/Dashboard.qml"

                onBusyChanged: {
                    if (!busy && root.pendingNavigation)
                        Qt.callLater(function () {
                            const next = root.pendingNavigation;
                            if (!mainStack.busy && next)
                                root.navigateTo(next[0], next[1], next[2]);
                        });
                }

                replaceEnter: Transition {
                    ParallelAnimation {
                        NumberAnimation {
                            property: "y"
                            from: 42
                            to: 0
                            duration: 240
                            easing.type: Easing.OutQuint
                        }
                        NumberAnimation {
                            property: "opacity"
                            from: 0
                            to: 1
                            duration: 220
                        }
                    }
                }
                replaceExit: Transition {
                    ParallelAnimation {
                        NumberAnimation {
                            property: "y"
                            from: 0
                            to: -24
                            duration: 170
                            easing.type: Easing.OutQuint
                        }
                        NumberAnimation {
                            property: "opacity"
                            from: 1
                            to: 0
                            duration: 160
                        }
                    }
                }
            }
        }

        Row {
            id: windowControls
            anchors.verticalCenter: topBar.verticalCenter
            anchors.right: parent.right
            anchors.rightMargin: 8
            z: 999
            spacing: 6

            StatusPill {
                anchors.verticalCenter: parent.verticalCenter
                text: root.daemonApi ? root.daemonApi.state : I18n.t("app.unavailable", "Unavailable")
                accentColor: root.daemonApi && root.daemonApi.mqttConnected ? Theme.success : root.daemonApi && root.daemonApi.running ? Theme.warning : Theme.mutedText
            }

            WindowControl {
                iconText: Icons.bell
                Accessible.name: I18n.t("notifications.title", "Notifications")
                ToolTip.visible: hovered
                ToolTip.text: Accessible.name
                onClicked: notificationPanel.visible ? notificationPanel.close() : notificationPanel.open()
                Rectangle {
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 4
                    width: 7
                    height: 7
                    radius: 4
                    color: Theme.accent
                    visible: root.unreadNotifications > 0
                }
            }
            WindowControl {
                iconText: Icons.minimize
                onClicked: root.showMinimized()
            }
            WindowControl {
                iconText: root.visibility === Window.Maximized ? Icons.maximizeOn : Icons.maximizeOff
                onClicked: root.toggleMaximized()
            }
            WindowControl {
                iconText: Icons.cancel
                danger: true
                onClicked: root.close()
            }
        }
    }

    MouseArea {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 6
        z: 1000
        cursorShape: Qt.SizeHorCursor
        acceptedButtons: Qt.LeftButton
        onPressed: root.startSystemResize(Qt.RightEdge)
    }
    MouseArea {
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 6
        z: 1000
        cursorShape: Qt.SizeHorCursor
        acceptedButtons: Qt.LeftButton
        onPressed: root.startSystemResize(Qt.LeftEdge)
    }
    MouseArea {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: 6
        z: 1000
        cursorShape: Qt.SizeVerCursor
        acceptedButtons: Qt.LeftButton
        onPressed: root.startSystemResize(Qt.TopEdge)
    }
    MouseArea {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 6
        z: 1000
        cursorShape: Qt.SizeVerCursor
        acceptedButtons: Qt.LeftButton
        onPressed: root.startSystemResize(Qt.BottomEdge)
    }
    MouseArea {
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        width: 12
        height: 12
        z: 1001
        cursorShape: Qt.SizeFDiagCursor
        acceptedButtons: Qt.LeftButton
        onPressed: root.startSystemResize(Qt.BottomRightCorner)
    }
    MouseArea {
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        width: 12
        height: 12
        z: 1001
        cursorShape: Qt.SizeBDiagCursor
        acceptedButtons: Qt.LeftButton
        onPressed: root.startSystemResize(Qt.BottomLeftCorner)
    }
    MouseArea {
        anchors.right: parent.right
        anchors.top: parent.top
        width: 12
        height: 12
        z: 1001
        cursorShape: Qt.SizeBDiagCursor
        acceptedButtons: Qt.LeftButton
        onPressed: root.startSystemResize(Qt.TopRightCorner)
    }
    MouseArea {
        anchors.left: parent.left
        anchors.top: parent.top
        width: 12
        height: 12
        z: 1001
        cursorShape: Qt.SizeFDiagCursor
        acceptedButtons: Qt.LeftButton
        onPressed: root.startSystemResize(Qt.TopLeftCorner)
    }

    component NotificationText: ColumnLayout {
        property string heading: ""
        property string detail: ""
        property string tone: ""
        property string stamp: ""
        spacing: 4

        Text {
            Layout.fillWidth: true
            text: parent.heading
            font.bold: true
            color: parent.tone === "error" ? Theme.danger : parent.tone === "success" ? Theme.success : Theme.text
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
        }
        Text {
            Layout.fillWidth: true
            visible: text.length > 0
            text: parent.detail
            color: Theme.subText
            wrapMode: Text.Wrap
            maximumLineCount: 4
            elide: Text.ElideRight
            textFormat: Text.PlainText
        }
        Text {
            visible: text.length > 0
            text: parent.stamp
            color: Theme.subText
            font.pixelSize: 11
        }
    }

    Rectangle {
        objectName: "notificationToast"
        parent: Overlay.overlay
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.topMargin: 54
        anchors.rightMargin: 16
        z: 998
        width: 320
        height: toastContent.implicitHeight + 28
        visible: !notificationPanel.visible && (root.latestNotification !== null || (root.exportInProgress && !root.exportToastDismissed))
        color: Theme.dialog
        border.color: Theme.border
        radius: 10

        NotificationText {
            id: toastContent
            x: 14
            y: 14
            width: parent.width - 60
            heading: root.latestNotification ? root.latestNotification.heading : I18n.t("common.exportingTelemetry", "Exporting telemetry")
            detail: root.latestNotification ? root.latestNotification.detail : root.exportTarget + "\n" + root.exportStatus
            tone: root.latestNotification ? root.latestNotification.tone : "info"
        }
        WindowControl {
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.margins: 6
            iconText: Icons.cancel
            Accessible.name: I18n.t("notifications.dismiss", "Dismiss notification")
            onClicked: {
                if (root.latestNotification === null)
                    root.exportToastDismissed = true;
                root.latestNotification = null;
                toastTimer.stop();
            }
        }
    }

    Popup {
        id: notificationPanel
        z: 997
        objectName: "notificationPanel"
        parent: Overlay.overlay
        x: parent.width - width - 16
        y: 54
        width: 360
        height: Math.min(420, parent.height - y - 16)
        padding: 16
        focus: true
        enter: Transition {
            NumberAnimation {
                property: "opacity"
                from: 0
                to: 1
                duration: 170
            }
            NumberAnimation {
                property: "scale"
                from: 0.97
                to: 1
                duration: 170
                easing.type: Easing.OutCubic
            }
        }
        exit: Transition {
            NumberAnimation {
                property: "opacity"
                from: 1
                to: 0
                duration: 120
            }
        }
        onAboutToShow: root.unreadNotifications = 0
        background: Rectangle {
            color: Theme.dialog
            radius: 10
            border.color: Theme.border
        }

        contentItem: ColumnLayout {
            spacing: 12
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: I18n.t("notifications.title", "Notifications")
                    color: Theme.text
                    font.pixelSize: 18
                    font.bold: true
                }
                WindowControl {
                    iconText: Icons.cancel
                    Accessible.name: I18n.t("common.close", "Close")
                    onClicked: notificationPanel.close()
                }
            }
            NotificationText {
                Layout.fillWidth: true
                visible: root.exportInProgress
                heading: I18n.t("common.exportingTelemetry", "Exporting telemetry")
                detail: root.exportTarget + "\n" + root.exportStatus
            }
            NotificationText {
                Layout.fillWidth: true
                visible: !!root.appBackend && root.appBackend.legacyImportActive
                heading: I18n.t("notifications.importingSqlite", "Importing SQLite telemetry")
                detail: root.appBackend ? root.appBackend.legacyImportFilename + "\n" + root.appBackend.legacyImportStatus : ""
            }
            Text {
                visible: notificationHistory.count === 0 && !root.exportInProgress
                    && !(root.appBackend && root.appBackend.legacyImportActive)
                text: I18n.t("notifications.empty", "No notifications yet")
                color: Theme.subText
            }
            ListView {
                id: notificationList
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 8
                model: notificationHistory
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    width: notificationList.width - 10
                    height: entryText.implicitHeight + 20
                    radius: 8
                    color: Theme.controlBg
                    NotificationText {
                        id: entryText
                        x: 10
                        y: 10
                        width: parent.width - 20
                        heading: model.heading
                        detail: model.detail
                        tone: model.tone
                        stamp: model.stamp
                    }
                }
            }
        }
    }

    FirstSetup {
        id: firstSetup
        appBackend: root.appBackend
    }

    AddLocation {
        id: locationDialog
        appBackend: root.appBackend
    }
    SensorPicker {
        id: sensorPicker
        property string pendingProfile: ""

        onSensorSelected: function (profile) {
            pendingProfile = profile;
            close();
        }
        onClosed: {
            if (!pendingProfile)
                return;
            sensorDialog.targetLocation = targetLocation;
            sensorDialog.selectedProfile = pendingProfile;
            pendingProfile = "";
            sensorDialog.resetForm();
            sensorDialog.open();
        }
    }
    AddSensor {
        id: sensorDialog
        appBackend: root.appBackend
        onBackRequested: root.openAddSensor(sensorDialog.targetLocation)
    }
}
