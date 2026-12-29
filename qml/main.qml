// CarPlay Full - the page: how things stand, one button, and the place for the iPhone's picture. From Lysview, with all else taken out.
//
// The window covers all 768 x 1024 pixels, see-through; carplay-core/example/shell.cpp sets the properties below. 748 x 856 of it are the app's in
// full view. The core draws the iPhone's picture over this page.
//
// Opening the app is all there is to do: with an iPhone connected it asks for full view by itself, once for each opening. After the home button
// the lower part of CarPlay goes on in the app's place on the home screen; a tap there leads back to full view.
import QtQuick 2.0
import "Theme.js" as T

Item {
    id: plane
    width: 768; height: 1024

    property int safeX: 0
    property int safeY: 0
    property int safeWidth: 0
    property int safeHeight: 0
    property int freeY: 0                         // on the home screen the unit takes the touches above this
    property int layoutState: 0                   // 2: closed on the home screen, 3: open there, 4: full view
    property int car: 0                           // the car's CarPlay program. -3: another app shows CarPlay already, -2: another one than we know, -1: out of reach, 0: not found yet, 1: there, 2: with an iPhone
    property int size: 0                          // 0: the car's own, 1: full once the iPhone is unplugged, 2: full
    property int restoreStatus: 0                 // 0 idle, 1 requested, 2 checking, 3 confirmed, -1 unconfirmed
    property bool checkingSize: restoreStatus === 1 || restoreStatus === 2
    property bool canRestore: shown && car === 1 && live < 1
    property int live: 0                          // 0: no, 1: the iPhone is asked, 2: its picture is there, below 0: why it ended
    property int pictureWidth: 0                  // dimensions of the iPhone's picture while it is on the screen
    property int pictureHeight: 0
    property int directStatus: 0               // -1 waiting, >0 rejected with CP17 reason
    property int videoFps: -2                    // -2: no swap signal, -1: waiting for the first sample
    property int inputFps: -1
    property int decodeFps: -1
    property int bufferFps: -1
    property int requestFps: -1
    property int drawFps: -1
    property int queueBlocked: 0
    property int diagnosticMode: 0              // 0: frame rates, 1: timings, 2: copy and upload, 3: load
    property int queueMs: -1
    property int waitMs: -1
    property int uploadMs: -1
    property int submitMs: -1
    property int swapMs: -1
    property int ageMs: -1                      // decoder callback to copy start, including any intentional wait
    property int copyMs: -1
    property int yMs: -1
    property int uvMs: -1
    property int pairCount: -1
    property int directFrames: 0                 // direct uploads in the latest sample, independent of the pair count
    property int otherFrames: 0                  // fresh EGL_SHARED + EGL_DIRECT swaps
    property int transferReason: 0
    property string transferLabel: otherFrames > 0 ? "EGL" : directFrames > 0 ? "DIR" :
        (["PAIR", "ROW", "BUF", "FMT", "BUSY", "PERF", "ERR", "WARM", "TIME", "PAD", "LIMIT", "BOUND"][transferReason] || "PAIR")
    property int skippedRate: -1
    property int replacedRate: -1
    property int beatMaxMs: -1
    property int cpuMs: -1
    property int wallMs: -1
    // Test state and the latest completed result belong to the shell.
    property int testState: 0                   // idle, armed, recording, saving, preparing QR, loading
    property int testDuration: 0
    property int testRemaining: 0
    property int testElapsed: 0                  // whole seconds since the accepted Start tap
    property int testHidden: 0
    property int probeMode: 0                    // 1 manual, 2 saved only, 3 screen check, 4 guided manual, 5 NAVER drag
    property int probeState: 0
    property int probeReason: 0
    // Saved comparisons use the same two rows. The mask distinguishes
    // CP26/27 (CE), CP28 (panel), CP29 (app-local slider), CP30/31 (NAVER).
    // CP31 uses the first row for observations during the test. No coordinates.
    property int winDown: 0
    property int winMove: 0
    property int winUp: 0
    property int winCancel: 0
    property int qmlMoves: 0
    property int readAttempts: 0
    property int readOk: 0
    property int readFail: 0
    property int readBusy: 0
    property int readSkip: 0
    property int diagFlags: 0
    property int cursorSamples: 0
    property int cursorChanges: 0
    property int keySamples: 0
    property int keyDowns: 0
    property int abTouchReady: 0
    property int abTouchDown: 0
    property int abLocalPixels: 0
    property int abLocalCancel: 0
    property int abQtMask: 0
    property int abQtCtors: 0                    // CP29: bit 9 present, bits 6–8 choice, bits 0–5 found
    property int abQtContacts: 0
    property int abPanelContacts: 0
    property int abPanelFlags: 0
    property int abWithheld: 0
    property int abPanelZero: 0
    property int abPanelNonzero: 0
    property int abQtStatus: 0
    property int abQtSent: 0
    property int abQtUp: 0
    property int abQtDown: 0
    property int abQtMove: 0
    property int abQtRelease: 0
    property int abQtForwarded: 0
    property int abCeStatus: 0
    property int abCeSent: 0
    property int abCeUp: 0
    property int abCeDown: 0
    property int abCeMove: 0
    property int abCeRelease: 0
    property int abCeCancel: 0
    property int abCeForwarded: 0
    property int abCeHover: 0
    // Read-only, disconnected checks. The shell publishes the reason last.
    property int preflightApis: 0
    property int preflightChecks: 0
    property int preflightRoute: 0
    property int preflightWidth: 0
    property int preflightHeight: 0
    property int preflightReason: -1
    // CP23 display readings and CP24 window checks. Empty means no snapshot.
    property string preflightDisplay: ""
    property string resultBeforeDisplay: ""
    property string resultLiveDisplay: ""
    property string resultPath: ""
    // Keep the existing integer-only Qt bridge. Publish a complete bank
    // in one update so a refresh never mixes rows from different checks.
    property int displayWord: 0
    property string displayBuffer: ""
    onDisplayWordChanged: {
        var tag = (displayWord >>> 20) - 1
        var field = tag % 24
        var value = displayWord & 1048575
        displayBuffer = (field === 0 ? "" : displayBuffer + ",") + value
        if (field !== 23) return
        var snapshot = /[1-9]/.test(displayBuffer) ? displayBuffer : ""
        if (tag === 23) preflightDisplay = snapshot
        else if (tag === 47) resultBeforeDisplay = snapshot
        else if (tag === 71) resultLiveDisplay = snapshot
        else if (tag === 95) resultPath = snapshot
    }
    property int resultProbeMode: 0
    property int resultProbeState: 0
    property int resultProbeReason: 0
    property int resultProbeAttempts: -1         // CP21 did not record attempts
    property int resultProbeRejected: 0
    property int resultProbeSent: 0
    property int resultProbeUp: 0
    property int resultProbeUpAttempts: 0
    property int resultProbeRoute: 0
    property int resultProbeApis: 0
    property int resultProbeChecks: 0
    property int resultProbeWidth: 0
    property int resultProbeHeight: 0
    property int resultProbeDown: 0
    property int resultProbeRelease: 0
    property int resultProbeContacts: 0
    property int resultProbeForwarded: 0
    property int resultProbeNonzero: 0
    property int resultMs: 0
    property int resultSamples: 0
    property int resultAvg10: -1
    property int resultMin: -1
    property int resultMax: -1
    property int resultP95: -1
    property int resultP99: -1
    property int resultLowMs: 0
    property int resultHighMs: 0
    property int resultGaps: 0
    property int resultPages: 0
    property int resultPartial: 0
    property int qrReady: 0
    property int testError: 0
    onTestStateChanged: {
        if (testState === 2) visitNotice.mode = box.covered && (probeMode === 4 || probeMode === 5) ? probeMode : 0
        else if (testState !== 3 && testState !== 0) visitNotice.mode = 0
    }
    onQrReadyChanged: if (qrReady === 0) tests.cleared = true
    onCanRestoreChanged: if (!canRestore) tests.close()
    signal fullScreenAsked()
    signal command(int what, int value)           // 1: the full size, from the iPhone's next connection on; 2: show CarPlay, 0 ends it; 3: a finger comes down on it
    property bool large: size === 1 || size === 2 // what is wanted
    property bool full: layoutState === 4
    property bool shown: layoutState === 3 || layoutState === 4      // not by way of `full`, which may be a moment behind
    property bool showing: shown && live === 2

    // ---- by itself: CarPlay in the tile and in full view, and the way from one to the other ----
    property bool fresh: true                     // not in full view since the app was opened
    property bool opening: false                  // just opened: goes to full view as soon as an iPhone is there
    onLayoutStateChanged: {
        if (layoutState !== 4) tests.close()
        if (layoutState === 2) { fresh = true; opening = false }
        else if (layoutState === 3) { if (fresh && !opening) { opening = true; patience.restart(); if (car === 2) goFull.restart() } }
        else if (layoutState === 4) { fresh = false; opening = false }
    }
    onShownChanged: if (shown) goLive.restart(); else { goLive.stop(); command(2, 0) }
    onCarChanged: {
        if (car !== 2) return
        if (opening) goFull.restart()
        if (shown) goLive.restart()
    }
    Timer { id: patience; interval: 120000; onTriggered: plane.opening = false }      // an iPhone that comes much later does not take the screen
    Timer { id: goFull; interval: 400; onTriggered: if (plane.opening && plane.layoutState === 3) plane.toFull() }      // the unit is still moving the tile
    Timer { id: goLive; interval: 500; onTriggered: if (plane.shown && plane.live < 1) plane.show() }
    Timer { id: asked; interval: 1000 }           // until the answer is here, there is no button to press
    function toFull() { opening = false; fullScreenAsked() }
    function show() { asked.restart(); command(2, 1) }
    // Use the original press in Qt window pixels. Keep the local Start
    // control and map disjoint. Only the shell's classifications are saved.
    function probePoint(area, localX, localY, start) {
        var point = area.mapToItem(plane, localX, localY)
        var x = Math.floor(point.x), y = Math.floor(point.y)
        if (!(x >= 10 && x < 758 && y >= 56 && y < 912) || (x < 154 && y < 120) !== start) return -1
        return x + 1024 * y
    }
    function probeName(mode) { return ["", "Manual", "Auto", "Screen check", "One visit", "NAVER drag"][mode] || "Manual" }
    function dragStatus() {
        return ["Not started", "", "In progress", "Requested", "API missing", "Focus lost", "", "", "Stopped"][abCeStatus] || "Unknown"
    }
    function abStatus(status) {
        return ["Not run", "Hover only", "Partial", "Sent", "No API", "No target", "No match",
                "Rejected", "Stopped", "No release", "No press"][status] || "Unknown"
    }
    function probeStatus(state) {
        return ["No data", "Countdown", "Drag", "Observe", "Recorded", "Unavailable", "Stopped", "Input error"][state] || "Unknown"
    }
    function probeDetail(reason, checks) {
        if (reason === 15 && checks >= 0 && (checks & 256)) return "CE and Qt thread IDs disagree"
        return ["", "SendInput unavailable", "Display or window check unavailable", "Unexpected screen size",
                "CarPlay window or drag path unverified", "Vehicle not ready or overlay open", "Stop pressed",
                "Unexpected contact", "Timing interrupted", "OS rejected input", "OS rejected release",
                "Touch cancelled", "Connection or layout changed", "Button already down",
                "Move filter unavailable", "Internal error"][reason] || "Unknown reason"
    }

    property string says: {
        if (car === -3) return "Another CarPlay app is running, and only one can. Uninstall Lysview if you have it, then restart the screen."
        if (car === -2) return "This car has another CarPlay program. Nothing was changed."
        if (car === -1) return "The car's CarPlay program is out of reach. Nothing was changed."
        if (car === 0) return "Looking for the car's CarPlay program."
        if (car === 1) {
            if (canRestore && checkingSize) return "Checking full screen…"
            if (canRestore && testState === 1 && probeMode === 5)
                return "NAVER drag armed. Connect and open NAVER Map."
            if (canRestore && testState === 1 && probeMode)
                return probeName(probeMode) + " armed. Connect and open a map."
            if (canRestore && testState === 1 && testDuration === 60) return "60 s armed. Connect, then tap Start."
            if (canRestore && restoreStatus === 3 && size === 2) return "Full screen ready. Connect the iPhone."
            if (canRestore && restoreStatus < 0) return "Full screen not confirmed. Try again."
            if (canRestore && testState === 1) return testDuration + " s test armed. Connect the iPhone."
            return "Connect the iPhone."
        }
        if (live === -1) return "The car's CarPlay picture was not found."
        if (live === -2) return "The car's CarPlay program did not answer."
        if (live === -3) return "The iPhone sent no picture."
        if (live === -4) return "The car has no second video decoder free."
        if (live === 1 || goLive.running || asked.running) return "Opening CarPlay."
        return "The iPhone is connected."
    }

    Rectangle {
        id: box
        objectName: "box"
        visible: plane.safeWidth > 0
        x: plane.safeX; y: plane.safeY
        width: plane.safeWidth; height: plane.safeHeight
        clip: true
        // Core draws an opaque picture over this exact rectangle in full view.
        // Skip the background fill only while every pixel is covered. Keep the touch area active.
        property bool covered: plane.full && plane.showing && x === 10 && y === 56
                               && width === 748 && height === 856
                               && plane.pictureWidth === width && plane.pictureHeight === height
        onCoveredChanged: if (!covered) visitNotice.mode = 0
        color: covered && !plane.directStatus ? "transparent" : T.surface
        property int freeHeight: height + y - plane.freeY
        property int keyHeight: freeHeight < 375 ? 60 : 84

        Column {
            visible: !plane.showing && !tests.visible
            anchors.centerIn: parent; anchors.verticalCenterOffset: (plane.freeY - plane.safeY) / 2
            width: parent.width - 72
            spacing: plane.canRestore ? 10 : 32
            Image {
                visible: !plane.canRestore || box.freeHeight >= 490
                anchors.horizontalCenter: parent.horizontalCenter; width: 64; height: 64
                source: "phone.png"; opacity: plane.car === 2 ? 1 : 0.5
            }
            Text {
                objectName: "says"
                width: parent.width; horizontalAlignment: Text.AlignHCenter
                text: plane.says; color: T.text; font.pixelSize: 32; wrapMode: Text.WordWrap
            }
            Key {                                  // only where it does not go on by itself
                objectName: "again"
                visible: plane.shown && !asked.running && !goLive.running && plane.car === 2 && plane.live < 1
                width: parent.width; height: 120
                label: plane.live < 0 ? "Try again" : "CarPlay"
                onTapped: plane.show()
            }
            Key {
                objectName: "restoreFullScreen"
                visible: plane.canRestore
                enabled: !plane.checkingSize
                opacity: enabled ? 1 : 0.55
                width: parent.width; height: box.keyHeight
                label: "Restore Full Screen"
                onTapped: {
                    if (!plane.canRestore || plane.checkingSize) return
                    plane.restoreStatus = 1
                    plane.command(1, 1)
                }
            }
            Column {
                id: diagnostics
                visible: plane.canRestore && plane.large && plane.videoFps >= -1 && box.freeHeight >= 300
                width: parent.width; spacing: 8
                Text {
                    objectName: "selectedView"
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "Current view · " + ["Frame rates", "Timings (ms)", "Copy & upload", "Load"][plane.diagnosticMode]
                    color: T.text2; font.pixelSize: 24
                }
                Key {
                    objectName: "timingToggle"
                    width: parent.width; height: box.keyHeight
                    enabled: plane.testState !== 1 && plane.testState !== 2
                    opacity: enabled ? 1 : 0.45
                    label: ["Show timings (ms)", "Show copy & upload", "Show load", "Show frame rates"][plane.diagnosticMode]
                    onTapped: plane.diagnosticMode = (plane.diagnosticMode + 1) % 4
                }
            }
            Key {
                objectName: "fpsTest"
                visible: plane.canRestore && box.freeHeight >= 300
                width: parent.width; height: box.keyHeight
                label: "FPS test"
                onTapped: {
                    if (!plane.canRestore) return
                    tests.open = true
                    if (!plane.full) plane.fullScreenAsked()
                }
            }
        }

        // Only the separate Start button above the picture handles a test action during playback.
        // Leaving the test page never cancels an armed measurement.
        Item {
            id: tests
            objectName: "testPanel"
            width: 676; height: 820; anchors.centerIn: parent
            visible: open && plane.canRestore && plane.full && box.width >= width && box.height >= height
            property bool open: false
            property int seconds: 60
            property bool hideCounter: false
            property int profile: 0
            property int page: 0
            property bool cleared: false
            property bool armed: plane.testState === 1
            property bool measured: plane.resultSamples > 0
            property bool canArm: plane.testState === 0 && plane.videoFps >= -1 && plane.large && !plane.checkingSize && plane.testError !== 4
            property bool planning: false
            property bool details: false
            property int detailPage: 0           // 0 input, 1 display, 2 path
            property int probeChoice: 4
            property bool parked: false
            property bool abResult: !planning && plane.resultProbeMode === 5
            property bool traceResult: abResult && plane.abQtMask === 4096
            property bool naverResult: abResult && (plane.abQtMask === 2048 || traceResult)
            property bool localResult: abResult && (plane.abQtMask & 1024) !== 0
            property bool panelResult: abResult && !localResult && (plane.abQtMask & 512) !== 0
            property bool apiResult: localResult || panelResult
            property string localStatus: plane.abCeStatus === 3 ? "Done" : plane.abStatus(plane.abCeStatus)
            function preflight() {
                if (!visible || !canArm || !plane.canRestore) return
                parked = false
                planning = true
                plane.preflightReason = -1
                plane.preflightDisplay = ""
                plane.command(10, 1)
            }
            function leaveProbe() { details = false; detailPage = 0; planning = false; probeChoice = 4; parked = false }
            onCanArmChanged: if (!canArm) leaveProbe()
            function close() { leaveProbe(); open = false; page = 0; cleared = false }
            function requestPage(number) {
                if (!visible || plane.testState !== 0 || number < 1 || number > plane.resultPages) return
                cleared = false
                page = number
                cleared = plane.qrReady !== number
                plane.command(5, number)
            }
            function time(ms) { return (ms / 1000).toFixed(1) + " s" }
            function interval(ms) { return ms < 0 ? "--" : ms + " ms" }
            Text {
                anchors.verticalCenter: back.verticalCenter
                text: tests.page ? "Test results" : traceView.visible ? "Input details" : naverView.visible ? "NAVER drag" :
                      panelView.visible ? (tests.localResult ? "Qt + Local" : "Qt + DiPO") : abView.visible ? "A/B details"
                      : pathView.visible ? "Path" : displayView.visible ? "Display" : tests.details ? "Test checks"
                      : tests.planning ? "Touch test" : "FPS test"
                color: T.text; font.pixelSize: pathSwitch.visible ? 34 : 44; font.bold: true
            }
            Rectangle {
                objectName: "probeEntry"
                visible: !tests.page && !tests.planning && !tests.details
                enabled: tests.canArm
                opacity: enabled ? 1 : 0.45
                anchors.right: back.left; anchors.rightMargin: 14
                width: 206; height: 72; radius: 18
                color: enterProbe.pressed ? T.primaryDown : "#322959"
                border.color: "#a998ff"; border.width: 2
                Text { anchors.centerIn: parent; text: "Touch test"; color: T.text; font.pixelSize: 29 }
                MouseArea { id: enterProbe; anchors.fill: parent; onClicked: tests.preflight() }
            }
            Rectangle {
                objectName: "probeSwitch"
                visible: tests.details && displayView.available
                anchors.right: pathSwitch.visible ? pathSwitch.left : back.left; anchors.rightMargin: 14
                width: pathSwitch.visible ? 132 : 190; height: 72; radius: 18
                color: switchView.pressed ? T.primaryDown : "#322959"
                border.color: "#a998ff"; border.width: 2
                Text { anchors.centerIn: parent; text: displayView.visible ? "Input" : "Display"; color: T.text; font.pixelSize: 28 }
                MouseArea { id: switchView; anchors.fill: parent; onClicked: tests.detailPage = displayView.visible ? 0 : 1 }
            }
            Rectangle {
                id: pathSwitch
                objectName: "probePathSwitch"
                visible: tests.details && pathView.available
                anchors.right: back.left; anchors.rightMargin: 14
                width: 132; height: 72; radius: 18
                color: switchPath.pressed ? T.primaryDown : "#322959"
                border.color: "#a998ff"; border.width: 2
                Text { anchors.centerIn: parent; text: pathView.visible ? "Input" : "Path"; color: T.text; font.pixelSize: 28 }
                MouseArea { id: switchPath; anchors.fill: parent; onClicked: tests.detailPage = pathView.visible ? 0 : 2 }
            }
            Key {
                id: back
                objectName: "testBack"
                anchors.right: parent.right; width: 156; height: 72
                label: "Back"
                onTapped: {
                    if (tests.page) tests.page = 0
                    else if (tests.details) tests.details = false
                    else if (tests.planning) tests.leaveProbe()
                    else tests.close()
                }
            }
            // Live availability and the saved run have separate sources. Checking
            // again must never rewrite the evidence from a previous recording.
            Rectangle {
                id: probeSummary
                visible: !tests.page && (tests.planning || plane.resultProbeMode > 0)
                y: tests.details ? 90 : tests.planning ? 132 : 490
                width: parent.width; height: 100; radius: 14; color: "#222227"
                property int apis: tests.planning ? plane.preflightApis : plane.resultProbeApis
                property int checks: tests.planning ? plane.preflightChecks : plane.resultProbeChecks
                property int route: tests.planning ? plane.preflightRoute : plane.resultProbeRoute
                property int screenW: tests.planning ? plane.preflightWidth : plane.resultProbeWidth
                property int screenH: tests.planning ? plane.preflightHeight : plane.resultProbeHeight
                property bool known: tests.planning ? plane.preflightReason >= 0 : plane.resultProbeAttempts >= 0
                property string routeName: !known ? "Unknown" : ["None", "CE thread ID", "Qt thread ID (fallback)",
                                                                  "Qt window owner (fallback)"][route] || "Unknown"
                property string sizeRead: known && (checks & 16) && screenW > 0 && screenH > 0
                                          ? screenW + " × " + screenH : "Unknown"
                property bool fullDrag: plane.resultProbeMode === 2 && plane.resultProbeSent === 22 && plane.resultProbeUp === 1
                property bool visitSetup: tests.planning && tests.probeChoice === 4 && !tests.details
                property bool abSetup: tests.planning && tests.probeChoice === 5
                property string resultMessage: {
                    if (tests.naverResult) {
                        if (plane.abCeStatus === 4 || plane.resultProbeReason === 1) return "mouse_event unavailable."
                        if (plane.abCeStatus === 5) return "CarPlay Full lost focus."
                        if (plane.resultProbeReason) return plane.probeDetail(plane.resultProbeReason, plane.resultProbeChecks)
                        return "Check NAVER Map visually for movement."
                    }
                    if (tests.abResult && plane.resultProbeReason === 10)
                        return "Release failed. Open Details to check each step."
                    if (tests.localResult && !plane.resultProbeReason)
                        return "B · App only    " + plane.abLocalPixels + " px    ·    " + plane.abCeMove + " moves"
                    if (tests.panelResult && !plane.resultProbeReason)
                        return "B · Contacts  " + plane.abPanelContacts + "     Forward calls  " + plane.abCeForwarded
                    if (tests.abResult && !plane.resultProbeReason)
                        return "Check map motion visually for A and B."
                    if (plane.resultProbeMode === 4 && plane.resultProbeReason === 13)
                        return "Finger still down when the test ended."
                    if (plane.resultProbeMode === 4 && !plane.resultProbeReason)
                        return tests.details ? "Check map motion visually. Calls do not confirm delivery."
                                             : "DiPO contacts  " + plane.resultProbeContacts + "     Forward calls  " + plane.resultProbeForwarded
                    if (pathView.available && !plane.resultProbeReason)
                        return tests.details ? "Open Path to compare raw and converted points." : "Open Details to compare raw and converted points."
                    if (plane.resultProbeMode === 3 && !plane.resultProbeReason)
                        return tests.details ? "Tap Display to compare readings." : "Open Details to compare display readings."
                    if (!plane.resultProbeReason) return "Only a visual check can confirm map movement."
                    if (plane.resultProbeReason === 10) return "Both release attempts failed."
                    return plane.probeDetail(plane.resultProbeReason, plane.resultProbeChecks) +
                           (fullDrag ? " · Check map visually." : "")
                }
                function issue() {
                    if (!known) return tests.details ? "Tap Refresh to check again" : "Open Details to refresh the check"
                    if (plane.preflightReason === 0) return routeName + " · Read-only"
                    if (plane.preflightReason === 1) return "Screen " + sizeRead
                    if (plane.preflightReason === 2) {
                        if (!(apis & 2)) return "GetSystemMetrics unavailable"
                        if (!(apis & 4)) return "GetForegroundWindow unavailable"
                        if (!(apis & 8)) return "WindowFromPoint unavailable"
                        if (!(apis & 16)) return "GetWindowThreadProcessId unavailable"
                        if (!(apis & 32)) return "GetAsyncKeyState unavailable"
                        if (!route) return "No GUI thread route"
                    }
                    if (plane.preflightReason === 3) return "Reported size  " + sizeRead
                    return plane.probeDetail(plane.preflightReason, checks)
                }
                function outcome() {
                    if (tests.traceResult)
                        return plane.dragStatus() + " · " + plane.abCeSent + "/21 positions · QML moves " + plane.qmlMoves
                    if (tests.naverResult)
                        return plane.dragStatus() + "   ·   Positions " + plane.abCeSent + " / 21   ·   Qt moves " + plane.abCeMove
                    if (tests.localResult)
                        return "A · Qt   " + plane.abStatus(plane.abQtStatus) + "     B · Local   " + tests.localStatus
                    if (tests.panelResult) {
                        var b = plane.abCeStatus === 0 ? "Not run" : plane.abCeStatus >= 4 ? "Stopped"
                              : plane.abCeForwarded ? "Forward called" : plane.abPanelContacts ? "Contact only" : "No contact"
                        return "A · Qt   " + plane.abStatus(plane.abQtStatus) + "     B · DiPO   " + b
                    }
                    if (tests.abResult)
                        return "A · Qt   " + plane.abStatus(plane.abQtStatus) + "      B · CE   " + plane.abStatus(plane.abCeStatus)
                    if (plane.resultProbeMode === 4)
                        return "Qt presses  " + plane.resultProbeDown + "     Releases  " + plane.resultProbeRelease
                    if (plane.resultProbeMode === 3) return "Read-only · No automatic input"
                    if (plane.resultProbeMode === 1) return "Manual reference · No automatic input"
                    if (!known) return "Earlier format · Attempt count unknown"
                    if (!plane.resultProbeAttempts) return "No input attempted"
                    if (plane.resultProbeUpAttempts && !plane.resultProbeUp) return "OS rejected release"
                    if (fullDrag)
                        return plane.resultProbeRejected ? "OS accepted drag after release retry" : "OS accepted the full drag"
                    // A release retry alone is not a rejected DOWN or MOVE.
                    if (plane.resultProbeRejected > plane.resultProbeUpAttempts - plane.resultProbeUp)
                        return plane.resultProbeSent ? "OS rejected part of the drag" : "OS rejected first input"
                    return "Partial drag · OS accepted " + plane.resultProbeSent + " calls"
                }
                Text {
                    objectName: "probeResult"
                    x: 20; y: 10; font.pixelSize: 26; font.bold: true
                    color: tests.planning ? (probeSummary.abSetup || probeSummary.visitSetup || plane.preflightReason === 0 ? "#91efb3" : "#ffbe55")
                                          : tests.naverResult ? (plane.abCeStatus !== 3 || plane.resultProbeState >= 5 ? "#ffbe55" : T.text)
                                          : tests.panelResult && !plane.abCeForwarded ? "#ffbe55"
                                          : tests.abResult && (plane.abQtStatus !== 3 || plane.abCeStatus !== 3) ? "#ffbe55"
                                          : plane.resultProbeState >= 5 ? "#ffbe55" : T.text
                    text: probeSummary.abSetup ? "NAVER Map  ·  One automatic drag"
                          : probeSummary.visitSetup ? "Five swipes  ·  One QR set"
                          : tests.planning ? "Read-only checks"
                          : (tests.localResult ? "Qt + Local" : tests.panelResult ? "Qt + DiPO" :
                             tests.abResult && !tests.naverResult ? "A/B test" : plane.probeName(plane.resultProbeMode)) +
                            "  ·  " + plane.probeStatus(plane.resultProbeState) +
                            (plane.resultProbeReason ? "  (" + plane.resultProbeReason + ")" : "")
                }
                Text {
                    objectName: "probeOutcome"
                    x: 20; y: 53; font.pixelSize: tests.abResult ? 21 : 22; color: probeSummary.abSetup ? "#ffbe55" : T.text
                    text: probeSummary.abSetup ? "Keep the center clear of buttons and popups."
                          : probeSummary.visitSetup ? "Follow the cues  ·  No automatic input"
                          : tests.planning ? probeSummary.issue() : probeSummary.outcome()
                }
                Rectangle {
                    objectName: "probeInfo"
                    visible: tests.planning ? !probeSummary.abSetup : !tests.details && (tests.abResult || probeSummary.known)
                    anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter
                    width: 152; height: 76; radius: 14
                    color: showChecks.pressed ? T.primaryDown : "#322959"
                    border.color: "#a998ff"; border.width: 2
                    Text { anchors.centerIn: parent; text: tests.details ? "Refresh" : "Details"; color: T.text; font.pixelSize: 26 }
                    MouseArea {
                        id: showChecks
                        anchors.fill: parent
                        onClicked: {
                            tests.parked = false
                            if (tests.details) tests.preflight()
                            else {
                                tests.detailPage = pathView.available ? 2
                                    : (tests.planning ? tests.probeChoice : plane.resultProbeMode) === 3 ? 1 : 0
                                tests.details = true
                            }
                        }
                    }
                }
            }
            // CP31 adds observations to the same one-shot NAVER test. Its
            // detail tabs only read the saved record and never start a test.
            Text {
                visible: traceView.visible
                anchors.right: back.left; anchors.rightMargin: 22; anchors.verticalCenter: back.verticalCenter
                font.pixelSize: 22; color: T.text2; text: "CP31"
            }
            Item {
                id: traceView
                objectName: "probeTrace"
                visible: tests.details && tests.traceResult
                anchors.fill: parent
                property int tab: 0
                onVisibleChanged: if (!visible) tab = 0
                function has(bit) { return (plane.diagFlags & bit) !== 0 }
                function api(bit) { return has(bit) ? "Available" : "Missing" }
                function reading(valid, value) { return valid ? String(value) : "—" }
                function contactCount() { return reading(plane.readOk || plane.abPanelContacts, plane.abPanelContacts) }
                property bool attempted: plane.abTouchDown || plane.abCeSent
                property bool cursorPair: has(16) && has(32)
                property bool keyDuring: plane.keySamples > (has(1024) ? 1 : 0) + (has(2048) ? 1 : 0)
                function rows(right) {
                    if (tab === 0) {
                        if (right) return [
                            ["QML presses", plane.abCeDown], ["QML moves", plane.qmlMoves],
                            ["QML releases", plane.abCeRelease], ["QML cancels", plane.abCeCancel],
                            ["DiPO contacts", contactCount()], ["Forward calls", plane.abCeForwarded]]
                        return [
                            ["mouse_event", plane.abTouchReady ? "Available" : "Missing"],
                            ["Status", plane.dragStatus()], ["Press", plane.abTouchDown ? "Yes" : "No"],
                            ["Positions", plane.abCeSent + " / 21"], ["Release", plane.abCeUp ? "Yes" : "No"]]
                    }
                    if (tab === 1) {
                        if (right) return [
                            ["Button API", api(8)], ["Samples", reading(has(8), plane.keySamples)],
                            ["Down samples", reading(plane.keySamples, plane.keyDowns)],
                            ["Before drag", reading(has(1024), has(64) ? "Down" : "Up")],
                            ["Down during drag", reading(keyDuring, has(128) ? "Yes" : "No")],
                            ["After drag", reading(has(2048), has(256) ? "Down" : "Up")]]
                        return [
                            ["Cursor API", api(4)], ["Valid samples", reading(has(4), plane.cursorSamples)],
                            ["Changes", reading(plane.cursorSamples > 1, plane.cursorChanges)],
                            ["Before drag", reading(has(16), "Valid")], ["After drag", reading(has(32), "Valid")],
                            ["End vs. start", reading(cursorPair, has(512) ? "Different" : "Same")]]
                    }
                    if (tab === 2) {
                        if (right) return [
                            ["Presses", plane.abCeDown], ["Moves while pressed", plane.qmlMoves],
                            ["Releases", plane.abCeRelease], ["Cancels", plane.abCeCancel]]
                        return [
                            ["Presses", reading(has(1), plane.winDown)], ["All moves", reading(has(1), plane.winMove)],
                            ["Releases", reading(has(1), plane.winUp)], ["Cancels", reading(has(1), plane.winCancel)],
                            ["Moves while pressed", reading(has(1), plane.abCeMove)], ["Window filter", api(1)]]
                    }
                    if (right) return [
                        ["Valid during drag", reading(attempted, has(4096) ? "Yes" : "No")],
                        ["Contacts", contactCount()], ["Forward calls", plane.abCeForwarded],
                        ["Zero returns", reading(plane.abCeForwarded, plane.abPanelZero)],
                        ["Nonzero returns", reading(plane.abCeForwarded, plane.abPanelNonzero)]]
                    return [
                        ["Interface ready", has(2) ? "Seen" : "Not seen"], ["Attempts", plane.readAttempts],
                        ["Successful", plane.readOk], ["Failed", plane.readFail],
                        ["Busy", plane.readBusy], ["Skipped", plane.readSkip]]
                }
                function verdict() {
                    if (tab === 1) {
                        if (!plane.cursorSamples && !plane.keySamples) return "No cursor or button samples available."
                        if (!cursorPair) return "No before-and-after cursor comparison."
                        return has(512) ? "The cursor ended at a different position." : "The cursor ended where it started."
                    }
                    if (tab === 2) {
                        if (!has(1)) return "Qt window filter unavailable."
                        if (!plane.winDown) return plane.abCeDown ? "Only QML recorded a press." : "Neither Qt nor QML recorded a press."
                        return plane.abCeDown ? "Qt and QML both recorded presses." : "Qt recorded a press. QML recorded none."
                    }
                    if (tab === 3) {
                        if (!plane.readAttempts) return has(2) ? "DiPO was ready. No reads attempted." : "DiPO never reported ready."
                        if (!plane.readOk) return "No successful DiPO reads."
                        if (plane.abCeForwarded) return "DiPO forwarding calls recorded."
                        if (plane.abPanelContacts) return "DiPO contact recorded. No forward calls."
                        if (attempted && !has(4096)) return "No successful reads during the drag."
                        return "Successful reads. No contact observed."
                    }
                    if (!attempted) return "No press requested."
                    if (!plane.abCeUp) return "No release request recorded."
                    if (plane.abCeCancel) return "QML recorded a cancelled contact."
                    return plane.abCeDown ? "QML recorded a press." : "QML recorded no press."
                }
                Row {
                    y: 206; spacing: 8
                    Repeater {
                        model: traceView.visible ? 4 : 0
                        Rectangle {
                            objectName: "traceTab" + index
                            width: 163; height: 66; radius: 12
                            property bool selected: traceView.tab === index
                            color: chooseTab.pressed ? T.primaryDown : selected ? "#322959" : "#26262b"
                            border.width: selected ? 2 : 0; border.color: "#a998ff"
                            Text {
                                anchors.centerIn: parent; font.pixelSize: 22; font.bold: parent.selected
                                color: T.text; text: ["Overview", "Windows CE", "Qt / QML", "DiPO"][index]
                            }
                            MouseArea { id: chooseTab; anchors.fill: parent; onClicked: traceView.tab = index }
                        }
                    }
                }
                Repeater {
                    model: traceView.visible ? 2 : 0
                    Item {
                        id: traceColumn
                        property bool rightSide: index === 1
                        property var readings: traceView.rows(rightSide)
                        x: index * 344; y: 296; width: 332
                        Text {
                            x: 10; font.pixelSize: 24; font.bold: true
                            color: traceColumn.rightSide ? "#d0c6ff" : "#91efb3"
                            text: traceColumn.rightSide ? ["Observed", "Left button", "QML map", "Contact and calls"][traceView.tab]
                                                       : ["Requested", "Cursor", "Qt window", "DiPO reads"][traceView.tab]
                        }
                        Repeater {
                            model: traceColumn.readings.length
                            Rectangle {
                                y: 46 + index * 50; width: parent.width; height: 50
                                color: index % 2 ? "transparent" : "#222227"
                                Text {
                                    x: 10; anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 21; color: T.text
                                    text: traceColumn.readings[index][0]
                                }
                                Text {
                                    objectName: (traceColumn.rightSide ? "traceRight" : "traceLeft") + index
                                    anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter
                                    font.pixelSize: 21; font.bold: true; color: text === "—" ? T.text2 : T.text
                                    text: traceColumn.readings[index][1]
                                }
                            }
                        }
                    }
                }
                Rectangle { y: 658; width: parent.width; height: 1; color: "#39393e" }
                Text {
                    objectName: "traceVerdict"
                    x: 10; y: 677; font.pixelSize: 24; font.bold: true; color: "#ffbe55"
                    text: traceView.verdict()
                }
                Text {
                    x: 10; y: 730; font.pixelSize: 21; color: T.text2; lineHeight: 1.2
                    text: ["21 positions include the start and 20 moves.\nCheck NAVER Map visually to confirm movement.",
                           "A dash means no reading. Changes compare consecutive\nvalid cursor samples. No coordinates are saved.",
                           "Qt counts touch and mouse events before QML, including\nrepeats and moves without a press. A dash means no reading.",
                           "Idle reads count as successful. Skips are not attempts.\nForward calls do not confirm delivery to the phone."][traceView.tab]
                }
            }
            // CP30 records requests separately from Qt and DiPO observations.
            Item {
                id: naverView
                objectName: "probeNaverDetails"
                visible: tests.details && tests.naverResult && !tests.traceResult
                anchors.fill: parent
                Repeater {
                    model: naverView.visible ? 2 : 0
                    Item {
                        id: results
                        property bool observed: index === 1
                        x: index * 344; y: 218; width: 332
                        Text {
                            x: 10; font.pixelSize: 25; font.bold: true
                            color: results.observed ? "#d0c6ff" : "#91efb3"
                            text: results.observed ? "Observed" : "Requested"
                        }
                        Repeater {
                            model: results.observed ? 7 : 5
                            Rectangle {
                                y: 52 + index * 55; width: parent.width; height: 55
                                color: index % 2 ? "transparent" : "#222227"
                                Text {
                                    x: 10; anchors.verticalCenter: parent.verticalCenter
                                    font.pixelSize: 21; color: T.text
                                    text: results.observed ? ["Qt presses", "Qt moves", "Qt releases", "DiPO contacts",
                                                              "Forward calls", "Zero returns", "Nonzero returns"][index]
                                         : ["mouse_event", "Status", "Press", "Positions", "Release"][index]
                                }
                                Text {
                                    objectName: (results.observed ? "probeObserved" : "probeRequested") + index
                                    anchors.right: parent.right; anchors.rightMargin: 10
                                    anchors.verticalCenter: parent.verticalCenter
                                    font.pixelSize: 21; font.bold: true; color: T.text
                                    text: results.observed ? [plane.abCeDown, plane.abCeMove, plane.abCeRelease,
                                                              plane.abPanelContacts, plane.abCeForwarded, plane.abPanelZero,
                                                              plane.abPanelNonzero][index]
                                         : [plane.abTouchReady ? "Available" : "Missing", plane.dragStatus(),
                                            plane.abTouchDown ? "Yes" : "No", plane.abCeSent + " / 21",
                                            plane.abCeUp ? "Yes" : "No"][index]
                                }
                            }
                        }
                    }
                }
                Text {
                    x: 10; y: 568; font.pixelSize: 21; color: T.text2
                    text: "21 positions include the\nstart and 20 moves."
                }
                Rectangle { y: 685; width: parent.width; height: 1; color: "#39393e" }
                Text {
                    x: 10; y: 710; color: T.text; font.pixelSize: 22
                    text: "Qt and DiPO counts show what CarPlay Full observed."
                }
                Text {
                    x: 10; y: 765; color: "#ffbe55"; font.pixelSize: 22
                    text: "Only a visual check can confirm map movement."
                }
            }
            // CP28 and the first CP29 records only checked one constructor.
            Item {
                id: panelView
                objectName: "probePanelDetails"
                visible: tests.details && tests.apiResult
                anchors.fill: parent
                property bool ctorResult: tests.localResult && (plane.abQtCtors & 512) !== 0
                function apiLabel(i) {
                    if (ctorResult && i === 5) return "Any mouse ctor"
                    return ["Qt5Core.dll", "Qt5Gui.dll", "Qt5Quick.dll", "QQuickItem.x (dbl)", "QQuickItem.x (float)",
                            "QMouseEvent ctor", "QMouseEvent dtor", "sendEvent", "notifyInternal"][i]
                }
                function panelLabel(i) {
                    if (tests.localResult)
                        return ["Status", "Press + moves", "Presses", "Moves", "Releases", "Cancels",
                                "Moved", "Release accepted", "Destination"][i]
                    return ["IPILib.dll", "GetInstance", "Initialize", "NotifyTouchEvent", "Interface ready",
                            "Buffer read", "Swipe detected", "Rightward", "Qt presses withheld"][i]
                }
                function value(panel, i) {
                    if (panel && tests.localResult)
                        return [tests.localStatus, plane.abCeSent + " / 21", String(plane.abCeDown), String(plane.abCeMove),
                                String(plane.abCeRelease), String(plane.abLocalCancel), plane.abLocalPixels + " px",
                                plane.abCeUp ? "Yes" : plane.abCeSent ? "No" : "—", "App only"][i]
                    var flags = panel ? plane.abPanelFlags : plane.abQtMask
                    if (panel && i === 8) return String(plane.abWithheld)
                    if (panel && i >= 4) return flags & (1 << i) ? "Yes" : "No"
                    if (!panel && (i === 3 || i === 4) && !(flags & 4)) return "—"
                    if (!panel && (i === 5 || i === 6) && !(flags & 2)) return "—"
                    if (!panel && i >= 7 && !(flags & 1)) return "—"
                    if (panel && i > 0 && !(flags & 1)) return "—"
                    return flags & (1 << i) ? "Found" : "Missing"
                }
                Repeater {
                    model: 2
                    Item {
                        id: panelColumn
                        property bool panel: index === 1
                        width: 332; height: 374; x: index * 344; y: 202
                        Text {
                            x: 10; font.pixelSize: 22; font.bold: true
                            color: panelColumn.panel ? "#d0c6ff" : "#91efb3"
                            text: !panelColumn.panel ? "A · Qt APIs" : tests.localResult ? "B · Local drag" : "B · DiPO panel"
                        }
                        Repeater {
                            model: 9
                            Rectangle {
                                width: parent.width; height: 37; y: 38 + index * 37
                                color: index % 2 ? "transparent" : "#222227"
                                Text {
                                    x: 10; anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 21; color: T.text
                                    text: panelColumn.panel ? panelView.panelLabel(index) : panelView.apiLabel(index)
                                }
                                Text {
                                    objectName: (!panelColumn.panel ? "probeQtApi" : tests.localResult ? "probeLocalValue" : "probePanelApi") + index
                                    anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter
                                    font.pixelSize: 20; font.bold: true
                                    text: panelView.value(panelColumn.panel, index)
                                    color: panelColumn.panel && tests.localResult ?
                                           (index === 8 ? "#d0c6ff" : index === 0 || index === 7 ?
                                            (plane.abCeStatus === 3 ? "#91efb3" : "#ffbe55") : T.text)
                                         : text === "Found" || text === "Yes" ? "#91efb3" : text === "—" ? T.text2
                                         : !panelColumn.panel && (((index === 3 || index === 4) && (plane.abQtMask & 24)) ||
                                           (index >= 7 && (plane.abQtMask & 384))) ? T.text2
                                         : panelColumn.panel && index === 8 ? T.text : "#ffbe55"
                                }
                            }
                        }
                    }
                }
                Rectangle { y: 583; width: parent.width; height: 1; color: "#39393e" }
                Item {
                    id: ctors
                    objectName: "probeQtCtors"
                    visible: panelView.ctorResult
                    x: 10; y: 588; width: parent.width - 20; height: 96
                    property int choice: (plane.abQtCtors >> 6) & 7
                    function points(i) { return ["1 point", "2 points", "3 points"][i % 3] }
                    Text {
                        text: "A · QMouseEvent constructors"
                        font.pixelSize: 21; font.bold: true; color: "#91efb3"
                    }
                    Text {
                        objectName: "probeQtCtorChoice"
                        anchors.right: parent.right; font.pixelSize: 21; color: T.text
                        // Selection is independent of the other APIs and actual event delivery.
                        text: "Selected    " + (!ctors.choice ? "None" : ctors.choice > 6 ? "Unknown" :
                              (ctors.choice <= 3 ? "QFlags" : "uint") + " · " + ctors.points(ctors.choice - 1))
                    }
                    Repeater {
                        model: 2
                        Text {
                            objectName: "probeQtCtorType" + index
                            y: 32 + index * 32; font.pixelSize: 20; color: T.text
                            text: index ? "uint" : "QFlags"
                        }
                    }
                    Repeater {
                        model: 6
                        Item {
                            x: 92 + (index % 3) * 192; y: 32 + Math.floor(index / 3) * 32
                            Text { text: ctors.points(index); font.pixelSize: 20; color: T.text2 }
                            Text {
                                objectName: "probeQtCtor" + index
                                x: 88; font.pixelSize: 20; font.bold: true
                                text: !(plane.abQtMask & 2) ? "—" : plane.abQtCtors & (1 << index) ? "Found" : "Missing"
                                color: text === "Found" ? "#91efb3" : text === "—" || ctors.choice ? T.text2 : "#ffbe55"
                            }
                        }
                    }
                }
                Repeater {
                    model: panelView.ctorResult ? 2 : 4
                    Text {
                        objectName: "probePanelLine" + index
                        x: 10; y: panelView.ctorResult ? 686 + index * 32 : 593 + index * 36
                        font.pixelSize: 21; color: T.text
                        text: ["A · Qt presses / moves / releases     " + plane.abQtDown + " / " + plane.abQtMove + " / " + plane.abQtRelease,
                               "A · DiPO contacts  " + plane.abQtContacts + "     Forward calls  " + plane.abQtForwarded,
                               (tests.localResult ? "B · Local" : "B · Qt") + " presses / moves / releases     " + plane.abCeDown + " / " + plane.abCeMove + " / " + plane.abCeRelease,
                               tests.localResult ? "B moves the slider only. No input goes to the phone." :
                               "B · Forward calls  " + plane.abCeForwarded + "     Zero  " + plane.abPanelZero + "     Nonzero  " + plane.abPanelNonzero][index]
                    }
                }
                Text {
                    x: 10; y: 747; color: T.text2; font.pixelSize: 20
                    text: "Qt needs one x type and sendEvent or notifyInternal."
                }
                Text {
                    x: 10; y: 781; color: "#ffbe55"; font.pixelSize: 20
                    text: tests.localResult ? "Only A tests the map. Check map movement visually."
                                            : "Check the map visually. B uses the physical screen."
                }
            }
            // The saved CP26/27 steps have independent event counts. A skipped
            // drag has no Qt observations to compare with a real zero.
            Item {
                id: abView
                objectName: "probeABDetails"
                visible: tests.details && tests.abResult && !tests.apiResult && !tests.naverResult
                anchors.fill: parent
                function value(ce, row) {
                    var status = ce ? plane.abCeStatus : plane.abQtStatus
                    if (row === 0)
                        return ["Not run", "Hover only", "Partial drag", "Events sent", "Missing API",
                                "No target", "No hover match", "Rejected", "Interrupted",
                                "Release failed", "No Qt press"][status] || "Unknown"
                    if (!status) return "—"
                    var sent = ce ? plane.abCeSent : plane.abQtSent
                    if (row === 1) {
                        if (ce && plane.abCeHover) return plane.abCeHover === 1 ? "1 hover call" : "2 hover calls"
                        return sent ? "Direct" : "—"
                    }
                    var up = ce ? plane.abCeUp : plane.abQtUp
                    if (row === 2) return sent ? sent + " / 21" : "—"
                    if (row === 3) return up ? "Yes" : sent || status === 9 ? "No" : "—"
                    var count = row === 4 ? (ce ? plane.abCeDown : plane.abQtDown)
                              : row === 5 ? (ce ? plane.abCeMove : plane.abQtMove)
                              : row === 6 ? (ce ? plane.abCeRelease : plane.abQtRelease)
                              : (ce ? plane.abCeForwarded : plane.abQtForwarded)
                    return sent || count ? String(count) : "—"
                }
                Text {
                    x: 14; y: 210; color: T.text2; font.pixelSize: 22; font.bold: true
                    text: "Recorded events"
                }
                Repeater {
                    model: 2
                    Text {
                        x: 266 + index * 204 + (204 - width) / 2; y: 210
                        color: index ? "#c1b3ff" : "#91efb3"; font.pixelSize: 22; font.bold: true
                        text: index ? "B · CE right" : "A · Qt left"
                    }
                }
                Repeater {
                    model: 8
                    Rectangle {
                        id: abRow
                        property int field: index
                        y: 250 + index * 51; width: parent.width; height: 51
                        color: index % 2 ? "transparent" : "#222227"
                        Text {
                            x: 14; anchors.verticalCenter: parent.verticalCenter; color: T.text; font.pixelSize: 22
                            text: ["Input status", "Before press", "Press + move calls", "Release accepted",
                                   "Qt presses", "Qt moves", "Qt releases", "DiPO forward calls"][abRow.field]
                        }
                        Repeater {
                            model: 2
                            Text {
                                objectName: (index ? "probeABCe" : "probeABQt") + abRow.field
                                x: 266 + index * 204 + (204 - width) / 2; anchors.verticalCenter: parent.verticalCenter
                                text: abView.value(index, abRow.field)
                                font.pixelSize: abRow.field ? 23 : 21
                                color: !abRow.field && (index ? plane.abCeStatus : plane.abQtStatus) !== 3 ? "#ffbe55"
                                       : text === "—" ? T.text2 : T.text
                            }
                        }
                    }
                }
                Text {
                    x: 14; y: 678; color: T.text; font.pixelSize: 21
                    text: "A uses the Qt mouse. B uses Windows CE SendInput."
                }
                Text {
                    x: 14; y: 721; color: T.text2; font.pixelSize: 21
                    text: "Direct means no hover check. A dash means no reading."
                }
                Text {
                    x: 14; y: 764; color: "#ffbe55"; font.pixelSize: 21
                    text: "Only a visual check can confirm map movement."
                }
            }
            Item {
                id: checksView
                objectName: "probeChecks"
                visible: tests.details && !tests.abResult && !displayView.visible && !pathView.visible
                anchors.fill: parent
                // Row index is the bit position in the native API mask. The
                // checks mask contains outcomes, not raw thread/window handles.
                property int flags: probeSummary.checks
                function observation(row) {
                    if (!probeSummary.known) return "Unknown"
                    // Screen check resamples while the map is open. Its
                    // independent reads do not set the automatic input guards.
                    var diagnostic = plane.resultProbeMode === 3 || plane.resultProbeMode === 4
                    if (!tests.planning && diagnostic && row === 1)
                        return displayView.reading(displayView.live, 0)
                    if (row === 1) return probeSummary.sizeRead
                    if (!(probeSummary.apis & (1 << row))) return "—"
                    if (row === 0) return tests.planning || !plane.resultProbeAttempts ? "Not used" : plane.resultProbeAttempts + " calls"
                    if (row <= 5) {
                        if (tests.planning) return row === 4 && probeSummary.route === 3 ? "GUI ID read" : "At start"
                        if (row === 5) return "—"
                        if (diagnostic) return displayView.target(row === 2 ? 0 : row === 3 ? 2 : 1)
                        if (!(flags & 512)) return "Not checked"
                        if (row === 2) return flags & 32 ? "Window found" : "No window"
                        if (row === 3) return flags & 128 ? "Path matched" : "Unverified"
                        return flags & 64 ? "Owner matched" : "Unverified"
                    }
                    if (row === 6 || row === 7) return flags & (row === 6 ? 1 : 2) ? "ID read" : "No ID"
                    if (row === 8) return flags & 4 ? "Valid" : "No window"
                    return "—"
                }
                Row {
                    y: 205; x: 14
                    Repeater {
                        model: 3
                        Text {
                            width: [337, 130, 180][index]
                            text: ["Input and display", "Support", "Observation"][index]
                            font.pixelSize: 21; font.bold: true; color: T.text2
                        }
                    }
                }
                Repeater {
                    model: 10
                    Rectangle {
                        visible: index !== 0 || (!tests.planning && plane.resultProbeMode === 2)
                        y: 241 + index * 35; width: parent.width; height: 35
                        color: index % 2 ? "transparent" : "#222227"
                        property bool present: (probeSummary.apis & (1 << index)) !== 0
                        Text {
                            x: 14; anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 21; color: T.text
                            text: ["SendInput", "GetSystemMetrics", "GetForegroundWindow", "WindowFromPoint",
                                   "GetWindowThreadProcessId", "GetAsyncKeyState", "GetCurrentThreadId",
                                   "QThread::currentThreadId", "QWindow::winId", "Qt move filter"][index]
                        }
                        Text {
                            objectName: "probeApi" + index
                            x: 351; anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 20
                            text: !probeSummary.known ? "Unknown" : index === 9 ? (parent.present ? "Installed" : "Off")
                                  : parent.present ? "Found" : "Missing"
                            color: !probeSummary.known ? T.text2 : parent.present ? "#91efb3" : "#ffbe55"
                        }
                        Text {
                            objectName: "probeCheck" + index
                            x: 481; anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 20
                            text: checksView.observation(index)
                            color: index === 1 && text !== "768 × 1024" ? "#ffbe55" : T.text
                        }
                    }
                }
                Text {
                    objectName: "probeRoute"
                    y: 600; x: 14; font.pixelSize: 22; font.bold: true; color: T.text
                    text: "GUI route    " + probeSummary.routeName
                }
                Text {
                    objectName: "probeIdentity"
                    y: 637; x: 14; font.pixelSize: 21
                    text: "CE / Qt IDs    " + (!probeSummary.known ? "Unknown" : checksView.flags & 256 ? "Conflict"
                          : (checksView.flags & 3) === 3 ? "Agree" : "Unverified")
                    color: probeSummary.known && (checksView.flags & 256) ? "#ffbe55" : T.text2
                }
                Text {
                    objectName: "probeSync"
                    y: 637; x: 351; font.pixelSize: 21; color: T.text2
                    text: "GUI sync    " + (!probeSummary.known ? "Unknown" : checksView.flags & 8 ? "Seen"
                          : tests.planning ? "Pending" : "Not seen")
                }
                Rectangle { y: 681; width: parent.width; height: 1; color: "#39393e" }
                Text {
                    objectName: "probeAdvice"
                    x: 14; y: 699; color: T.text; font.pixelSize: 21
                    text: tests.planning ? "Read-only check. No touch input sent." : probeSummary.resultMessage
                }
                Text {
                    objectName: "probeCounts"
                    x: 14; y: 739; color: T.text; font.pixelSize: 21
                    text: tests.planning ? "Foreground, owner and path need a live map."
                          : plane.resultProbeMode === 4 ? "DiPO contacts  " + plane.resultProbeContacts + "     Forward calls  " + plane.resultProbeForwarded
                          : "Calls  " + plane.resultProbeAttempts + "      OS accepted  " + plane.resultProbeSent +
                            "      Rejected  " + plane.resultProbeRejected
                }
                Text {
                    objectName: "probeRelease"
                    x: 14; y: 779; font.pixelSize: 21
                    color: !tests.planning && plane.resultProbeUpAttempts > 0 && !plane.resultProbeUp ? "#ffbe55" : T.text2
                    text: tests.planning ? "Stay parked. Keep the map clear of buttons and popups."
                          : plane.resultProbeMode === 4 ? "Nonzero returns  " + plane.resultProbeNonzero + "     No automatic input"
                          : "Release    " + (!plane.resultProbeUpAttempts ? "Not attempted"
                            : (plane.resultProbeUp ? "Accepted" : "Rejected") + "    ·    Calls  " + plane.resultProbeUpAttempts)
                }
            }
            Item {
                id: displayView
                objectName: "probeDisplay"
                anchors.fill: parent
                visible: tests.details && tests.detailPage === 1 && available
                property var before: (tests.planning ? plane.preflightDisplay : plane.resultBeforeDisplay).split(",")
                property var live: (tests.planning ? "" : plane.resultLiveDisplay).split(",")
                property bool available: !tests.abResult && (before.length === 24 || live.length === 24)
                property int flags: live.length === 24 ? Number(live[21]) : 0
                function reading(data, source) {
                    if (data.length !== 24) return "—"
                    if (!(data[0] & (1 << source))) return "Unavailable"
                    if (!(data[0] & (64 << source))) return "No reading"
                    var i = source < 2 ? 1 + 2 * source : 7 + 4 * (source - 2)
                    // CP23 stores signed rectangle origins with a 32768 bias.
                    return data[i] + " × " + data[i + 1] +
                           (source < 2 ? "" : "\n(" + (data[i - 2] - 32768) + ", " + (data[i - 1] - 32768) + ")")
                }
                function target(row) {
                    if (!row) {
                        if (!(flags & 1) || !(plane.resultProbeChecks & 4)) return "Unknown"
                        return flags & 2 ? "Match" : "Mismatch"
                    }
                    if (row === 1) return !(flags & 4) ? "Unknown" : flags & 8 ? "Match" : "Mismatch"
                    return flags & 16 ? live[22] + " / 21" : "Unknown"
                }
                Row {
                    x: 14; y: 205
                    Repeater {
                        model: 3
                        Text {
                            width: index ? 212 : 224
                            text: ["Source", "Unplugged", "Live"][index]
                            color: T.text2; font.pixelSize: 21; font.bold: true
                        }
                    }
                }
                Repeater {
                    model: 6
                    Rectangle {
                        id: displayRow
                        property int source: index
                        y: 241 + index * 64; width: parent.width; height: 64
                        color: index % 2 ? "transparent" : "#222227"
                        Text {
                            x: 14; anchors.verticalCenter: parent.verticalCenter
                            text: ["System metrics", "Device caps", "Window rect", "Qt window", "SysUI area", "GL viewport"][index]
                            color: T.text; font.pixelSize: 22
                        }
                        Repeater {
                            model: 2
                            Text {
                                objectName: (index ? "probeLive" : "probeBefore") + displayRow.source
                                x: 238 + index * 212; anchors.verticalCenter: parent.verticalCenter
                                property var dataSet: index ? displayView.live : displayView.before
                                text: displayView.reading(dataSet, displayRow.source)
                                color: !(dataSet[0] & (64 << displayRow.source)) ? T.text2
                                     : !displayRow.source && text !== "768 × 1024" ? "#ffbe55" : T.text
                                font.pixelSize: 21
                            }
                        }
                    }
                }
                Rectangle { y: 630; width: parent.width; height: 1; color: "#39393e" }
                Text {
                    x: 14; y: 643; color: T.text2; font.pixelSize: 20
                    text: displayView.live.length !== 24 ? "Width × height in pixels. Origins are shown as (x, y)."
                          : "Width × height  ·  (x, y)  ·  Live reading at " + tests.time(Number(displayView.live[23]))
                }
                Text {
                    visible: tests.planning
                    x: 14; y: 690; color: T.text; font.pixelSize: 22
                    text: "Arm Screen check to compare readings on a live map.\nNo automatic touch input is needed."
                }
                Row {
                    visible: !tests.planning
                    x: 14; y: 684
                    Repeater {
                        model: 3
                        Item {
                            width: 216; height: 70
                            Text { text: ["Foreground", "GUI owner", "Path matches"][index]; color: T.text2; font.pixelSize: 21 }
                            Text {
                                objectName: "probeTarget" + index
                                y: 31; text: displayView.target(index); font.pixelSize: 23; font.bold: true
                                color: text === "Unknown" ? T.text2 : text === "Mismatch" ||
                                       (index === 2 && !(displayView.flags & 32)) ? "#ffbe55" : T.text
                            }
                        }
                    }
                }
                Text {
                    x: 14; y: 775; color: "#ffbe55"; font.pixelSize: 21
                    text: "Display readings alone cannot verify touch coordinates."
                }
            }
            // CP24 contains window classes only. Neither the comparison nor a
            // successful round trip changes the automatic input checks.
            Item {
                id: pathView
                objectName: "probePath"
                anchors.fill: parent
                visible: tests.details && tests.detailPage === 2 && available
                property var dataSet: plane.resultPath.split(",")
                property bool available: !tests.planning && dataSet.length === 24 &&
                                         (plane.resultProbeMode === 1 || plane.resultProbeMode === 3 || plane.resultProbeMode === 4)
                property int flags: Number(dataSet[0])
                property int converted: {
                    var count = 0
                    if (available) for (var i = 11; i <= 16; ++i) count += Number(dataSet[i])
                    return count
                }
                function geometry(index) {
                    if (index === 0) return flags & 16 ? dataSet[1] + " × " + dataSet[2] : flags & 1 ? "No reading" : "No API"
                    if (index === 1) return flags & 32 ? "(" + (dataSet[3] - 32768) + ", " + (dataSet[4] - 32768) + ")"
                                                       : flags & 2 ? "No reading" : "No API"
                    return flags & 256 ? dataSet[17] + " / " + converted : flags & 4 ? "Not checked" : "No API"
                }
                function hits(kind, mapped) {
                    var total = mapped ? converted : (flags & 64 ? 21 : 0)
                    if (!total) return "—"
                    if ((kind === 3 || kind === 4) && !(flags & 8)) return "No IsChild"
                    if ((kind === 4 || kind === 5) && !(plane.resultProbeApis & 16)) return "No thread ID"
                    return dataSet[(mapped ? 10 : 4) + kind] + " / " + total
                }
                function point(row, column) {
                    var offset = 18 + 3 * row, state = Number(dataSet[offset])
                    if (!(state & 1)) return "No data"
                    if (column && !(state & 2)) return flags & 2 ? "Failed" : "No API"
                    if (column < 2)
                        return ["No lookup", "None", "Main", "Child", "Same GUI", "Other thread", "Unknown"][dataSet[offset + 1 + column]]
                    if (!(state & 4)) return flags & 4 ? "Failed" : "No API"
                    return state & 8 ? "Exact" : "Changed"
                }
                function verdict() {
                    if (!(flags & 64)) return "Raw window lookup unavailable."
                    if (!(flags & 2)) return "ClientToScreen unavailable."
                    if (!(flags & 128)) return "Only " + converted + " of 21 points converted and checked."
                    var raw = Number(dataSet[6]), mapped = Number(dataSet[12])
                    if (raw === 21 && mapped === 21) return "Both paths hit the main window at all 21 points."
                    if (mapped === 21) return "Only the converted path hits the main window 21/21."
                    if (raw === 21) return "Only the raw path hits the main window 21/21."
                    if (!raw && !mapped) return "Neither path hits the main window."
                    return "Both paths miss the main window at some points."
                }
                function guard() {
                    return "Setup  " + displayView.reading(displayView.before, 0) +
                           "     Live  " + displayView.reading(displayView.live, 0)
                }
                Row {
                    x: 14; y: 202
                    Repeater {
                        model: 3
                        Item {
                            width: 216; height: 68
                            Text { text: ["Client size", "Screen origin", "Exact round trips"][index]; font.pixelSize: 21; color: T.text2 }
                            Text {
                                objectName: "probeGeometry" + index
                                y: 28; text: pathView.geometry(index)
                                font.pixelSize: 23; font.bold: true; color: T.text
                            }
                        }
                    }
                }
                Row {
                    x: 14; y: 276
                    Repeater {
                        model: 3
                        Text {
                            objectName: "probePathHeading" + index
                            width: 216
                            text: index ? (index === 1 ? "Raw" : "Converted") : "Window hit" +
                                  (displayView.live.length === 24 ? " · " + tests.time(Number(displayView.live[23])) : "")
                            font.pixelSize: 21; font.bold: true; color: T.text2
                        }
                    }
                }
                Repeater {
                    model: [2, 3, 4, 5, 1, 6]
                    Rectangle {
                        id: hitRow
                        property int kind: modelData
                        y: 310 + index * 35; width: parent.width; height: 35
                        color: index % 2 ? "transparent" : "#222227"
                        Text {
                            x: 14; anchors.verticalCenter: parent.verticalCenter
                            text: ["", "None", "Main window", "Child", "Same GUI thread", "Other thread", "Unknown"][hitRow.kind]
                            color: T.text; font.pixelSize: 21
                        }
                        Repeater {
                            model: 2
                            Text {
                                objectName: (index ? "probeConverted" : "probeRaw") + hitRow.kind
                                x: 230 + index * 216; anchors.verticalCenter: parent.verticalCenter
                                text: pathView.hits(hitRow.kind, index === 1)
                                color: hitRow.kind === 2 && text !== "21 / 21" ? "#ffbe55" : T.text
                                font.pixelSize: 21; font.bold: hitRow.kind === 2
                            }
                        }
                    }
                }
                Rectangle { y: 523; width: parent.width; height: 1; color: "#39393e" }
                Row {
                    x: 14; y: 534
                    Repeater {
                        model: 4
                        Text {
                            width: 162; text: ["Press", "Raw", "Converted", "Round trip"][index]
                            font.pixelSize: 21; font.bold: true; color: T.text2
                        }
                    }
                }
                Repeater {
                    model: 2
                    Row {
                        id: pressRow
                        property int sample: index
                        visible: !index || plane.resultProbeMode === 1 || plane.resultProbeMode === 4
                        x: 14; y: 571 + index * 37
                        Text { width: 162; text: pressRow.sample ? "First on map" : "Start hold"; color: T.text; font.pixelSize: 21 }
                        Repeater {
                            model: 3
                            Text {
                                objectName: (pressRow.sample ? "probeDrag" : "probeHold") + index
                                width: 162; text: pathView.point(pressRow.sample, index)
                                color: T.text; font.pixelSize: 21
                            }
                        }
                    }
                }
                Text {
                    x: 14; y: 608; visible: plane.resultProbeMode === 3
                    text: "Converted points use the client-to-screen mapping."
                    color: T.text2; font.pixelSize: 21
                }
                Rectangle { y: 648; width: parent.width; height: 1; color: "#39393e" }
                Text {
                    objectName: "probeVerdict"
                    x: 14; y: 661; text: pathView.verdict()
                    color: T.text; font.pixelSize: 22; font.bold: true
                }
                Text {
                    objectName: "probeGuard"
                    x: 14; y: 704; text: pathView.guard()
                    color: "#ffbe55"; font.pixelSize: 22
                }
                Text {
                    x: 14; y: 749; text: "Window hits do not confirm iPhone delivery."
                    color: T.text2; font.pixelSize: 21
                }
            }
            Item {
                objectName: "probePanel"
                visible: tests.planning && !tests.details
                anchors.fill: parent
                Text {
                    y: 85; color: "#ffbe55"; font.pixelSize: 25; font.bold: true
                    text: "Parked only    ·    " + (tests.probeChoice === 4 ? 24 : 10) + " seconds    ·    Map only"
                }
                Row {
                    y: 249; spacing: 8
                    Repeater {
                        model: [5, 4, 1, 3]
                        Rectangle {
                            objectName: ["probeAB", "probeVisit", "probeManual", "probeScreen"][index]
                            property bool selected: tests.probeChoice === modelData
                            width: 163; height: 80; radius: 14
                            color: selectMode.pressed ? T.primaryDown : selected ? "#322959" : "#26262b"
                            border.width: selected ? 3 : 0; border.color: "#a998ff"
                            Text {
                                anchors.centerIn: parent; color: index ? T.text : "#91efb3"; font.pixelSize: index ? 20 : 22
                                horizontalAlignment: Text.AlignHCenter; font.bold: parent.selected || !index
                                text: ["NAVER drag", "One visit", "Manual\nreference", "Screen\ncheck"][index]
                            }
                            MouseArea {
                                id: selectMode; anchors.fill: parent
                                onClicked: if (tests.probeChoice !== modelData) {
                                    tests.parked = false
                                    tests.probeChoice = modelData
                                }
                            }
                        }
                    }
                }
                Row {
                    visible: tests.probeChoice === 5
                    y: 345; spacing: 12
                    Repeater {
                        model: 2
                        Rectangle {
                            width: 332; height: 66; radius: 12
                            color: index ? "#322959" : "#263933"
                            Text {
                                objectName: index ? "probePlanB" : "probePlanA"
                                anchors.centerIn: parent; horizontalAlignment: Text.AlignHCenter
                                color: index ? "#d0c6ff" : "#91efb3"; font.pixelSize: 21; font.bold: true
                                text: index ? "20 moves of 12 px\nAt least 50 ms apart" : "3 s countdown\n240 px to the right"
                            }
                        }
                    }
                }
                Row {
                    visible: tests.probeChoice === 4
                    y: 345; spacing: 4
                    Repeater {
                        model: ["Wait", "Left", "Right", "Up", "Left ×2", "Rest"]
                        Rectangle {
                            width: 109; height: 66; radius: 10
                            color: index === 0 || index === 5 ? "#222227" : "#263933"
                            Text {
                                anchors.centerIn: parent; color: index === 0 || index === 5 ? T.text2 : "#91efb3"
                                text: modelData; font.pixelSize: 23; font.bold: true
                            }
                        }
                    }
                }
                Rectangle {
                    y: 345; width: parent.width; height: 66; color: "#222227"; radius: 14
                    visible: tests.probeChoice === 1
                    Text {
                        x: 20; anchors.verticalCenter: parent.verticalCenter; color: T.text; font.pixelSize: 24
                        text: "Center · 240 px left · 0.4 s"
                    }
                    Rectangle { x: 428; y: 31; width: 183; height: 4; color: "#a998ff" }
                    Rectangle { x: 424; y: 22; width: 25; height: 4; rotation: -45; color: "#a998ff" }
                    Rectangle { x: 424; y: 40; width: 25; height: 4; rotation: 45; color: "#a998ff" }
                    Rectangle { x: 598; y: 20; width: 26; height: 26; radius: 13; color: "#a998ff" }
                }
                Text {
                    visible: tests.probeChoice === 3
                    x: 0; y: 361; color: "#91efb3"; font.pixelSize: 24
                    text: "Read-only    ·    No drag or automatic input"
                }
                Text {
                    objectName: "probeGuide"
                    y: 427; width: parent.width; color: T.text; font.pixelSize: 25
                    wrapMode: Text.WordWrap; lineHeight: 1.15
                    text: tests.probeChoice === 5 ? "Arm, connect and open NAVER Map.\nConfirm a clear map at the top right.\nHold Start at top left for 1.2 s, then release.\nHands off. Watch the map. STOP ends early.\nUnplug to see Details and QR in FPS test."
                         : tests.probeChoice === 4 ? "Arm, connect and open a clear map.\nHold at top left for 1.2 s, then release.\nFollow each 4 s cue. Lift after each swipe.\nWatch the map. Press STOP to end early.\nUnplug and capture all QR pages in FPS test."
                         : tests.probeChoice === 3 ? "Arm, connect and open a map.\nHold at top left for 1.2 s, then release.\nKeep hands off for 10 s. Press STOP to end early.\nUnplug and open FPS test → Details to compare\nwindow hits and display sizes."
                         : "Arm, connect and open a map you can pan.\nKeep the center clear of buttons and popups.\nHold for 1.2 s at top left, then release.\nWait for the cue, then drag once and release.\nPress STOP to interrupt the test."
                }
                Item {
                    objectName: "probeParked"

                    y: 621; width: parent.width; height: 88
                    Rectangle {
                        x: 4; anchors.verticalCenter: parent.verticalCenter
                        width: 38; height: 38; radius: 8
                        border.width: 2; border.color: tests.parked ? T.primary : T.text2
                        color: tests.parked ? T.primary : "transparent"
                        Rectangle { visible: tests.parked; x: 7; y: 20; width: 11; height: 4; rotation: 45; color: T.text }
                        Rectangle { visible: tests.parked; x: 13; y: 16; width: 18; height: 4; rotation: -45; color: T.text }
                    }
                    Text { x: 60; anchors.verticalCenter: parent.verticalCenter; color: T.text; font.pixelSize: 26; text: "I am parked and will stay parked." }
                    MouseArea { anchors.fill: parent; onClicked: tests.parked = !tests.parked }
                }
                Key {
                    objectName: "probeArm"
                    y: 736; width: parent.width; height: 84
                    enabled: tests.canArm && tests.parked && [1, 3, 4, 5].indexOf(tests.probeChoice) >= 0
                    opacity: enabled ? 1 : 0.45
                    label: tests.probeChoice === 5 ? "Arm NAVER drag" : tests.probeChoice === 4 ? "Arm one visit"
                         : tests.probeChoice === 3 ? "Arm screen check" : "Arm manual test"
                    onTapped: if (visible && enabled) {
                        var choice = tests.probeChoice
                        tests.leaveProbe()
                        plane.command(8, choice)
                    }
                }
            }
            Item {
                visible: !tests.page && !tests.planning && !tests.details
                anchors.fill: parent
                Text {
                    objectName: "testHint"
                    y: 86; width: parent.width; wrapMode: Text.WordWrap
                    color: tests.armed ? "#91efb3" : T.text2
                    font.pixelSize: tests.armed && plane.probeMode ? 21 : 24
                    text: {
                        if (tests.armed && plane.probeMode === 5) return "NAVER drag armed. Connect and open NAVER Map.\nConfirm top right. Hold Start for 1.2 s and release."
                        if (tests.armed && plane.probeMode) return plane.probeName(plane.probeMode) + " armed. Connect and open a map.\nHold at top left for 1.2 s and release to start."
                        if (tests.armed && plane.testDuration === 60) return "60 s armed. Connect, then tap Start at top left."
                        if (tests.armed) return "Ready for " + plane.testDuration + " s. Connect the iPhone to start."
                        if (plane.testState === 2) return "Recording · " + plane.testRemaining + " s left"
                        if (plane.testState === 3) return "Saving test results…"
                        if (plane.testState === 4) return "Preparing QR code…"
                        if (plane.testState === 5) return "Loading the last test…"
                        if (plane.videoFps < -1 || plane.testError === 4) return "FPS testing is unavailable on this display."
                        if (!plane.large || plane.checkingSize) return "Restore full screen before arming the test."
                        return tests.seconds === 60 ? "Connect after arming, then tap Start at top left."
                                                   : "Starts on the next full-screen CarPlay connection."
                    }
                }
                Row {
                    y: 146; spacing: 12
                    opacity: tests.armed && plane.probeMode ? 0.45 : 1
                    Repeater {
                        model: 3
                        Rectangle {
                            property int duration: [30, 60, 120][index]
                            property bool chosen: duration === (tests.armed ? plane.testDuration : tests.seconds)
                            objectName: "testDuration" + duration
                            width: 217; height: 76; radius: 14
                            color: pick.pressed ? T.primaryDown : chosen ? "#322959" : "#26262b"
                            border.width: chosen ? 3 : 0; border.color: "#a998ff"
                            Text { anchors.centerIn: parent; text: parent.duration + " s"; color: T.text; font.pixelSize: 32 }
                            MouseArea { id: pick; anchors.fill: parent; enabled: tests.canArm; onClicked: tests.seconds = parent.duration }
                        }
                    }
                }
                Row {
                    y: 233; spacing: 12
                    Repeater {
                        model: 2
                        Rectangle {
                            objectName: index === 0 ? "testMovement" : "testRetry"
                            width: 332; height: 64; radius: 14
                            color: toggle.pressed ? T.primaryDown : "#322959"
                            opacity: tests.canArm ? 1 : 0.65
                            Text {
                                anchors.centerIn: parent; color: T.text; font.pixelSize: 27
                                text: index === 0 ? (tests.profile & 1 ? "Move off" : "Move on")
                                                  : (tests.profile & 2 ? "Retry 40 ms" : "Retry 16 ms")
                            }
                            MouseArea {
                                id: toggle
                                anchors.fill: parent; enabled: tests.canArm
                                onClicked: tests.profile = tests.profile ^ (1 << index)
                            }
                        }
                    }
                }
                Item {
                    id: hide
                    objectName: "testHide"
                    y: 310; width: 206; height: 84
                    opacity: tests.armed && plane.probeMode ? 0.45 : 1
                    property bool checked: tests.armed ? plane.testHidden !== 0 : tests.hideCounter
                    Rectangle {
                        x: 4; anchors.verticalCenter: parent.verticalCenter; width: 36; height: 36; radius: 8
                        color: hide.checked ? T.primary : "transparent"
                        border.width: 2; border.color: hide.checked ? T.primary : T.text2
                        Rectangle { visible: hide.checked; x: 7; y: 19; width: 11; height: 4; rotation: 45; color: T.text }
                        Rectangle { visible: hide.checked; x: 12; y: 16; width: 18; height: 4; rotation: -45; color: T.text }
                    }
                    Text { x: 54; anchors.verticalCenter: parent.verticalCenter; text: "Hide FPS"; font.pixelSize: 27; color: T.text }
                    MouseArea { anchors.fill: parent; enabled: tests.canArm; onClicked: tests.hideCounter = !tests.hideCounter }
                }
                Key {
                    objectName: "testArm"
                    x: 222; y: 310; width: parent.width - x; height: 84
                    enabled: tests.armed || tests.canArm
                    opacity: enabled ? 1 : 0.45
                    label: tests.armed ? "Cancel test" : "Arm " + tests.seconds + " s test"
                    onTapped: {
                        if (!tests.visible) return
                        if (tests.armed) plane.command(4, 0)
                        else if (tests.canArm) {
                            plane.command(7, tests.profile + 4 * plane.diagnosticMode)
                            plane.command(4, tests.hideCounter ? -tests.seconds : tests.seconds)
                        }
                    }
                }

                Rectangle { y: 418; width: parent.width; height: 1; color: "#39393e" }
                Text {
                    objectName: "resultTitle"
                    y: 438; color: T.text; font.pixelSize: 30; font.bold: true
                    text: plane.resultPartial ? "Last test · Partial" : "Last test"
                }
                Text {
                    objectName: "resultSpan"
                    anchors.right: parent.right; y: 444; font.pixelSize: 22; color: T.text2
                    text: tests.measured ? tests.time(plane.resultMs) + " · " + plane.resultSamples + " samples · " + plane.resultGaps + " gaps" : ""
                }
                Rectangle {
                    visible: !plane.resultProbeMode
                    y: 490; width: parent.width; height: 100; radius: 14; color: "#222227"
                    Repeater {
                        model: 3
                        Item {
                            x: index * 225; width: 225; height: 100
                            Text {
                                y: 9; anchors.horizontalCenter: parent.horizontalCenter
                                text: ["Average FPS", "Minimum FPS", "Maximum FPS"][index]
                                font.pixelSize: 21; color: T.text2
                            }
                            Text {
                                objectName: "resultValue" + index
                                y: 38; anchors.horizontalCenter: parent.horizontalCenter
                                property int value: index === 0 ? plane.resultAvg10 : index === 1 ? plane.resultMin : plane.resultMax
                                text: !tests.measured || value < 0 ? "--" : index === 0 ? (value / 10).toFixed(1) : String(value)
                                color: index === 0 ? "#91efb3" : T.text; font.pixelSize: 40; font.bold: true
                            }
                        }
                    }
                }
                Text {
                    objectName: "resultIntervals"
                    visible: !plane.resultProbeMode
                    y: 602; color: T.text; font.pixelSize: 23
                    text: tests.measured ? "Frame interval     P95  " + tests.interval(plane.resultP95) + "      P99  " + tests.interval(plane.resultP99)
                                         : "Disconnect after a test to view the results here."
                }
                Text {
                    objectName: "resultTimes"
                    visible: !plane.resultProbeMode
                    y: 639; color: T.text; font.pixelSize: 23
                    text: tests.measured ? "Below 20 FPS   " + tests.time(plane.resultLowMs) + "       30+ FPS   " + tests.time(plane.resultHighMs) : ""
                }
                Text {
                    objectName: "probeResultDetail"
                    visible: plane.resultProbeMode > 0
                    y: 602; color: T.text; font.pixelSize: 23
                    text: probeSummary.resultMessage
                }
                Text {
                    visible: plane.resultProbeMode > 0 && tests.measured
                    y: 639; color: T.text2; font.pixelSize: 23
                    text: "FPS    Avg " + (plane.resultAvg10 < 0 ? "--" : (plane.resultAvg10 / 10).toFixed(1)) +
                          "      Min " + (plane.resultMin < 0 ? "--" : plane.resultMin) + "      Max " + (plane.resultMax < 0 ? "--" : plane.resultMax)
                }
                Text {
                    objectName: "testWarning"
                    y: 686; color: "#ffbe55"; font.pixelSize: 22
                    text: !plane.testError && (plane.resultProbeMode === 4 || tests.abResult) && plane.resultPages > 0
                          ? "Capture all QR pages before starting another test."
                          : ["", "Save failed. Results are in memory only.", "QR code unavailable. Try again.",
                           "No valid samples were recorded.", "FPS testing is unavailable."][plane.testError] || ""
                }
                Key {
                    objectName: "testQr"
                    y: 736; width: parent.width; height: 84
                    enabled: plane.resultPages > 0 && plane.testState === 0
                    opacity: enabled ? 1 : 0.45
                    label: "Show QR code"
                    onTapped: tests.requestPage(1)
                }
            }
            Item {
                visible: tests.page > 0
                anchors.fill: parent
                Image {
                    id: code
                    objectName: "qrImage"
                    x: 59; y: 105; width: 558; height: 558
                    smooth: false; cache: false
                    // The same PNG is replaced for every page. Clear the old
                    // source until this request is acknowledged by the shell.
                    source: visible && tests.cleared && plane.testState === 0 && plane.qrReady === tests.page
                            && plane.testError !== 2 ? "../../data/fps-qr.png" : ""
                }
                Text {
                    objectName: "qrStatus"
                    anchors.centerIn: code; visible: code.status !== Image.Ready
                    text: (plane.testError === 2 && plane.testState !== 4) || code.status === Image.Error
                          ? "QR unavailable. Go back and try again." : "Preparing QR code…"
                    color: T.text2; font.pixelSize: 28
                }
                Text {
                    objectName: "qrGuide"
                    y: 685; anchors.horizontalCenter: parent.horizontalCenter; color: T.text2; font.pixelSize: 24
                    text: plane.resultPages > 1 ? (tests.page === plane.resultPages ? "Last page. Check that every photo is clear."
                                                                                      : "Capture each page with its white border.")
                                               : "Scan with your phone."
                }
                Key {
                    objectName: "qrPrev"
                    y: 736; width: 196; height: 84
                    enabled: plane.testState === 0 && tests.page > 1
                    opacity: enabled ? 1 : 0.45
                    label: "Prev"; onTapped: tests.requestPage(tests.page - 1)
                }
                Text {
                    objectName: "qrPage"
                    y: 757; anchors.horizontalCenter: parent.horizontalCenter; color: T.text; font.pixelSize: 30
                    text: "Page " + tests.page + " of " + plane.resultPages
                }
                Key {
                    objectName: "qrNext"
                    anchors.right: parent.right; y: 736; width: 196; height: 84
                    enabled: plane.testState === 0 && tests.page < plane.resultPages
                    opacity: enabled ? 1 : 0.45
                    label: "Next"; onTapped: tests.requestPage(tests.page + 1)
                }
            }
        }

        Text {
            objectName: "small"
            x: 40; width: parent.width - 80
            anchors.bottom: parent.bottom; anchors.bottomMargin: 36
            visible: plane.full && plane.showing && plane.pictureHeight > 0 && plane.pictureHeight < 600
            color: T.text2; font.pixelSize: 24; wrapMode: Text.WordWrap
            text: "Unplug the iPhone, tap Restore Full Screen and wait for confirmation before reconnecting."
        }
        Text {
            objectName: "directNotice"
            visible: plane.showing && plane.directStatus !== 0 && plane.pictureHeight === 856
            anchors.centerIn: parent
            width: parent.width - 80
            color: T.text; font.pixelSize: 26; wrapMode: Text.WordWrap
            horizontalAlignment: Text.AlignHCenter
            text: plane.directStatus < 0 ? "Waiting for EGL_DIRECT"
                 : "EGL_DIRECT stopped (" + plane.directStatus + ")\nUnplug the iPhone to return to the app."
        }
        // Core leaves the opaque badges uncovered. Their digits pass taps through.
        property bool manualTest: covered && plane.videoFps >= -1 && plane.testDuration === 60
        property bool waitingForStart: manualTest && plane.testState === 1
        property bool probe: covered && plane.probeMode > 0 && plane.testDuration === (plane.probeMode === 4 ? 24 : 10)
                             && (plane.testState === 1 || plane.testState === 2)
        property bool probePoints: plane.probeMode === 1 || plane.probeMode === 3 || plane.probeMode === 4
        // Segoe UI uses the full 17 + 31 pixels. Centre shorter fonts
        // within the same two rows without moving either badge or cutout.
        property int hudLabelHeight: 17
        Rectangle {
            objectName: "elapsedBadge"
            visible: box.manualTest && plane.testState === 2
            anchors.top: parent.top; anchors.left: parent.left
            width: 88; height: 48; color: "#123320"
            Text {
                objectName: "elapsedLabel"
                anchors.horizontalCenter: parent.horizontalCenter
                y: Math.floor((box.hudLabelHeight - height) / 2)
                text: "TIME"; color: "#91efb3"; font.pixelSize: 13; font.bold: true
            }
            Text {
                objectName: "elapsedDigits"
                anchors.horizontalCenter: parent.horizontalCenter
                y: Math.floor((box.hudLabelHeight + parent.height - height) / 2)
                function two(n) { return (n < 10 ? "0" : "") + n }
                text: two(Math.floor(plane.testElapsed / 60)) + ":" + two(plane.testElapsed % 60)
                color: "#39ff75"; font.pixelSize: 23; font.bold: true
            }
        }
        Rectangle {
            // Only use the existing FPS opening during this connection.
            // Wait for the worker to return the outcome before suggesting unplug.
            id: visitNotice
            property int mode: 0
            visible: mode !== 0 && box.covered && !plane.directStatus && (plane.testState === 3 || plane.testState === 0)
            anchors.top: parent.top; anchors.right: parent.right
            width: 288; height: 48; color: "#131315"
            Timer {
                running: visitNotice.mode !== 0 && plane.testState === 0
                interval: 6000
                onTriggered: visitNotice.mode = 0
            }
            Text {
                objectName: "visitStatus"
                anchors.centerIn: parent
                font.pixelSize: 19; font.bold: true
                color: plane.testState !== 3 && (plane.testError || plane.resultPartial || plane.resultProbeState !== 4)
                       ? "#ffbe55" : "#91efb3"
                text: plane.testState === 3 ? "Saving… Keep connected"
                      : plane.testError === 1 ? "Memory only · Unplug"
                      : plane.testError || plane.resultProbeMode !== visitNotice.mode || !plane.resultPages ? "Check results · Unplug"
                      : plane.resultPartial ? "Partial saved · Unplug"
                      : plane.resultProbeReason === 13 ? "Stopped · Lift finger"
                      : plane.resultProbeState !== 4 ? "Check results · Unplug" : "Saved · Unplug iPhone"
            }
        }
        Rectangle {
            objectName: "fpsBadge"
            visible: box.covered && !box.probe && !visitNotice.visible && plane.videoFps >= -1 && (box.waitingForStart || !plane.testHidden)
            anchors.top: parent.top; anchors.right: parent.right
            width: 288; height: 48
            color: "#0c1411"
            Repeater {
                model: 6
                delegate: Item {
                    id: cell
                    x: index * 48; width: 48; height: 48
                    property int rate: {
                        if (index === 5) return plane.videoFps
                        if (plane.diagnosticMode === 3)
                            return index === 0 ? plane.skippedRate : index === 1 ? plane.replacedRate
                                 : index === 2 ? plane.beatMaxMs : index === 3 ? plane.cpuMs : plane.wallMs
                        if (plane.diagnosticMode === 2)
                            return index === 0 ? plane.ageMs : index === 1 ? plane.copyMs
                                 : index === 2 ? plane.yMs : index === 3 ? plane.uvMs
                                 : plane.otherFrames > 0 ? plane.otherFrames : plane.pairCount
                        if (plane.diagnosticMode === 1)
                            return index === 0 ? plane.queueMs : index === 1 ? plane.waitMs
                                 : index === 2 ? plane.uploadMs : index === 3 ? plane.submitMs : plane.swapMs
                        return index === 0 ? plane.inputFps : index === 1 ? plane.decodeFps
                             : index === 2 ? plane.bufferFps : index === 3 ? plane.requestFps : plane.drawFps
                    }
                    property bool blocked: plane.diagnosticMode === 0 && index === 0 && plane.queueBlocked !== 0
                    Rectangle {
                        visible: index === 5; anchors.fill: parent; color: "#123320"
                    }
                    Text {
                        objectName: "fpsLabel" + index
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: Math.floor((box.hudLabelHeight - height) / 2)
                        text: plane.diagnosticMode === 3 ? ["SKIP", "REPL", "BEAT", "CPU", "WALL", "FPS"][index]
                              : plane.diagnosticMode === 2 ? ["AGE", "CP", "Y", "UV", plane.transferLabel, "FPS"][index]
                              : plane.diagnosticMode === 1 ? ["Q", "WAIT", "UP", "DRAW", "SWP", "FPS"][index]
                              : cell.blocked ? "IN!" : ["IN", "DEC", "BUF", "UI", "GL", "FPS"][index]
                        color: cell.blocked ? "#ffbe55" : index === 5 ? "#91efb3" : "#b6c9c3"
                        font.pixelSize: text.length > 4 ? 11 : 13; font.bold: true
                    }
                    Text {
                        objectName: index === 5 ? "fpsDigits" : "stage" + index
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: Math.floor((box.hudLabelHeight + parent.height - height) / 2)
                        text: cell.rate < 0 ? "--" : cell.rate > 999 ? "999+" : String(cell.rate)
                        color: index === 5 ? "#39ff75" : "#ffffff"
                        font.pixelSize: cell.rate > 999 ? 14 : cell.rate >= 100 ? 18 : 23
                        font.bold: true
                    }
                }
            }
        }
        MouseArea {
            id: touch
            objectName: "touch"
            anchors.fill: parent
            enabled: plane.showing
            property bool tracking: false
            property bool probeContact: false
            property bool manualRecording: plane.testState === 2 && (plane.probeMode === 1 || plane.probeMode === 4)
            property bool mapChecked: false
            // Keep the starting position only while the finger is down.
            // Command 12 carries a direction bit, never the gesture coordinates.
            property point swipeOrigin: Qt.point(-1, -1)
            onManualRecordingChanged: { mapChecked = false; swipeOrigin = Qt.point(-1, -1) }
            function direction(dx, dy) {
                if (Math.max(Math.abs(dx), Math.abs(dy)) < 24 || Math.abs(dx) === Math.abs(dy)) return 16
                if (Math.abs(dx) > Math.abs(dy)) return dx < 0 ? 1 : 2
                return dy < 0 ? 4 : 8
            }
            function endContact(cancelled) {
                if (tracking) plane.command(3, cancelled && probeContact ? 2 : 0)
                tracking = false
                swipeOrigin = Qt.point(-1, -1)
            }
            onPressed: {
                naverCheck.checked = false
                tracking = plane.full && !plane.directStatus
                probeContact = box.probe && plane.testState === 2
                if (tracking) {
                    plane.command(3, 1)
                    if (probeContact && manualRecording && (plane.probeState === 2 || (plane.probeMode === 4 && plane.probeState === 3))) {
                        if (plane.probeMode === 4) swipeOrigin = Qt.point(mouse.x, mouse.y)
                        if (!mapChecked) {
                            var point = plane.probePoint(touch, mouse.x, mouse.y, false)
                            if (point >= 0) { mapChecked = true; plane.command(11, 1 + point) }
                        }
                    }
                }
            }
            // Count only position changes in an active, pressed map contact.
            // This observation is independent of the Qt window event filter.
            onPositionChanged: if (tracking && pressed && probeContact && box.probe && plane.probeMode === 5 &&
                                   plane.testState === 2 && plane.probeState < 4 && !plane.directStatus)
                                   plane.command(14, 1)
            onReleased: {
                if (tracking && probeContact && manualRecording && plane.probeMode === 4 &&
                        plane.probeState < 4 && swipeOrigin.x >= 0)
                    plane.command(12, direction(mouse.x - swipeOrigin.x, mouse.y - swipeOrigin.y))
                endContact(false)
            }
            onCanceled: endContact(true)
            onClicked: if (!plane.full) plane.toFull()
        }
        // These margins match the START and FPS openings in the native video strip.
        Rectangle {
            id: probeHud
            objectName: "probeBadge"
            visible: box.probe
            anchors.top: parent.top; anchors.right: parent.right
            width: 288; height: 48; color: "#131315"
            property bool guided: plane.probeMode === 4 && plane.testState === 2 && plane.probeState < 4 && !plane.directStatus
            property bool dragging: plane.probeMode === 5 && plane.testState === 2 && plane.probeState < 4 && !plane.directStatus
            function naverCue() {
                if (plane.abCeStatus === 0) return "Right drag in " + Math.max(0, 3 - plane.testElapsed) + " s"
                if (plane.abCeStatus === 2) return "Requesting " + plane.abCeSent + " / 21 positions"
                if (plane.abCeStatus === 3) return "Requested · Watch map"
                return plane.dragStatus()
            }
            // Consent is valid only for this view of the map. Keep all
            // controls inside the two existing openings in the video.
            Item {
                id: naverCheck
                objectName: "naverCheck"
                anchors.fill: parent
                visible: box.probe && plane.probeMode === 5 && plane.testState === 1 && plane.car === 2 && !plane.directStatus
                property bool checked: false
                onVisibleChanged: if (!visible) checked = false
                Rectangle {
                    x: 8; y: 8; width: 32; height: 32; radius: 6
                    border.width: 2; border.color: "#91efb3"
                    color: naverCheck.checked ? "#91efb3" : "transparent"
                    Rectangle { visible: naverCheck.checked; x: 5; y: 16; width: 10; height: 4; rotation: 45; color: "#0c1411" }
                    Rectangle { visible: naverCheck.checked; x: 10; y: 14; width: 17; height: 4; rotation: -45; color: "#0c1411" }
                }
                Text {
                    objectName: "naverConsent"
                    x: 50; anchors.verticalCenter: parent.verticalCenter
                    font.pixelSize: 16; font.bold: true; color: T.text
                    text: "I'm parked. NAVER Map\ncenter is clear."
                }
                MouseArea { anchors.fill: parent; onClicked: naverCheck.checked = !naverCheck.checked }
            }
            property int step: Math.min(5, Math.max(0, Math.floor(plane.testElapsed / 4)))
            Row {
                visible: probeHud.guided
                x: 7; y: 40; spacing: 5
                Repeater {
                    model: 6
                    Rectangle {
                        width: 41; height: 4; radius: 2
                        color: index === probeHud.step ? "#91efb3" : index < probeHud.step ? "#927fff" : "#39393e"
                    }
                }
            }
            Text {
                objectName: "probePhase"
                visible: !naverCheck.visible
                anchors.centerIn: parent
                anchors.verticalCenterOffset: probeHud.dragging ? -12 : probeHud.guided ? -4 : 0
                color: plane.probeState >= 5 || plane.directStatus || (probeHud.dragging && plane.abCeStatus >= 4)
                       ? "#ffbe55" : "#91efb3"
                font.pixelSize: probeHud.dragging ? 17 : probeHud.guided ? 22 : 19; font.bold: true
                text: {
                    if (plane.directStatus) return "Video unavailable"
                    var mode = plane.probeName(plane.probeMode)
                    if (plane.probeMode === 5) {
                        if (plane.testState === 1) return "Waiting for NAVER Map"
                        if (probeHud.dragging) return probeHud.naverCue()
                    }
                    if (plane.probeMode === 4) {
                        if (plane.testState === 1) return "Parked with map open?"
                        if (probeHud.guided) {
                            var cue = ["Hands off", "Swipe left", "Swipe right", "Swipe up", "2 short left swipes", "Hands off"][probeHud.step]
                            return cue + " · " + Math.max(0, (probeHud.step + 1) * 4 - plane.testElapsed) + " s"
                        }
                    }
                    if (plane.probeMode === 3) {
                        if (plane.testState === 1) return "Parked with map open?"
                        if (plane.probeState < 4) return "Hands off · " + Math.max(0, 10 - plane.testElapsed) + " s"
                    }
                    if (plane.testState === 1) return mode + " · Parked, map open?"
                    if (plane.probeState === 1) return mode + " · Wait " + Math.max(1, 2 - plane.testElapsed) + " s"
                    if (plane.probeState === 2) return "Drag left once"
                    if (plane.probeState === 3) return "Watch map · " + Math.max(0, 10 - plane.testElapsed) + " s"
                    return plane.probeStatus(plane.probeState) + (plane.probeReason ? " (" + plane.probeReason + ")" : "")
                }
            }
            Text {
                objectName: "probeABTimer"
                visible: probeHud.dragging
                anchors.horizontalCenter: parent.horizontalCenter; y: 26
                color: T.text; font.pixelSize: 16; font.bold: true
                text: "Hands off · " + Math.max(0, 10 - plane.testElapsed) + " s left"
            }
        }
        Rectangle {
            id: probeButton
            objectName: "probeAction"
            visible: box.probe
            property bool canStart: visible && plane.testState === 1 && plane.car === 2 && !plane.directStatus
                                    && (plane.probeMode !== 5 || naverCheck.checked)
            property bool canStop: visible && plane.testState === 2 && plane.probeState < 4 && plane.testElapsed < plane.testDuration
            onCanStartChanged: if (!canStart) hold.reset()
            anchors.top: parent.top; anchors.left: parent.left
            width: 144; height: 64; color: "#0c1411"
            Rectangle {
                anchors.fill: parent; anchors.margins: 4; radius: 9
                color: probeButton.canStop ? "#ff825e" : probeButton.canStart ? (hold.ready ? "#39ff75" : "#91efb3") : "#34343b"
                Text {
                    objectName: "probeActionLabel"
                    anchors.centerIn: parent
                    color: probeButton.canStart || probeButton.canStop ? "#0c1411" : T.text2
                    font.pixelSize: probeButton.canStop ? 27 : 21; font.bold: true
                    text: probeButton.canStop ? "STOP" : !probeButton.canStart ? (naverCheck.visible ? "Start" : "Wait")
                          : hold.ready ? "Release" : hold.holding ? "Hold…" : plane.probeMode === 5 ? "Start · 1.2 s" : "Hold 1.2 s"
                }
            }
            Timer {
                id: holdTime
                interval: 1200
                onTriggered: if (hold.holding && hold.pressed && probeButton.canStart) hold.ready = true
            }
            MouseArea {
                id: hold
                anchors.fill: parent
                property bool holding: false
                property bool ready: false
                property double began: 0
                property int pressPoint: -1
                function reset() { holdTime.stop(); holding = false; ready = false; pressPoint = -1 }
                onPressed: {
                    reset()
                    if (probeButton.canStop) plane.command(9, 0)
                    else if (probeButton.canStart) {
                        began = Date.now()
                        if (box.probePoints)
                            pressPoint = plane.probePoint(hold, mouse.x, mouse.y, true)
                        holding = true
                        holdTime.start()
                    }
                }
                onPositionChanged: if (mouse.x < 0 || mouse.y < 0 || mouse.x >= width || mouse.y >= height) reset()
                onCanceled: reset()
                onReleased: {
                    var start = ready && holding && probeButton.canStart && Date.now() - began >= holdTime.interval &&
                                mouse.x >= 0 && mouse.y >= 0 && mouse.x < width && mouse.y < height
                    var value = box.probePoints && pressPoint >= 0 ? 2 + pressPoint : 1
                    reset()
                    if (start) {
                        naverCheck.checked = false
                        plane.command(9, value)
                    }
                }
            }
        }
        // Above the phone's touch area. A rejected Start leaves the control available.
        Rectangle {
            objectName: "testStart"
            visible: box.waitingForStart
            anchors.top: parent.top; anchors.left: parent.left
            width: 144; height: 64; color: "#0c1411"
            Rectangle {
                anchors.fill: parent; anchors.margins: 4; radius: 9
                color: startPress.pressed ? "#91efb3" : "#39ff75"
                Text {
                    objectName: "startLabel"
                    anchors.centerIn: parent; text: "Start"
                    color: "#0c2418"; font.pixelSize: 29; font.bold: true
                }
            }
            MouseArea {
                id: startPress
                anchors.fill: parent
                onClicked: if (box.waitingForStart) plane.command(6, 1)
            }
        }
    }
}
