import QtQuick
import "../../common"

WinComboBox {
    id: control
    property bool inclination: false
    property int accelerationIndex: 1
    property int inclinationIndex: 0
    readonly property int limit: inclination ? [45, 90][inclinationIndex] : [2, 3, 4, 8][accelerationIndex]

    implicitWidth: 104
    implicitHeight: 30
    Accessible.name: qsTr("Y-axis range")
    model: inclination ? ["±45°", "±90°"] : ["±2 g", "±3 g", "±4 g", "±8 g"]
    currentIndex: inclination ? inclinationIndex : accelerationIndex
    onActivated: index => {
        if (inclination)
            inclinationIndex = index;
        else
            accelerationIndex = index;
    }
}
