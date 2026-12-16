import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../"
import "../../common"

Rectangle {
    id: panel

    default property alias chartData: chartHost.data

    property string titleText: ""
    property string iconText: Icons.chart
    property color iconColor: Theme.info
    property var seriesModel: []
    property bool frozen: false
    property bool autoScaleY: false
    property bool inclination: false
    readonly property int yLimit: rangePicker.limit
    property bool panMode: true
    property int staleSeconds: 0
    property bool hasLiveSamples: true
    readonly property bool livePlotAvailable: hasLiveSamples && staleSeconds < 15
    signal historyRequested

    signal freezeToggled
    signal panModeToggled
    signal resetRequested
    signal seriesToggled(int index, bool checked)

    readonly property int responsiveMinimumHeight: width < 360 ? 610 : (width < 540 ? 560 : 520)

    Layout.fillWidth: true
    Layout.fillHeight: true
    Layout.minimumWidth: 0
    Layout.minimumHeight: responsiveMinimumHeight
    color: Theme.card
    radius: 10
    border.color: Theme.border

    ColumnLayout {
        anchors.fill: parent
        spacing: 10

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: headerGrid.implicitHeight + 22
            radius: 9
            color: Theme.controlBg
            border.color: Theme.border

            GridLayout {
                id: headerGrid
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                columns: width >= 2 * Math.max(titleRow.implicitWidth, seriesFlow.implicitWidth)
                    + controls.implicitWidth + 2 * columnSpacing ? 3 : 2
                columnSpacing: 12
                rowSpacing: 7

                RowLayout {
                    id: titleRow
                    Layout.row: 0
                    Layout.column: 0
                    Layout.minimumWidth: 0
                    Layout.preferredWidth: headerGrid.columns === 3 ? Math.max(implicitWidth, seriesFlow.implicitWidth) : implicitWidth
                    Layout.fillWidth: headerGrid.columns === 2
                    spacing: 10

                    Rectangle {
                        Layout.preferredWidth: 30
                        Layout.preferredHeight: 30
                        radius: 8
                        color: Qt.rgba(panel.iconColor.r, panel.iconColor.g, panel.iconColor.b, 0.14)
                        LucideIcon {
                            anchors.centerIn: parent
                            icon: panel.iconText
                            color: panel.iconColor
                            size: Theme.iconSize
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        Text {
                            text: panel.titleText
                            color: Theme.text
                            font.pixelSize: 16
                            font.bold: true
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }
                }


                Flow {
                    id: controls
                    Layout.row: headerGrid.columns === 3 ? 0 : 1
                    Layout.column: headerGrid.columns === 3 ? 1 : 0
                    Layout.columnSpan: headerGrid.columns === 3 ? 1 : 2
                    Layout.minimumWidth: 0
                    Layout.preferredWidth: Math.min(implicitWidth, headerGrid.width)
                    Layout.alignment: Qt.AlignHCenter | Qt.AlignVCenter
                    spacing: 8

                    WinButton {
                        width: 118
                        height: 34
                        iconName: panel.frozen ? Icons.play : Icons.pause
                        text: panel.frozen ? I18n.t("common.resume", "Resume") : I18n.t("common.freeze", "Freeze")
                        isDanger: panel.frozen
                        onClicked: panel.freezeToggled()
                    }

                    WinButton {
                        width: 104
                        height: 34
                        iconName: panel.panMode ? Icons.hand : Icons.pinPoint
                        text: panel.panMode ? I18n.t("common.pan", "Pan") : I18n.t("common.select", "Select")
                        isAccent: !panel.panMode
                        enabled: panel.frozen
                        onClicked: panel.panModeToggled()
                    }

                    WinButton {
                        width: 104
                        height: 34
                        iconName: Icons.refresh
                        text: I18n.t("common.reset", "Reset")
                        enabled: panel.frozen
                        onClicked: panel.resetRequested()
                    }
                    WinButton {
                        height: 34
                        text: I18n.t("common.autoscaleY", "Autoscale Y")
                        checkable: true
                        checked: panel.autoScaleY
                        isAccent: checked
                        onToggled: panel.autoScaleY = checked
                    }
                }

                Flow {
                    id: seriesFlow
                    Accessible.role: Accessible.Grouping
                    Accessible.name: I18n.t("common.visibleSeries", "Visible series")
                    Layout.preferredWidth: Math.min(implicitWidth, headerGrid.width)
                    Layout.row: 0
                    Layout.column: headerGrid.columns - 1
                    Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                    spacing: 8

                    Repeater {
                        model: panel.seriesModel
                        delegate: SeriesToggle {
                            required property int index
                            required property var modelData
                            text: modelData.label
                            seriesColor: modelData.color
                            checked: modelData.visible !== false
                            onToggled: panel.seriesToggled(index, checked)
                        }
                    }
                    MotionRange {
                        id: rangePicker
                        inclination: panel.inclination
                        onActivated: panel.autoScaleY = false
                    }
                }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 360

            Item {
                id: chartHost
                anchors.fill: parent
                visible: panel.livePlotAvailable
                enabled: visible
                clip: true
            }

            Rectangle {
                anchors.centerIn: parent
                width: Math.min(parent.width, 520)
                height: bannerContent.implicitHeight + 32
                visible: !panel.livePlotAvailable
                radius: 10
                color: Theme.controlBg
                border.color: Theme.border

                GridLayout {
                    id: bannerContent
                    anchors.fill: parent
                    anchors.margins: 16
                    columns: width >= 400 ? 2 : 1
                    columnSpacing: 16
                    rowSpacing: 12

                    Text {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignVCenter
                        wrapMode: Text.WordWrap
                        font.bold: true
                        color: panel.staleSeconds >= 60 ? Theme.danger : panel.staleSeconds >= 15 ? Theme.warning : Theme.subText
                        text: panel.staleSeconds >= 15 ? I18n.format("sensor.motionStale", {
                            "seconds": panel.staleSeconds
                        }, "No live samples for {seconds} s") : I18n.t("sensor.waitingForMotion", "Waiting for live samples")
                    }

                    WinButton {
                        visible: panel.staleSeconds >= 60
                        Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                        iconName: Icons.chart
                        text: I18n.t("sensor.viewMotionHistory", "View motion history")
                        onClicked: panel.historyRequested()
                    }
                }
            }
        }
    }
}
