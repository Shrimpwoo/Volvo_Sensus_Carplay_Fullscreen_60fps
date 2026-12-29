// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick 2.0

Item {
    id: root
    width: 768; height: 1024
    property int nativeHost: 0
    property int placeX: 10
    property int placeY: 56
    property int placeWidth: 748
    property int placeHeight: 856
    property int full: 0
    property int activePane: 0
    property int phase: 0
    property int secondsLeft: 0
    property int moves: 0
    property int waitReason: 0
    signal probe(int action)
    signal wantsFullScreen()

    Rectangle {
        x: root.placeX; y: root.placeY
        width: root.placeWidth; height: root.placeHeight
        visible: root.activePane && root.nativeHost
        clip: true
        color: "#0c1117"
        DragPanel {
            id: panel
            objectName: "dragPanel"
            visible: root.full && parent.width === 748 && parent.height === 856
            enabled: visible
            phase: root.phase
            moves: root.moves
            secondsLeft: root.secondsLeft
            waitReason: root.waitReason
            onRequest: root.probe(action)
        }
        Column {
            visible: !panel.visible
            anchors.centerIn: parent
            spacing: 8
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Drag Test"; color: "#70e1db"; font.pixelSize: 32; font.bold: true
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: root.full ? "Requires a 748 x 856 view" : "Park first, then tap to open"
                color: "#f4f8fc"; font.pixelSize: 23
            }
        }
        MouseArea {
            anchors.fill: parent
            enabled: !root.full
            onClicked: root.wantsFullScreen()
        }
    }
}
