import QtQuick
import QtQuick.Controls
import QtLocation
import QtPositioning

import "../"
import "../common"

MapItemView {
    id: sensorMapView

    property bool selectable: true
    property string selectedSensorName: ""
    signal sensorSelected(string sensorName)

    delegate: MapQuickItem {
        id: marker
        required property string sensorName
        required property string locationName
        required property real sensorLat
        required property real sensorLon
        required property int colorIndex
        required property int markerOffset

        readonly property bool selected: sensorName === sensorMapView.selectedSensorName
        z: selected ? 3 : 2
        coordinate: QtPositioning.coordinate(sensorLat, sensorLon)
        anchorPoint.x: pin.width / 2
        anchorPoint.y: pin.height / 2 + markerOffset

        sourceItem: Rectangle {
            id: pin
            width: 24
            height: 24
            radius: 6
            color: Theme.locationGroupColor(marker.colorIndex)
            border.color: marker.selected ? Theme.accent : "white"
            border.width: marker.selected ? 3 : 2

            Rectangle {
                anchors.centerIn: parent
                z: -1
                width: 48
                height: 48
                radius: 24
                color: Qt.rgba(pin.color.r, pin.color.g, pin.color.b, 0.22)
            }

            LucideIcon {
                anchors.centerIn: parent
                icon: Icons.sensor
                size: Theme.iconSizeSmall
                color: "white"
            }

            MouseArea {
                id: sensorMouse
                anchors.fill: parent
                hoverEnabled: true
                enabled: !!sensorMapView.selectable
                cursorShape: Qt.PointingHandCursor
                onClicked: sensorMapView.sensorSelected(marker.sensorName)
            }

            ThemedToolTip {
                visible: sensorMouse.containsMouse
                text: marker.locationName + " / " + marker.sensorName
                delay: 250
            }
        }
    }
}
