import QtQuick

ListModel {
    id: regions
    property var groups: []

    onGroupsChanged: {
        clear();
        for (const group of groups) {
            const points = (group.sensorCoordinates || []).filter(point =>
                Number.isFinite(point.lat) && Number.isFinite(point.lon) &&
                Math.abs(point.lat) <= 90 && Math.abs(point.lon) <= 180);
            if (!points.length) {
                if (!Number.isFinite(group.lat) || !Number.isFinite(group.lon) ||
                        Math.abs(group.lat) > 90 || Math.abs(group.lon) > 180)
                    continue;
                points.push({lat: group.lat, lon: group.lon});
            }

            let south = 90;
            let north = -90;
            let west = 360;
            let east = -360;
            const reference = points[0].lon;
            for (const point of points) {
                const longitude = reference + ((point.lon - reference + 540) % 360) - 180;
                south = Math.min(south, point.lat);
                north = Math.max(north, point.lat);
                west = Math.min(west, longitude);
                east = Math.max(east, longitude);
            }
            const latitudePadding = Math.max(0.00045, (north - south) * 0.08);
            const midpoint = (north + south) / 2;
            const longitudePadding = Math.max(0.00045 / Math.max(0.1, Math.cos(midpoint * Math.PI / 180)),
                (east - west) * 0.08);
            const wrap = longitude => ((longitude + 540) % 360) - 180;
            append({
                groupKey: group.key || group.name, groupName: group.name, colorIndex: group.colorIndex,
                north: Math.min(90, north + latitudePadding), south: Math.max(-90, south - latitudePadding),
                west: wrap(west - longitudePadding), east: wrap(east + longitudePadding),
                centerLat: midpoint, centerLon: wrap((west + east) / 2)
            });
        }
    }
}
