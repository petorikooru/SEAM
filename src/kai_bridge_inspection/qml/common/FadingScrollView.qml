import QtQuick
import QtQuick.Controls

import "../"

ScrollView {
    id: view

    property color edgeColor: Theme.surface
    readonly property Flickable viewport: contentItem as Flickable

    // Keep the fades above the viewport and clear of the scrollbar.
    readonly property Item fades: Item {
        parent: view
        z: 1
        x: view.leftPadding
        y: view.topPadding
        width: Math.max(0, view.availableWidth - view.effectiveScrollBarWidth)
        height: view.availableHeight

        Rectangle {
            width: parent.width + 10
            height: Math.min(18, parent.height / 4)
            opacity: view.viewport ? Math.min(1, Math.max(0,
                view.viewport.contentY - view.viewport.originY) / Math.max(1, height)) : 0
            gradient: Gradient {
                GradientStop { position: 0; color: view.edgeColor }
                GradientStop {
                    position: 1
                    color: Qt.rgba(view.edgeColor.r, view.edgeColor.g, view.edgeColor.b, 0)
                }
            }
        }

        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: Math.min(18, parent.height / 4)
            opacity: view.viewport ? Math.min(1, Math.max(0,
                view.viewport.originY + view.viewport.contentHeight
                - view.viewport.contentY - view.viewport.height) / Math.max(1, height)) : 0
            gradient: Gradient {
                GradientStop {
                    position: 0
                    color: Qt.rgba(view.edgeColor.r, view.edgeColor.g, view.edgeColor.b, 0)
                }
                GradientStop { position: 1; color: view.edgeColor }
            }
        }
    }
}
