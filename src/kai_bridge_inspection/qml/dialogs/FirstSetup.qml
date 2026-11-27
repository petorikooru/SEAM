import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../"
import "../common"

Popup {
    id: wizard

    required property var appBackend
    required property var openInfluxSetup
    property int step: 0
    property var detected: ({})
    property string message: ""
    property bool error: false
    property bool testing: false

    modal: true
    focus: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(620, Overlay.overlay ? Overlay.overlay.width - 48 : 620)
    padding: 24
    closePolicy: Popup.CloseOnEscape
    background: Rectangle {
        color: Theme.dialog
        border.color: Theme.border
        radius: 12
    }

    function start() {
        step = 0;
        message = "";
        error = false;
        hostField.text = appBackend.nodeRedAddress;
        portField.text = appBackend.nodeRedPort;
        open();
    }

    function next() {
        message = "";
        error = false;
        if (step === 2) {
            const result = appBackend.configureSetupNodeRed(hostField.text, portField.text);
            if (result) {
                message = result;
                error = true;
                return;
            }
        }
        if (step === 4) {
            appBackend.finishFirstSetup();
            close();
            return;
        }
        ++step;
        if (step === 1)
            detected = appBackend.setupSoftware();
    }

    Connections {
        target: wizard.appBackend
        function onSetupNodeRedTestFinished(success, detail) {
            wizard.testing = false;
            if (!wizard.visible || wizard.step !== 2)
                return;
            wizard.message = detail;
            wizard.error = !success;
        }
    }

    component Copy: Text {
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        color: Theme.subText
        font.pixelSize: 14
    }

    component Field: WinTextField {
        Layout.fillWidth: true
        enabled: !wizard.testing
        onTextEdited: wizard.message = ""
    }

    contentItem: ColumnLayout {
        spacing: 16

        Text {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: Theme.text
            font.pixelSize: 24
            font.bold: true
            text: [
                I18n.t("setup.welcome", "Welcome to SEAM"),
                I18n.t("setup.detect", "Detect required software"),
                I18n.t("setup.nodeRed", "Install and configure Node-RED"),
                I18n.t("setup.influx", "Install and configure InfluxDB"),
                I18n.t("setup.finish", "Finish setup")
            ][wizard.step]
        }

        ProgressBar {
            Layout.fillWidth: true
            from: 0
            to: 4
            value: wizard.step
        }

        ColumnLayout {
            Layout.fillWidth: true
            visible: wizard.step === 0
            Copy {
                text: I18n.t("setup.intro", "Set up the services SEAM uses to receive and store telemetry. You can use local or remote services and return to setup from Settings.")
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            visible: wizard.step === 1

            Copy {
                text: I18n.t("setup.pathCheck", "These checks look for executables on this computer’s PATH. You can also use services running in a container or on another machine.")
            }
            Repeater {
                model: [
                    { label: "Node.js", found: wizard.detected.node },
                    { label: "Node-RED", found: wizard.detected.nodeRed },
                    { label: "InfluxDB (influxd)", found: wizard.detected.influx }
                ]
                Copy {
                    required property var modelData
                    text: modelData.label + " · " + (modelData.found
                        ? I18n.t("setup.found", "Found on PATH")
                        : I18n.t("setup.missing", "Not found on PATH"))
                }
            }
            WinButton {
                iconName: Icons.refresh
                text: I18n.t("setup.recheck", "Check again")
                onClicked: wizard.detected = wizard.appBackend.setupSoftware()
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            visible: wizard.step === 2
            Copy {
                text: I18n.t("setup.nodeRedHelp", "Install Node.js and Node-RED, or use an existing server. In the Node-RED editor, install the SEAM decoder and import the telemetry flow. Then enter the editor host and port here.")
            }
            Flow {
                Layout.fillWidth: true
                spacing: 8
                WinButton {
                    iconName: Icons.externalLink
                    text: I18n.t("setup.nodeRedInstall", "Node-RED installation guide")
                    onClicked: Qt.openUrlExternally("https://nodered.org/docs/getting-started/local")
                }
                WinButton {
                    iconName: Icons.externalLink
                    text: I18n.t("setup.seamFlow", "SEAM flow setup")
                    onClicked: Qt.openUrlExternally("https://github.com/petorikooru/SEAM/tree/HEAD/nodered#readme")
                }
            }
            FieldLabel {
                labelText: I18n.t("nodeRed.host", "Host or IP address")
            }
            Field {
                id: hostField
                Accessible.name: I18n.t("nodeRed.host", "Host or IP address")
                placeholderText: "127.0.0.1"
            }
            FieldLabel {
                labelText: I18n.t("nodeRed.port", "HTTP port")
            }
            Field {
                id: portField
                Accessible.name: I18n.t("nodeRed.port", "HTTP port")
                placeholderText: "1880"
                inputMethodHints: Qt.ImhDigitsOnly
                maximumLength: 5
            }
            WinButton {
                text: wizard.testing ? I18n.t("influx.testing", "Testing…") : I18n.t("influx.test", "Test connection")
                enabled: !wizard.testing
                onClicked: {
                    wizard.message = wizard.appBackend.testSetupNodeRed(hostField.text, portField.text);
                    wizard.error = !!wizard.message;
                    wizard.testing = !wizard.error;
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            visible: wizard.step === 3
            Copy {
                text: I18n.t("setup.influxHelp", "Install InfluxDB 2.x or use an existing server. Create a bucket and a token with read and write access, then configure the connection in SEAM.")
            }
            Copy {
                text: wizard.appBackend && wizard.appBackend.influxConfigured
                    ? I18n.t("setup.influxReady", "An InfluxDB connection is configured.")
                    : I18n.t("setup.influxMissing", "Telemetry collection needs an InfluxDB connection.")
            }
            Flow {
                Layout.fillWidth: true
                spacing: 8
                WinButton {
                    iconName: Icons.externalLink
                    text: I18n.t("influx.guide", "InfluxDB installation guide")
                    onClicked: Qt.openUrlExternally("https://docs.influxdata.com/influxdb/v2/install/")
                }
                WinButton {
                    iconName: Icons.database
                    isAccent: true
                    text: I18n.t("influx.configure", "Configure InfluxDB")
                    onClicked: wizard.openInfluxSetup()
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            visible: wizard.step === 4
            Copy {
                text: I18n.t("setup.finishHelp", "Import earlier SQLite telemetry or restore a SEAM configuration from Settings. Keep your old telemetry database until you verify the imported readings.")
            }
            FieldLabel {
                labelText: I18n.t("setup.localFolder", "Local application data folder")
            }
            WinTextField {
                Layout.fillWidth: true
                readOnly: true
                text: wizard.appBackend ? wizard.appBackend.actualDataPath() : ""
            }
        }

        Copy {
            visible: wizard.step === 2 && !!wizard.message
            color: wizard.error ? Theme.danger : Theme.subText
            text: wizard.message
        }

        RowLayout {
            Layout.fillWidth: true
            WinButton {
                text: I18n.t("common.close", "Close")
                onClicked: wizard.close()
            }
            Item {
                Layout.fillWidth: true
            }
            WinButton {
                text: I18n.t("common.back", "Back")
                visible: wizard.step > 0
                enabled: !wizard.testing
                onClicked: {
                    --wizard.step;
                    wizard.message = "";
                }
            }
            WinButton {
                text: wizard.step === 4 ? I18n.t("setup.finishButton", "Finish") : I18n.t("common.next", "Next")
                enabled: !wizard.testing
                isAccent: true
                onClicked: wizard.next()
            }
        }
    }
}
