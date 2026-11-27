import QtQuick
import "../"

Item {
    id: hover

    required property MouseArea pointer
    required property rect plot
    required property real xMin
    required property real xMax
    required property real yMin
    required property real yMax
    required property var series
    property bool dateTime: false
    readonly property real hitRadius: 10
    readonly property bool tracking: visible && pointer.enabled && pointer.containsMouse && !pointer.pressed
        && pointer.mouseX >= plot.x && pointer.mouseX <= (plot.x + plot.width)
        && pointer.mouseY >= plot.y && pointer.mouseY <= (plot.y + plot.height)
    property var hit: null

    function updatePoint() {
        const xSpan = xMax - xMin;
        const ySpan = yMax - yMin;
        if (plot.width <= 0 || plot.height <= 0 || xSpan <= 0 || ySpan <= 0) {
            hit = null;
            return;
        }

        const px = pointer.mouseX;
        const py = pointer.mouseY;
        const xScale = plot.width / xSpan;
        const yScale = plot.height / ySpan;
        const left = Math.max(xMin, xMin + (px - plot.x - hitRadius) / xScale);
        const right = Math.min(xMax, xMin + (px - plot.x + hitRadius) / xScale);
        let nearest = null;
        let bestDistance = hitRadius * hitRadius;

        for (const line of series) {
            if (!line || !line.visible)
                continue;
            // Both history and live series are ordered by x. Seek into the
            // hit radius before comparing distances in screen pixels.
            const count = line.count;
            let low = 0;
            let high = count;
            while (low < high) {
                const mid = Math.floor((low + high) / 2);
                if (line.at(mid).x < left)
                    low = mid + 1;
                else
                    high = mid;
            }

            for (let i = low; i < count; ++i) {
                const point = line.at(i);
                if (point.x > right)
                    break;
                if (!Number.isFinite(point.y) || point.y < yMin || point.y > yMax)
                    continue;
                const x = plot.x + (point.x - xMin) * xScale;
                const y = (plot.y + plot.height) - (point.y - yMin) * yScale;
                const distance = (px - x) ** 2 + (py - y) ** 2;
                if (distance < bestDistance) {
                    bestDistance = distance;
                    nearest = { x, y, time: point.x, value: point.y, name: line.name, color: line.color };
                }
            }
        }
        hit = nearest;
    }

    // Recheck while hovering so the marker follows live data and axis changes
    // even when the mouse is stationary.
    Timer {
        interval: 33
        repeat: true
        triggeredOnStart: true
        running: hover.tracking
        onTriggered: hover.updatePoint()
    }

    onTrackingChanged: if (!tracking)
        hit = null

    Rectangle {
        visible: hover.tracking && hover.hit !== null
        width: 9
        height: width
        radius: width / 2
        x: hover.hit ? hover.hit.x - width / 2 : 0
        y: hover.hit ? hover.hit.y - height / 2 : 0
        color: hover.hit ? hover.hit.color : "transparent"
        border.color: Theme.text
    }

    Rectangle {
        id: callout
        objectName: "chartPointCallout"
        visible: hover.tracking && hover.hit !== null
        width: Math.min(hover.width, details.implicitWidth + 16)
        height: details.implicitHeight + 12
        x: hover.hit ? Math.max(0, Math.min(hover.width - width, hover.hit.x + 12)) : 0
        y: {
            if (!hover.hit)
                return 0;
            const above = hover.hit.y - height - 10;
            return above >= 0 ? above : Math.max(0, Math.min(hover.height - height, hover.hit.y + 10));
        }
        color: Theme.dialog
        border.color: hover.hit ? hover.hit.color : Theme.border
        radius: 6

        Text {
            id: details
            objectName: "chartPointDetails"
            anchors.fill: parent
            anchors.margins: 6
            anchors.leftMargin: 8
            anchors.rightMargin: 8
            color: Theme.text
            font.pixelSize: 12
            elide: Text.ElideRight
            text: {
                if (!hover.hit)
                    return "";
                const time = hover.dateTime
                    ? Qt.formatDateTime(new Date(hover.hit.time), "yyyy-MM-dd HH:mm:ss.zzz")
                    : hover.hit.time.toFixed(4) + " s";
                return hover.hit.name + "  " + String(hover.hit.value) + "\n" + time;
            }
        }
    }
}
