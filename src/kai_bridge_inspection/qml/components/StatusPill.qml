import QtQuick
import QtQuick.Layouts
import ".."

Rectangle {
    id: pill

    property string text: "Unknown"
    property color accentColor: Theme.mutedText
    property string iconText: ""

    implicitWidth: content.implicitWidth + 2 * Theme.mediumSpacing
    implicitHeight: Math.max(28, content.implicitHeight + 2 * Theme.smallSpacing)
    radius: height / 2
    color: Qt.rgba(accentColor.r, accentColor.g, accentColor.b, 1)
    readonly property color foreground: Theme.contrastingText(color)

    RowLayout {
        id: content
        anchors.centerIn: parent
        spacing: Theme.smallSpacing

        LucideIcon {
            visible: pill.iconText.length > 0
            icon: pill.iconText
            size: 12
            color: pill.foreground
        }

        Text {
            text: pill.text
            font.family: Theme.fontFamily
            font.pixelSize: 12
            font.bold: true
            color: pill.foreground
        }
    }
}
