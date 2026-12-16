import QtQuick
import QtQuick.Controls as Controls
import "../"

Controls.Dialog {
    id: sheet
    parent: Controls.Overlay.overlay
    anchors.centerIn: parent
    modal: true
    dim: true
    focus: true
    padding: Theme.largeSpacing
    spacing: Theme.mediumSpacing
    font.family: Theme.fontFamily
    palette.windowText: Theme.text
    palette.text: Theme.text
    palette.window: Theme.dialog
    palette.base: Theme.controlBg
    palette.button: Theme.controlBg
    palette.buttonText: Theme.text
    palette.highlight: Theme.accent
    palette.highlightedText: Theme.accentText
    Controls.Overlay.modal: ModalShade {}
    enter: DialogMotion {}
    exit: DialogMotion { opening: false }
    background: Rectangle {
        color: Theme.dialog
        border.color: Theme.border
        radius: Theme.cornerRadius * 2
    }
    header: Text {
        text: sheet.title
        color: Theme.text
        font.family: Theme.fontFamily
        font.bold: true
        font.pixelSize: 18
        wrapMode: Text.WordWrap
        topPadding: Theme.largeSpacing
        leftPadding: Theme.largeSpacing
        rightPadding: Theme.largeSpacing
    }
}
