import QtQuick
import QtQuick.Layouts
import ".."

MetricTile {
    id: card

    property alias labelText: card.label
    property alias valueText: card.value
    property alias captionText: card.caption
    property alias iconColor: card.accentColor

    Layout.preferredHeight: 80
    valueText: "—"
}
