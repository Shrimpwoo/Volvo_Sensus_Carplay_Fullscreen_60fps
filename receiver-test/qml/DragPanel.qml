import QtQuick 2.0

Rectangle {
    id: panel
    width: 748; height: 856
    color: "#0c1117"

    // The native view controls the countdown and gesture. Only the
    // acknowledgement and the hold before release belong to this panel.
    property int phase: 0
    property int waitReason: 0
    property int moves: 0
    property int secondsLeft: 0
    signal request(int action)  // 1 arm, 2 stop, 3 reset

    property bool ready: phase === 1
    property bool running: phase === 2 || phase === 3
    property bool finished: phase >= 4 && phase <= 6
    property bool acknowledged: false
    property color ink: "#f4f8fc"
    property color muted: "#b2c1d0"
    property color accent: "#70e1db"
    property color caution: "#ffcc74"
    property string waitTitle: waitReason === 1 ? "Full view required"
                             : waitReason === 2 ? "Receiver already on screen"
                             : waitReason === 3 ? "Waiting for video"
                             : waitReason === 4 ? "Video decoder error"
                             : waitReason === 5 ? "Unsupported image size"
                             : "No receiver session"
    property string waitHint: waitReason === 1 ? "Open Drag Test in full view while parked."
                            : waitReason === 2 ? "Switch from SensusCarPlay to Drag Test."
                            : waitReason === 3 ? "Connect your iPhone and open a map."
                            : waitReason === 4 ? "Check the receiver and reconnect your iPhone."
                            : waitReason === 5 ? "Set the receiver image to 748 x 856 px."
                            : "Open SensusCarPlay 1.0.11-beta and connect your iPhone."

    onPhaseChanged: acknowledged = false
    onVisibleChanged: if (!visible) acknowledged = false
    onEnabledChanged: if (!enabled) acknowledged = false

    Rectangle {
        width: parent.width; height: 94; color: "#16202b"
        // A single rightward stroke.
        Item {
            x: 24; y: 18; width: 46; height: 24
            Rectangle { x: 6; y: 10; width: 36; height: 4; color: panel.accent }
            Rectangle { y: 5; width: 14; height: 14; radius: 7; color: panel.accent }
            Rectangle { x: 29; y: 5; width: 16; height: 4; rotation: 45; color: panel.accent }
            Rectangle { x: 29; y: 15; width: 16; height: 4; rotation: -45; color: panel.accent }
        }
        Text {
            id: title
            x: 84; y: 7; height: 46; verticalAlignment: Text.AlignVCenter
            text: "Drag Test"; font.pixelSize: 32; font.bold: true; color: panel.ink
        }
        Text {
            anchors.left: title.right; anchors.leftMargin: 14
            anchors.baseline: title.baseline
            text: "0.1.30"; color: panel.muted; font.pixelSize: 19
        }
        Text {
            anchors.right: parent.right; anchors.rightMargin: 24
            anchors.verticalCenter: title.verticalCenter
            text: "PARKED ONLY"; font.pixelSize: 21; font.bold: true; color: panel.caution
        }
        Text {
            x: 24; y: 52
            text: "One 240 px drag to the right after a 2 s countdown."
            color: panel.muted; font.pixelSize: 22
        }
    }

    // The native renderer draws over this exact area. The side marks
    // indicate the centre line without covering any part of the map.
    Rectangle { objectName: "viewport"; x: 104; y: 108; width: 540; height: 618; color: "black" }
    Rectangle { x: 80; y: 416; width: 20; height: 2; color: panel.accent }
    Rectangle { x: 648; y: 416; width: 20; height: 2; color: panel.accent }

    Rectangle {
        y: 740; width: parent.width; height: 116; color: "#16202b"
        MouseArea {
            objectName: "confirm"
            visible: panel.ready
            x: 18; y: 8; width: 432; height: 100
            onClicked: panel.acknowledged = !panel.acknowledged
            Rectangle {
                x: 6; y: 30; width: 40; height: 40; radius: 7
                border.width: 2; border.color: panel.acknowledged ? panel.accent : panel.muted
                color: panel.acknowledged ? panel.accent : "#0c1117"
                Rectangle { visible: panel.acknowledged; x: 7; y: 21; width: 12; height: 4; rotation: 45; color: "#092526" }
                Rectangle { visible: panel.acknowledged; x: 13; y: 18; width: 21; height: 4; rotation: -45; color: "#092526" }
            }
            Text {
                x: 64; anchors.verticalCenter: parent.verticalCenter
                text: "I'm parked. The center of\nthe map is clear."
                font.pixelSize: 24; color: panel.ink
            }
        }

        Column {
            visible: !panel.ready
            x: 24; anchors.verticalCenter: parent.verticalCenter; spacing: 4
            Text {
                objectName: "status"
                color: panel.running ? panel.accent : panel.phase >= 5 || (panel.phase === 0 && panel.waitReason >= 4) ? panel.caution : panel.ink
                font.pixelSize: 27; font.bold: true
                text: panel.phase === 2 ? "Drag starts in " + panel.secondsLeft + " s"
                    : panel.phase === 3 ? "Dragging right"
                    : panel.phase === 4 ? "Submitted to receiver"
                    : panel.phase === 5 ? "Test stopped"
                    : panel.phase === 6 ? "Receiver error"
                    : panel.waitTitle
            }
            Text {
                color: panel.muted; font.pixelSize: 21
                text: panel.phase === 2 ? "Tap anywhere to stop."
                    : panel.phase === 3 ? panel.moves + " / 20 moves. Tap anywhere to stop."
                    : panel.phase === 4 ? "Check the map for movement."
                    : panel.phase === 5 ? panel.moves + " / 20 moves submitted."
                    : panel.phase === 6 ? "Check the receiver connection."
                    : panel.waitHint
            }
        }

        Rectangle {
            visible: panel.ready || panel.running || panel.finished
            x: 464; y: 14; width: 260; height: 88; radius: 12
            color: panel.running ? "#c52936" : panel.finished ? (reset.pressed ? "#435668" : "#2b4053")
                 : panel.acknowledged ? panel.accent : "#293746"
            Text {
                anchors.centerIn: parent
                horizontalAlignment: Text.AlignHCenter
                color: panel.running || panel.finished ? panel.ink : panel.acknowledged ? "#092526" : panel.muted
                font.pixelSize: panel.running ? 31 : 24; font.bold: true
                text: panel.running ? "STOP" : panel.finished ? "Reset"
                    : hold.complete ? "Release to start" : hold.inProgress ? "Keep holding"
                    : "Hold for 1.2 s\nthen release"
            }
            Rectangle {
                id: progress
                x: 12; y: 76; height: 5; radius: 2; width: 0; color: "#092526"
                visible: hold.inProgress
                NumberAnimation on width {
                    id: fill
                    running: false; from: 0; to: 236; duration: holdTime.interval
                }
            }
            Timer {
                id: holdTime
                interval: 1200
                onTriggered: if (hold.inProgress && hold.pressed) hold.complete = true
            }
            MouseArea {
                id: hold
                objectName: "hold"
                anchors.fill: parent
                enabled: panel.ready && panel.acknowledged
                property bool inProgress: false
                property bool complete: false
                property double began: 0
                function clearHold() {
                    inProgress = false
                    complete = false
                    holdTime.stop()
                    fill.stop()
                }
                function inside() {
                    return mouseX >= 0 && mouseY >= 0 && mouseX < width && mouseY < height
                }
                onPressed: {
                    began = Date.now()
                    inProgress = true
                    holdTime.restart()
                    fill.restart()
                }
                onPositionChanged: if (inProgress && !inside()) clearHold()
                onEnabledChanged: if (!enabled) clearHold()
                onCanceled: clearHold()
                onReleased: {
                    var arm = enabled && inProgress && complete && inside() && Date.now() - began >= holdTime.interval
                    clearHold()
                    if (arm) {
                        panel.acknowledged = false
                        panel.request(1)
                    }
                }
            }
            MouseArea {
                id: reset
                objectName: "reset"
                anchors.fill: parent; enabled: panel.finished
                onClicked: panel.request(3)
            }
        }
    }

    // Stop immediately on press, including on the video and title.
    MouseArea {
        anchors.fill: parent; enabled: panel.running
        onPressed: panel.request(2)
    }
}
