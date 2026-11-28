import QtQuick
import QtLocation
import QtPositioning

import "../"

MapItemView {
    delegate: MapRectangle {
        required property int colorIndex
        required property real north
        required property real south
        required property real west
        required property real east

        readonly property color groupColor: Theme.locationGroupColor(colorIndex)
        z: 1
        autoFadeIn: false
        topLeft: QtPositioning.coordinate(north, west)
        bottomRight: QtPositioning.coordinate(south, east)
        border.width: 2
        border.color: groupColor
        color: Qt.rgba(groupColor.r, groupColor.g, groupColor.b, 0.23)
    }
}
