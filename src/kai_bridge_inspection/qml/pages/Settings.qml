import QtQuick
import QtQuick.Controls
import QtQuick.Controls as Controls
import QtQuick.Layouts
import Qt.labs.platform 1.1

import "../"
import "../common"
import "../components"

Item {
    id: page
    property var openFirstSetup: null
    property string configurationMessage: ""
    property bool configurationError: false
    property int configurationRevision: 0
    property int influxLauncherRevision: 0
    property string influxLaunchStatus: ""
    property bool influxLaunchError: false
    readonly property var influxExecutable: {
        influxLauncherRevision;
        return appBackend ? appBackend.influxExecutableDetails() : ({});
    }

    function changeInfluxExecutable(fileUrl) {
        const error = appBackend.setInfluxExecutable(fileUrl);
        influxLaunchError = !!error;
        influxLaunchStatus = error;
    }
    readonly property var appBackend: typeof backend !== "undefined" ? backend : null
    readonly property var updateController: typeof applicationController !== "undefined" ? applicationController : null

    Timer {
        interval: 3000
        running: page.visible && !!page.appBackend
        repeat: true
        triggeredOnStart: true
        onTriggered: page.appBackend.refreshInfluxProcessStatus()
    }

    component PathIconButton: IconButton {
        id: embedded
        buttonSize: 30
        anchors.right: parent.right
        anchors.rightMargin: 4
        anchors.verticalCenter: parent.verticalCenter
        background: Rectangle {
            radius: 5
            color: embedded.hovered || embedded.visualFocus ? Theme.controlHover : "transparent"
            border.color: embedded.visualFocus ? Theme.text : "transparent"
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 24
        anchors.topMargin: 24
        anchors.bottomMargin: 24
        anchors.rightMargin: 24
        spacing: 24
        Layout.alignment: Qt.AlignTop

        RowLayout {
            Layout.fillWidth: true
            Text {
                text: I18n.t("settings.title", "Settings")
                font.pixelSize: 28
                font.bold: true
                color: Theme.text
                Layout.fillWidth: true
            }
            Label {
                text: typeof workstation !== "undefined" ? workstation.status : ""
                color: Theme.subText
                elide: Text.ElideRight
                Layout.maximumWidth: page.width * 0.4
            }
            WorkstationButton {}
        }

        FadingScrollView {
            id: settingsScroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

            GridLayout {
                width: settingsScroll.availableWidth
                columns: width >= 880 ? 2 : 1
                uniformCellWidths: true
                columnSpacing: 24

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignTop
                    spacing: 24

                    DaemonPanel {}

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: dbCol.implicitHeight + 32
                        color: Theme.card
                        radius: 8
                        border.color: Theme.border

                        ColumnLayout {
                            id: dbCol
                            anchors.fill: parent
                            anchors.margins: 16
                            spacing: 12

                            Text {
                                text: I18n.t("settings.database", "Database Configuration")
                                font.pixelSize: 18
                                font.bold: true
                                color: Theme.text
                            }

                            InfluxConnectionForm {
                                id: influxForm
                                Layout.fillWidth: true
                                appBackend: page.appBackend
                            }

                            Rectangle {
                                Layout.fillWidth: true
                                implicitHeight: 1
                                color: Theme.divider
                            }

                            FieldLabel {
                                labelText: I18n.t("influx.executable", "Local InfluxDB executable")
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8

                                WinTextField {
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 104
                                    readOnly: true
                                    rightPadding: influxProcessButton.width + 8
                                    text: page.influxExecutable.override || page.influxExecutable.resolved || ""
                                    placeholderText: I18n.t("influx.executableMissing", "InfluxDB executable not found")
                                    Accessible.name: I18n.t("influx.executable", "Local InfluxDB executable")

                                    PathIconButton {
                                        id: influxProcessButton
                                        readonly property bool external: !!page.appBackend && page.appBackend.influxExternalRunning
                                        readonly property bool running: !!page.appBackend && page.appBackend.influxProcessRunning
                                        readonly property bool launchAllowed: !!page.appBackend && page.appBackend.influxLaunchLocally
                                        iconText: running || external ? Icons.maximizeOn : Icons.play
                                        tip: external ? I18n.t("influx.externalRunning", "InfluxDB is already running outside SEAM.")
                                            : running ? I18n.t("influx.stop", "Stop InfluxDB")
                                            : launchAllowed ? I18n.t("influx.run", "Run InfluxDB")
                                            : I18n.t("influx.launchDisabled", "Local startup is disabled in the InfluxDB workspace.")
                                        enabled: !!page.appBackend && !page.appBackend.influxLaunchBusy && !external
                                            && (running || launchAllowed)
                                        onClicked: {
                                            page.influxLaunchError = false;
                                            if (running) {
                                                page.influxLaunchStatus = I18n.t("influx.stopping", "Stopping InfluxDB…");
                                                page.appBackend.stopInfluxDB();
                                            } else {
                                                page.influxLaunchStatus = I18n.t("influx.starting", "Starting InfluxDB…");
                                                page.appBackend.runInfluxDB();
                                            }
                                        }
                                    }
                                }

                                WinButton {
                                    id: browseInflux
                                    text: I18n.t("influx.chooseExecutable", "Browse…")
                                    iconName: Icons.folder
                                    enabled: !!page.appBackend && !page.appBackend.influxLaunchBusy && !page.appBackend.influxProcessRunning
                                    onClicked: {
                                        if (page.influxExecutable.override)
                                            influxExecutableMenu.open();
                                        else
                                            influxExecutableDialog.open();
                                    }

                                    Controls.Menu {
                                        id: influxExecutableMenu
                                        y: browseInflux.height + 4
                                        Controls.MenuItem {
                                            text: I18n.t("influx.chooseExecutable", "Browse…")
                                            onTriggered: influxExecutableDialog.open()
                                        }
                                        Controls.MenuItem {
                                            text: I18n.t("influx.useDetection", "Use auto-detect")
                                            onTriggered: page.changeInfluxExecutable("")
                                        }
                                    }
                                }
                            }

                            FieldLabel {
                                labelText: I18n.t("setup.localFolder", "Local application data folder")
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8

                                WinTextField {
                                    id: dbPathField
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 104
                                    readOnly: true
                                    rightPadding: folderButton.width + 8
                                    text: page.appBackend ? page.appBackend.getDbPath() : ""
                                    Accessible.name: I18n.t("setup.localFolder", "Local application data folder")
                                    color: Theme.subText

                                    PathIconButton {
                                        id: folderButton
                                        iconText: Icons.folder
                                        tip: I18n.t("settings.openFolder", "Open Folder")
                                        enabled: !!page.appBackend
                                        onClicked: page.appBackend.openDbFolder()
                                    }
                                }

                                WinButton {
                                    text: I18n.t("settings.changeLocation", "Change Location")
                                    enabled: !!page.appBackend
                                    onClicked: {
                                        const folder = page.appBackend.chooseTelemetryPath(
                                            I18n.t("settings.selectDatabase", "Select New Database Folder"), true);
                                        if (folder) {
                                            page.appBackend.setDbFolder(folder);
                                            dbPathField.text = page.appBackend.getDbPath();
                                        }
                                    }
                                }
                            }

                            Text {
                                Layout.fillWidth: true
                                visible: text.length > 0
                                readonly property bool external: !!page.appBackend && page.appBackend.influxExternalRunning
                                text: external ? I18n.t("influx.externalRunning", "InfluxDB is already running outside SEAM.")
                                    : page.influxLaunchStatus
                                color: page.influxLaunchError && !external ? Theme.danger : Theme.subText
                                wrapMode: Text.Wrap
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: setupCol.implicitHeight + 32
                        color: Theme.card
                        radius: 8
                        border.color: Theme.border

                        ColumnLayout {
                            id: setupCol
                            anchors.fill: parent
                            anchors.margins: 16
                            spacing: 12

                            Text {
                                text: I18n.t("setup.settingsTitle", "Setup and configuration")
                                font.pixelSize: 18
                                font.bold: true
                                color: Theme.text
                            }

                            Flickable {
                                Layout.fillWidth: true
                                Layout.preferredHeight: setupActions.implicitHeight + (contentWidth > width ? 12 : 0)
                                contentWidth: setupActions.implicitWidth
                                contentHeight: setupActions.implicitHeight
                                flickableDirection: Flickable.HorizontalFlick
                                boundsBehavior: Flickable.StopAtBounds
                                clip: true
                                ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }

                                RowLayout {
                                    id: setupActions
                                    spacing: 8
                                    WinButton {
                                        text: I18n.t("setup.runAgain", "Run first setup")
                                        enabled: !!page.openFirstSetup
                                        onClicked: page.openFirstSetup()
                                    }
                                    WinButton {
                                        text: I18n.t("setup.exportConfig", "Export configuration")
                                        onClicked: exportConfigDialog.open()
                                    }
                                    WinButton {
                                        text: I18n.t("setup.importConfig", "Import configuration")
                                        onClicked: importConfigDialog.open()
                                    }
                                    WinButton {
                                        text: I18n.t("setup.importSqlite", "Import SQLite telemetry")
                                        enabled: !!page.appBackend && page.appBackend.influxConfigured
                                            && !page.appBackend.influxRestartRequired && !page.appBackend.legacyImportActive
                                        onClicked: legacyImportDialog.open()
                                    }
                                    WinButton {
                                        text: I18n.t("setup.cancelImport", "Cancel import")
                                        visible: !!page.appBackend && page.appBackend.legacyImportActive
                                        onClicked: page.appBackend.cancelLegacyImport()
                                    }
                                }
                            }

                            Text {
                                visible: !!page.configurationMessage
                                Layout.fillWidth: true
                                wrapMode: Text.WordWrap
                                color: page.configurationError ? Theme.danger : Theme.subText
                                text: page.configurationMessage
                            }

                            Text {
                                Layout.fillWidth: true
                                wrapMode: Text.WordWrap
                                color: Theme.subText
                                visible: !!text
                                text: page.appBackend ? page.appBackend.legacyImportStatus : ""
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: devCol.implicitHeight + 32
                        color: Theme.card
                        radius: 8
                        border.color: Theme.border

                        ColumnLayout {
                            id: devCol
                            anchors.fill: parent
                            anchors.margins: 16
                            spacing: 12

                            Text {
                                text: I18n.t("settings.dataOptions", "Data Gathering & Options")
                                font.pixelSize: 18
                                font.bold: true
                                color: Theme.text
                            }
                            Text {
                                text: I18n.t("settings.dataOptionsHelp", "Manage background telemetry collection and developer logging.")
                                font.pixelSize: 14
                                color: Theme.subText
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }

                            Switch {
                                id: gatheringSwitch
                                text: I18n.t("settings.backgroundCollection", "Enable Background Data Collection")
                                checked: {
                                    page.configurationRevision;
                                    return page.appBackend ? page.appBackend.getSetting("data_gathering", "true") === "true" : true;
                                }

                                indicator: Rectangle {
                                    implicitWidth: 44
                                    implicitHeight: 24
                                    x: gatheringSwitch.leftPadding
                                    y: parent.height / 2 - height / 2
                                    radius: 12
                                    color: gatheringSwitch.checked ? Theme.accent : Theme.controlBg
                                    border.color: gatheringSwitch.checked ? Theme.accent : Theme.border
                                    border.width: 1
                                    Behavior on color {
                                        ColorAnimation {
                                            duration: 150
                                        }
                                    }

                                    Rectangle {
                                        x: gatheringSwitch.checked ? parent.width - width - 2 : 2
                                        y: 2
                                        width: 20
                                        height: 20
                                        radius: 10
                                        color: "white"
                                        border.color: "#33000000"
                                        border.width: 1
                                        Behavior on x {
                                            NumberAnimation {
                                                duration: 150
                                                easing.type: Easing.OutQuint
                                            }
                                        }
                                    }
                                }

                                contentItem: Text {
                                    text: gatheringSwitch.text
                                    font.pixelSize: 14
                                    color: Theme.text
                                    verticalAlignment: Text.AlignVCenter
                                    leftPadding: gatheringSwitch.indicator.width + 12
                                }

                                onClicked: {
                                    if (typeof backend !== "undefined")
                                        backend.saveSetting("data_gathering", checked ? "true" : "false");
                                }
                            }

                            Switch {
                                id: debugSwitch
                                text: I18n.t("settings.debugLogs", "Enable Console Debug Logs")
                                checked: {
                                    page.configurationRevision;
                                    return page.appBackend ? page.appBackend.getDebugPrint() : false;
                                }

                                indicator: Rectangle {
                                    implicitWidth: 44
                                    implicitHeight: 24
                                    x: debugSwitch.leftPadding
                                    y: parent.height / 2 - height / 2
                                    radius: 12
                                    color: debugSwitch.checked ? Theme.accent : Theme.controlBg
                                    border.color: debugSwitch.checked ? Theme.accent : Theme.border
                                    border.width: 1
                                    Behavior on color {
                                        ColorAnimation {
                                            duration: 150
                                        }
                                    }

                                    Rectangle {
                                        x: debugSwitch.checked ? parent.width - width - 2 : 2
                                        y: 2
                                        width: 20
                                        height: 20
                                        radius: 10
                                        color: "white"
                                        border.color: "#33000000"
                                        border.width: 1
                                        Behavior on x {
                                            NumberAnimation {
                                                duration: 150
                                                easing.type: Easing.OutQuint
                                            }
                                        }
                                    }
                                }

                                contentItem: Text {
                                    text: debugSwitch.text
                                    font.pixelSize: 14
                                    color: Theme.text
                                    verticalAlignment: Text.AlignVCenter
                                    leftPadding: debugSwitch.indicator.width + 12
                                }

                                onClicked: {
                                    if (typeof backend !== "undefined")
                                        backend.setDebugPrint(checked);
                                }
                            }
                        }
                    }

                    Item {
                        Layout.fillHeight: true
                    } // Pushes content up
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignTop
                    spacing: 24

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: appCol.implicitHeight + 32
                        color: Theme.card
                        radius: 8
                        border.color: Theme.border

                        ColumnLayout {
                            id: appCol
                            anchors.fill: parent
                            anchors.margins: 16
                            spacing: 12

                            Text {
                                text: I18n.t("settings.appearance", "Appearance")
                                font.pixelSize: 18
                                font.bold: true
                                color: Theme.text
                            }
                            Text {
                                text: I18n.t("settings.appearanceHelp", "Select your preferred color scheme for the application.")
                                font.pixelSize: 14
                                color: Theme.subText
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }

                            GridLayout {
                                Layout.topMargin: 4
                                Layout.fillWidth: true
                                columns: width >= Theme.gridUnit * 24 ? 3 : 1
                                rowSpacing: Theme.smallSpacing
                                columnSpacing: Theme.smallSpacing

                                WinButton {
                                    text: I18n.t("settings.systemTheme", "Follow system")
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 45
                                    isAccent: Theme.followsSystem
                                    onClicked: {
                                        Theme.applyTheme("system");
                                        backend.saveSetting("theme", "system");
                                    }
                                }

                                WinButton {
                                    text: I18n.t("settings.dark", "Dark Mode")
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 45
                                    isAccent: Theme.currentTheme === "dark"
                                    onClicked: {
                                        Theme.applyTheme("dark");
                                        backend.saveSetting("theme", "dark");
                                    }
                                }
                                WinButton {
                                    text: I18n.t("settings.light", "Light Mode")
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 45
                                    isAccent: Theme.currentTheme === "light"
                                    onClicked: {
                                        Theme.applyTheme("light");
                                        backend.saveSetting("theme", "light");
                                    }
                                }
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: languageCol.implicitHeight + 32
                        color: Theme.card
                        radius: 8
                        border.color: Theme.border

                        ColumnLayout {
                            id: languageCol
                            anchors.fill: parent
                            anchors.margins: 16
                            spacing: 12

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 10
                                LucideIcon {
                                    icon: Icons.language
                                    size: Theme.iconSizeLarge
                                    color: Theme.accent
                                }
                                Text {
                                    text: I18n.t("settings.language", "Language")
                                    font.pixelSize: 18
                                    font.bold: true
                                    color: Theme.text
                                    Layout.fillWidth: true
                                }
                            }
                            Text {
                                text: I18n.t("settings.languageHelp", "Choose the interface language. Translation text is stored in editable JSON files.")
                                font.pixelSize: 14
                                color: Theme.subText
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }

                            GridLayout {
                                Layout.fillWidth: true
                                columns: width > 430 ? 2 : 1
                                rowSpacing: 10
                                columnSpacing: 10
                                WinButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 44
                                    text: I18n.t("settings.english", "English")
                                    isAccent: I18n.language === "en"
                                    onClicked: {
                                        I18n.setLanguage("en");
                                        if (typeof backend !== "undefined")
                                            backend.saveSetting("language", "en");
                                    }
                                }
                                WinButton {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 44
                                    text: I18n.t("settings.indonesian", "Bahasa Indonesia")
                                    isAccent: I18n.language === "id"
                                    onClicked: {
                                        I18n.setLanguage("id");
                                        if (typeof backend !== "undefined")
                                            backend.saveSetting("language", "id");
                                    }
                                }
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: abtCol.implicitHeight + 32
                        color: Theme.card
                        radius: 8
                        border.color: Theme.border

                        ColumnLayout {
                            id: abtCol
                            anchors.fill: parent
                            anchors.margins: 16
                            spacing: 12

                            Text {
                                text: I18n.t("settings.about", "About SEAM")
                                font.pixelSize: 18
                                font.bold: true
                                color: Theme.text
                            }
                            Text {
                                text: qsTr("Installed version %1").arg((page.updateController ? page.updateController.version : ""))
                                color: Theme.subText
                            }

                            WinButton {
                                Layout.fillWidth: true
                                text: I18n.t("settings.checkUpdates", "Check for Updates")
                                Layout.topMargin: 4
                                enabled: page.updateController && !page.updateController.updateBusy
                                onClicked: applicationController.checkForUpdates()
                            }
                            Text {
                                Layout.fillWidth: true
                                visible: text.length > 0
                                text: (page.updateController ? page.updateController.updateStatus : "")
                                color: Theme.subText
                                wrapMode: Text.WordWrap
                            }
                            WinButton {
                                Layout.fillWidth: true
                                visible: (page.updateController ? page.updateController.updateInstallable : false)
                                enabled: page.updateController && !page.updateController.updateBusy
                                text: qsTr("Download and open installer")
                                onClicked: applicationController.installUpdate()
                            }
                            WinButton {
                                Layout.fillWidth: true
                                text: qsTr("GitHub Releases")
                                enabled: !!page.updateController
                                onClicked: applicationController.openReleases()
                            }
                        }
                    }

                    Item {
                        Layout.fillHeight: true
                    }
                }
            }
        }
    }

    Connections {
        target: page.appBackend
        function onInfluxLauncherChanged() {
            ++page.influxLauncherRevision;
        }
        function onInfluxLaunchFinished(status, detail) {
            page.influxLaunchError = !["started", "stopped", "externalRunning"].includes(status);
            switch (status) {
            case "started":
                page.influxLaunchStatus = I18n.t("influx.launchStarted", "InfluxDB process launched. Startup log: %1").arg(detail);
                break;
            case "stopped":
                page.influxLaunchStatus = I18n.t("influx.stopped", "InfluxDB stopped.");
                break;
            case "exited":
                page.influxLaunchStatus = I18n.t("influx.exited", "InfluxDB exited. Check the startup log: %1").arg(detail);
                break;
            case "stopTimeout":
                page.influxLaunchStatus = I18n.t("influx.stopTimeout", "InfluxDB is still running after the stop request.");
                break;
            case "stopFailed":
                page.influxLaunchStatus = I18n.t("influx.stopFailed", "Could not stop InfluxDB.");
                break;
            case "externalRunning":
                page.influxLaunchStatus = "";
                break;
            case "inUse":
                page.influxLaunchStatus = I18n.t("influx.portInUse", "A local service is already listening on port %1.").arg(detail);
                break;
            case "cancelled":
                page.influxLaunchError = false;
                page.influxLaunchStatus = "";
                break;
            case "missing":
                page.influxLaunchStatus = I18n.t("influx.launchMissing", "Could not find influxd. Use Browse to select the executable.");
                break;
            default:
                page.influxLaunchStatus = I18n.t("influx.launchFailed", "Could not start InfluxDB. Check the executable and log location: %1").arg(detail);
            }
        }
        function onConfigurationImported() {
            ++page.configurationRevision;
            influxForm.reload();
        }
    }

    FileDialog {
        id: influxExecutableDialog
        title: I18n.t("influx.selectExecutable", "Select the InfluxDB executable")
        fileMode: FileDialog.OpenFile
        nameFilters: Qt.platform.os === "windows" ? ["Executables (*.exe)"] : ["All files (*)"]
        onAccepted: page.changeInfluxExecutable(file.toString())
    }

    FileDialog {
        id: exportConfigDialog
        title: I18n.t("setup.exportConfig", "Export configuration")
        fileMode: FileDialog.SaveFile
        defaultSuffix: "json"
        nameFilters: ["SEAM configuration (*.json)"]
        onAccepted: {
            const error = page.appBackend.exportConfiguration(file.toString());
            page.configurationError = !!error;
            page.configurationMessage = error || I18n.t("setup.exportDone", "Configuration exported.");
        }
    }

    FileDialog {
        id: importConfigDialog
        title: I18n.t("setup.importConfig", "Import configuration")
        fileMode: FileDialog.OpenFile
        nameFilters: ["SEAM configuration (*.json)"]
        onAccepted: {
            const error = page.appBackend.importConfiguration(file.toString());
            page.configurationError = !!error;
            page.configurationMessage = error || I18n.t("setup.importDone", "Configuration imported.");
        }
    }

    FileDialog {
        id: legacyImportDialog
        title: I18n.t("setup.importSqlite", "Import SQLite telemetry")
        fileMode: FileDialog.OpenFile
        nameFilters: ["SQLite databases (*.db *.sqlite *.sqlite3)", "All files (*)"]
        onAccepted: page.appBackend.startLegacyImport(file.toString())
    }
}
