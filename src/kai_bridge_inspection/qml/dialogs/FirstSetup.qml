import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../"
import "../common"
import "../components"

Popup {
    id: wizard

    required property var appBackend
    property int step: 0
    property var detected: ({})
    property string message: ""
    property bool error: false
    property bool testing: false

    readonly property var steps: [
        {label: I18n.t("setup.stepWelcome", "Welcome"), icon: Icons.dashboard,
         title: I18n.t("setup.welcome", "Welcome to SEAM")},
        {label: I18n.t("setup.stepSoftware", "Software"), icon: Icons.search,
         title: I18n.t("setup.detect", "Detect required software")},
        {label: "Node-RED", icon: Icons.nodeRed,
         title: I18n.t("setup.nodeRed", "Install and configure Node-RED")},
        {label: "InfluxDB", icon: Icons.database,
         title: I18n.t("setup.influx", "Install and configure InfluxDB")},
        {label: I18n.t("setup.stepFinish", "Finish"), icon: Icons.check,
         title: I18n.t("setup.finish", "Finish setup")}
    ]

    modal: true
    dim: true
    Overlay.modal: ModalShade {}
    transformOrigin: Popup.Center
    enter: DialogMotion {}
    exit: DialogMotion { opening: false }
    focus: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(690, Overlay.overlay ? Overlay.overlay.width - 48 : 690)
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
        influxForm.reset();
        open();
    }

    onClosed: influxForm.reset()

    function goToStep(target) {
        if (target === step || testing || influxForm.testing)
            return;
        message = "";
        error = false;
        if (step === 2 && target > step) {
            const result = appBackend.configureSetupNodeRed(hostField.text, portField.text);
            if (result) {
                message = result;
                error = true;
                return;
            }
        }
        step = target;
        if (step === 1)
            detected = appBackend.setupSoftware();
    }

    function next() {
        if (step + 1 === steps.length) {
            appBackend.finishFirstSetup();
            close();
        } else {
            goToStep(step + 1);
        }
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

        Item {
            Layout.fillWidth: true
            implicitHeight: stepLabels.implicitHeight

            Rectangle {
                x: parent.width / (2 * wizard.steps.length)
                y: 14
                width: parent.width - 2 * x
                height: 2
                radius: 1
                color: Theme.border

                Rectangle {
                    width: parent.width * wizard.step / (wizard.steps.length - 1)
                    height: parent.height
                    radius: 1
                    color: Theme.accent
                    Behavior on width {
                        NumberAnimation { duration: 160; easing.type: Easing.OutCubic }
                    }
                }
            }

            RowLayout {
                id: stepLabels
                width: parent.width
                spacing: 0

                Repeater {
                    model: wizard.steps

                    ColumnLayout {
                        id: stepLabel
                        required property int index
                        required property var modelData
                        readonly property bool current: index === wizard.step
                        readonly property bool reached: index <= wizard.step

                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        spacing: 5

                        Button {
                            id: stepButton
                            Layout.alignment: Qt.AlignHCenter
                            implicitWidth: 30
                            implicitHeight: 30
                            padding: 0
                            hoverEnabled: true
                            enabled: !wizard.testing && !influxForm.testing
                            text: String(stepLabel.index + 1)
                            Accessible.name: text + ". " + stepLabel.modelData.label
                            onClicked: wizard.goToStep(stepLabel.index)

                            background: Rectangle {
                                radius: 15
                                color: stepLabel.current ? Theme.accent : stepButton.hovered
                                    ? Theme.controlHover : stepLabel.reached ? Theme.accentSoft : Theme.controlBg
                                border.color: stepButton.visualFocus ? Theme.text
                                    : stepLabel.reached || stepButton.hovered ? Theme.accent : Theme.border
                                border.width: stepButton.visualFocus ? 2 : 1
                            }
                            contentItem: Text {
                                text: stepButton.text
                                color: stepLabel.current ? Theme.accentText : Theme.text
                                font.pixelSize: 13
                                font.bold: true
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            text: stepLabel.modelData.label
                            color: stepLabel.current ? Theme.text : Theme.subText
                            font.pixelSize: 12
                            font.bold: stepLabel.current
                            elide: Text.ElideRight
                            horizontalAlignment: Text.AlignHCenter
                            Accessible.name: (stepLabel.index + 1) + ". " + text
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 12

            Rectangle {
                implicitWidth: 42
                implicitHeight: 42
                radius: 9
                color: Theme.accentSoft

                LucideIcon {
                    anchors.centerIn: parent
                    icon: wizard.steps[wizard.step].icon
                    size: 20
                    color: Theme.accent
                }
            }

            Text {
                Layout.fillWidth: true
                text: wizard.steps[wizard.step].title
                wrapMode: Text.WordWrap
                color: Theme.text
                font.pixelSize: 24
                font.bold: true
            }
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
                text: I18n.t("setup.pathCheck", "Check for local executables. You can also connect to services on another machine or in a container.")
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                Repeater {
                    model: [
                        { label: "Node.js", icon: Icons.sensor, found: wizard.detected.node, path: wizard.detected.nodePath },
                        { label: "Node-RED", icon: Icons.nodeRed, found: wizard.detected.nodeRed, path: wizard.detected.nodeRedPath },
                        { label: "InfluxDB", icon: Icons.database, found: wizard.detected.influx, path: wizard.detected.influxPath }
                    ]

                    Rectangle {
                        id: dependencyCard
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredWidth: 1
                        implicitHeight: cardBody.implicitHeight + 24
                        radius: 8
                        color: Theme.card
                        border.color: Theme.border

                        ColumnLayout {
                            id: cardBody
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.margins: 12
                            spacing: 6

                            LucideIcon {
                                icon: dependencyCard.modelData.icon
                                size: Theme.iconSizeLarge
                                color: Theme.accent
                            }

                            Text {
                                Layout.fillWidth: true
                                text: dependencyCard.modelData.label
                                color: Theme.text
                                font.pixelSize: 15
                                font.bold: true
                                elide: Text.ElideRight
                            }

                            Text {
                                Layout.fillWidth: true
                                text: dependencyCard.modelData.found
                                    ? I18n.t("setup.found", "Detected locally")
                                    : I18n.t("setup.missing", "Not found locally")
                                color: dependencyCard.modelData.found ? Theme.success : Theme.warning
                                font.pixelSize: 12
                                wrapMode: Text.WordWrap
                            }

                            Text {
                                id: executablePath
                                Layout.fillWidth: true
                                text: dependencyCard.modelData.path || ""
                                color: Theme.subText
                                font.pixelSize: 11
                                elide: Text.ElideMiddle
                                ThemedToolTip {
                                    text: executablePath.text
                                    visible: pathHover.hovered && executablePath.truncated
                                }
                                HoverHandler { id: pathHover }
                            }
                        }
                    }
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
                enabled: !wizard.testing && !influxForm.testing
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
            InfluxConnectionForm {
                id: influxForm
                Layout.fillWidth: true
                appBackend: wizard.appBackend
            }
            WinButton {
                iconName: Icons.externalLink
                text: I18n.t("influx.guide", "InfluxDB installation guide")
                onClicked: Qt.openUrlExternally("https://docs.influxdata.com/influxdb/v2/install/")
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
                enabled: !wizard.testing && !influxForm.testing
                onClicked: wizard.goToStep(wizard.step - 1)
            }
            WinButton {
                text: wizard.step === 4 ? I18n.t("setup.finishButton", "Finish") : I18n.t("common.next", "Next")
                enabled: !wizard.testing && !influxForm.testing
                isAccent: true
                onClicked: wizard.next()
            }
        }
    }
}
