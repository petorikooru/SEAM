import QtQuick

// Qt Charts supplies the axes and legend. Draw each continuous run as its own
// path so an outage never becomes an interpolated line.
Canvas {
    id: traces

    required property rect plot
    required property real xMin
    required property real xMax
    required property real yMin
    required property real yMax
    required property var lines

    x: plot.x
    y: plot.y
    width: plot.width
    height: plot.height

    onLinesChanged: requestPaint()
    onXMinChanged: requestPaint()
    onXMaxChanged: requestPaint()
    onYMinChanged: requestPaint()
    onYMaxChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()

    onPaint: {
        const ctx = getContext("2d");
        ctx.clearRect(0, 0, width, height);
        if (xMax <= xMin || yMax <= yMin)
            return;
        const sx = width / (xMax - xMin);
        const sy = height / (yMax - yMin);
        ctx.lineWidth = 2.2;
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        for (const line of lines) {
            ctx.strokeStyle = line.color;
            ctx.beginPath();
            let gapIndex = 0;
            let previous = null;
            for (const point of line.points) {
                const x = (point[0] - xMin) * sx;
                const y = (yMax - point[1]) * sy;
                while (gapIndex < line.gaps.length && previous !== null && line.gaps[gapIndex][1] <= previous)
                    gapIndex++;
                const gap = line.gaps[gapIndex];
                if (previous === null || (gap && point[0] >= gap[1] && previous <= gap[0])) {
                    ctx.moveTo(x, y);
                    ctx.lineTo(x + 0.01, y);
                } else {
                    ctx.lineTo(x, y);
                }
                previous = point[0];
            }
            ctx.stroke();
        }
    }
}
