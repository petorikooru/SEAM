import QtQuick
import QtQuick.Controls.Basic as Basic

import "../"

Basic.CheckBox {
    id: control

    padding: 0
    spacing: 8
    hoverEnabled: true
    implicitHeight: Math.max(32, implicitContentHeight, implicitIndicatorHeight)
    implicitWidth: implicitContentWidth
    font.family: Theme.fontFamily
    font.pixelSize: 13

    background: null

    indicator: Rectangle {
        implicitWidth: 18
        implicitHeight: 18
        x: control.mirrored ? control.width - width : 0
        anchors.verticalCenter: parent.verticalCenter
        radius: 4
        color: {
            if (!control.enabled)
                return Theme.controlDisabled;
            if (control.checked)
                return control.down ? Theme.accentPressed : control.hovered ? Theme.accentHover : Theme.accent;
            return control.down ? Theme.controlPressed : control.hovered ? Theme.controlHover : Theme.controlBg;
        }
        border.width: control.visualFocus ? 2 : 1
        border.color: control.visualFocus ? Theme.text : control.checked && control.enabled ? color : Theme.borderLight

        LucideIcon {
            anchors.centerIn: parent
            icon: Icons.check
            size: Theme.iconSizeSmall
            visible: control.checked
            color: control.enabled ? Theme.accentText : Theme.disabledText
        }
    }

    contentItem: Text {
        leftPadding: control.mirrored ? 0 : control.implicitIndicatorWidth + control.spacing
        rightPadding: control.mirrored ? control.implicitIndicatorWidth + control.spacing : 0
        text: control.text
        font: control.font
        color: control.enabled ? Theme.text : Theme.disabledText
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
}
