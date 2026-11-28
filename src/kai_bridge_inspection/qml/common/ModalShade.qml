import QtQuick

Rectangle {
    color: "#B8000000"

    Behavior on opacity {
        NumberAnimation {
            duration: 150
            easing.type: Easing.OutCubic
        }
    }
}
