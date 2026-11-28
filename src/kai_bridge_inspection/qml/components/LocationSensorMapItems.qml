import QtQuick
import QtQuick.Controls
import QtLocation
import QtPositioning

import "../"

MapItemView {
    id: sensorMapView

    property bool selectable: true
    signal sensorSelected(string sensorName)

    delegate: MapQuickItem {
        id: marker
        required property string sensorName
        required property string locationName
        required property real sensorLat
        required property real sensorLon
        required property int colorIndex
        required property int markerOffset

        z: 2
        coordinate: QtPositioning.coordinate(sensorLat, sensorLon)
        anchorPoint.x: pin.width / 2
        anchorPoint.y: pin.height / 2 + markerOffset

        sourceItem: Rectangle {
            id: pin
            width: 24
            height: 24
            radius: 6
            color: Theme.locationGroupColor(marker.colorIndex)
            border.color: "white"
            border.width: 2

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

            ToolTip.visible: sensorMouse.containsMouse
            ToolTip.text: marker.locationName + " / " + marker.sensorName
            ToolTip.delay: 250
        }
    }
}
