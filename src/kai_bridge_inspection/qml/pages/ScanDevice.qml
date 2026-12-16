import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../"
import "../common"

FadingScrollView {
    id: page

    property var openDiscoveredSensor
    property var locationNames: []
    readonly property var appBackend: typeof backend !== "undefined" ? backend : null
    property bool scanning: false
    property string message: ""
    property bool scanError: false
    property var devices: []
    property var registered: ({})
    property bool initialized: false
    property bool showPassword: false
    property bool passwordEdited: false
    property string passwordNotice: ""
    readonly property int credentialsFieldWidth: 142
    property int macColumnWidth: 166
    property int actionColumnWidth: 108

    function savePreferences() {
        if (initialized && appBackend) {
            appBackend.saveBeanScanPreferences(hostField.text, portField.text, usernameField.text,
                tlsBox.checked, topicField.text, protocolBox.currentValue);
        }
    }

    function savePassword() {
        if (passwordSave.running) {
            passwordSave.stop();
            appBackend.saveBeanScanPassword(hostField.text, portField.text, usernameField.text,
                tlsBox.checked, passwordField.text);
        }
    }

    function onBrokerEdited() {
        passwordSave.stop();
        passwordEdited = true;
        passwordField.clear();
        showPassword = false;
        passwordNotice = "";
        savePreferences();
    }

    Component.onCompleted: {
        const saved = appBackend ? appBackend.beanScanPreferences() : {};
        hostField.text = saved.host ?? "";
        portField.text = saved.port ?? "1883";
        usernameField.text = saved.username ?? "";
        tlsBox.checked = saved.tls ?? false;
        topicField.text = saved.topic ?? "#/STREAMING";
        protocolBox.currentIndex = Math.max(0, protocolBox.indexOfValue(saved.protocol ?? "4"));
        initialized = true;
        if (appBackend)
            appBackend.loadBeanScanPassword(hostField.text, portField.text, usernameField.text, tlsBox.checked);
    }

    Timer {
        id: passwordSave
        interval: 400
        onTriggered: page.appBackend.saveBeanScanPassword(hostField.text, portField.text,
            usernameField.text, tlsBox.checked, passwordField.text)
    }

    contentWidth: availableWidth
    contentHeight: form.implicitHeight + 48
    clip: true

    Component.onDestruction: {
        if (appBackend) {
            savePassword();
            appBackend.cancelBeanDeviceScan();
        }
    }

    Connections {
        target: page.appBackend
        function onBeanDeviceScanReady(devices, error) {
            if (!page.scanning)
                return;
            page.scanning = false;
            page.scanError = !!error;
            page.devices = devices;
            page.registered = page.appBackend.registeredBeanDevices();
            page.message = error || (devices.length ? "" :
                I18n.t("scan.empty", "No active BeanDevices published during this scan."));
        }
        function onBeanScanPasswordLoaded(host, port, username, tls, password, available) {
            if (page.passwordEdited || host !== hostField.text.trim() || port !== portField.text ||
                    username !== usernameField.text || tls !== tlsBox.checked)
                return;
            if (available)
                passwordField.text = password;
            else
                page.passwordNotice = I18n.t("scan.keyringUnavailable", "The system keyring is unavailable. Enter the password for this session.");
        }
        function onBeanScanPasswordSaved(saved) {
            page.passwordNotice = saved ? "" :
                I18n.t("scan.keyringUnavailable", "The system keyring is unavailable. Enter the password for this session.");
        }
        function onSensorAdded() {
            page.registered = page.appBackend.registeredBeanDevices();
        }
    }

    component ScanField: ColumnLayout {
        id: field
        property string label: ""
        spacing: 5

        FieldLabel { hint: field.label }
    }

    ColumnLayout {
        id: form
        width: Math.max(0, page.availableWidth - 48)
        x: 24
        y: 24
        spacing: 12

        Text {
            text: I18n.t("scan.title", "Scan Remote Device")
            font.pixelSize: 28
            font.bold: true
            color: Theme.text
        }

        Text {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: Theme.subText
            text: I18n.t("scan.hint", "The scan listens for live BeanDevice Streaming messages for 10 seconds.")
        }

        Flickable {
            id: connectionScroll
            Layout.fillWidth: true
            Layout.preferredHeight: connectionRow.implicitHeight + (contentWidth > width ? 12 : 0)
            contentWidth: connectionRow.width
            contentHeight: connectionRow.height
            flickableDirection: Flickable.HorizontalFlick
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }

            RowLayout {
                id: connectionRow
                width: Math.max(implicitWidth, connectionScroll.width)
                spacing: 8

                ScanField {
                    label: I18n.t("scan.brokerAddress", "Broker IP / DNS")
                    Layout.fillWidth: true
                    Layout.minimumWidth: 128
                    Layout.preferredWidth: 128
                    Layout.horizontalStretchFactor: 1
                    WinTextField {
                        Layout.fillWidth: true
                        id: hostField
                        enabled: !page.scanning
                        placeholderText: I18n.t("scan.host", "Broker IP address or DNS name")
                        Accessible.name: placeholderText
                        onTextEdited: page.onBrokerEdited()
                    }
                }

                ScanField {
                    label: I18n.t("scan.portTls", "Port / TLS")
                    Layout.fillWidth: false
                    WinTextField {
                        id: portField
                        Layout.fillWidth: true
                        Layout.preferredWidth: 114
                        enabled: !page.scanning
                        rightPadding: tlsBox.width + 8
                        placeholderText: I18n.t("scan.port", "Broker port")
                        Accessible.name: placeholderText
                        validator: IntValidator { bottom: 1; top: 65535 }
                        onTextEdited: page.onBrokerEdited()

                        WinButton {
                            id: tlsBox
                            anchors.right: parent.right
                            anchors.rightMargin: 5
                            anchors.verticalCenter: parent.verticalCenter
                            text: "TLS"
                            checkable: true
                            isAccent: checked
                            cornerRadius: 6
                            implicitWidth: 43
                            implicitHeight: 30
                            leftPadding: 5
                            rightPadding: 5
                            Accessible.name: I18n.t("scan.tls", "Use TLS")
                            onToggled: {
                                if (portField.text === (checked ? "1883" : "8883"))
                                    portField.text = checked ? "8883" : "1883";
                                page.onBrokerEdited();
                            }
                        }
                    }
                }

                ScanField {
                    label: I18n.t("scan.userLabel", "Username")
                    Layout.fillWidth: true
                    Layout.minimumWidth: page.credentialsFieldWidth
                    Layout.preferredWidth: page.credentialsFieldWidth
                    Layout.horizontalStretchFactor: 3
                    WinTextField {
                        Layout.fillWidth: true
                        id: usernameField
                        enabled: !page.scanning
                        placeholderText: I18n.t("scan.username", "Username (optional)")
                        Accessible.name: placeholderText
                        onTextEdited: page.onBrokerEdited()
                    }
                }

                ScanField {
                    label: I18n.t("scan.passwordLabel", "Password")
                    Layout.fillWidth: true
                    Layout.minimumWidth: page.credentialsFieldWidth
                    Layout.preferredWidth: page.credentialsFieldWidth
                    Layout.horizontalStretchFactor: 3
                    WinTextField {
                        Layout.fillWidth: true
                        id: passwordField
                        enabled: !page.scanning
                        rightPadding: passwordToggle.width + 8
                        placeholderText: I18n.t("scan.password", "Password (optional)")
                        Accessible.name: placeholderText
                        echoMode: page.showPassword ? TextInput.Normal : TextInput.Password
                        inputMethodHints: Qt.ImhHiddenText | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                        onTextEdited: {
                            page.passwordEdited = true;
                            if (page.appBackend)
                                passwordSave.restart();
                        }
                        onEditingFinished: page.savePassword()

                        IconButton {
                            id: passwordToggle
                            buttonSize: 30
                            anchors.right: parent.right
                            anchors.rightMargin: 4
                            anchors.verticalCenter: parent.verticalCenter
                            iconText: page.showPassword ? Icons.eyeOff : Icons.eye
                            tip: page.showPassword ? I18n.t("scan.hidePassword", "Hide password")
                                : I18n.t("scan.showPassword", "Show password")
                            background: Rectangle {
                                radius: 5
                                color: passwordToggle.hovered || passwordToggle.visualFocus ? Theme.controlHover : "transparent"
                                border.color: passwordToggle.visualFocus ? Theme.text : "transparent"
                            }
                            onClicked: page.showPassword = !page.showPassword
                        }
                    }
                }

                ScanField {
                    label: I18n.t("scan.topicLabel", "Topic filter")
                    Layout.fillWidth: true
                    Layout.minimumWidth: 122
                    Layout.preferredWidth: 122
                    Layout.horizontalStretchFactor: 1
                    WinTextField {
                        Layout.fillWidth: true
                        id: topicField
                        enabled: !page.scanning
                        placeholderText: I18n.t("scan.topicFilter", "MQTT topic filter")
                        Accessible.name: placeholderText
                        onTextEdited: page.savePreferences()
                    }
                }

                ScanField {
                    label: I18n.t("scan.protocolLabel", "MQTT version")
                    Layout.fillWidth: false
                    Layout.preferredWidth: 118
                    WinComboBox {
                        Layout.fillWidth: true
                        id: protocolBox
                        enabled: !page.scanning
                        Accessible.name: I18n.t("scan.protocol", "MQTT protocol version")
                        textRole: "label"
                        valueRole: "value"
                        model: [
                            {label: "MQTT 3.1", value: "3"},
                            {label: "MQTT 3.1.1", value: "4"},
                            {label: "MQTT 5", value: "5"}
                        ]
                        onActivated: page.savePreferences()
                    }
                }

                WinButton {
                    id: scanButton
                    Layout.alignment: Qt.AlignBottom
                    readonly property string idleLabel: I18n.t("scan.start", "Scan")
                    readonly property string busyLabel: I18n.t("scan.running", "Scanning…")
                    Layout.fillWidth: false
                    Layout.preferredWidth: Math.ceil(Math.max(idleMetrics.advanceWidth, busyMetrics.advanceWidth)) + 52
                    text: page.scanning ? busyLabel : idleLabel
                    isAccent: true

                    TextMetrics {
                        id: idleMetrics
                        text: scanButton.idleLabel
                        font.family: Theme.fontFamily
                        font.pixelSize: 14
                        font.bold: true
                    }

                    TextMetrics {
                        id: busyMetrics
                        text: scanButton.busyLabel
                        font: idleMetrics.font
                    }
                    iconName: Icons.search
                    enabled: !!page.appBackend && !page.scanning && !!hostField.text.trim() &&
                        portField.acceptableInput && topicField.text.length > 0
                    onClicked: {
                        page.savePreferences();
                        page.savePassword();
                        page.showPassword = false;
                        page.devices = [];
                        page.message = page.appBackend.scanBeanDevices(hostField.text, Number(portField.text),
                            usernameField.text, passwordField.text, tlsBox.checked, topicField.text,
                            protocolBox.currentValue);
                        page.scanError = !!page.message;
                        page.scanning = !page.message;
                    }
                }
            }
        }

        Text {
            Layout.fillWidth: true
            text: I18n.t("scan.topicHint", "MQTT topic filter · (#) : Multi-level Wildcard · (+) : Single-level Wildcard")
            color: Theme.subText
            wrapMode: Text.WordWrap
        }

        Text {
            visible: text.length > 0
            Layout.fillWidth: true
            text: page.passwordNotice
            color: Theme.subText
            wrapMode: Text.WordWrap
        }

        FieldLabel {
            visible: page.devices.length > 0
            hint: I18n.t("addSensor.location", "Location")
        }

        WinComboBox {
            id: locationBox
            visible: page.devices.length > 0 && count > 0
            Layout.fillWidth: true
            model: page.locationNames
            Accessible.name: I18n.t("addSensor.location", "Location")
        }

        Text {
            visible: page.devices.length > 0 && locationBox.count === 0
            Layout.fillWidth: true
            text: I18n.t("scan.locationNeeded", "Create a location on the Dashboard before adding a sensor.")
            color: Theme.subText
            wrapMode: Text.WordWrap
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 48
                color: Theme.controlHover
                radius: 6

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 14
                    anchors.rightMargin: 14
                    spacing: 10

                    Text {
                        Layout.fillWidth: true
                        text: I18n.t("scan.sensorName", "Sensor name")
                        color: Theme.text
                        font.pixelSize: 13
                        font.bold: true
                    }
                    Text {
                        Layout.preferredWidth: page.macColumnWidth
                        text: "MAC ID"
                        color: Theme.text
                        font.pixelSize: 13
                        font.bold: true
                    }
                    Item { Layout.preferredWidth: page.actionColumnWidth }
                }
            }

            Rectangle {
                visible: page.scanning || page.devices.length === 0
                Layout.fillWidth: true
                implicitHeight: Math.max(64, scanStatus.implicitHeight + 24)
                radius: 6
                color: Theme.card

                RowLayout {
                    id: scanStatus
                    width: parent.width - 28
                    anchors.centerIn: parent
                    spacing: 10

                    Item { Layout.fillWidth: true }

                    BusyIndicator {
                        visible: page.scanning
                        Layout.preferredWidth: 34
                        Layout.preferredHeight: 34
                        running: page.scanning
                        palette.dark: Theme.accent
                    }

                    Text {
                        Layout.maximumWidth: scanStatus.width - (page.scanning ? 44 : 0)
                        text: page.scanning ? I18n.t("scan.searchingTable", "Searching for remote devices…")
                            : page.message || I18n.t("scan.readyTable", "Scan to find remote devices.")
                        color: page.scanError ? Theme.danger : Theme.text
                        font.pixelSize: 13
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        Accessible.role: Accessible.StaticText
                    }

                    Item { Layout.fillWidth: true }
                }
            }

            Repeater {
                model: page.devices

                Rectangle {
                    id: resultRow
                    required property var modelData
                    required property int index
                    readonly property string savedName: page.registered[modelData.mac] || ""
                    Layout.fillWidth: true
                    implicitHeight: 58
                    color: index % 2 ? Theme.card2 : Theme.card
                    radius: 6

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 14
                        anchors.rightMargin: 14
                        spacing: 10

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2

                            Text {
                                Layout.fillWidth: true
                                text: resultRow.savedName || ("BeanDevice-" + resultRow.modelData.mac)
                                color: Theme.text
                                font.pixelSize: 14
                                elide: Text.ElideRight
                            }
                            Text {
                                Layout.fillWidth: true
                                text: resultRow.modelData.model || I18n.t("scan.unknownModel", "Model unknown")
                                color: Theme.subText
                                font.pixelSize: 12
                                elide: Text.ElideRight
                            }
                        }
                        Text {
                            Layout.preferredWidth: page.macColumnWidth
                            text: resultRow.modelData.mac
                            color: Theme.subText
                            font.pixelSize: 14
                        }
                        WinButton {
                            Layout.preferredWidth: page.actionColumnWidth
                            text: resultRow.savedName ? I18n.t("scan.added", "Added") : I18n.t("scan.add", "Add")
                            enabled: !resultRow.savedName && locationBox.currentIndex >= 0
                            onClicked: page.openDiscoveredSensor(resultRow.modelData.mac, locationBox.currentText,
                                resultRow.modelData.profile)
                        }
                    }
                }
            }
        }
    }
}
