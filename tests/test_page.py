#!/usr/bin/env python3
"""Drives the packaged page on a PC the way carplay-core/example/shell.cpp does on the unit.

  python carplay-core/build.py --app . && python tests/test_page.py [folder for screenshots]

Needs PySide6. A PC has Qt 6, the unit Qt 5.1. carplay-core/tests/test_unit.py runs the program itself."""
import os
import sys
import traceback

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QPoint, Qt, QUrl, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQuick import QQuickItem, QQuickView  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

PKG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "pkg")
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
warnings, failed, commands, full = [], [], [], []


def broken(*what):                                             # else Qt keeps the program alive after an error
    traceback.print_exception(*what); sys.stdout.flush(); os._exit(1)


sys.excepthook = broken


def check(what, ok, seen=""):
    print(("ok    " if ok else "FAILED") + " " + what + ("" if ok else "   " + str(seen)))
    if not ok:
        failed.append(what)


app = QGuiApplication(sys.argv[:1])
qInstallMessageHandler(lambda kind, where, text: warnings.append(text))
view = QQuickView()
view.setResizeMode(QQuickView.SizeRootObjectToView)
view.resize(768, 1024)
view.setSource(QUrl.fromLocalFile(os.path.join(PKG, "qml", "main.qml")))
view.show()
root = view.rootObject()


def part(name, among=None):
    """by its name, also inside a Repeater, which findChild does not see"""
    for item in [root] if among is None else among.childItems():
        found = item if item.objectName() == name else part(name, item)
        if found: return found


root.command.connect(lambda what, value: commands.append((what, value)))
root.fullScreenAsked.connect(lambda: full.append(1))


def tell(**values):
    for k, v in values.items():
        root.setProperty(k, v)
    QTest.qWait(60)


def place(state):
    """what the test car's unit said for the home screen and for full view"""
    x, y, w, h, free = (8, 320, 748, 576, 499) if state == 3 else (10, 56, 748, 856, 56)
    tell(safeX=x, safeY=y, safeWidth=w, safeHeight=h, freeY=free, layoutState=state)


def look(name):
    """a screenshot, and whether every visible text and button is inside the app's place and clear of the others"""
    box, areas = part("box"), []
    inside = box.mapRectToScene(box.boundingRect())

    def walk(item):
        if not item.isVisible():
            return
        text = item.property("text")
        if text or item.property("label"):
            r = item.mapRectToScene(item.boundingRect())
            r.setWidth(min(r.width(), item.property("contentWidth") or r.width()))
            check("%s: inside: %s" % (name, text or item.property("label")), inside.contains(r) and not item.property("truncated"), r)
            areas.append((r, text or item.property("label")))
        if not item.property("label"):
            for c in item.childItems():
                walk(c)
    walk(box)
    for i, (a, s) in enumerate(areas):
        for b, t in areas[i + 1:]:
            if a.intersects(b):
                check("%s: '%s' and '%s' are apart" % (name, s, t), False, (a, b))
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        view.grabWindow().save(os.path.join(SHOTS, name + ".png"))


def tap(name):
    item = part(name)
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, item.mapToScene(QPoint(int(item.width() / 2), int(item.height() / 2))).toPoint())
    QTest.qWait(30)


def check_background(state, *, covered=False):
    box = part("box")
    color = box.property("color")
    check(state + ": the touch container stays visible", box.isVisible() and part("touch").isVisible())
    check(state + ": background coverage", color.alpha() == (0 if covered else 255), color)


def did(what, *expected):
    """the commands since the last time"""
    check(what, commands == list(expected), commands); commands.clear()


def asked(what, times):
    """how often full view was asked for since the last time"""
    check(what, len(full) == times, full); full.clear()


says = lambda: part("says").property("text") if part("says").isVisible() else ""
button = lambda: part("again").property("label") if part("again").isVisible() else ""
wait = QTest.qWait

