import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtWebEngine

import "../"
import "../common"
import "../components"

Page {
    id: page

    readonly property var appBackend: typeof backend !== "undefined" ? backend : null
    // Keep the credentials and result marker in Qt WebEngine's isolated application world.
    readonly property int signInWorld: 1
    property string endpoint: ""
    property string pendingEndpoint: ""
    readonly property string draftEndpoint: appBackend
        ? (appBackend.influxWebEndpoint(hostField.text, portField.text).endpoint || "") : ""
    readonly property bool managedTarget: !!appBackend && appBackend.influxManagedPort > 0
        && appBackend.influxWorkspaceIsManaged(draftEndpoint)
    readonly property bool canConnect: !!draftEndpoint && !pendingEndpoint && !loading && !signingIn
    property bool connected: false
    property bool loading: false
    property bool showConnection: true
    property bool passwordEdited: false
    property bool passwordDirty: false
    property bool signingIn: false
    property int signInAttempt: 0
    property int signInTicks: 0
    property string error: ""
    property string keyringNotice: ""

    background: Rectangle { color: Theme.surface }

    Component.onCompleted: {
        if (!appBackend)
            return;
        const prefs = appBackend.influxWebPreferences();
        hostField.text = prefs.host;
        portField.text = prefs.port;
        userField.text = prefs.username;
        if (prefs.endpoint && prefs.username)
            appBackend.loadInfluxWebPassword(prefs.endpoint, prefs.username);
    }

    function credentialsChanged() {
        passwordField.clear();
        passwordEdited = false;
        passwordDirty = false;
        keyringNotice = "";
        credentialLookup.restart();
    }

    Timer {
        id: credentialLookup
        interval: 350
        onTriggered: {
            const draft = page.appBackend ? page.appBackend.influxWebEndpoint(hostField.text, portField.text) : {};
            if (draft.endpoint && userField.text.trim() && !page.passwordEdited)
                page.appBackend.loadInfluxWebPassword(draft.endpoint, userField.text.trim());
        }
    }

    function persistConnection() {
        const prefs = appBackend.saveInfluxWebPreferences(hostField.text, portField.text, userField.text);
        error = prefs.error || "";
        if (prefs.endpoint && passwordDirty && userField.text.trim()) {
            appBackend.saveInfluxWebPassword(prefs.endpoint, userField.text.trim(), passwordField.text);
            passwordDirty = false;
        }
        return prefs.endpoint || "";
    }

    function openWorkspace() {
        if (!canConnect)
            return;
        const target = persistConnection();
        if (!target)
            return;
        if (endpoint === target && connected)
            return;
        pendingEndpoint = target;
        appBackend.connectInfluxWorkspace(target);
    }

    function loadWorkspace(target) {
        const alreadyOnTarget = view.url.toString() === target;
        endpoint = target;
        connected = false;
        loading = true;
        if (alreadyOnTarget)
            view.reload();
        else
            view.url = endpoint;
    }

    function disconnectWorkspace() {
        const target = pendingEndpoint || endpoint || draftEndpoint;
        pendingEndpoint = "";
        ++signInAttempt;
        signingIn = false;
        connected = false;
        loading = false;
        endpoint = "";
        error = "";
        view.stop();
        view.url = "about:blank";
        showConnection = true;
        appBackend.disconnectInfluxWorkspace(target);
    }

    function signIn() {
        if (!connected || signingIn || !passwordField.text || !userField.text.trim())
            return;
        const draft = appBackend.influxWebEndpoint(hostField.text, portField.text);
        if (draft.endpoint !== endpoint) {
            error = I18n.t("influx.openFirst", "Connect to this endpoint before signing in.");
            return;
        }
        if (userField.text.trim().includes(":")) {
            error = I18n.t("influx.invalidUser", "The username cannot contain a colon.");
            return;
        }
        if (persistConnection() !== endpoint)
            return;

        signingIn = true;
        signInTicks = 0;
        const attempt = ++signInAttempt;
        const args = JSON.stringify([endpoint, userField.text.trim(), passwordField.text, attempt]);
        const script = `
            (() => {
                const [endpoint, username, password, attempt] = ${args};
                const base = new URL(endpoint);
                if (location.origin !== base.origin) return false;
                const authBytes = new TextEncoder().encode(username + ":" + password);
                let auth = "";
                for (const byte of authBytes) auth += String.fromCharCode(byte);
                window.__seamInfluxLogin = {attempt, status: -1};
                fetch(new URL("api/v2/signin", base), {
                    method: "POST",
                    credentials: "same-origin",
                    redirect: "error",
                    signal: AbortSignal.timeout(8000),
                    headers: {Authorization: "Basic " + btoa(auth)}
                }).then(response => window.__seamInfluxLogin = {attempt, status: response.status},
                        () => window.__seamInfluxLogin = {attempt, status: 0});
                return true;
            })()
        `;
        view.runJavaScript(script, signInWorld, function (started) {
            if (attempt !== page.signInAttempt || started === true)
                return;
            page.signingIn = false;
            page.error = I18n.t("influx.originChanged", "Open the configured InfluxDB server before signing in.");
        });
    }

    Connections {
        target: page.appBackend
        function onInfluxWorkspaceReady(target, error) {
            if (page.pendingEndpoint !== target)
                return;
            page.pendingEndpoint = "";
            if (error) {
                page.showConnection = true;
                page.error = error;
                return;
            }
            page.loadWorkspace(target);
        }
        function onInfluxWebPasswordLoaded(endpoint, username, password, available) {
            const draft = page.appBackend.influxWebEndpoint(hostField.text, portField.text);
            if (page.passwordEdited || endpoint !== draft.endpoint || username !== userField.text.trim())
                return;
            if (available)
                passwordField.text = password;
            else
                page.keyringNotice = I18n.t("influx.keyringUnavailable", "The system keyring is unavailable. Enter the password for this session.");
        }

        function onInfluxWebPasswordSaved(endpoint, username, available) {
            const draft = page.appBackend.influxWebEndpoint(hostField.text, portField.text);
            if (endpoint === draft.endpoint && username === userField.text.trim())
                page.keyringNotice = available ? "" : I18n.t("influx.keyringUnavailable", "The system keyring is unavailable. Enter the password for this session.");
        }
    }

    Timer {
        interval: 250
        repeat: true
        running: page.signingIn
        onTriggered: {
            if (++page.signInTicks > 40) {
                page.signingIn = false;
                ++page.signInAttempt;
                page.error = I18n.t("influx.loginTimeout", "InfluxDB sign-in timed out.");
                return;
            }
            const attempt = page.signInAttempt;
            view.runJavaScript("window.__seamInfluxLogin || null", page.signInWorld, function (result) {
                if (!page.signingIn || !result || attempt !== page.signInAttempt ||
                        result.attempt !== attempt || result.status === -1)
                    return;
                page.signingIn = false;
                if (result.status >= 200 && result.status < 300) {
                    page.error = "";
                    page.showConnection = false;
                    page.openWorkspaceAfterSignIn();
                } else {
                    page.error = I18n.t("influx.loginFailed", "InfluxDB sign-in failed. Check your username and password.");
                }
            });
        }
    }

    function openWorkspaceAfterSignIn() {
        connected = false;
        loading = true;
        if (view.url.toString() === endpoint)
            view.reload();
        else
            view.url = endpoint;
    }

    component ConnectionField: ColumnLayout {
        id: connectionField
        property string label: ""
        Layout.fillWidth: true
        spacing: 6

        FieldLabel { labelText: connectionField.label }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: page.width < 760 ? 16 : 22
        spacing: 14

        RowLayout {
            Layout.fillWidth: true

            SectionHeader {
                title: I18n.t("influx.webTitle", "InfluxDB workspace")
                subtitle: I18n.t("influx.webSubtitle", "Open InfluxDB to explore and visualize inspection telemetry.")
                Layout.fillWidth: true
            }

            WinButton {
                Layout.preferredHeight: 36
                iconName: Icons.refresh
                text: I18n.t("nodeRed.reload", "Reload")
                enabled: !!page.endpoint && !page.loading && !page.signingIn
                onClicked: view.reload()
            }
            WinButton {
                Layout.preferredHeight: 36
                iconName: Icons.plug
                text: I18n.t("nodeRed.disconnect", "Disconnect")
                enabled: !!page.appBackend && (!!page.endpoint || !!page.pendingEndpoint || page.managedTarget)
                onClicked: page.disconnectWorkspace()
            }
            WinButton {
                Layout.preferredHeight: 36
                iconName: Icons.settings
                text: I18n.t("common.connect", "Connect")
                isAccent: page.showConnection
                enabled: page.connected || page.canConnect
                onClicked: {
                    if (page.connected)
                        page.showConnection = !page.showConnection;
                    else {
                        page.showConnection = true;
                        page.openWorkspace();
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: Theme.card
            radius: 10
            clip: true

            WebEngineView {
                id: view
                anchors.fill: parent
                visible: !!page.endpoint
                profile: WebEngineProfile { offTheRecord: true }

                onLoadingChanged: function (request) {
                    if (!page.endpoint || request.url.toString() === "about:blank")
                        return;
                    page.loading = request.status === WebEngineView.LoadStartedStatus;
                    if (request.status === WebEngineView.LoadSucceededStatus) {
                        page.connected = true;
                        if (!userField.text.trim())
                            page.showConnection = false;
                    } else if (request.status === WebEngineView.LoadFailedStatus) {
                        page.connected = false;
                        page.showConnection = true;
                        page.error = I18n.t("influx.webLoadError", "InfluxDB could not be loaded. Check the address and service.");
                    }
                }
            }

            Rectangle {
                id: configPanel
                z: 2
                anchors.top: parent.top
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                width: page.showConnection ? Math.min(390, parent.width) : 0
                visible: width > 0
                clip: true
                color: Theme.dialog
                border.color: Theme.borderLight

                Behavior on width {
                    NumberAnimation { duration: 160; easing.type: Easing.OutCubic }
                }

                ScrollView {
                    id: panelScroll
                    anchors.fill: parent
                    anchors.margins: 22
                    clip: true
                    contentWidth: availableWidth
                    contentHeight: panelFields.implicitHeight
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

                    ColumnLayout {
                        id: panelFields
                        width: panelScroll.availableWidth
                        spacing: 12

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: I18n.t("nodeRed.settings", "Connection settings")
                                color: Theme.text
                                font.pixelSize: 20
                                font.bold: true
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                            }
                            WinButton {
                                iconName: Icons.cancel
                                Accessible.name: I18n.t("common.close", "Close")
                                isQuiet: true
                                Layout.preferredWidth: 36
                                Layout.preferredHeight: 36
                                onClicked: page.showConnection = false
                            }
                        }

                        ConnectionField {
                            label: I18n.t("nodeRed.host", "Host or IP address")
                            WinTextField {
                                id: hostField
                                Layout.fillWidth: true
                                enabled: !page.pendingEndpoint && !page.loading && !page.signingIn
                                placeholderText: "127.0.0.1 or https://influxdb.example"
                                Accessible.name: I18n.t("nodeRed.host", "Host or IP address")
                                onTextEdited: page.credentialsChanged()
                                onAccepted: page.openWorkspace()
                            }
                        }

                        ConnectionField {
                            label: I18n.t("nodeRed.port", "HTTP port")
                            WinTextField {
                                id: portField
                                Layout.fillWidth: true
                                enabled: !page.pendingEndpoint && !page.loading && !page.signingIn
                                placeholderText: "8086"
                                Accessible.name: I18n.t("nodeRed.port", "HTTP port")
                                inputMethodHints: Qt.ImhDigitsOnly
                                validator: IntValidator { bottom: 1; top: 65535 }
                                onTextEdited: page.credentialsChanged()
                                onAccepted: page.openWorkspace()
                            }
                        }

                        ConnectionField {
                            label: I18n.t("influx.webUsername", "Username")
                            WinTextField {
                                id: userField
                                Layout.fillWidth: true
                                enabled: !page.loading && !page.signingIn
                                Accessible.name: I18n.t("influx.webUsername", "Username")
                                onTextEdited: page.credentialsChanged()
                            }
                        }

                        ConnectionField {
                            label: I18n.t("influx.webPassword", "Password")
                            WinTextField {
                                id: passwordField
                                Layout.fillWidth: true
                                enabled: !page.loading && !page.signingIn
                                Accessible.name: I18n.t("influx.webPassword", "Password")
                                echoMode: TextInput.Password
                                inputMethodHints: Qt.ImhHiddenText | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                                onTextEdited: {
                                    page.passwordEdited = true;
                                    page.passwordDirty = true;
                                }
                                onAccepted: {
                                    if (page.connected)
                                        page.signIn();
                                }
                            }
                        }

                        Switch {
                            id: autoStartup
                            text: I18n.t("common.launchLocalService", "Start local server when needed")

                            enabled: !!page.appBackend && !page.pendingEndpoint && !page.loading
                            checked: !!page.appBackend && page.appBackend.influxLaunchLocally

                            indicator: Rectangle {
                                implicitWidth: 44
                                implicitHeight: 24
                                x: autoStartup.leftPadding
                                y: parent.height / 2 - height / 2
                                radius: 12
                                color: autoStartup.checked ? Theme.accent : Theme.controlBg
                                border.color: autoStartup.checked ? Theme.accent : Theme.border
                                border.width: 1
                                Behavior on color {
                                    ColorAnimation {
                                        duration: 150
                                    }
                                }

                                Rectangle {
                                    x: autoStartup.checked ? parent.width - width - 2 : 2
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
                                text: autoStartup.text
                                font.pixelSize: 14
                                color: Theme.text
                                verticalAlignment: Text.AlignVCenter
                                leftPadding: autoStartup.indicator.width + 12
                            }

                            onClicked: page.appBackend.saveSetting("influx_launch_local", checked ? "true" : "false")
                        }

                        Text {
                            visible: text.length > 0
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: page.error || (page.pendingEndpoint
                                ? I18n.t("influx.starting", "Starting InfluxDB…") : page.keyringNotice)
                            color: page.error ? Theme.danger : Theme.subText
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            WinButton {
                                Layout.fillWidth: true
                                iconName: Icons.plug
                                text: I18n.t("common.connect", "Connect")
                                enabled: page.canConnect
                                onClicked: page.openWorkspace()
                            }

                            WinButton {
                                Layout.fillWidth: true
                                text: page.signingIn ? I18n.t("influx.signingIn", "Signing in…") : I18n.t("influx.signIn", "Sign in")
                                enabled: page.connected && !page.loading && !page.signingIn &&
                                    !!userField.text.trim() && !!passwordField.text
                                isAccent: true
                                onClicked: page.signIn()
                            }
                        }
                    }
                }
            }

            Text {
                anchors.centerIn: parent
                visible: !page.endpoint && !page.showConnection
                text: I18n.t("influx.connectWorkspace", "Connect to an InfluxDB server to open its workspace.")
                color: Theme.subText
            }
        }
    }
}
