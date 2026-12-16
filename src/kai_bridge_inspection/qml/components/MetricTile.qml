import QtQuick
import QtQuick.Layouts
import ".."
import "../common"

Rectangle {
    id: tile

    property string label: ""
    property string value: "—"
    property string caption: ""
    property string iconText: Icons.chart
    property url artwork: ""
    property bool spinning: false
    property string openLabel: ""
    signal openRequested()
    property color accentColor: Theme.accent
    property color valueColor: Theme.text

    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.preferredWidth: 190
    Layout.preferredHeight: 108
    radius: 12
    color: Theme.card
    border.color: Theme.border

    Image {
        id: photo
        source: tile.artwork
        visible: false
        onStatusChanged: artworkCanvas.requestPaint()
    }

    Canvas {
        id: artworkCanvas
        anchors.fill: parent
        visible: photo.status === Image.Ready
        opacity: Theme.darkMode ? 0.51 : 0.36

        onAvailableChanged: if (available) requestPaint()
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            const ctx = getContext("2d");
            ctx.clearRect(0, 0, width, height);
            if (photo.status !== Image.Ready || !photo.sourceSize.width || !photo.sourceSize.height)
                return;
            const scale = Math.max(width / photo.sourceSize.width, height / photo.sourceSize.height);
            const imageHeight = photo.sourceSize.height * scale;
            ctx.save();
            ctx.beginPath();
            ctx.roundedRect(0, 0, width, height, tile.radius, tile.radius);
            ctx.clip();
            ctx.drawImage(photo, 0, (height - imageHeight) / 2, photo.sourceSize.width * scale, imageHeight);
            ctx.restore();
        }
    }

    LucideIcon {
        anchors.left: parent.left
        anchors.leftMargin: 16
        anchors.verticalCenter: parent.verticalCenter
        icon: tile.iconText
        color: tile.accentColor
        size: Math.min(44, tile.height * 0.45)
        opacity: tile.spinning ? 0.36 : 0.18
        visible: photo.status !== Image.Ready
        RotationAnimator on rotation {
            running: tile.spinning && tile.visible
            from: 0
            to: 360
            duration: 950
            loops: Animation.Infinite
        }
    }

    Rectangle {
        anchors.fill: parent
        radius: tile.radius
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.00; color: "transparent" }
            GradientStop { position: 0.32; color: Qt.rgba(tile.color.r, tile.color.g, tile.color.b, 0.26) }
            GradientStop { position: 0.62; color: tile.color }
        }
        color: "transparent"
        border.color: tile.border.color
    }

    Rectangle {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.margins: 1
        radius: 2
        width: 4
        color: tile.accentColor
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 14
        anchors.rightMargin: 16
        anchors.topMargin: 8
        anchors.bottomMargin: 8
        spacing: 8

        IconButton {
            visible: tile.openLabel.length > 0
            Layout.alignment: Qt.AlignVCenter
            buttonSize: 40
            iconText: Icons.externalLink
            tip: tile.openLabel
            onClicked: tile.openRequested()
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 3

            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignRight
                text: tile.label
                color: Theme.subText
                font.pixelSize: 12
                elide: Text.ElideRight
            }
            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignRight
                text: tile.value
                color: tile.valueColor
                font.pixelSize: tile.height < 86 || tile.openLabel ? 19 : 25
                fontSizeMode: Text.HorizontalFit
                minimumPixelSize: 12
                font.bold: true
                elide: Text.ElideRight
            }
            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignRight
                visible: text.length > 0
                text: tile.caption
                color: Theme.subText
                font.pixelSize: 11
                elide: Text.ElideRight
            }
        }
    }
}