tell(car=2, size=2); commands.clear()
place(3); wait(150); asked("the unit is left to finish its move first", 0)
wait(500); asked("opened with an iPhone connected: full view, without a tap", 1); did("and CarPlay already starts", (2, 1))
tell(live=1); place(4); wait(700); wait(400); look("asking"); check("it says so, and there is no button", says() == "Opening CarPlay." and not button(), (says(), button()))
did("it is not asked for twice")
check_background("opening")
tell(live=2, pictureWidth=748, pictureHeight=856); look("live"); check("the page makes room", not says() and not button() and not part("small").isVisible())
check_background("full picture", covered=True)
badge, digits = part("fpsBadge"), part("fpsDigits")
check("no swap signal leaves the counter hidden", not badge.isVisible())
tell(videoFps=-1)
check("warm-up is not an FPS reading", badge.isVisible() and digits.property("text") == "--")
check("opaque badge fills the exact opening in the GL strip",
      badge.mapToScene(QPoint(0, 0)) == QPoint(470, 56) and badge.width() == 288 and badge.height() == 48
      and badge.property("color").alpha() == 255)
labels = [part("fpsLabel%d" % i) for i in range(6)]
numbers = [part("stage%d" % i) for i in range(5)] + [digits]
check("stage labels are ordered", [label.property("text") for label in labels] == ["IN", "DEC", "BUF", "UI", "GL", "FPS"])
check("no synthetic values before sampling", all(n.property("text") == "--" for n in numbers))
tell(inputFps=60, decodeFps=59, bufferFps=58, requestFps=50, drawFps=28, videoFps=27)
check("each digit is bound to its own channel", [n.property("text") for n in numbers] == ["60","59","58","50","28","27"])
look("pipeline")
if SHOTS:
    # An illustrative slow renderer. Capture the actual badge without the
    # blank space where the native GLES video would be on the car.
    tell(inputFps=60, decodeFps=60, bufferFps=60, requestFps=60, drawFps=28, videoFps=28)
    preview = badge.grabToImage()
    for _ in range(50):
        if not preview.image().isNull(): break
        QTest.qWait(20)
    check("badge preview saved", preview.saveToFile(os.path.join(SHOTS, "diagnostic-example.png")))
tell(queueBlocked=1)
check("queue pressure is flagged", labels[0].property("text") == "IN!" and labels[0].property("color").name() == "#ffbe55")
check("the live view has no mode switch", not part("timingToggle").isVisible())
tell(timingView=True, queueMs=77, waitMs=-1, uploadMs=0, submitMs=123, swapMs=1001, videoFps=28)
check("timing labels replace only the first five stages",
      [label.property("text") for label in labels] == ["Q", "WAIT", "UP", "DRAW", "SWP", "FPS"])
check("timings distinguish missing from zero and keep the swap rate",
      [n.property("text") for n in numbers] == ["77", "--", "0", "123", "999+", "28"])
check("timings fit in the same rectangle", all(n.parentItem().boundingRect().contains(
      n.mapRectToItem(n.parentItem(), n.boundingRect())) for n in numbers + labels))
look("timings")
tap("fpsBadge"); did("taps on timings also reach CarPlay", (3, 1))
tell(timingView=False)
tell(queueBlocked=0)
check("queue pressure can clear", labels[0].property("text") == "IN")
for fps in (0, 9, 30, 120, 60):
    tell(inputFps=fps, decodeFps=fps, bufferFps=fps, requestFps=fps, drawFps=fps, videoFps=fps)
    check("counter fits: %d" % fps, all(n.isVisible() and n.property("text") == str(fps)
          and n.parentItem().boundingRect().contains(n.mapRectToItem(n.parentItem(), n.boundingRect())) for n in numbers))
look("fps-60")
image = view.grabWindow()
check("green digits are drawn in the top right", not image.isNull() and sum(
    image.pixelColor(x, y).name() == "#39ff75" for x in range(710, 758) for y in range(56, 104)) > 40)
