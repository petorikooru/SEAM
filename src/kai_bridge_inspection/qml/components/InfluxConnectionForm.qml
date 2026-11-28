import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../"
import "../common"

ColumnLayout {
    id: dialog

    required property var appBackend
    property var details: ({})
    property int testRequest: 0
    property string statusText: ""
    property bool statusError: false

    spacing: 8
    readonly property bool testing: testRequest !== 0

    Component.onCompleted: reload()

    function serverUrl() {
        const address = urlField.text.trim();
        return address && !address.includes("://") ? "http://" + address : address;
    }

    function reset() {
        testRequest = 0;
        reload();
    }

    function reload() {
        details = appBackend ? appBackend.influxConnectionDetails() : {};
        statusText = details.error || (appBackend && appBackend.influxRestartRequired
            ? I18n.t("influx.restart", "Settings saved. Restart SEAM to switch the active connection.") : "");
        statusError = !!details.error;
        urlField.text = details.url || (details.managed ? "" : "http://127.0.0.1:8086");
        orgField.text = details.org || "";
        bucketField.text = details.bucket || "";
        tokenField.clear();
    }

    Connections {
        target: dialog.appBackend
        function onInfluxSettingsChanged() { dialog.reload(); }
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

    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        ColumnLayout {
            Layout.fillWidth: true
            Layout.preferredWidth: 190
            spacing: 4
            SetupLabel { labelText: I18n.t("influx.hostPort", "Host and port") }
            SetupField {
                id: urlField
                Accessible.name: I18n.t("influx.hostPort", "Host and port")
                placeholderText: "http://127.0.0.1:8086"
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.preferredWidth: 115
            spacing: 4
            SetupLabel { labelText: I18n.t("influx.org", "Organization") }
            SetupField {
                id: orgField
                Accessible.name: I18n.t("influx.org", "Organization")
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.preferredWidth: 115
            spacing: 4
            SetupLabel { labelText: I18n.t("influx.bucket", "Bucket") }
            SetupField {
                id: bucketField
                Accessible.name: I18n.t("influx.bucket", "Bucket")
            }
        }
    }

    SetupLabel {
        visible: !dialog.details.managed
        labelText: I18n.t("influx.token", "API token")
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        SetupField {
            id: tokenField
            visible: !dialog.details.managed
            Accessible.name: I18n.t("influx.token", "API token")
            echoMode: TextInput.Password
            inputMethodHints: Qt.ImhHiddenText | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
            placeholderText: dialog.details.hasToken ? I18n.t("influx.savedToken", "Leave blank to keep the saved token") : ""
        }

        Item {
            visible: !!dialog.details.managed
            Layout.fillWidth: true
        }

        WinButton {
            text: dialog.testRequest ? I18n.t("influx.testing", "Testing…") : I18n.t("influx.test", "Test connection")
            enabled: !!dialog.appBackend && !dialog.testRequest
            onClicked: {
                const result = dialog.appBackend.testInfluxConnection(dialog.serverUrl(), orgField.text, bucketField.text, tokenField.text);
                dialog.testRequest = result.request || 0;
                dialog.statusText = result.error || "";
                dialog.statusError = !!result.error;
            }
        }

        WinButton {
            text: I18n.t("common.save", "Save")
            enabled: !!dialog.appBackend && !dialog.testRequest
            visible: !dialog.details.managed
            isAccent: true
            onClicked: {
                const error = dialog.appBackend.saveInfluxConnection(dialog.serverUrl(), orgField.text, bucketField.text, tokenField.text);
                if (error) {
                    dialog.statusText = error;
                    dialog.statusError = true;
                    return;
                }
                dialog.statusError = false;
                dialog.statusText = dialog.appBackend.influxRestartRequired
                    ? I18n.t("influx.restart", "Settings saved. Restart SEAM to switch the active connection.")
                    : I18n.t("influx.saved", "InfluxDB settings saved.");
            }
        }
    }

    Text {
        visible: text.length > 0
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        color: dialog.statusError ? Theme.danger : Theme.subText
        text: dialog.statusText || (dialog.details.managed
            ? I18n.t("influx.managed", "This connection is configured by the SEAM_INFLUX environment variables.") : "")
    }
}
