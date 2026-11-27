import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Qt.labs.platform 1.1

import "../"
import "../common"
import "../components"

Item {
    id: page
    property var openInfluxSetup: null
    property var openFirstSetup: null
    property string configurationMessage: ""
    property bool configurationError: false
    property int configurationRevision: 0
    readonly property var appBackend: typeof backend !== "undefined" ? backend : null
    readonly property var updateController: typeof applicationController !== "undefined" ? applicationController : null

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 24
        anchors.topMargin: 24
        anchors.bottomMargin: 24
        anchors.rightMargin: 24
        spacing: 24
        Layout.alignment: Qt.AlignTop

        Text {
            text: I18n.t("settings.title", "Settings")
            font.pixelSize: 28
            font.bold: true
            color: Theme.text
        }

        ScrollView {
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
                rowSpacing: 24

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
                                columns: width >= 380 ? 2 : 1
                                rowSpacing: 12
                                columnSpacing: 12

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
                                text: I18n.t("settings.about", "About KAI Bridge Inspection")
                                font.pixelSize: 18
                                font.bold: true
                                color: Theme.text
                            }
                            Text {
                                text: qsTr("Installed version %1").arg((page.updateController ? page.updateController.version : ""))
                                color: Theme.subText
                            }

                            WinButton {
                                text: I18n.t("settings.checkUpdates", "Check for Updates")
                                Layout.preferredWidth: 200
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
                                visible: (page.updateController ? page.updateController.updateInstallable : false)
                                enabled: page.updateController && !page.updateController.updateBusy
                                text: qsTr("Download and open installer")
                                onClicked: applicationController.installUpdate()
                            }
                            WinButton {
                                text: qsTr("GitHub Releases")
                                onClicked: applicationController.openReleases()
                            }
                        }
                    }

                    Item {
                        Layout.fillHeight: true
                    }
                }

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
                            Text {
                                text: page.appBackend && page.appBackend.influxRestartRequired
                                    ? I18n.t("influx.restart", "Settings saved. Restart SEAM to switch the active connection.")
                                    : page.appBackend && page.appBackend.influxConfigured
                                        ? I18n.t("settings.influxConfigured", "Telemetry storage: InfluxDB 2.x. The folder below contains local application settings.")
                                        : I18n.t("settings.influxUnconfigured", "Configure InfluxDB to enable telemetry storage. The folder below contains local application settings.")
                                font.pixelSize: 14
                                color: Theme.subText
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }

                            WinButton {
                                text: I18n.t("influx.configure", "Configure InfluxDB")
                                iconName: Icons.database
                                enabled: !!page.openInfluxSetup
                                onClicked: page.openInfluxSetup()
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 12
                                Layout.topMargin: 4

                                WinTextField {
                                    id: dbPathField
                                    Layout.fillWidth: true
                                    readOnly: true
                                    text: page.appBackend ? page.appBackend.getDbPath() : ""
                                    color: Theme.subText
                                }
                            }

                            Flow {
                                Layout.fillWidth: true
                                spacing: 8
                                WinButton {
                                    text: I18n.t("settings.openFolder", "Open Folder")
                                    height: 38
                                    onClicked: {
                                        if (typeof backend !== "undefined")
                                            backend.openDbFolder();
                                    }
                                }
                                WinButton {
                                    text: I18n.t("settings.changeLocation", "Change Location")
                                    isAccent: true
                                    height: 38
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

                            Flow {
                                Layout.fillWidth: true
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
                            }

                            Text {
                                Layout.fillWidth: true
                                wrapMode: Text.WordWrap
                                font.pixelSize: 13
                                color: Theme.subText
                                text: I18n.t("setup.configHelp", "Configuration files carry preferences, server addresses, locations, and sensor mappings. Enter your API token separately.")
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
                                font.pixelSize: 13
                                color: Theme.subText
                                text: I18n.t("setup.legacyHelp", "Copy readings from a legacy SQLite telemetry.db file into the active InfluxDB bucket.")
                            }

                            Flow {
                                Layout.fillWidth: true
                                spacing: 8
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
            }
        }
    }

    Connections {
        target: page.appBackend
        function onConfigurationImported() {
            ++page.configurationRevision;
        }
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
