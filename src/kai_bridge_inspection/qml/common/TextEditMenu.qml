import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../"

Menu {
    id: menu

    required property Item editor
    readonly property bool hasSelection: editor.selectionStart !== editor.selectionEnd
    readonly property bool copyAllowed: hasSelection
        && (editor.echoMode === undefined || editor.echoMode === TextInput.Normal)

    objectName: "textEditMenu"
    popupType: Popup.Item
    padding: Theme.smallSpacing
    width: Math.max(192, implicitContentWidth + leftPadding + rightPadding)
    background: Rectangle {
        radius: Theme.cornerRadius
        color: Theme.dialog
        border.color: Theme.border
    }

    component EditItem: MenuItem {
        id: item

        required property string iconName
        height: Math.max(34, implicitHeight)
        leftPadding: Theme.mediumSpacing
        rightPadding: Theme.mediumSpacing

        contentItem: RowLayout {
            spacing: Theme.mediumSpacing
            LucideIcon {
                icon: item.iconName
                color: label.color
            }
            Label {
                id: label
                Layout.fillWidth: true
                text: item.text
                color: item.enabled ? Theme.text : Theme.mutedText
            }
        }
        background: Rectangle {
            radius: Theme.cornerRadius - 2
            color: item.enabled && item.highlighted ? Theme.controlHover : "transparent"
        }
    }

    component EditSeparator: MenuSeparator {
        contentItem: Rectangle {
            implicitHeight: 1
            color: Theme.divider
        }
    }

    EditItem {
        text: I18n.t("textEditing.undo", "Undo")
        iconName: "undo-2"
        enabled: !menu.editor.readOnly && menu.editor.canUndo
        onTriggered: menu.editor.undo()
    }
    EditItem {
        text: I18n.t("textEditing.redo", "Redo")
        iconName: "redo-2"
        enabled: !menu.editor.readOnly && menu.editor.canRedo
        onTriggered: menu.editor.redo()
    }
    EditSeparator {}
    EditItem {
        text: I18n.t("textEditing.cut", "Cut")
        iconName: "scissors"
        enabled: !menu.editor.readOnly && menu.copyAllowed
        onTriggered: menu.editor.cut()
    }
    EditItem {
        text: I18n.t("textEditing.copy", "Copy")
        iconName: "copy"
        enabled: menu.copyAllowed
        onTriggered: menu.editor.copy()
    }
    EditItem {
        text: I18n.t("textEditing.paste", "Paste")
        iconName: "clipboard-paste"
        enabled: !menu.editor.readOnly && menu.editor.canPaste
        onTriggered: menu.editor.paste()
    }
    EditItem {
        text: I18n.t("common.delete", "Delete")
        iconName: Icons.trash
        enabled: !menu.editor.readOnly && menu.hasSelection
        onTriggered: menu.editor.remove(menu.editor.selectionStart, menu.editor.selectionEnd)
    }
    EditSeparator {}
    EditItem {
        text: I18n.t("textEditing.selectAll", "Select All")
        iconName: "scan-text"
        enabled: menu.editor.length > 0
        onTriggered: menu.editor.selectAll()
    }
}
