import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../"
import "../common"

WinTextField {
    id: search

    property var entries: []
    property int selectedIndex: 0
    signal resultSelected(var entry)

    readonly property string prefixHelp: I18n.t("search.prefixHelp",
        "Use sensor:, location:, or page: to narrow results. Ctrl+K opens search.")
    readonly property var results: {
        const raw = text.trim().toLowerCase();
        const prefix = /^(sensor|location|page):/.exec(raw);
        const query = (prefix ? raw.slice(prefix[0].length) : raw).trim();
        const words = query ? query.split(/\s+/) : [];
        return entries.filter(entry => {
            if (prefix && entry.kind !== prefix[1])
                return false;
            const haystack = (entry.name + " " + entry.detail + " " + (entry.keywords || "")).toLowerCase();
            return words.every(word => haystack.includes(word));
        }).slice(0, 30);
    }

    placeholderText: I18n.t("search.placeholder", "Search SEAM…")
    Accessible.name: placeholderText
    Accessible.description: prefixHelp
    implicitHeight: 34
    leftPadding: 32
    font.pixelSize: 13

    function activate() {
        forceActiveFocus();
        selectAll();
        menu.open();
    }

    function choose(index) {
        if (index < 0 || index >= results.length)
            return;
        const entry = results[index];
        menu.close();
        clear();
        focus = false;
        resultSelected(entry);
    }

    onTextEdited: {
        selectedIndex = 0;
        menu.open();
    }

    onActiveFocusChanged: {
        if (activeFocus) {
            selectedIndex = 0;
            menu.open();
        } else {
            menu.close();
        }
    }

    onResultsChanged: selectedIndex = Math.min(selectedIndex, Math.max(0, results.length - 1))

    Keys.onPressed: event => {
        if (event.key === Qt.Key_Escape && menu.visible) {
            menu.close();
            focus = false;
        } else if (event.key === Qt.Key_Down || event.key === Qt.Key_Up) {
            if (!menu.visible)
                menu.open();
            if (results.length) {
                selectedIndex = (selectedIndex + (event.key === Qt.Key_Down ? 1 : -1)
                    + results.length) % results.length;
                resultList.positionViewAtIndex(selectedIndex, ListView.Contain);
            }
        } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            if (!menu.visible)
                return;
            choose(selectedIndex);
        } else {
            return;
        }
        event.accepted = true;
    }

    LucideIcon {
        anchors.left: parent.left
        anchors.leftMargin: 10
        anchors.verticalCenter: parent.verticalCenter
        icon: Icons.search
        size: 14
        color: Theme.subText
    }

    HoverHandler { id: fieldHover }
    ThemedToolTip {
        visible: fieldHover.hovered && !menu.visible
        delay: 400
        text: prefixHelp
    }

    Popup {
        id: menu
        y: search.height + 6
        width: search.width
        padding: 6
        focus: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent

        background: Rectangle {
            color: Theme.dialog
            radius: 9
            border.color: Theme.borderLight
        }

        contentItem: ColumnLayout {
            spacing: 6

            Text {
                Layout.fillWidth: true
                Layout.leftMargin: 10
                Layout.rightMargin: 10
                text: search.prefixHelp
                color: Theme.subText
                wrapMode: Text.WordWrap
                font.pixelSize: 12
            }

            Text {
                visible: !search.results.length
                Layout.fillWidth: true
                Layout.leftMargin: 10
                Layout.rightMargin: 10
                text: I18n.t("search.noResults", "No matching pages, locations, or sensors.")
                color: Theme.subText
                wrapMode: Text.WordWrap
                font.pixelSize: 12
            }

            ListView {
                id: resultList
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(contentHeight, 378)
                clip: true
                model: menu.visible ? search.results : []
                ScrollBar.vertical: ScrollBar {}

                delegate: ItemDelegate {
                    id: result
                    required property int index
                    required property var modelData
                    width: ListView.view ? ListView.view.width : search.width
                    height: 54
                    padding: 0
                    leftPadding: 10
                    rightPadding: 18
                    focusPolicy: Qt.NoFocus
                    highlighted: index === search.selectedIndex
                    Accessible.name: modelData.name + (modelData.detail ? ", " + modelData.detail : "")
                    onClicked: search.choose(index)

                    background: Rectangle {
                        radius: 5
                        color: result.highlighted || result.hovered ? Theme.controlHover : "transparent"
                    }

                    contentItem: Item {
                        LucideIcon {
                            id: resultIcon
                            anchors.left: parent.left
                            anchors.verticalCenter: parent.verticalCenter
                            width: size
                            height: size
                            size: 18
                            icon: result.modelData.icon
                            color: Theme.subText
                        }
                        Column {
                            anchors.left: resultIcon.right
                            anchors.right: parent.right
                            anchors.leftMargin: 10
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 2
                            Text {
                                width: parent.width
                                text: result.modelData.name
                                elide: Text.ElideRight
                                color: Theme.text
                                font.pixelSize: 13
                            }
                            Text {
                                width: parent.width
                                visible: text !== ""
                                text: result.modelData.detail
                                elide: Text.ElideRight
                                color: Theme.subText
                                font.pixelSize: 12
                            }
                        }
                    }
                }
            }
        }
    }
}
