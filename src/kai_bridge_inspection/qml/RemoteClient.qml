import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "./common"

ApplicationWindow {
    id: client
    visible: true
    title: "SEAM · Client"
    width: 1080
    height: 740
    minimumWidth: 870
    minimumHeight: 610
    color: Theme.bg
    palette.windowText: Theme.text
    palette.text: Theme.text
    property var sensors: []
    property var locations: []
    property var rows: []
    property string pending: ""
    property string message: ""
    property var historyQuery: null
    property int total: 0
    function readPage(offset) {
        const query = Object.assign({}, historyQuery, {offset:offset})
        historyQuery = query
        send(query)
    }
    property string receipt: ""
    onClosing: event => {
        if (workstation.hideOnClose())
            event.accepted = false
    }
    function send(body) {
        if (pending)
            return
        if (body.op !== "history")
            historyQuery = null
        pending = body.op
        message = qsTr("Contacting server…")
        workstation.request(body)
    }
    function latest() {
        if (sensor.currentText)
            send({op:"latest", name:sensor.currentText})
    }
    Component.onCompleted: send({op:"catalog"})
    Connections {
        target: workstation
        function onResponse(reply) {
            const op = client.pending
            client.pending = ""
            if (reply.error) {
                client.historyQuery = null
                client.message = reply.error
                live.checked = false
                return
            }
            if (op === "catalog") {
                const last = sensor.currentText
                client.locations = reply.locations
                client.sensors = reply.sensors
                sensor.currentIndex = Math.max(0, sensor.find(last))
                client.rows = []
                client.message = qsTr("%1 sensors on server").arg(client.sensors.length)
                if (client.sensors.length)
                    client.latest()
            } else if (reply.saved) {
                client.receipt = qsTr("Server saved %1 at %2").arg(reply.saved).arg(Qt.formatTime(new Date(), "HH:mm:ss"))
                client.send({op:"catalog"})
            } else {
                client.rows = reply.rows
                client.total = reply.total
                list.positionViewAtBeginning()
                client.message = (op === "history" ? qsTr("History") : qsTr("Latest")) + " · " +
                    reply.rows.length + " / " + reply.total + " · " + Qt.formatTime(new Date(), "HH:mm:ss")
            }
        }
    }
    Timer {
        interval: 5000
        repeat: true
        running: live.checked && client.visible && !client.pending
        onTriggered: client.latest()
    }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.largeSpacing
        spacing: Theme.mediumSpacing
        RowLayout {
            Label { text: "SEAM  /  Client"; color: Theme.text; font.pixelSize: 23; font.bold: true; Layout.fillWidth: true }
            WorkstationButton {}
            WinButton { text: qsTr("Refresh catalog"); enabled: !client.pending; onClicked: client.send({op:"catalog"}) }
            WinButton { text: qsTr("Add to server"); enabled: !client.pending; isAccent: true; onClicked: { live.checked=false; create.open() } }
        }
        Label { text: client.receipt; visible: !!text; color: Theme.text }
        RowLayout {
            enabled: !client.pending
            WinComboBox {
                id: sensor
                Layout.fillWidth: true
                Accessible.name: qsTr("Sensor")
                model: client.sensors
                textRole: "name"
                onActivated: { client.rows=[]; metric.clear(); client.latest() }
            }
            Label { text: client.sensors[sensor.currentIndex]?.location || ""; color: Theme.subText }
            WinCheckBox { id: live; text: qsTr("Refresh every 5 s") }
            WinButton { text: qsTr("Latest"); enabled: !!sensor.currentText; onClicked: client.latest() }
        }
        RowLayout {
            enabled: !client.pending
            WinTextField { id: metric; placeholderText: qsTr("Metric or select a row"); Layout.fillWidth: true }
            Label { text: qsTr("From"); color: Theme.text }
            DateTimeFields {
                id: from
                fieldName: "From"
                Layout.preferredWidth: 370
                Component.onCompleted: setDateTime(new Date(Date.now()-3600000))
            }
            SpinBox { id: hours; from: 1; to: 24; value: 1; Accessible.name: qsTr("Hours") }
            Label { text: qsTr("h"); color: Theme.text }
            WinButton {
                text: qsTr("History")
                enabled: !!metric.text.trim() && !!sensor.currentText
                onClicked: {
                    live.checked = false
                    const start = Date.fromLocaleString(Qt.locale("en_US"), from.value(), "yyyy-MM-dd HH:mm:ss").getTime()
                    client.historyQuery = {op:"history", name:sensor.currentText, metric:metric.text.trim(),
                        start:start, end:Math.min(Date.now(), start+hours.value*3600000)}
                    client.readPage(0)
                }
            }
        }
        RowLayout {
            Label {
                text: client.message
                color: Theme.text
                Layout.fillWidth: true
                Accessible.role: Accessible.StatusBar
            }
            RowLayout {
                visible: !!client.historyQuery && !client.pending && client.total > 500
                WinButton {
                    text: qsTr("Previous")
                    enabled: (client.historyQuery?.offset || 0) > 0
                    onClicked: client.readPage(client.historyQuery.offset - 500)
                }
                Label { color: Theme.text; text: qsTr("Page %1").arg(1 + (client.historyQuery?.offset || 0) / 500) }
                WinButton {
                    text: qsTr("Next")
                    enabled: (client.historyQuery?.offset || 0) + 500 < client.total
                    onClicked: client.readPage(client.historyQuery.offset + 500)
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: Theme.card
            radius: 8
            ListView {
                id: list
                anchors.fill: parent
                anchors.margins: Theme.mediumSpacing
                clip: true
                model: client.rows
                ScrollBar.vertical: ScrollBar {}
                header: Label {
                    text: qsTr("Local time  /  Metric  /  Value and unit  /  Source")
                    color: Theme.subText
                    height: 36
                }
                delegate: ItemDelegate {
                    required property var modelData
                    width: list.width
                    height: 40
                    onClicked: metric.text = modelData.metric
                    contentItem: RowLayout {
                        Label { Layout.preferredWidth: 210; text: Qt.formatDateTime(new Date(modelData.time), "yyyy-MM-dd HH:mm:ss.zzz"); color: Theme.text }
                        Label { Layout.fillWidth: true; text: modelData.metric; color: Theme.text; elide: Text.ElideRight; textFormat: Text.PlainText }
                        Label { Layout.fillWidth: true; text: modelData.value + " " + modelData.unit; color: Theme.text; elide: Text.ElideRight; textFormat: Text.PlainText }
                        Label { text: modelData.manual ? qsTr("Manual") : qsTr("Telemetry"); color: Theme.subText }
                    }
                }
            }
        }
    }
    WinDialog {
        id: create
        width: 470
        title: qsTr("Add to server")
        contentItem: ColumnLayout {
            spacing: Theme.mediumSpacing
            WinComboBox { id: kind; model: ["Location","Sensor","Manual reading"]; Layout.fillWidth: true }
            WinTextField { id: entry; visible: kind.currentIndex !== 2; placeholderText: qsTr("Name"); Layout.fillWidth: true }
            RowLayout {
                visible: kind.currentIndex === 0
                WinTextField { id: lat; placeholderText: qsTr("Latitude"); Layout.fillWidth: true }
                WinTextField { id: lon; placeholderText: qsTr("Longitude"); Layout.fillWidth: true }
            }
            ColumnLayout {
                visible: kind.currentIndex === 1
                Label { text: qsTr("Location and profile"); color: Theme.text }
                WinComboBox { id: place; model: client.locations; Layout.fillWidth: true }
                WinComboBox {
                    id: profile
                    model: ["nemosense","beandevice_accelerometer","beandevice_inclinometer","beandevice_combo","custom"]
                    Layout.fillWidth: true
                }
                WinTextField { id: device; placeholderText: qsTr("Device ID"); Layout.fillWidth: true }
                WinTextField { id: path; placeholderText: qsTr("Existing Node-RED WebSocket path"); Layout.fillWidth: true }
                WinTextField { id: custom; visible: profile.currentText === "custom"; placeholderText: qsTr("Metric"); Layout.fillWidth: true }
                Label { text: qsTr("BeanDevice uses Streaming mode."); color: Theme.subText }
            }
            ColumnLayout {
                visible: kind.currentIndex === 2
                Label { text: sensor.currentText + " / " + metric.text; color: Theme.text; textFormat: Text.PlainText }
                Label { text: qsTr("Uses server time and the existing metric unit."); color: Theme.subText }
                WinTextField { id: reading; placeholderText: qsTr("Numeric value"); Layout.fillWidth: true }
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                WinButton { text: qsTr("Cancel"); onClicked: create.close() }
                WinButton {
                    text: qsTr("Save on server")
                    isAccent: true
                    enabled: kind.currentIndex === 2 ? !!sensor.currentText && !!metric.text && !!reading.text :
                        !!entry.text && (kind.currentIndex === 0 ? !!lat.text && !!lon.text : !!place.currentText && !!device.text && !!path.text)
                    onClicked: {
                        client.receipt = ""
                        if (kind.currentIndex === 0)
                            client.send({op:"location", name:entry.text, lat:lat.text, lon:lon.text})
                        else if (kind.currentIndex === 1)
                            client.send({op:"sensor", name:entry.text, location:place.currentText, profile:profile.currentText,
                                         device:device.text, path:path.text, metric:custom.text})
                        else
                            client.send({op:"reading", name:sensor.currentText, metric:metric.text, value:reading.text})
                        create.close()
                    }
                }
            }
        }
    }
}
