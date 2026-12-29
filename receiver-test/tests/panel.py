#!/usr/bin/env python3
"""Offscreen interaction and layout checks for DragPanel.qml using PySide6."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QPoint, QRectF, Qt, QUrl, qInstallMessageHandler
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtQuick import QQuickItem, QQuickView
from PySide6.QtTest import QTest

HERE = Path(__file__).resolve().parents[1]
SHOTS = HERE.parent / "build" / "panel30"
SHOTS.mkdir(parents=True, exist_ok=True)
app = QGuiApplication(sys.argv[:1])
# The Windows offscreen plugin can start with an empty font database.
if os.name == "nt" and not QFontDatabase.families():
    fonts = Path(os.environ["WINDIR"]) / "Fonts"
    for face in ("segoeui", "segoeuib", "arial", "arialbd", "malgun", "malgunbd"):
        QFontDatabase.addApplicationFont(str(fonts / (face + ".ttf")))
    app.setFont(QFont("Segoe UI"))
if os.environ.get("S90_TEST_FONT"):
    app.setFont(QFont(os.environ["S90_TEST_FONT"]))
warnings = []
qInstallMessageHandler(lambda kind, context, text: warnings.append(text))
view = QQuickView()
view.setSource(QUrl.fromLocalFile(str(HERE / "qml" / "DragPanel.qml")))
view.show()
panel = view.rootObject()
assert panel is not None, warnings
events = []
panel.request.connect(events.append)


def part(name):
    return panel.findChild(QQuickItem, name)


def expect(*actions):
    assert events == list(actions), (events, actions)
    events.clear()


def update(**properties):
    for name, value in properties.items():
        assert panel.setProperty(name, value), name
    QTest.qWait(32)


def capture(name):
    labels = []
    slot = QRectF(104, 108, 540, 618)
    assert panel.boundingRect() == QRectF(0, 0, 748, 856)
    viewport = part("viewport")
    assert viewport.mapRectToScene(viewport.boundingRect()) == slot

    def check(item):
        if not item.isVisible():
            return
        label = item.property("text")
        if label:
            rect = item.mapRectToScene(item.boundingRect())
            assert panel.boundingRect().contains(rect), (name, label, rect)
            assert not item.property("truncated") and not slot.intersects(rect), (name, label)
            for other, bounds in labels:
                assert not rect.intersects(bounds), (name, label, rect, other, bounds)
            labels.append((label, rect))
        for child in item.childItems():
            check(child)

    check(panel)
    image = view.grabWindow()
    assert image.pixelColor(374, 417).name() == "#000000"
    assert image.save(str(SHOTS / (name + ".png")))
    assert not warnings, warnings
    return " ".join(label for label, rect in labels)


def press(at):
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, at)


def release(at):
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, at)


def tap(at):
    press(at)
    release(at)
    QTest.qWait(20)


confirm, button, video = QPoint(142, 790), QPoint(590, 790), QPoint(374, 417)
for reason, hint in enumerate(("SensusCarPlay 1.0.11-beta", "full view", "Switch from",
                               "Waiting for video", "decoder error", "748 x 856")):
    update(phase=0, waitReason=reason)
    assert hint in capture("waiting" if reason == 0 else "waiting-%d" % reason)
    tap(confirm)
    tap(button)
    expect()
update(phase=1)
assert "parked" in capture("ready")
assert not part("hold").property("enabled")
tap(video)
tap(button)
tap(confirm)
assert part("hold").property("enabled")
capture("confirmed")
tap(confirm)
assert not part("hold").property("enabled")
tap(confirm)
press(button)
QTest.qWait(600)
assert "Keep holding" in capture("holding")
release(button)
expect()

# Leaving and returning cannot restore the hold. Losing a session or
# hiding the panel also clears acknowledgement before the next press.
press(button)
QTest.mouseMove(view, video)
QTest.mouseMove(view, button)
QTest.qWait(1260)
release(button)
expect()
press(button)
update(phase=0)
update(phase=1)
QTest.qWait(1260)
release(button)
assert not part("hold").property("enabled")
tap(confirm)
update(visible=False)
update(visible=True)
assert not part("hold").property("enabled")
expect()

# No request until a full hold AND release, even if native replies late.
tap(confirm)
press(button)
QTest.qWait(1300)
assert "Release to start" in capture("release")
expect()
release(button)
tap(button)
expect(1)
update(secondsLeft=2, phase=2)
assert "in 2 s" in capture("countdown")
update(secondsLeft=1)
assert "in 1 s" in part("status").property("text")
press(button)
expect(2)
update(phase=5)
release(button)
assert "Test stopped" in capture("stopped")
expect()
tap(button)
expect(3)

for phase in (2, 3):
    update(phase=phase, moves=8)
    if phase == 3:
        assert "8 / 20 moves" in capture("active")
    for target in (video, QPoint(60, 32), confirm, button):
        press(target)
        expect(2)
        release(target)
        expect()

touch = QTest.createTouchDevice()
QTest.touchEvent(view, touch).press(0, video, view).commit()
QTest.qWait(32)
expect(2)
QTest.touchEvent(view, touch).release(0, video, view).commit()
QTest.qWait(32)
expect()

update(moves=20, phase=4)
result = capture("submitted")
assert "Submitted to receiver" in result and "Check the map for movement" in result
tap(video)
tap(button)
expect(3)
update(phase=6)
assert "Receiver error" in capture("error")
tap(button)
expect(3)
update(phase=1)
assert not part("hold").property("enabled")
assert not warnings, warnings
print("PASS: DragPanel states, hold, stop, reset and layout. Screenshots in", SHOTS)

# Verify Qt's view-to-panel bridge, including focus loss and tile geometry.
view.close()
view = QQuickView()
view.setSource(QUrl.fromLocalFile(str(HERE / "qml" / "main.qml")))
view.show()
root = view.rootObject()
assert root is not None, warnings
panel = root.findChild(QQuickItem, "dragPanel")
root.probe.connect(events.append)
root.wantsFullScreen.connect(lambda: events.append("open"))
assert not panel.isVisible()
for name, value in (("nativeHost", 1), ("activePane", 1), ("placeHeight", 290)):
    assert root.setProperty(name, value)
QTest.qWait(64)
tap(QPoint(410, 144))
expect("open")
assert root.setProperty("full", 1)
assert not panel.isVisible()
assert root.setProperty("placeHeight", 856)
assert root.setProperty("phase", 1)
QTest.qWait(32)
assert panel.isVisible()
offset = QPoint(10, 56)
assert part("viewport").mapRectToScene(part("viewport").boundingRect()) == QRectF(114, 164, 540, 618)
tap(offset + confirm)
assert panel.property("acknowledged")
root.setProperty("activePane", 0)
root.setProperty("activePane", 1)
assert not panel.property("acknowledged")
tap(offset + confirm)
press(offset + button)
QTest.qWait(1310)
release(offset + button)
expect(1)
root.setProperty("phase", 2)
tap(offset + video)
expect(2)
root.setProperty("phase", 5)
tap(offset + button)
expect(3)
# Qt 5.1 exposes named signal arguments implicitly. Qt 6 deprecates this.
assert all("Injection of parameters" in msg for msg in warnings), warnings
print("PASS: full screen tile and native probe signal bridge")
