import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtWebEngine

import "../"
import "../common"
import "../components"

Page {
    id: page

    readonly property var daemonApi: typeof daemonController !== "undefined" ? daemonController : null
    property var appBackend: typeof backend !== "undefined" ? backend : null
    property bool isConfiguring: !editorOpen || configPanel.visible
    property bool loading: false
    property string loadState: !editorOpen ? I18n.t("common.notConnected", "Not connected") : I18n.t("common.ready", "Ready")
    property string lastError: ""
    property string connectedEndpoint: ""
    property bool checking: false
    property bool connecting: false
    property bool fileDialogBusy: false
    property bool editorDisconnected: false
    readonly property bool editorOpen: !editorDisconnected && webView.url.toString() !== ""

    Connections {
        target: page.daemonApi
        function onNodeRedReady(endpoint, error) {
            if (!page.connecting)
                return;
            page.connecting = false;
            if (error) {
                page.loadState = I18n.t("app.unavailable", "Unavailable");
                page.lastError = error;
                return;
            }
            page.editorDisconnected = false;
            page.daemonApi.startCollection();
            if (webView.url.toString() === endpoint.toString())
                webView.reload();
            else
                webView.url = endpoint;
            configPanel.visible = false;
        }
    }

    Connections {
        target: webView.profile
        function onDownloadRequested(request) {
            if (request.view !== webView)
                return;
            if (!page.appBackend || page.fileDialogBusy) {
                request.cancel();
                return;
            }

            page.fileDialogBusy = true;
            const destination = page.appBackend.chooseNodeRedDownload(request.suggestedFileName);
            page.fileDialogBusy = false;
            if (!destination.name) {
                request.cancel();
                return;
            }
            request.downloadDirectory = destination.directory;
            request.downloadFileName = destination.name;
            request.accept();
        }
    }

    Timer {
        interval: 5000
        repeat: true
        running: page.connectedEndpoint !== ""
        onTriggered: {
            if (page.loading || page.checking)
                return;
            const endpoint = page.connectedEndpoint;
            const probe = new XMLHttpRequest();
            page.checking = true;
            probe.onreadystatechange = function () {
                if (probe.readyState !== XMLHttpRequest.DONE)
                    return;
                page.checking = false;
                if (page.connectedEndpoint !== endpoint || page.loading)
                    return;
                if (probe.status === 0 || probe.status >= 500) {
                    page.connectedEndpoint = "";
                    page.loadState = I18n.t("app.unavailable", "Unavailable");
                    page.lastError = I18n.t("nodeRed.loadError", "Node-RED could not be loaded. Check the host, port, and service status.");
                    configPanel.visible = true;
                }
            };
            probe.open("HEAD", endpoint);
            probe.send();
        }
    }

    background: Rectangle {
        color: Theme.surface
    }

    function normalizedAddress(value) {
        return value.trim().replace(/\/$/, "");
    }

    function disconnectNodeRed() {
        connecting = false;
        editorDisconnected = true;
        connectedEndpoint = "";
        loading = false;
        lastError = "";
        loadState = I18n.t("common.notConnected", "Not connected");
        daemonApi.stopDaemon();
        webView.stop();
        webView.url = "about:blank";
        configPanel.visible = true;
    }

    function connectToNodeRed() {
        if (connecting)
            return;
        const address = normalizedAddress(addressInput.text);
        const port = portInput.text.trim();
        lastError = "";

        const numericPort = Number(port);
        if (address.length === 0 || !Number.isInteger(numericPort) || numericPort < 1 || numericPort > 65535) {
            lastError = I18n.t("nodeRed.invalid", "Enter a valid host and port from 1 to 65535.");
            return;
        }
        if (appBackend)
            appBackend.saveNodeRedConfig(address, port);

        loadState = I18n.t("common.connecting", "Connecting");
        connectedEndpoint = "";
        connecting = true;
        daemonApi.connectNodeRed(address, port);
    }

    Component.onCompleted: {
        addressInput.text = appBackend ? (appBackend.nodeRedAddress || "127.0.0.1") : "127.0.0.1";
        portInput.text = appBackend ? (appBackend.nodeRedPort || "1880") : "1880";
    }

    component ToolbarButton: WinButton {
        Layout.preferredHeight: 36
        cornerRadius: 8
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: page.width < 760 ? 16 : 22
        spacing: 14

        RowLayout {
            Layout.fillWidth: true
            spacing: 12

            SectionHeader {
                title: I18n.t("nodeRed.title", "Node-RED workspace")
                subtitle: I18n.t("nodeRed.subtitle", "Open the flow editor used to transform, route, and visualize inspection telemetry.")
                Layout.fillWidth: true
            }

            StatusPill {
                text: page.loading ? I18n.t("common.loading", "Loading") : page.loadState
                iconText: page.loading ? Icons.sync : Icons.nodeRed
                accentColor: page.lastError.length > 0 ? Theme.danger : page.loading ? Theme.warning : page.editorOpen ? Theme.success : Theme.mutedText
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 58
            radius: 11
            color: Theme.card
            border.color: Theme.border

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                spacing: 8

                Rectangle {
                    Layout.preferredWidth: 34
                    Layout.preferredHeight: 34
                    radius: 9
                    color: Theme.accentSoft
                    LucideIcon {
                        anchors.centerIn: parent
                        icon: Icons.nodeRed
                        size: Theme.iconSizeSmall
                        color: Theme.accent
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    Text {
                        text: page.editorOpen ? webView.url.toString() : I18n.t("nodeRed.noEndpoint", "No Node-RED endpoint configured")
                        color: Theme.text
                        font.pixelSize: 13
                        font.bold: true
                        elide: Text.ElideMiddle
                        Layout.fillWidth: true
                    }
                    Text {
                        text: page.lastError.length > 0 ? page.lastError : I18n.t("nodeRed.embedded", "The editor remains embedded inside the dashboard.")
                        color: page.lastError.length > 0 ? Theme.danger : Theme.subText
                        font.pixelSize: 11
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                }

                ToolbarButton {
                    iconName: Icons.refresh
                    text: I18n.t("nodeRed.reload", "Reload")
                    enabled: page.editorOpen
                    onClicked: webView.reload()
                }
                ToolbarButton {
                    iconName: Icons.plug
                    text: I18n.t("nodeRed.disconnect", "Disconnect")
                    enabled: page.daemonApi && (page.connecting || page.editorOpen || page.daemonApi.collectionEnabled)
                    onClicked: page.disconnectNodeRed()
                }
                ToolbarButton {
                    iconName: Icons.settings
                    text: I18n.t("nodeRed.connection", "Connection")
                    isAccent: configPanel.visible
                    onClicked: configPanel.visible = !configPanel.visible
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: 12
            color: Theme.card
            border.color: Theme.border
            clip: true

            WebEngineView {
                id: webView
                anchors.fill: parent
                visible: page.editorOpen

                onFileDialogRequested: function (request) {
                    if (!page.appBackend)
                        return;
                    request.accepted = true;
                    if (page.fileDialogBusy) {
                        request.dialogReject();
                        return;
                    }
                    const mode = request.mode === FileDialogRequest.FileModeOpenMultiple ? "multiple"
                        : request.mode === FileDialogRequest.FileModeUploadFolder ? "folder"
                        : request.mode === FileDialogRequest.FileModeSave ? "save" : "open";
                    page.fileDialogBusy = true;
                    const paths = page.appBackend.chooseNodeRedUpload(mode);
                    page.fileDialogBusy = false;
                    if (paths.length)
                        request.dialogAccept(paths);
                    else
                        request.dialogReject();
                }

                onLoadingChanged: function (loadRequest) {
                    if (page.editorDisconnected || loadRequest.url.toString() === "about:blank")
                        return;
                    page.loading = loadRequest.status === WebEngineView.LoadStartedStatus;
                    if (loadRequest.status === WebEngineView.LoadSucceededStatus) {
                        page.loadState = I18n.t("common.connected", "Connected");
                        page.lastError = "";
                        page.connectedEndpoint = webView.url.toString();
                    } else if (loadRequest.status === WebEngineView.LoadFailedStatus) {
                        page.loadState = I18n.t("app.unavailable", "Unavailable");
                        page.lastError = loadRequest.errorString || I18n.t("nodeRed.loadError", "Node-RED could not be loaded. Check the host, port, and service status.");
                        page.connectedEndpoint = "";
                        configPanel.visible = true;
                    }
                }
            }

            ColumnLayout {
                anchors.centerIn: parent
                visible: !page.editorOpen && !configPanel.visible
                spacing: 12
                LucideIcon {
                    icon: Icons.nodeRed
                    size: 52
                    color: Theme.mutedText
                    opacity: 0.5
                    Layout.alignment: Qt.AlignHCenter
                }
                Text {
                    text: I18n.t("nodeRed.connect", "Connect a Node-RED instance to open the flow editor.")
                    color: Theme.subText
                    font.pixelSize: 14
                    Layout.alignment: Qt.AlignHCenter
                }
                WinButton {
                    iconName: Icons.plug
                    text: I18n.t("nodeRed.configure", "Configure connection")
                    isAccent: true
                    Layout.alignment: Qt.AlignHCenter
                    onClicked: configPanel.visible = true
                }
            }

            Rectangle {
                id: configPanel
                anchors.top: parent.top
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                width: Math.min(390, parent.width)
                visible: !page.editorOpen
                color: Theme.dialog
                border.color: Theme.borderLight

                Behavior on width {
                    NumberAnimation {
                        duration: 160
                    }
                }

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 22
                    spacing: 16

                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            text: I18n.t("nodeRed.settings", "Connection settings")
                            color: Theme.text
                            font.pixelSize: 20
                            font.bold: true
                            Layout.fillWidth: true
                        }
                        WinButton {
                            visible: page.editorOpen
                            iconName: Icons.cancel
                            Accessible.name: I18n.t("common.close", "Close")
                            isQuiet: true
                            Layout.preferredWidth: 36
                            Layout.preferredHeight: 36
                            onClicked: configPanel.visible = false
                        }
                    }

                    Text {
                        text: I18n.t("nodeRed.help", "Enter the address of the Node-RED service accessible from this workstation.")
                        color: Theme.subText
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        Text {
                            text: I18n.t("nodeRed.host", "Host or IP address")
                            color: Theme.subText
                            font.pixelSize: 12
                            font.bold: true
                        }
                        WinTextField {
                            id: addressInput
                            Layout.fillWidth: true
                            placeholderText: "127.0.0.1 or https://nodered.example"
                            onAccepted: page.connectToNodeRed()
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        Text {
                            text: I18n.t("nodeRed.port", "HTTP port")
                            color: Theme.subText
                            font.pixelSize: 12
                            font.bold: true
                        }
                        WinTextField {
                            id: portInput
                            Layout.fillWidth: true
                            placeholderText: "1880"
                            inputMethodHints: Qt.ImhDigitsOnly
                            validator: IntValidator {
                                bottom: 1
                                top: 65535
                            }
                            onAccepted: page.connectToNodeRed()
                        }
                    }

                    Text {
                        visible: page.lastError.length > 0
                        text: page.lastError
                        color: Theme.danger
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }

                    Item {
                        Layout.fillHeight: true
                    }

                    WinButton {
                        iconName: Icons.plug
                        text: I18n.t("nodeRed.connectButton", "Connect to Node-RED")
                        isAccent: true
                        Layout.fillWidth: true
                        enabled: !page.connecting && addressInput.text.trim().length > 0 && portInput.acceptableInput
                        onClicked: page.connectToNodeRed()
                    }
                }
            }
        }
    }
}
