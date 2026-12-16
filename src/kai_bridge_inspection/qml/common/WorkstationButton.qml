import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../"

WinButton {
    id: button
    objectName: "workstationButton"
    text: qsTr("Workstation")
    iconName: Icons.settings
    enabled: typeof workstation !== "undefined"
    onClicked: {
        const saved = workstation.preferences()
        role.currentIndex = role.find(saved.role)
        detected.model = saved.addresses
        localIp.text = saved.listenHost
        remoteIp.text = saved.host
        serverPort.text = saved.port
        clientPort.text = saved.clientPort
        background.checked = saved.background
        note.text = workstation.status
        generated.clear()
        pasted.clear()
        options.open()
    }

    WinDialog {
        id: options
        objectName: "workstationDialog"
        width: Math.min(parent.width - 2 * Theme.largeSpacing, 510)
        title: qsTr("Workstation")
        onClosed: { generated.clear(); pasted.clear() }
        readonly property bool server: role.currentIndex === 1
        readonly property bool client: role.currentIndex === 2
        contentItem: ColumnLayout {
            spacing: Theme.mediumSpacing
            Label { text: qsTr("Role after restart"); color: Theme.text }
            WinComboBox {
                id: role
                objectName: "workstationRole"
                Layout.fillWidth: true
                model: ["Standalone", "Server", "Client"]
                Accessible.name: qsTr("Workstation role")
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: Theme.subText
                text: options.server ? qsTr("Choose this computer’s LAN address. Use 127.0.0.1 for local access only.")
                    : options.client ? qsTr("Enter the server’s private IPv4 address and port. Paste the access key from the server.")
                    : qsTr("Collect locally without sharing.")
            }
            GridLayout {
                visible: options.server || options.client
                Layout.fillWidth: true
                columns: 2
                columnSpacing: Theme.mediumSpacing
                rowSpacing: Theme.smallSpacing
                Label {
                    color: Theme.text
                    text: options.server ? qsTr("Listen on") : qsTr("Server IP address")
                }
                Label { text: qsTr("Port"); color: Theme.text }
                WinTextField {
                    id: localIp
                    objectName: "listenAddress"
                    Layout.fillWidth: true
                    visible: options.server
                    placeholderText: "192.168.1.20"
                    Accessible.name: qsTr("Local IPv4 address")
                }
                WinTextField {
                    id: remoteIp
                    objectName: "serverAddress"
                    Layout.fillWidth: true
                    visible: options.client
                    placeholderText: "192.168.1.20"
                    Accessible.name: qsTr("Server IP address")
                }
                WinTextField {
                    id: serverPort
                    visible: options.server
                    Layout.preferredWidth: 96
                    maximumLength: 5
                    Accessible.name: qsTr("Listening port")
                }
                WinTextField {
                    id: clientPort
                    visible: options.client
                    enabled: !remoteIp.text.startsWith("wss://")
                    Layout.preferredWidth: 96
                    maximumLength: 5
                    Accessible.name: qsTr("Server port")
                }
            }
            Flow {
                id: addresses
                Layout.fillWidth: true
                visible: options.server
                spacing: Theme.smallSpacing
                Repeater {
                    id: detected
                    delegate: WinButton {
                        required property string modelData
                        text: modelData
                        height: 32
                        isAccent: localIp.text === modelData
                        onClicked: localIp.text = modelData
                    }
                }
            }
            RowLayout {
                visible: options.server
                Layout.fillWidth: true
                WinTextField {
                    id: generated
                    Layout.fillWidth: true
                    readOnly: true
                    placeholderText: qsTr("Generate a new editor key")
                    echoMode: TextInput.Password
                    Accessible.name: qsTr("Generated access key")
                }
                WinButton {
                    text: qsTr("Generate")
                    onClicked: generated.text = workstation.generateAccessKey()
                }
                WinButton {
                    text: qsTr("Copy")
                    onClicked: {
                        if (workstation.copyAccessKey(generated.text))
                            note.text = generated.text ? qsTr("Key copied. Save and restart to activate it.") : qsTr("Saved key copied.")
                        else
                            note.text = qsTr("Generate a key first.")
                    }
                }
            }
            WinTextField {
                id: pasted
                visible: options.client
                Layout.fillWidth: true
                echoMode: TextInput.Password
                placeholderText: qsTr("Paste access key")
                Accessible.name: qsTr("Server access key")
            }
            WinCheckBox {
                id: background
                Layout.fillWidth: true
                text: qsTr("Keep SEAM running in the system tray on close")
            }
            Label {
                id: note
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: Theme.subText
                Accessible.role: Accessible.StatusBar
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: Theme.mediumSpacing
                WinButton { text: qsTr("Close"); onClicked: options.close() }
                WinButton {
                    text: qsTr("Save")
                    isAccent: true
                    onClicked: note.text = workstation.configure(role.currentText,
                        options.server ? localIp.text.trim() : remoteIp.text.trim(),
                        options.server ? serverPort.text : clientPort.text, background.checked,
                        options.server ? generated.text : pasted.text.trim())
                }
            }
        }
    }
}