tap("fpsBadge"); did("the counter passes taps through to CarPlay", (3, 1))
tell(pictureWidth=736); check_background("narrow picture")
check("no badge on a narrow picture", not badge.isVisible())
tell(pictureWidth=748, safeX=11); check_background("shifted layout")
check("no badge on a shifted layout", not badge.isVisible())
tell(safeX=10); check_background("full picture restored", covered=True)
tap("touch"); did("a finger on the picture is told", (3, 1)); asked("and is nothing else", 0)
place(3); wait(1000); look("tile, live"); did("the home button: CarPlay goes on in the tile"); asked("and it stays there", 0)
check("with nothing of the page over it", not says() and not button())
check_background("tile")
check("no badge in the home tile", not badge.isVisible())
tap("touch"); asked("a tap on the small picture leads to full view", 1); did("and is not passed on")
place(4); place(3); wait(700); asked("and home again", 0)
place(2); did("closing the tile ends it", (2, 0)); tell(live=0, pictureWidth=0, pictureHeight=0)
place(3); wait(600); asked("the next opening leads to full view again", 1); did("with CarPlay", (2, 1))
place(4); tell(live=2, pictureWidth=748, pictureHeight=480, size=1); look("live, small"); check("a small picture says how it gets large", part("small").isVisible())
check_background("short picture")
check("no badge on the short picture", not badge.isVisible())
place(3); check("but not in the tile", not part("small").isVisible())
place(4); tell(size=2, live=0, pictureWidth=0, pictureHeight=0); wait(1100); look("given back"); check("the iPhone gave the screen back: a button, and nothing by itself", button() == "CarPlay" and not commands, (button(), commands))
check_background("given back")
check("no badge when CarPlay has ended", not badge.isVisible())
tap("again"); did("which opens it", (2, 1)); check("and goes", not button(), button())
for live, why in ((-1, "not found"), (-2, "did not answer"), (-3, "sent no picture"), (-4, "no second video decoder")):
    tell(live=live); wait(1000); look("ended %d" % live); check("why it ended: " + why, why in says() and button() == "Try again", (says(), button()))
tell(size=0); tap("again"); did("a tap sets the size too, if it is not", (1, 1), (2, 1))
place(3); wait(1100); look("tile, ended"); check("the same in the tile", button() == "Try again"); commands.clear(); full.clear()

tell(live=0, car=1, size=2); wait(1000); look("no iPhone"); check("no iPhone", says() == "Connect the iPhone." and not button(), (says(), button()))
mode = part("timingToggle")
check("timings can be selected while disconnected", mode.isVisible() and mode.property("label") == "Show timings (ms)")
tap("timingToggle")
check("timing mode can be switched back", mode.property("label") == "Show frame rates")
tap("timingToggle")
check("back to rates without any CarPlay commands", mode.property("label") == "Show timings (ms)" and not commands)
tell(car=2); wait(600); did("the iPhone comes: CarPlay by itself", (2, 1)); asked("in the tile, if that was open for long", 0)
place(2); commands.clear(); tell(car=1); place(3); wait(600); did("opened without an iPhone: asked for all the same, it costs nothing", (2, 1)); asked("it stays on the home screen", 0)
look("tile, no iPhone"); tell(car=2); wait(600); asked("until the iPhone is there", 1)
commands.clear(); place(2); commands.clear(); place(3); place(2); wait(700); asked("closed at once: no full view", 0); did("and no CarPlay", (2, 0))
place(4); tell(car=1, size=0); wait(1700); look("size left alone"); commands.clear(); tap("again"); did("after a bad start the size is set by a tap", (1, 1))
for car, why in ((-1, "out of reach"), (-2, "another CarPlay program"), (-3, "Another CarPlay app"), (0, "Looking for")):
    tell(car=car); look("car %d" % car); check(why, why in says() and not button(), (says(), button()))
place(3); look("tile, Lysview"); 
warnings = [w for w in warnings if "Injection of parameters" not in w]      # Qt 6 wants another way to write it, which Qt 5.1 does not know
check("no warnings from the page", not warnings, warnings)
sys.exit(1 if failed else 0)
