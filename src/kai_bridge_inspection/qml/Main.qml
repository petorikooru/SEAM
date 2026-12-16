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
    color: Theme.sidebarBg
    font.family: Theme.fontFamily
    palette.window: Theme.dialog
    palette.windowText: Theme.text
    palette.base: Theme.card
    palette.text: Theme.text
    palette.button: Theme.controlBg
    palette.buttonText: Theme.text
    palette.highlight: Theme.followsSystem ? Theme.systemPalette.highlight : Theme.accent
    palette.highlightedText: Theme.followsSystem ? Theme.systemPalette.highlightedText : Theme.accentText

    property bool notificationsOpen: false
    onNotificationsOpenChanged: if (notificationsOpen) {
        unreadNotifications = 0;
        notificationNow = Date.now();
    }

    property bool closingServices: false
    property bool shutdownComplete: false

    onClosing: function (event) {
        if (shutdownComplete)
            return;
        if (closingServices) {
            event.accepted = false;
            return;
        }
        if (typeof workstation !== "undefined" && workstation.hideOnClose()) {
            event.accepted = false;
            return;
        }
        const current = mainStack.currentItem;
        if (activePage === "scanDevice" && current && current.savePassword)
            current.savePassword();
        const services = appBackend ? appBackend.managedServicesForShutdown() : [];
        if (!services.length)
            return;
        event.accepted = false;
        closingServices = true;
        if (typeof workstation !== "undefined") workstation.endSharing();
        shutdownDialog.services = services.join(", ");
        shutdownDialog.open();
        appBackend.beginShutdown();
    }

    Connections {
        target: root.appBackend
        function onShutdownFinished() {
            root.shutdownComplete = true;
            root.close();
        }
    }

    Dialog {
        id: shutdownDialog
        objectName: "shutdownDialog"
        property string services: ""

        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(parent.width - 2 * Theme.largeSpacing, Theme.gridUnit * 24)
        modal: true
        focus: true
        z: 1001
        closePolicy: Popup.NoAutoClose
        title: I18n.t("app.closing", "Closing SEAM")
        padding: Theme.largeSpacing
        spacing: Theme.mediumSpacing
        background: Rectangle {
            radius: Theme.cornerRadius * 2
            color: Theme.dialog
            border.color: Theme.border
        }
        header: Label {
            text: shutdownDialog.title
            color: Theme.text
            font.bold: true
            font.pixelSize: 18
            topPadding: Theme.largeSpacing
            leftPadding: Theme.largeSpacing
            rightPadding: Theme.largeSpacing
        }

        contentItem: ColumnLayout {
            spacing: Theme.smallSpacing
            Label {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: I18n.t("app.stoppingServices", "Stopping local services (%1) and finishing background work.").arg(shutdownDialog.services)
            }
            ProgressBar {
                Layout.fillWidth: true
                indeterminate: true
                Accessible.name: shutdownDialog.title
                background: Rectangle {
                    implicitHeight: 6
                    radius: height / 2
                    color: Theme.controlHover
                }
                contentItem: Item {
                    id: progressTrack
                    implicitHeight: 6
                    clip: true

                    Rectangle {
                        id: progressSegment
                        width: progressTrack.width * 0.32
                        height: progressTrack.height
                        radius: height / 2
                        color: Theme.accent

                        SequentialAnimation on x {
                            running: shutdownDialog.visible
                            loops: Animation.Infinite
                            NumberAnimation {
                                from: -progressSegment.width
                                to: progressTrack.width
                                duration: 1250
                                easing.type: Easing.InOutSine
                            }
                        }
                    }
                }
            }
        }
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
        enabled: !root.closingServices
        sequence: "Ctrl+K"
        onActivated: universalSearch.activate()
    }

    property bool sidebarCollapsed: compactUi
    property bool compactUi: width < 1080

    readonly property int expandedSidebarWidth: Math.max(250, Math.min(310, width * 0.235))
    readonly property int collapsedSidebarWidth: 76
    readonly property int activeSidebarWidth: sidebarCollapsed ? collapsedSidebarWidth : expandedSidebarWidth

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

    function confirmDeletion(kind, name) {
        if (!appBackend || !name || deletionDialog.opened)
            return;
        deletionDialog.kind = kind;
        deletionDialog.targetName = name;
        deletionDialog.open();
    }

    Dialog {
        id: deletionDialog
        objectName: "deletionDialog"
        property string kind: ""
        property string targetName: ""
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(parent.width - 32, 490)
        padding: Theme.largeSpacing
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        onOpened: cancelDeletion.forceActiveFocus()
        background: Rectangle {
            radius: Theme.cornerRadius * 2
            color: Theme.dialog
            border.color: Theme.border
        }
        contentItem: ColumnLayout {
            spacing: Theme.mediumSpacing
            RowLayout {
                spacing: Theme.mediumSpacing
                LucideIcon { icon: Icons.trash; color: Theme.danger }
                Label {
                    Layout.fillWidth: true
                    text: deletionDialog.kind === "location" ? I18n.t("nav.deleteLocation", "Delete location")
                        : I18n.t("nav.deleteSensor", "Delete sensor")
                    color: Theme.text
                    font.bold: true
                    font.pixelSize: 18
                }
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: deletionDialog.targetName
                textFormat: Text.PlainText
                color: Theme.text
                font.bold: true
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: Theme.subText
                text: deletionDialog.kind === "location"
                    ? qsTr("Removes the location, its sensor settings, and any routes managed by SEAM. Recorded telemetry is retained.")
                    : qsTr("Removes the sensor settings and any route managed by SEAM. Recorded telemetry is retained.")
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: Theme.mediumSpacing
                WinButton {
                    id: cancelDeletion
                    text: I18n.t("common.cancel", "Cancel")
                    onClicked: deletionDialog.close()
                }
                WinButton {
                    text: I18n.t("common.delete", "Delete")
                    iconName: Icons.trash
                    isDanger: true
                    onClicked: deletionDialog.accept()
                }
            }
        }
        onAccepted: {
            if (kind === "location")
                root.appBackend.deleteLocation(targetName);
            else
                root.appBackend.deleteSensor(targetName);
        }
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
        return I18n.t("app.title", "SEAM");
    }

    Component.onCompleted: {
        loadNotifications();
        if (appBackend) {
            Theme.applyTheme(appBackend.getSetting("theme", "system"));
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
    property bool influxNotifiedRunning: false
    property var latestNotification: null
    property var notificationHistory: []
    property int notificationPeriod: 0
    property double notificationNow: Date.now()
    readonly property var filteredNotifications: {
        const query = notificationSearch.text.trim().toLowerCase();
        const since = notificationPeriod ? notificationNow - notificationPeriod * 3600000 : 0;
        return notificationHistory.filter(entry => entry.time >= since &&
            (!query || (Qt.formatDateTime(new Date(entry.time), "yyyy-MM-dd HH:mm:ss") + " " +
                Qt.formatDateTime(new Date(entry.time), "dd MMM yyyy, HH:mm:ss") + " " +
                entry.heading + " " + entry.detail).toLowerCase().includes(query)));
    }

    function clearNotifications() {
        if (appBackend)
            appBackend.saveSetting("notification_history", "[]");
        notificationHistory = [];
        latestNotification = null;
        unreadNotifications = 0;
        toastTimer.stop();
        notificationRing.complete();
        notificationSearch.clear();
    }

    WinDialog {
        id: clearNotices
        objectName: "clearNotices"
        width: Math.min(parent.width - 2 * Theme.largeSpacing, 430)
        title: qsTr("Delete all notifications?")
        onAccepted: root.clearNotifications()
        contentItem: ColumnLayout {
            spacing: Theme.largeSpacing
            Label {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: Theme.subText
                text: qsTr("All saved notifications will be deleted, including those hidden by filters. This cannot be undone.")
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: Theme.mediumSpacing
                WinButton {
                    text: qsTr("Cancel")
                    focus: true
                    onClicked: clearNotices.reject()
                }
                WinButton {
                    iconName: Icons.trash
                    text: qsTr("Delete all")
                    isDanger: true
                    onClicked: clearNotices.accept()
                }
            }
        }
    }

    function loadNotifications() {
        if (!appBackend)
            return;
        try {
            const entries = JSON.parse(appBackend.getSetting("notification_history", "[]"));
            if (Array.isArray(entries))
                notificationHistory = entries.filter(item => item && Number.isFinite(item.time)).slice(0, 500);
        } catch (error) {
            console.warn("Saved notifications could not be read:", error);
        }
    }

    function notify(title, message, tone) {
        const entry = {
            heading: title,
            detail: message,
            tone: tone,
            time: Date.now()
        };
        notificationNow = entry.time;
        notificationHistory = [entry].concat(notificationHistory).slice(0, 500);
        if (appBackend)
            appBackend.saveSetting("notification_history", JSON.stringify(notificationHistory));
        notificationRing.restart();
        if (!root.notificationsOpen)
            unreadNotifications++;
        latestNotification = entry;
        toastTimer.restart();
    }

    Timer {
        interval: 60000
        repeat: true
        running: root.notificationsOpen && root.notificationPeriod !== 0
        onTriggered: root.notificationNow = Date.now()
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
        function onInfluxLaunchFinished(status, detail) {
            if (status === "started" && !root.influxNotifiedRunning) {
                root.influxNotifiedRunning = true;
                root.notify(I18n.t("notifications.influxStarted", "InfluxDB started"), "", "success");
            } else if (status === "stopped" || status === "exited") {
                root.influxNotifiedRunning = false;
                root.notify(I18n.t("notifications.influxStopped", "InfluxDB stopped"), "", "info");
            }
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
            Theme.applyTheme(root.appBackend.getSetting("theme", "system"));
            I18n.setLanguage(root.appBackend.getSetting("language", "en"));
        }
        function onLocationAdded() {
            root.refreshSidebar();
        }
        function onSensorAdded() {
            root.refreshSidebar();
        }
        function onLocationDeleted(name) {
            if (root.activePage === "loc_" + name)
                root.navigateTo("dashboard", "pages/Dashboard.qml", {});
        }
        function onDeletionFinished(kind, name, error) {
            const title = kind === "location"
                ? (error ? qsTr("Location deletion failed") : qsTr("Location deleted"))
                : (error ? qsTr("Sensor deletion failed") : qsTr("Sensor deleted"));
            root.notify(title, error ? name + "\n" + error : name, error ? "error" : "success");
        }
        function onSensorDeleted(name) {
            if (root.activePage === "sensor_" + name)
                root.navigateTo("dashboard", "pages/Dashboard.qml", {});
        }
    }

    Connections {
        target: typeof daemonController !== "undefined" ? daemonController : null
        function onNodeRedServiceChanged(running) {
            root.notify(running ? I18n.t("notifications.nodeRedStarted", "Node-RED started")
                                : I18n.t("notifications.nodeRedStopped", "Node-RED stopped"),
                        "", running ? "success" : "info");
        }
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
        property real iconRotation: 0

        implicitWidth: 32
        implicitHeight: 32
        padding: 0
        hoverEnabled: true

        background: Rectangle {
            radius: Theme.cornerRadius
            border.width: control.visualFocus ? 2 : 0
            border.color: Theme.text
            color: control.down ? Theme.controlPressed : (control.hovered || control.checked) ? Theme.controlHover : "transparent"
        }

        contentItem: LucideIcon {
            icon: control.iconText
            rotation: control.iconRotation
            size: Theme.iconSizeSmall
            color: Theme.text
        }
    }

    Rectangle {
        id: appContainer
        anchors.fill: parent
        color: Theme.sidebarBg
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
            onDeletionRequested: (kind, name) => root.confirmDeletion(kind, name)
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
            height: Theme.gridUnit * 2 + Theme.mediumSpacing
            color: Theme.sidebarBg
            z: 25

            Label {
                anchors.left: parent.left
                anchors.leftMargin: Theme.largeSpacing
                anchors.right: universalSearch.left
                anchors.rightMargin: Theme.mediumSpacing
                anchors.verticalCenter: parent.verticalCenter
                text: root.activeTitle()
                color: Theme.text
                font.bold: true
                elide: Text.ElideRight

                DragHandler {
                    target: null
                    acceptedDevices: PointerDevice.Mouse
                    onActiveChanged: if (active) root.startSystemMove()
                }
                TapHandler {
                    acceptedButtons: Qt.LeftButton
                    onDoubleTapped: root.toggleMaximized()
                }
            }

            UniversalSearch {
                id: universalSearch
                objectName: "universalSearch"
                anchors.verticalCenter: parent.verticalCenter
                x: appContainer.width / 2 - topBar.x - width / 2
                width: Math.max(0, Math.min(Theme.gridUnit * 24, 2 * Math.min(
                    appContainer.width / 2 - topBar.x - Theme.largeSpacing,
                    windowControls.x + topBar.x - appContainer.width / 2 - Theme.mediumSpacing)))
                entries: root.searchEntries
                onResultSelected: entry => root.navigateTo(entry.id, "pages/" + entry.file + ".qml", entry.properties)
            }

            RowLayout {
                id: windowControls
                anchors.right: parent.right
                anchors.rightMargin: Theme.mediumSpacing
                anchors.verticalCenter: parent.verticalCenter
                spacing: Theme.smallSpacing

                StatusPill {
                    text: root.daemonApi ? root.daemonApi.state : I18n.t("app.unavailable", "Unavailable")
                    accentColor: root.daemonApi && root.daemonApi.mqttConnected ? Theme.success
                                 : root.daemonApi && root.daemonApi.running ? Theme.warning : Theme.mutedText
                }

                WindowControl {
                    objectName: "notificationsButton"
                    iconText: Icons.bell
                    SequentialAnimation on iconRotation {
                        id: notificationRing
                        running: false
                        NumberAnimation { from: 0; to: -20; duration: 90 }
                        NumberAnimation { to: 20; duration: 160 }
                        NumberAnimation { to: -12; duration: 130 }
                        NumberAnimation { to: 0; duration: 100 }
                    }
                    checkable: true
                    checked: root.notificationsOpen
                    Accessible.name: I18n.t("notifications.title", "Notifications")
                    ThemedToolTip {
                        visible: parent.hovered || parent.activeFocus
                        text: I18n.t("notifications.title", "Notifications")
                    }
                    onClicked: root.notificationsOpen = checked
                    Rectangle {
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.margins: Theme.smallSpacing
                        width: 7
                        height: 7
                        radius: width / 2
                        color: Theme.accent
                        visible: root.unreadNotifications > 0
                    }
                }
                WindowControl {
                    iconText: Icons.minimize
                    Accessible.name: I18n.t("app.minimizeWindow", "Minimize")
                    onClicked: root.showMinimized()
                }
                WindowControl {
                    iconText: root.visibility === Window.Maximized ? Icons.maximizeOff : Icons.maximizeOn
                    Accessible.name: root.visibility === Window.Maximized
                        ? I18n.t("app.restoreWindow", "Restore") : I18n.t("app.maximizeWindow", "Maximize")
                    onClicked: root.toggleMaximized()
                }
                WindowControl {
                    iconText: Icons.cancel
                    Accessible.name: I18n.t("common.close", "Close")
                    onClicked: root.close()
                }
            }
        }

        Rectangle {
            anchors.top: topBar.bottom
            anchors.left: appSidebar.right
            anchors.right: notificationPanel.left
            anchors.bottom: parent.bottom
            anchors.rightMargin: Theme.mediumSpacing
            anchors.bottomMargin: 8
            color: Theme.surface
            radius: Theme.cornerRadius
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

        Rectangle {
            id: notificationPanel
            objectName: "notificationPanel"
            anchors.top: topBar.bottom
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            width: root.notificationsOpen ? Math.min(340, root.width * 0.34) : 0
            visible: width > 0
            enabled: root.notificationsOpen
            color: Theme.sidebarBg
            clip: true

            Behavior on width {
                NumberAnimation { duration: 180; easing.type: Easing.InOutQuad }
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Theme.largeSpacing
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
                        onClicked: root.notificationsOpen = false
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
                WinComboBox {
                    Layout.fillWidth: true
                    Accessible.name: I18n.t("notifications.filterTime", "Filter notifications by time")
                    model: [
                        I18n.t("notifications.allTime", "All time"),
                        I18n.t("notifications.lastHour", "Last hour"),
                        I18n.t("notifications.lastDay", "Last 24 hours"),
                        I18n.t("notifications.lastWeek", "Last 7 days")
                    ]
                    onActivated: index => {
                        root.notificationNow = Date.now();
                        root.notificationPeriod = [0, 1, 24, 168][index];
                    }
                }
                WinTextField {
                    id: notificationSearch
                    objectName: "notificationSearch"
                    Layout.fillWidth: true
                    placeholderText: qsTr("YYYY-MM-DD HH:mm or text")
                    Accessible.name: qsTr("Search by local date, time or message")
                    selectByMouse: true
                }
                RowLayout {
                    Layout.fillWidth: true
                    Label {
                        Layout.fillWidth: true
                        text: root.filteredNotifications.length + " / " + root.notificationHistory.length
                        color: Theme.subText
                    }
                    WinButton {
                        iconName: Icons.trash
                        text: qsTr("Clear all")
                        enabled: root.notificationHistory.length > 0
                        onClicked: clearNotices.open()
                    }
                }
                Text {
                    visible: root.filteredNotifications.length === 0 && !root.exportInProgress
                        && !(root.appBackend && root.appBackend.legacyImportActive)
                    text: root.notificationHistory.length ? qsTr("No matches") : I18n.t("notifications.empty", "No notifications yet")
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: Theme.subText
                }
                ListView {
                    id: notificationList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 8
                    model: root.filteredNotifications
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
                            heading: modelData.heading
                            detail: modelData.detail
                            tone: modelData.tone
                            stamp: Qt.formatDateTime(new Date(modelData.time), "dd MMM yyyy, HH:mm:ss")
                        }
                    }
                }
            }
        }
    }

    MouseArea {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 6
        enabled: root.visibility !== Window.Maximized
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
        enabled: root.visibility !== Window.Maximized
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
        enabled: root.visibility !== Window.Maximized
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
        enabled: root.visibility !== Window.Maximized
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
        enabled: root.visibility !== Window.Maximized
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
        enabled: root.visibility !== Window.Maximized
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
        enabled: root.visibility !== Window.Maximized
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
        enabled: root.visibility !== Window.Maximized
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
        visible: !root.notificationsOpen && (root.latestNotification !== null || (root.exportInProgress && !root.exportToastDismissed))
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
