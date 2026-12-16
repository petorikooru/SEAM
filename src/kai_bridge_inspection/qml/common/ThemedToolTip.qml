import QtQuick
import QtQuick.Controls

import "../"

ToolTip {
    id: tip

    delay: 350
    padding: Theme.mediumSpacing
    margins: Theme.mediumSpacing
    implicitWidth: Math.min(340, contentItem.implicitWidth + leftPadding + rightPadding)

    contentItem: Label {
        text: tip.text
        color: Theme.text
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
    }

    background: Rectangle {
        radius: Theme.cornerRadius
        color: Theme.dialog
        border.color: Theme.border
    }
}
