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

            // Start at the western end and visit the closest remaining position.
            // Unwrap around the first longitude for groups crossing the date line.
            const reference = points[0].lon;
            const offset = lon => ((lon - reference + 540) % 360) - 180;
            const remaining = points.map(p => ({lat: p.lat, lon: p.lon}));
            remaining.sort((a, b) => offset(a.lon) - offset(b.lon) || a.lat - b.lat);
            const route = [remaining.shift()];
            while (remaining.length) {
                const last = route[route.length - 1];
                const scale = Math.cos(last.lat * Math.PI / 180);
                let best = Infinity;
                let next = 0;
                for (let i = 0; i < remaining.length; ++i) {
                    const point = remaining[i];
                    const dx = (((point.lon - last.lon + 540) % 360) - 180) * scale;
                    const dy = point.lat - last.lat;
                    const distance = dx * dx + dy * dy;
                    if (distance < best) {
                        best = distance;
                        next = i;
                    }
                }
                const point = remaining.splice(next, 1)[0];
                if (best > 0)
                    route.push(point);
            }
            const middle = route[Math.floor(route.length / 2)];
            append({
                groupKey: group.key || group.name, groupName: group.name, colorIndex: group.colorIndex,
                route: route, centerLat: middle.lat, centerLon: middle.lon
            });
        }
    }
}
