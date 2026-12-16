import QtQuick
import QtLocation
import QtPositioning
import "../"

MapItemView {
    delegate: MapItemGroup {
        id: area
        required property int colorIndex
        required property var route
        readonly property color groupColor: Theme.locationGroupColor(colorIndex)
        readonly property color shade: Qt.rgba(groupColor.r, groupColor.g, groupColor.b, 0.23)
        readonly property var coordinates: {
            const result = [];
            for (let i = 0; i < route.count; ++i) {
                const point = route.get(i);
                result.push(QtPositioning.coordinate(point.lat, point.lon));
            }
            return result;
        }
        z: 1

        MapPolyline {
            autoFadeIn: false
            line.width: 48
            line.color: area.shade
            path: area.coordinates.length > 1 ? area.coordinates : []
        }
        MapCircle {
            autoFadeIn: false
            visible: area.coordinates.length === 1
            center: area.coordinates[0] || QtPositioning.coordinate()
            radius: 50
            color: area.shade
            border.width: 1
            border.color: area.groupColor
        }
    }
}
