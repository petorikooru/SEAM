import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../"
import "../common"

Popup {
    id: dialog

    required property var appBackend
    property var details: ({})
    property int testRequest: 0
    property string statusText: ""
    property bool statusError: false

    z: 10
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    anchors.centerIn: Overlay.overlay
    width: 520
    padding: 20
    background: Rectangle {
        color: Theme.dialog
        border.color: Theme.border
        radius: 12
    }

    function showSetup() {
        details = appBackend.influxConnectionDetails();
        statusText = details.error || "";
        statusError = !!statusText;
        urlField.text = details.url || (details.managed ? "" : "http://127.0.0.1:8086");
        orgField.text = details.org || "";
        bucketField.text = details.bucket || "";
        tokenField.clear();
        open();
    }

    onClosed: {
        tokenField.clear();
        testRequest = 0;
    }

    Connections {
        target: dialog.appBackend
        function onInfluxTestFinished(request, success, error) {
            if (request !== dialog.testRequest)
                return;
            dialog.testRequest = 0;
            dialog.statusError = !success;
            dialog.statusText = success
                ? I18n.t("influx.readOk", "Connection verified. The token can read this bucket.")
                : error;
        }
    }

    component SetupLabel: FieldLabel {
        Layout.fillWidth: true
    }

    component SetupField: WinTextField {
        Layout.fillWidth: true
        readOnly: !!dialog.details.managed
        enabled: dialog.testRequest === 0
        onTextEdited: {
            dialog.statusText = "";
            dialog.statusError = false;
        }
    }

    contentItem: ColumnLayout {
        spacing: 10

        Text {
            text: I18n.t("influx.title", "InfluxDB telemetry setup")
            color: Theme.text
            font.pixelSize: 20
            font.bold: true
        }

        Text {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: Theme.subText
            text: dialog.details.managed
                ? I18n.t("influx.managed", "This connection is configured by the SEAM_INFLUX environment variables.")
                : I18n.t("influx.help", "Use an InfluxDB 2.x bucket and a token with read and write access. Use HTTPS for remote servers.")
        }

        SetupLabel {
            labelText: I18n.t("influx.url", "Server URL")
        }
        SetupField {
            id: urlField
            Accessible.name: I18n.t("influx.url", "Server URL")
            placeholderText: "http://127.0.0.1:8086"
        }

        SetupLabel {
            labelText: I18n.t("influx.org", "Organization")
        }
        SetupField {
            id: orgField
            Accessible.name: I18n.t("influx.org", "Organization")
        }

        SetupLabel {
            labelText: I18n.t("influx.bucket", "Bucket")
        }
        SetupField {
            id: bucketField
            Accessible.name: I18n.t("influx.bucket", "Bucket")
        }

        SetupLabel {
            visible: !dialog.details.managed
            labelText: I18n.t("influx.token", "API token")
        }
        SetupField {
            id: tokenField
            visible: !dialog.details.managed
            Accessible.name: I18n.t("influx.token", "API token")
            echoMode: TextInput.Password
            inputMethodHints: Qt.ImhHiddenText | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
            placeholderText: dialog.details.hasToken ? I18n.t("influx.savedToken", "Leave blank to keep the saved token") : ""
        }

        Text {
            visible: text.length > 0
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: dialog.statusError ? Theme.danger : Theme.subText
            text: dialog.statusText
        }

        WinButton {
            iconName: Icons.externalLink
            text: I18n.t("influx.guide", "InfluxDB installation guide")
            onClicked: Qt.openUrlExternally("https://docs.influxdata.com/influxdb/v2/install/")
        }

        RowLayout {
            Layout.fillWidth: true

            WinButton {
                text: I18n.t("common.close", "Close")
                onClicked: dialog.close()
            }

            Item {
                Layout.fillWidth: true
            }

            WinButton {
                text: dialog.testRequest ? I18n.t("influx.testing", "Testing…") : I18n.t("influx.test", "Test connection")
                enabled: !dialog.testRequest
                onClicked: {
                    const result = dialog.appBackend.testInfluxConnection(urlField.text, orgField.text, bucketField.text, tokenField.text);
                    dialog.testRequest = result.request || 0;
                    dialog.statusText = result.error || "";
                    dialog.statusError = !!result.error;
                }
            }

            WinButton {
                text: I18n.t("common.save", "Save")
                enabled: !dialog.testRequest
                visible: !dialog.details.managed
                isAccent: true
                onClicked: {
                    const error = dialog.appBackend.saveInfluxConnection(urlField.text, orgField.text, bucketField.text, tokenField.text);
                    if (error) {
                        dialog.statusText = error;
                        dialog.statusError = true;
                        return;
                    }
                    dialog.details = dialog.appBackend.influxConnectionDetails();
                    tokenField.clear();
                    dialog.statusError = false;
                    dialog.statusText = dialog.appBackend.influxRestartRequired
                        ? I18n.t("influx.restart", "Settings saved. Restart SEAM to switch the active connection.")
                        : I18n.t("influx.saved", "InfluxDB settings saved.");
                }
            }
        }
    }
}
