import QtQuick

ListModel {
    id: sensors
    property var groups: []

    onGroupsChanged: {
        clear();
        const overlaps = {};
        for (const group of groups) {
            for (const sensor of group.sensorCoordinates || []) {
                if (!Number.isFinite(sensor.lat) || !Number.isFinite(sensor.lon) ||
                        Math.abs(sensor.lat) > 90 || Math.abs(sensor.lon) > 180)
                    continue;
                const key = sensor.lat + "," + sensor.lon;
                const count = overlaps[key] || 0;
                overlaps[key] = count + 1;
                append({
                    sensorName: sensor.name, locationName: group.name,
                    sensorLat: sensor.lat, sensorLon: sensor.lon, colorIndex: group.colorIndex,
                    markerOffset: count * 25
                });
            }
        }
    }
}
