import QtQuick

Transition {
    id: motion

    property bool opening: true

    ParallelAnimation {
        NumberAnimation {
            property: "opacity"
            from: motion.opening ? 0 : 1
            to: motion.opening ? 1 : 0
            duration: motion.opening ? 180 : 140
            easing.type: Easing.OutCubic
        }
        NumberAnimation {
            property: "scale"
            from: motion.opening ? 0.97 : 1
            to: motion.opening ? 1 : 0.98
            duration: motion.opening ? 210 : 140
            easing.type: Easing.OutCubic
        }
    }
}
