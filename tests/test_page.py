#!/usr/bin/env python3
"""Drives the packaged page on a PC the way carplay-core/example/shell.cpp does on the unit.

  python carplay-core/build.py --app . && python tests/test_page.py [folder for screenshots]
  Set APP_PKG to the application root to check QML before packaging.
  Set S90_TEST_FONT to a second installed family to check alternate text metrics.

Needs PySide6. A PC has Qt 6, the unit Qt 5.1. carplay-core/tests/test_unit.py runs the program itself."""
import os
import sys
import traceback

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import QPoint, Qt, QUrl, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage  # noqa: E402
from PySide6.QtQml import QQmlAbstractUrlInterceptor  # noqa: E402
from PySide6.QtQuick import QQuickImageProvider, QQuickItem, QQuickView  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.abspath(os.environ.get("APP_PKG") or os.path.join(ROOT, "build", "pkg"))
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
warnings, failed, commands, full = [], [], [], []


def broken(*what):                                             # else Qt keeps the program alive after an error
    traceback.print_exception(*what); sys.stdout.flush(); os._exit(1)


sys.excepthook = broken


class TestImageUrl(QQmlAbstractUrlInterceptor):
    """Exercise the real relative path without accessing or replacing a user's saved QR."""
    requested = []

    def intercept(self, url, kind):
        if url.fileName() == "fps-qr.png":
            self.requested.append(os.path.normcase(os.path.abspath(url.toLocalFile())))
            return QUrl("image://testresult/page")
        return url


class TestImage(QQuickImageProvider):
    """Different pixels for each read of the same URL detect stale image reuse."""
    reads = 0

    def requestImage(self, name, size, requestedSize):
        self.reads += 1
        image = QImage(558, 558, QImage.Format_RGB32)
        image.fill(QColor("#ffffff"))
        image.setPixelColor(279, 279, QColor(self.reads, 0, 0))
        return image


def check(what, ok, seen=""):
    print(("ok    " if ok else "FAILED") + " " + what + ("" if ok else "   " + str(seen)))
    if not ok:
        failed.append(what)


app = QGuiApplication(sys.argv[:1])
if os.name == "nt":
    # Some PySide6 Windows offscreen builds expose no system fonts.
    from PySide6.QtGui import QFont, QFontDatabase
    if not QFontDatabase.families():
        for face in ("segoeui", "segoeuib", "arial", "arialbd", "malgun", "malgunbd"):
            QFontDatabase.addApplicationFont(os.path.join(os.environ["WINDIR"], "Fonts", face + ".ttf"))
        app.setFont(QFont("Segoe UI"))
if os.environ.get("S90_TEST_FONT"):
    from PySide6.QtGui import QFont, QFontInfo
    app.setFont(QFont(os.environ["S90_TEST_FONT"]))
    check("requested test font is installed", QFontInfo(app.font()).family() == os.environ["S90_TEST_FONT"])
qInstallMessageHandler(lambda kind, where, text: warnings.append(text))
view = QQuickView()
view.setResizeMode(QQuickView.SizeRootObjectToView)
view.resize(768, 1024)
view.setSource(QUrl.fromLocalFile(os.path.join(PKG, "qml", "main.qml")))
view.show()
root = view.rootObject()
image_url, images = TestImageUrl(), TestImage(QQuickImageProvider.Image)
view.engine().addUrlInterceptor(image_url)
view.engine().addImageProvider("testresult", images)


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
tell(diagnosticMode=1, queueMs=77, waitMs=-1, uploadMs=0, submitMs=123, swapMs=1001, videoFps=28)
check("timing labels replace only the first five stages",
      [label.property("text") for label in labels] == ["Q", "WAIT", "UP", "DRAW", "SWP", "FPS"])
check("timings distinguish missing from zero and keep the swap rate",
      [n.property("text") for n in numbers] == ["77", "--", "0", "123", "999+", "28"])
check("timings fit in the same rectangle", all(n.parentItem().boundingRect().contains(
      n.mapRectToItem(n.parentItem(), n.boundingRect())) for n in numbers + labels))
look("timings")
tap("fpsBadge"); did("taps on timings also reach CarPlay", (3, 1), (3, 0))
tell(diagnosticMode=0)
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
tap("fpsBadge"); did("the counter passes taps through to CarPlay", (3, 1), (3, 0))
start, timer, clock = part("testStart"), part("elapsedBadge"), part("elapsedDigits")
check("no Start or timer in ordinary playback", not start.isVisible() and not timer.isVisible())
tell(testDuration=60, testState=1, pictureHeight=480)
check("a small picture cannot start a test", not start.isVisible() and not timer.isVisible())
tell(pictureHeight=856)
check("Start at top left leaves the active upper right FPS badge in view",
      start.isVisible() and badge.isVisible() and not timer.isVisible() and part("startLabel").property("text") == "Start"
      and start.mapToScene(QPoint(0, 0)) == QPoint(10, 56) and start.width() == 144 and start.height() == 64
      and start.property("color").alpha() == 255)
tell(videoFps=43)
check("waiting FPS continues changing on the right", digits.property("text") == "43" and badge.mapToScene(QPoint(0,0)) == QPoint(470,56))
tap("fpsBadge"); did("waiting FPS passes touches to CarPlay", (3, 1), (3, 0))
tell(videoFps=60)
look("manual-wait")
tell(directStatus=-1)
check("waiting for direct keeps Start available", start.isVisible() and part("directNotice").isVisible())
tap("touch"); did("no blind taps while waiting for a valid frame")
tell(directStatus=11)
check("direct import failure shows the reason", "stopped (11)" in part("directNotice").property("text"))
tap("touch"); did("blocked direct cannot send blind touches")
tap("testStart"); did("blocked direct can still record diagnostics", (6, 1))
tell(directStatus=0)
check("direct notice clears after recovery", not part("directNotice").isVisible())
tap("touch"); did("CarPlay can be prepared before pressing Start", (3, 1), (3, 0))
tap("testStart"); did("the Start tap belongs only to the recorder", (6, 1))
check("wait for confirmation from the shell", start.isVisible() and not timer.isVisible())
tell(testHidden=1)
check("hide FPS applies only once the test starts", start.isVisible() and badge.isVisible())
tap("testStart"); did("Start can still be pressed after a rejected attempt", (6, 1))
tell(testState=2, testRemaining=60, testElapsed=0)
check("the hidden counter leaves an upper left timer from zero",
      not start.isVisible() and not badge.isVisible() and timer.isVisible() and clock.property("text") == "00:00"
      and timer.mapToScene(QPoint(0, 0)) == QPoint(10, 56) and timer.width() == 88 and timer.height() == 48)
check("TIME uses the green label, digits, type and background of the FPS cell",
      timer.property("color").name() == "#123320" and clock.property("color") == digits.property("color")
      and clock.property("font") == digits.property("font") and part("elapsedLabel").property("font") == labels[5].property("font")
      and part("elapsedLabel").property("color") == labels[5].property("color"))
tap("testStart"); did("the former Start area now belongs to CarPlay", (3, 1), (3, 0))
tap("elapsedBadge"); did("the timer passes through to CarPlay", (3, 1), (3, 0))
look("manual-timer-only")
tell(testHidden=0)
for elapsed in (1, 9, 10, 27, 59):
    tell(testElapsed=elapsed, testRemaining=60-elapsed)
    check("elapsed clock at %d seconds is independent of FPS" % elapsed,
          clock.property("text") == "00:%02d" % elapsed and badge.isVisible() and digits.property("text") == "60"
          and timer.boundingRect().contains(clock.mapRectToItem(timer, clock.boundingRect())))
    if elapsed == 27: look("manual-running")
tell(testState=3, testElapsed=0)
check("saving dismisses the timer and restores ordinary playback", badge.isVisible() and not timer.isVisible() and not start.isVisible())
for duration in (30, 120):
    tell(testState=1, testDuration=duration)
    check("no manual Start for %d seconds" % duration, not start.isVisible() and not timer.isVisible() and badge.isVisible())
tell(testState=0, testDuration=0, testRemaining=0)
tell(pictureWidth=736); check_background("narrow picture")
check("no badge on a narrow picture", not badge.isVisible())
tell(pictureWidth=748, safeX=11); check_background("shifted layout")
check("no badge on a shifted layout", not badge.isVisible())
tell(safeX=10); check_background("full picture restored", covered=True)
tap("touch"); did("a finger on the picture is told", (3, 1), (3, 0)); asked("and is nothing else", 0)
place(3); wait(1000); look("tile, live"); did("the home button: CarPlay goes on in the tile"); asked("and it stays there", 0)
check("with nothing of the page over it", not says() and not button())
check_background("tile")
check("no badge in the home tile", not badge.isVisible())
tap("touch"); asked("a tap on the small picture leads to full view", 1); did("and is not passed on")
place(4); place(3); wait(700); asked("and home again", 0)
place(2); did("closing the tile ends it", (2, 0)); tell(live=0, pictureWidth=0, pictureHeight=0)
place(3); wait(600); asked("the next opening leads to full view again", 1); did("with CarPlay", (2, 1))
place(4); tell(live=2, pictureWidth=748, pictureHeight=480, size=1); look("live, small"); check("a small picture says how it gets large", part("small").isVisible())
restore = part("restoreFullScreen")
check("the short picture guides the user to disconnect without offering a live resize",
      "Restore Full Screen" in part("small").property("text") and not restore.isVisible())
check_background("short picture")
check("no badge on the short picture", not badge.isVisible())
place(3); check("but not in the tile", not part("small").isVisible())
place(4); tell(size=2, live=0, pictureWidth=0, pictureHeight=0); wait(1100); look("given back"); check("the iPhone gave the screen back: a button, and nothing by itself", button() == "CarPlay" and not commands, (button(), commands))
check_background("given back")
check("no badge when CarPlay has ended", not badge.isVisible())
tap("again"); did("which opens it", (2, 1)); check("and goes", not button(), button())
for live, why in ((-1, "not found"), (-2, "did not answer"), (-3, "sent no picture"), (-4, "no second video decoder")):
    tell(live=live); wait(1000); look("ended %d" % live); check("why it ended: " + why, why in says() and button() == "Try again", (says(), button()))
tell(size=0); tap("again"); did("an attached phone can retry playback without resizing", (2, 1))
place(3); wait(1100); look("tile, ended"); check("the same in the tile", button() == "Try again"); commands.clear(); full.clear()

tell(live=0, car=1, size=2); wait(1000); look("no iPhone"); check("no iPhone", says() == "Connect the iPhone." and not button(), (says(), button()))
check("full screen can be rechecked even when already selected",
      restore.isVisible() and restore.isEnabled() and restore.property("label") == "Restore Full Screen")
tap("restoreFullScreen"); did("one explicit size request", (1, 1)); asked("not a tile layout request", 0)
check("the cached size does not confirm the new request", not restore.isEnabled() and "Checking" in says(), says())
tap("restoreFullScreen"); did("no duplicate command while checking")
tell(restoreStatus=2); check("wait for a fresh read", "Checking" in says() and not restore.isEnabled())
tell(restoreStatus=3); check("full screen is confirmed after readback", says() == "Full screen ready. Connect the iPhone." and restore.isEnabled())
look("tile restored")
for name in ("says", "restoreFullScreen", "selectedView", "timingToggle"):
    item = part(name)
    check("tile controls below the reserved header: " + name, item.mapToScene(QPoint(0, 0)).y() >= root.property("freeY"))
tap("restoreFullScreen"); did("one more explicit check", (1, 1))
tell(restoreStatus=-1); check("an unconfirmed request can be retried", "not confirmed" in says() and restore.isEnabled())
tell(restoreStatus=0, live=1); check("no recovery during connection", not restore.isVisible())
tell(live=0)
mode, selected = part("timingToggle"), part("selectedView")


def check_mode(current, action):
    check("disconnected view identifies " + current, selected.isVisible() and selected.property("text") == "Current view · " + current)
    check("next action is " + action, mode.isVisible() and mode.property("label") == action)


check_mode("Frame rates", "Show timings (ms)")
tell(videoFps=-2)
check("no diagnostic controls without the swap callback", not selected.isVisible() and not mode.isVisible())
check("restoration is independent of the graphics counter", restore.isVisible())
tell(videoFps=-1)
tap("timingToggle")
check_mode("Timings (ms)", "Show copy & upload")
look("select timings")
tap("timingToggle")
check_mode("Copy & upload", "Show load")
look("select copy")
tap("timingToggle")
check_mode("Load", "Show frame rates")
tap("timingToggle")
check_mode("Frame rates", "Show timings (ms)")
tap("timingToggle"); tap("timingToggle")
did("switching views sends no CarPlay commands")
tell(car=2); wait(600); did("the iPhone comes: CarPlay by itself", (2, 1)); asked("in the tile, if that was open for long", 0)
check("a connected phone hides the disconnected controls", not mode.isVisible() and not selected.isVisible() and not restore.isVisible())
place(4); tell(live=2, pictureWidth=748, pictureHeight=856, queueBlocked=1)
check_background("copy and upload", covered=True)
check("copy selection survives connecting and entering full view",
      badge.isVisible() and [label.property("text") for label in labels] == ["AGE", "CP", "Y", "UV", "PAIR", "FPS"])
check("copy mode shows no synthetic measurements", all(n.property("text") == "--" for n in numbers))
tell(ageMs=19, copyMs=8, yMs=5, uvMs=0, videoFps=28)
for pairs in (1, 2):
    tell(pairCount=pairs)
    check("copy and upload fields with %d texture pairs" % pairs,
          [n.property("text") for n in numbers] == ["19", "8", "5", "0", str(pairs), "28"])
check("copy view retains green FPS and ignores the IN warning",
      digits.property("color").name() == "#39ff75" and labels[0].property("color").name() == "#b6c9c3")
look("copy and upload")
tap("fpsBadge"); did("taps on copy measurements reach CarPlay", (3, 1), (3, 0))
for reason, label in enumerate(("PAIR", "ROW", "BUF", "FMT", "BUSY", "PERF", "ERR", "WARM", "TIME", "PAD", "LIMIT", "BOUND")):
    tell(transferReason=reason)
    check("copy path is " + label, labels[4].property("text") == label and
          labels[4].parentItem().boundingRect().contains(labels[4].mapRectToItem(labels[4].parentItem(), labels[4].boundingRect())))
tell(otherFrames=12, directFrames=1)
check("a mixed interval shows swaps outside both legacy paths without naming an EGL mode",
      labels[4].property("text") == "EGL" and numbers[4].property("text") == "12" and digits.property("text") == "28")
look("mixed transfer")
tell(otherFrames=999, pairCount=-1, directFrames=0, copyMs=-1, yMs=-1, uvMs=-1)
check("no legacy uploads leave transfer times missing and the residual visible",
      labels[4].property("text") == "EGL" and [n.property("text") for n in numbers][1:5] == ["--", "--", "--", "999"])
look("outside legacy paths")
tell(otherFrames=0, pairCount=2, copyMs=8, yMs=5, uvMs=0)
tell(directFrames=1)
check("even one direct upload marks DIR without changing the pair count or packed copy time",
      labels[4].property("text") == "DIR" and numbers[4].property("text") == "2" and numbers[1].property("text") == "8")
tell(directFrames=28, copyMs=-1)
check("no packed copies leave CP unavailable while DIR shows the active pair count",
      [n.property("text") for n in numbers] == ["19", "--", "5", "0", "2", "28"])
look("direct upload")
tell(directFrames=0, transferReason=1)
check("a packed sample restores the actual reason", labels[4].property("text") == "ROW" and numbers[4].property("text") == "2")
tell(ageMs=1000, copyMs=-1, yMs=123, uvMs=987, pairCount=-1, videoFps=60)
check("copy mode distinguishes missing and oversized measurements",
      [n.property("text") for n in numbers] == ["999+", "--", "123", "987", "--", "60"])
check("all copy labels and measurements fit their cells", all(n.parentItem().boundingRect().contains(
      n.mapRectToItem(n.parentItem(), n.boundingRect())) for n in numbers + labels))
tell(diagnosticMode=3, skippedRate=40, replacedRate=8, beatMaxMs=120, videoFps=12)
check("load counters show unavailable clocks honestly",
      [item.property("text") for item in labels] == ["SKIP", "REPL", "BEAT", "CPU", "WALL", "FPS"] and
      [item.property("text") for item in numbers] == ["40", "8", "120", "--", "--", "12"])
tell(cpuMs=6, wallMs=12)
check("CPU and elapsed upload time fit alongside FPS",
      [item.property("text") for item in numbers] == ["40", "8", "120", "6", "12", "12"] and
      all(n.parentItem().boundingRect().contains(n.mapRectToItem(n.parentItem(), n.boundingRect())) for n in numbers + labels))
look("load")
tap("fpsBadge"); did("load view forwards touch", (3, 1), (3, 0))
tell(diagnosticMode=2)
place(3); check("copy view stays out of the home tile", not badge.isVisible())
place(2); commands.clear(); tell(car=1, live=0, pictureWidth=0, pictureHeight=0, videoFps=-1)
place(3); wait(600); did("opened without an iPhone: asked for all the same, it costs nothing", (2, 1)); asked("it stays on the home screen", 0)
check_mode("Copy & upload", "Show load")
look("tile, no iPhone"); tell(car=2); wait(600); asked("until the iPhone is there", 1)
commands.clear(); place(2); commands.clear(); place(3); place(2); wait(700); asked("closed at once: no full view", 0); did("and no CarPlay", (2, 0))
place(4); tell(car=1, size=0); wait(1700); look("size left alone"); commands.clear()
check("one restore action is available even when the full size was left alone", restore.isVisible() and not mode.isVisible() and not button())
tap("restoreFullScreen"); did("the same button requests the size after a bad start", (1, 1))
tell(restoreStatus=2, size=2); check("size alone cannot confirm the request", "Checking" in says())
tell(restoreStatus=3); look("full screen restored"); check("restoration keeps the selected diagnostics", mode.isVisible() and "ready" in says())
did("no automatic follow-up request")
for car, why in ((-1, "out of reach"), (-2, "another CarPlay program"), (-3, "Another CarPlay app"), (0, "Looking for")):
    tell(car=car); look("car %d" % car); check(why, why in says() and not button() and not restore.isVisible(), (says(), button()))
place(3); look("tile, Lysview")
entry, panel = part("fpsTest"), part("testPanel")
arm, hide = part("testArm"), part("testHide")
code, qr = part("qrImage"), part("testQr")
check("the FPS test stays out of an unavailable session", not entry.isVisible() and not panel.isVisible())
tell(car=1, live=0, size=2, restoreStatus=0, videoFps=-1, freeY=596)
wait(1600); commands.clear(); full.clear()
look("short test tile")
for item in (entry, restore, selected, mode, part("says")):
    area = item.mapRectToScene(item.boundingRect())
    check("the short tile keeps " + item.objectName() + " clear of the header",
          item.isVisible() and area.top() >= 596 and area.bottom() <= 896, area)
tell(freeY=597)
check("a smaller tile retains restoration without squeezing in extra controls",
      not entry.isVisible() and not mode.isVisible() and restore.isVisible())
place(3); tap("fpsTest")
asked("the tile requests the full view for test setup", 1)
check("no setup panel in the tile", not panel.isVisible())
place(4); look("FPS test")
check("entry opens the full test screen without starting a test",
      panel.isVisible() and not entry.isVisible() and arm.property("label") == "Arm 60 s test" and not qr.isEnabled())
check("an empty result has no synthetic FPS", all(part("resultValue%d" % i).property("text") == "--" for i in range(3)))
did("opening setup never starts recording")
tap("testBack")
check("back restores the existing controls", entry.isVisible() and restore.isVisible() and mode.isVisible())
tap("fpsTest"); asked("a full screen needs no layout request", 0)
tell(diagnosticMode=2)
for key, expected in (("testMovement", 1), ("testRetry", 3), ("testMovement", 2), ("testRetry", 0)):
    tap(key)
    check("independent movement and retry controls", panel.property("profile") == expected)
    tap("testArm"); did("lock profile and visible HUD before arming", (7, 8 + expected), (4, 60))
    tell(testState=1, testDuration=60)
    tap("testMovement"); tap("testRetry")
    check("armed profile stays fixed", panel.property("profile") == expected)
    tap("testArm"); did("only cancellation is accepted", (4, 0))
    tell(testState=0)
for seconds in (30, 60, 120):
    tap("testDuration%d" % seconds)
    check("selected duration %d s" % seconds, arm.property("label") == "Arm %d s test" % seconds)
    tap("testArm"); did("arm for %d seconds with HUD visible" % seconds, (7, 8), (4, seconds))
    tell(testState=1, testDuration=seconds)
    check("manual Start hint applies only to the 60 s preset", ("tap Start" in part("testHint").property("text")) == (seconds == 60))
    check("the pending test can be cancelled", arm.property("label") == "Cancel test" and str(seconds) in part("testHint").property("text"))
    tap("testHide"); check("the armed choice cannot change", not hide.property("checked"))
    tap("testArm"); did("cancel once while waiting", (4, 0))
    tell(testState=0)
tell(size=0); check("restore full size before arming", not arm.isEnabled())
tell(size=2, videoFps=-2); check("no arm without fresh swap support", not arm.isEnabled())
tell(videoFps=-1, testError=4); check("unsupported tests cannot be armed", not arm.isEnabled())
tell(testError=0)
tap("testHide"); check("the checkbox selects a counter-free test", hide.property("checked"))
tap("testArm"); did("the hidden HUD is encoded by a negative duration", (7, 8), (4, -120))
tell(testState=1, testDuration=120, testHidden=1); look("test armed")
tap("testBack"); check("armed status survives closing setup", "120 s" in says())
check("armed HUD selection stays aligned with the native profile", not mode.isEnabled())
tap("fpsTest"); did("navigation never cancels an armed test")
tell(car=2); check("connecting closes setup immediately", not panel.isVisible() and not entry.isVisible())
wait(600); did("normal playback still starts on connection", (2, 1))
tell(live=2, pictureWidth=748, pictureHeight=856, videoFps=36, testState=2, testRemaining=90)
check("recording can leave the full video unobstructed", not badge.isVisible() and not panel.isVisible())
tap("fpsBadge"); did("a hidden counter does not block CarPlay touch", (3, 1), (3, 0))
tell(testState=3, testHidden=0)
check("the HUD is restored when recording ends", badge.isVisible() and not panel.isVisible())
tell(live=0, car=1, pictureWidth=0, pictureHeight=0, videoFps=-1)
check("disconnecting never opens results automatically", not panel.isVisible() and entry.isVisible())
tap("fpsTest")
for state, status in ((3, "Saving"), (5, "Loading"), (2, "90 s")):
    tell(testState=state)
    check("busy state " + status, status in part("testHint").property("text") and not arm.isEnabled() and not qr.isEnabled())
tell(testState=0, resultMs=27500, resultSamples=27, resultAvg10=237, resultMin=8, resultMax=44,
     resultP95=78, resultP99=-1, resultLowMs=2300, resultHighMs=5100, resultGaps=2, resultPages=3, resultPartial=1)
look("partial test")
check("summary distinguishes a partial result and counts invalid windows",
      "Partial" in part("resultTitle").property("text") and part("resultSpan").property("text") == "27.5 s · 27 samples · 2 gaps")
check("summary shows actual FPS with tenths on the mean",
      [part("resultValue%d" % i).property("text") for i in range(3)] == ["23.7", "8", "44"])
check("unavailable percentiles and threshold durations are distinct",
      "78 ms" in part("resultIntervals").property("text") and "--" in part("resultIntervals").property("text")
      and all(value in part("resultTimes").property("text") for value in ("2.3 s", "5.1 s")))
for error, hint in ((1, "memory"), (2, "QR"), (3, "No valid")):
    tell(testError=error)
    check("explains " + hint, hint in part("testWarning").property("text"))
tell(testError=1, resultMs=120000, resultSamples=120, resultPartial=0, resultP99=135)
look("saved in memory")
check("no automatic QR access", qr.isEnabled() and not images.reads and not image_url.requested)
did("displaying statistics sends no commands")


def check_qr(button_name, number):
    before = images.reads
    tap(button_name); did("request page %d only on tap" % number, (5, number))
    check("the old code disappears immediately", code.property("source").isEmpty() and images.reads == before)
    tell(qrReady=0, testState=4)
    check("generation never displays a stale code", code.property("source").isEmpty() and not part("qrNext").isEnabled())
    tell(qrReady=number); check("wait for generation to finish", images.reads == before)
    tell(testState=0)
    check("the QR uses the saved result path", image_url.requested and
          image_url.requested[-1] == os.path.normcase(os.path.abspath(os.path.join(PKG, "..", "data", "fps-qr.png"))), image_url.requested)
    check("one uncached native-sized image with no smoothing",
          code.isVisible() and code.width() == code.height() == 558 and not code.property("smooth") and not code.property("cache")
          and images.reads == before + 1 and not part("qrStatus").isVisible(), images.reads)
    center = code.mapToScene(QPoint(279, 279)).toPoint()
    check("the rendered page has fresh pixels", view.grabWindow().pixelColor(center).red() == before + 1)
    check("bounded navigation for page %d" % number, part("qrPage").property("text") == "Page %d of 3" % number
          and part("qrPrev").isEnabled() == (number > 1) and part("qrNext").isEnabled() == (number < 3))


check_qr("testQr", 1)
tap("testBack"); check("leaving QR clears the image", code.property("source").isEmpty())
check_qr("testQr", 1)                          # same page and fixed path, new read required
check_qr("qrNext", 2); check_qr("qrNext", 3); check_qr("qrPrev", 2)
tap("qrPrev"); did("one more page requested", (5, 1))
tell(testState=4, qrReady=0); tell(testState=0, testError=2)
check("a failed page shows recovery guidance without the previous code",
      code.property("source").isEmpty() and "try again" in part("qrStatus").property("text"))
tap("testBack"); tell(testError=0)
check_qr("testQr", 1)
tell(resultPages=156, qrReady=156)
panel.setProperty("page", 156)
wait(50)
label = part("qrPage")
check("CP20 high page numbers fit between the navigation buttons",
      label.property("text") == "Page 156 of 156" and
      label.x() > part("qrPrev").x() + part("qrPrev").width() and
      label.x() + label.width() < part("qrNext").x() and
      part("qrPrev").isEnabled() and not part("qrNext").isEnabled())
tell(car=2)
check("connection also closes QR and releases its source", not panel.isVisible() and code.property("source").isEmpty())
tell(live=2, pictureWidth=748, pictureHeight=856); wait(600)
did("no test actions leak into playback")
tell(car=1, live=0); tap("fpsTest"); place(3)
check("home dismisses the menu", not panel.isVisible() and entry.isVisible())
place(4); check("the menu stays closed when the layout returns", not panel.isVisible())

# Touch trials are independent of the three FPS presets. Never
# infer a map response from the OS or the Qt event count.
commands.clear()
probe = part("probePanel")
probe_arm, action = part("probeArm"), part("probeAction")
phase = part("probePhase")


def probe_text(key):
    return part("probe" + key).property("text")


def preflight(reason, *, apis=1022, flags=23, route=1, size=(768, 1024)):
    tell(preflightApis=apis, preflightChecks=flags, preflightRoute=route, preflightWidth=size[0],
         preflightHeight=size[1], preflightReason=reason)


tap("fpsTest"); tap("probeEntry")
did("opening touch setup only requests a read-only check", (10, 1))
check("fresh touch trial defaults to the guided session without consent",
      probe.isVisible() and panel.property("probeChoice") == 4 and not probe_arm.isEnabled()
      and "No automatic input" in probe_text("Outcome") and "Lift" in probe_text("Guide"))
look("One visit - setup")
tap("probeArm"); did("cannot arm with parked box empty")
tap("probeParked"); check("confirmation enables just this choice", probe_arm.isEnabled())
tap("probeManual"); check("manual requires fresh confirmation", not probe_arm.isEnabled())
check("SendInput cannot be selected", part("probeAuto") is None)
panel.setProperty("probeChoice", 2)
tap("probeParked"); tap("probeArm")
check("obsolete auto mode cannot be armed", not probe_arm.isEnabled())
tap("probeManual")
tap("probeInfo")
check("details replace setup and mark missing data as unknown", part("probeChecks").isVisible()
      and not probe.isVisible() and probe_text("Check1") == "Unknown" and probe_text("Api0") == "Unknown")
did("unknown checks cannot send input or arm")
preflight(1, apis=510, flags=0, route=0, size=(0, 0))
look("Preflight - unsupported")
check("unused SendInput is hidden and dimensions are unknown",
      probe_text("Result") == "Read-only checks" and not part("probeApi0").isVisible()
      and probe_text("Api9") == "Off" and probe_text("Check1") == "Unknown" and not qr.isVisible())
did("read-only checks never issue an arm or a start")
for bit, api in enumerate(("GetSystemMetrics", "GetForegroundWindow", "WindowFromPoint",
                           "GetWindowThreadProcessId", "GetAsyncKeyState"), start=1):
    preflight(2, apis=1023 ^ (1 << bit))
    check("reports missing " + api, api in probe_text("Outcome") and probe_text("Api%d" % bit) == "Missing"
          and not probe_arm.isEnabled())
    if bit == 4:
        look("Preflight - missing owner API")
preflight(2, apis=1023 ^ (64 | 128 | 256), flags=16, route=0)
check("missing GUI thread route is explicit", "No GUI" in probe_text("Outcome"))
preflight(3, size=(1024, 768))
check("screen shows actual dimensions", "1024 × 768" in probe_text("Outcome") and not probe_arm.isEnabled())
preflight(14, apis=511)
check("missing move filter is reported", "filter" in probe_text("Outcome") and not probe_arm.isEnabled())
preflight(15, flags=23 | 256, route=0)

look("Preflight - conflict")
check("conflicting thread identities are visible", "Conflict" in probe_text("Identity")
      and "disagree" in probe_text("Outcome"))
tap("probeInfo"); did("refresh is read-only", (10, 1))
check("refresh discards stale availability", probe_text("Api6") == "Unknown" and probe_text("Check1") == "Unknown")
preflight(0, apis=1023 ^ 64, flags=22, route=2)
look("Preflight - Qt fallback")
check("Qt fallback is distinct from the missing CE API and pending sync",
      probe_text("Api6") == "Missing" and probe_text("Check7") == "ID read"
      and "Qt thread ID (fallback)" in probe_text("Route") and "Pending" in probe_text("Sync")
      and probe_text("Check1") == "768 × 1024" and probe_text("Check3") == "At start")
preflight(0, apis=1023 ^ (64 | 128), flags=20, route=3)
check("Qt window fallback is explicit", "window owner (fallback)" in probe_text("Route")
      and probe_text("Check8") == "Valid")
tap("testBack"); look("Preflight - window fallback")
tap("probeParked")
check("read-only checks show as such", probe_arm.isEnabled() and "Read-only" in probe_text("Result"))
tap("probeInfo"); tap("probeInfo"); did("refresh with earlier consent cannot arm", (10, 1))
tap("testBack"); check("refresh resets consent", not probe_arm.isEnabled() and not panel.property("parked"))
preflight(0); tap("probeParked"); tap("probeScreen")
check("new choice requires fresh consent", not probe_arm.isEnabled())
tap("probeParked"); tap("testBack"); tap("probeEntry")
did("each setup visit makes a fresh check", (10, 1))
check("back forgets both confirmation and previous selection",
      panel.property("probeChoice") == 4 and not probe_arm.isEnabled())
tap("probeManual"); look("Touch test - manual")
preflight(1, apis=1022)
tap("probeParked"); tap("probeArm"); did("manual arms once without FPS commands", (8, 1))
check("arm clears the parked consent", not probe.isVisible() and not panel.property("parked"))
tell(testDuration=10, probeMode=1, testState=1)
check("manual test remains cancellable while armed",
      "Manual" in part("testHint").property("text") and not part("probeEntry").isEnabled())
tap("testArm"); did("cancel an armed touch trial", (4, 0))
tell(testState=0, probeMode=0)
tap("probeEntry"); did("new check after cancelling manual", (10, 1))
preflight(0); tap("probeAB"); tap("probeParked")
look("Touch test - NAVER")
tap("probeArm"); did("arm only the requested trial", (8, 5))
tell(testState=1, probeMode=5)
look("Touch test - armed")
tap("testBack"); check("arm status is visible outside the panel", "NAVER drag armed" in says())
tell(car=2, live=2, pictureWidth=748, pictureHeight=856, videoFps=42, testElapsed=0)
wait(550); did("connecting never starts an armed touch trial")
look("Touch test - hold")
check("trial reuses both native cutouts, without FPS or ordinary Start",
      not badge.isVisible() and not start.isVisible() and not timer.isVisible() and action.isVisible()
      and action.width() == 144 and action.height() == 64 and action.mapToScene(QPoint(0,0)) == QPoint(10,56)
      and part("probeBadge").mapToScene(QPoint(0,0)) == QPoint(470,56)
      and part("probeBadge").width() == 288 and part("probeBadge").height() == 48)
tap("touch"); did("prepare the map before holding", (3, 1), (3, 0))
tap("probeAction"); did("a tap cannot start or reach the phone")
hold_point = action.mapToScene(QPoint(72,32)).toPoint()


def hold_down():
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, hold_point)


def hold_up():
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, hold_point)
    wait(30)


hold_down(); wait(1300); hold_up(); did("even a full hold requires a clear map confirmation")
tap("naverCheck"); hold_down(); wait(1050); hold_up(); did("a short hold is ignored")
hold_down(); QTest.mouseMove(view, hold_point + QPoint(112,0)); QTest.mouseMove(view, hold_point)
wait(1280); hold_up(); did("leaving and returning to the button cancels the hold")
hold_down(); wait(100); tell(directStatus=11); tell(directStatus=0); wait(1240); hold_up()
did("a temporary display failure invalidates the hold")
check("display loss clears live confirmation", not part("naverCheck").property("checked"))
tap("naverCheck")
hold_down(); wait(1300)
check("a complete hold prompts for release", part("probeActionLabel").property("text") == "Release")
did("no test starts under a finger")
hold_up(); did("only a valid release starts the trial", (9, 1))
tell(testState=2, probeState=1)
check("the three-second countdown has a local stop button",
      part("probeActionLabel").property("text") == "STOP" and "3 s" in phase.property("text"))
hold_down(); did("STOP is immediate on press", (9, 0))
hold_up(); did("STOP release does not restart or reach CarPlay")
tell(probeState=2, testElapsed=3, abCeStatus=2)
look("Touch test - active")
check("NAVER trial calls for no touch", "Hands off" in probe_text("ABTimer"))
tap("touch"); did("NAVER has no manual coordinate report", (3, 1), (3, 0))
QTest.mouseMove(view, QPoint(388, 484))
did("a hover on NAVER produces no move report")
QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, QPoint(388, 484))
QTest.mouseMove(view, QPoint(402, 484))
QTest.mouseMove(view, QPoint(415, 486))
did("only pressed QML moves are counted without coordinates", (3, 1), (14, 1), (14, 1))
tell(probeState=6)
QTest.mouseMove(view, QPoint(427, 486))
QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, QPoint(427, 486))
did("stopping during contact leaves only the normal release", (3, 0))
tell(testState=1, probeMode=1, probeState=0, testElapsed=0)
tap("touch"); did("map setup is outside a manual recording", (3, 1), (3, 0))
hold_down(); wait(1300); hold_up()
did("manual Start reports only the held window point", (9, 2 + 82 + 1024 * 88))
tell(testState=2, probeState=1)
tap("touch"); did("manual countdown has no map report", (3, 1), (3, 0))
tell(probeState=2, testElapsed=2)
check("manual reference asks for one drag", "Drag left" in phase.property("text"))
QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, QPoint(504, 484))
QTest.mouseMove(view, QPoint(264, 484))
QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, QPoint(264, 484))
did("manual first press follows normal down and no movement is reported", (3, 1), (11, 1 + 504 + 1024 * 484), (3, 0))
tap("touch"); did("further manual contacts use the normal pipeline only", (3, 1), (3, 0))
tell(probeState=3, testElapsed=8)
check("watch for movement after the drag", "Watch map" in phase.property("text"))
tell(testElapsed=10)
tap("probeAction"); did("STOP is inactive at the deadline")
tell(probeState=6, probeReason=6, testElapsed=1)
tap("probeAction"); did("STOP cannot fire again after an abort")
check("aborted trial shows the reason number", "Stopped (6)" in phase.property("text"))
tell(testState=3, probeMode=0)
check("the trial cutouts clear on save", not action.isVisible() and not phase.isVisible() and badge.isVisible())
tell(testState=0, live=0, car=1, videoFps=-1, pictureWidth=0, pictureHeight=0, resultProbeMode=2,
     resultProbeState=5, resultProbeReason=1, resultPages=1, resultMs=10000, resultSamples=10, resultGaps=0)
tap("fpsTest")
look("Touch test - unavailable")
check("an unavailable probe shows mode and reason alongside its QR",
      part("probeResult").property("text") == "Auto  ·  Unavailable  (1)"
      and "SendInput" in part("probeResultDetail").property("text") and qr.isEnabled())
check("older records do not claim zero attempts", not part("probeInfo").isVisible()
      and "unknown" in probe_text("Outcome"))
tell(resultProbeReason=15, resultProbeChecks=-1)
check("legacy unknown flags do not imply a thread conflict", probe_text("ResultDetail") == "Internal error")
tell(resultProbeReason=1, resultProbeAttempts=0, resultProbeApis=1022, resultProbeChecks=23, resultProbeRoute=1,
     resultProbeWidth=768, resultProbeHeight=1024)
check("no attempt is distinct from rejection", probe_text("Outcome") == "No input attempted")
tap("probeInfo")
check("saved checks are independent of current preflight", probe_text("Api0") == "Missing"
      and probe_text("Check3") == "Not checked" and not part("probeInfo").isVisible()
      and "Not attempted" in probe_text("Release") and not part("probeSwitch").isVisible())
tap("testBack")
tell(resultProbeState=7, resultProbeReason=9, resultProbeAttempts=1, resultProbeRejected=1,
     resultProbeApis=1023, resultProbeChecks=767)
check("first input rejected is explicit", probe_text("Outcome") == "OS rejected first input")
tell(resultProbeAttempts=8, resultProbeSent=7, resultProbeUpAttempts=1, resultProbeUp=1)
check("partial rejection is distinct from failed down", "rejected part" in probe_text("Outcome"))
tell(resultProbeState=6, resultProbeReason=6, resultProbeAttempts=7, resultProbeRejected=0)
check("stopped drag reports partial OS evidence", "Partial" in probe_text("Outcome"))
tell(resultProbeAttempts=8, resultProbeUpAttempts=2, resultProbeRejected=1)
check("successful release retry alone does not imply rejected movement", "Partial" in probe_text("Outcome"))
tell(resultProbeAttempts=22, resultProbeSent=22, resultProbeUpAttempts=1, resultProbeRejected=0)
check("stopping after OS acceptance still needs a visual check", "visually" in probe_text("ResultDetail"))
tell(resultProbeState=4, resultProbeReason=0)
look("Touch test - recorded")
check("a recorded trial still requires visual confirmation",
      "visual check" in part("probeResultDetail").property("text") and "OS accepted" in probe_text("Outcome"))
tap("probeInfo"); look("Touch test - recorded checks")
check("displays actual live checks, sync and counts in saved details",
      probe_text("Check2") == "Window found" and probe_text("Check3") == "Path matched"
      and probe_text("Check4") == "Owner matched" and "Seen" in probe_text("Sync")
      and "OS accepted  22" in probe_text("Counts") and "Accepted" in probe_text("Release"))
tell(resultProbeRejected=1, resultProbeAttempts=23, resultProbeUpAttempts=2)
check("accepted release retry remains visible", "retry" in probe_text("Outcome") and "Calls  2" in probe_text("Release"))
tell(resultProbeState=7, resultProbeReason=10, resultProbeUp=0, resultProbeSent=21, resultProbeRejected=2)
look("Touch test - failed release")
check("both release attempts rejected", "Rejected" in probe_text("Release") and "Rejected  2" in probe_text("Counts"))
tap("testBack")
check("failed release is visible", "release" in part("probeResultDetail").property("text")
      and "OS rejected release" in probe_text("Outcome"))
tell(resultProbeMode=1, resultProbeState=4, resultProbeReason=0, resultProbeAttempts=0, resultProbeRejected=0,
     resultProbeSent=0, resultProbeUpAttempts=0)
check("manual reference does not claim any replay", "No automatic input" in probe_text("Outcome"))
did("saved details never query the live device")
tell(resultProbeMode=0)
check("a subsequent FPS result restores its original summary",
      not part("probeResult").isVisible() and part("resultIntervals").isVisible() and part("resultTimes").isVisible())
tap("probeEntry"); tap("probeParked"); place(3); place(4); tap("fpsTest"); tap("probeEntry")
check("changing the layout invalidates prior confirmation", not probe_arm.isEnabled())
did("reopening after layout changes requests only new preflights", (10, 1), (10, 1))


def display(bank, fields):
    """Deliver 24 separate native integer property writes, including signed origins with a 32768 bias."""
    assert len(fields) == 24
    for i, value in enumerate(fields):
        root.setProperty("displayWord", ((1 + bank * 24 + i) << 20) + value)
    wait(30)


origin = 32768
before = [31 | (29 << 6), 1, 1, 0, 0, origin - 2, origin, 768, 1024, origin, origin, 768, 1024,
          origin + 10, origin + 56, 748, 856, 0, 0, 0, 0, 0, 0, 0]
connected = [4095, 768, 1024, 768, 1024, origin, origin, 768, 1024, origin, origin, 768, 1024,
             origin + 10, origin + 56, 748, 856, origin, origin, 768, 1024, 63, 21, 9033]
display(0, before)
preflight(3, flags=30, route=2, size=(1, 1))
check("1 x 1 does not replace One visit or silently arm a test",
      panel.property("probeChoice") == 4 and not probe_arm.isEnabled())
tap("probeScreen")
look("Screen check - setup")
check("the independent read-only check remains available",
      panel.property("probeChoice") == 3 and not probe_arm.isEnabled() and "Read-only" in probe_text("Result")
      and "1 × 1" in probe_text("Outcome") and "10 s" in probe_text("Guide"))
tap("probeInfo"); look("Screen check - unplugged")
check("display details distinguish invalid, missing and unobserved sources",
      part("probeDisplay").isVisible() and not part("probeChecks").isVisible()
      and probe_text("Before0") == "1 × 1" and probe_text("Before1") == "No reading"
      and probe_text("Before2") == "768 × 1024\n(-2, 0)" and probe_text("Before5") == "Unavailable"
      and probe_text("Live0") == "—" and not part("probeTarget0").isVisible())
tap("probeSwitch"); look("Screen check - input checks")
check("the input view remains reachable", part("probeChecks").isVisible() and probe_text("Check1") == "1 × 1")
tap("probeSwitch"); tap("probeInfo"); did("refresh requests only the read-only checks", (10, 1))
check("refresh clears stale dimensions", not part("probeDisplay").isVisible() and probe_text("Before0") == "—")
display(0, before)
preflight(3, flags=30, route=2, size=(1, 1))
tap("testBack"); tap("probeParked"); tap("probeManual"); tap("probeArm")
check("changing modes invalidates consent", panel.property("probeChoice") == 1 and not probe_arm.isEnabled())
tap("probeScreen")
check("screen check still requires a fresh parked confirmation", not panel.property("parked") and not probe_arm.isEnabled())
tap("probeParked"); tap("probeArm"); did("read-only mode arms independently", (8, 3))
tell(testState=1, probeMode=3, testElapsed=0, probeState=0, probeReason=0)
look("Screen check - armed")
tell(car=2, live=2, pictureWidth=748, pictureHeight=856, videoFps=42)
wait(550); look("Screen check - hold")
tap("probeAction"); did("screen check requires the long hold on a live map")
hold_down(); QTest.mouseMove(view, QPoint(154, 88)); QTest.mouseMove(view, hold_point)
wait(1300); hold_up(); did("a cancelled screen hold cannot report a point")
QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, QPoint(153, 119))
QTest.mouseMove(view, hold_point); wait(1300)
did("the held press is private until release")
hold_up(); did("screen check reports the original press, not the release", (9, 2 + 153 + 1024 * 119))
tell(testState=2, probeState=3)
look("Screen check - active")
check("the HUD asks for no touch while the screen is sampled", phase.property("text") == "Hands off · 10 s")
tap("touch"); did("screen check never reports map coordinates", (3, 1), (3, 0))
tap("probeAction"); did("screen check supports the same local stop", (9, 0))
display(1, before); display(2, connected)
tell(testState=0, probeMode=0, live=0, car=1, videoFps=-1, pictureWidth=0, pictureHeight=0,
     resultProbeMode=3, resultProbeChecks=30, resultProbeApis=959, resultProbeRoute=2,
     resultProbeWidth=1, resultProbeHeight=1, resultProbeState=4, resultProbeReason=0)
tap("fpsTest"); look("Screen check - result")
check("screen results make no claim of a map response", "Read-only" in probe_text("Outcome")
      and "compare" in probe_text("ResultDetail") and qr.isEnabled())
tap("probeInfo"); look("Screen check - comparison")
check("saved comparison has independent sources with absolute and relative origins",
      probe_text("Before0") == "1 × 1" and probe_text("Live0") == "768 × 1024"
      and probe_text("Live4") == "748 × 856\n(10, 56)" and probe_text("Live5") == "768 × 1024\n(0, 0)"
      and [probe_text("Target%d" % i) for i in range(3)] == ["Match", "Match", "21 / 21"])
display(0, [0] * 24)
display(2, connected[:21] + [21, 18, 9900])
look("Screen check - mismatch")
check("partial path matches and mismatches remain visible after preflight changes", probe_text("Before0") == "1 × 1"
      and [probe_text("Target%d" % i) for i in range(3)] == ["Mismatch", "Mismatch", "18 / 21"])
tap("probeSwitch"); look("Screen check - independent input observations")
check("screen check shows live observations separately from automatic guards",
      [probe_text("Check%d" % i) for i in range(1, 5)] == ["768 × 1024", "Mismatch", "18 / 21", "Mismatch"]
      and "Tap Display" in probe_text("Advice"))
tap("probeSwitch")
display(2, connected[:21] + [0, 0, 10000])
check("unchecked target fields remain unknown", all(probe_text("Target%d" % i) == "Unknown" for i in range(3)))
tap("probeSwitch"); tap("probeSwitch")
check("recorded details have no refresh action", not part("probeInfo").isVisible() and part("probeDisplay").isVisible())
did("display comparison never requests live data")
tap("testBack")

# Raw path misses all 21 main-window points. A converted path with 21
# matches must never override the bad metrics or imply delivery to iOS.
display(2, connected[:1] + [1, 1] + connected[3:21] + [31, 0, 9400])
path = [511, 768, 1024, origin - 12, origin + 56, 3, 0, 2, 4, 5, 7, 0, 21, 0, 0, 0, 0, 21, 15, 1, 2, 0, 0, 0]
display(3, path)
look("CP24 - saved result")
tap("probeInfo"); look("CP24 - converted path")
check("saved CP24 opens directly on the path comparison",
      part("probePath").isVisible() and not part("probeDisplay").isVisible() and not part("probeChecks").isVisible()
      and not part("probeInfo").isVisible() and not part("probeDrag0").isVisible())
check("signed screen origin, client size and exact round trips",
      [probe_text("Geometry%d" % i) for i in range(3)] == ["768 × 1024", "(-12, 56)", "21 / 21"]
      and "9.4 s" in probe_text("PathHeading0"))
check("all six raw classes and converted main hits stay separate",
      [probe_text("Raw%d" % i) for i in range(1, 7)] == ["%d / 21" % n for n in (3, 0, 2, 4, 5, 7)]
      and probe_text("Converted2") == "21 / 21" and "Only the converted" in probe_text("Verdict"))
check("original Start hit, converted hit and round trip",
      [probe_text("Hold%d" % i) for i in range(3)] == ["None", "Main", "Exact"])
check("converted hits preserve the screen reading", "Setup" in probe_text("Guard")
      and "1 × 1" in probe_text("Guard") and not part("probeArm").isVisible())
tap("probeSwitch"); look("CP24 - display")
check("the display comparison still shows the raw result", part("probeDisplay").isVisible()
      and probe_text("Target2") == "0 / 21")
tap("probePathSwitch"); tap("probePathSwitch"); look("CP24 - input")
check("the input checks are one tap from Path", part("probeChecks").isVisible() and "Path" in probe_text("Advice"))
tap("probePathSwitch")
display(3, path[:11] + [0, 0, 0, 21, 0, 0, 19, 7, 3, 4, 0, 0, 0])
check("same GUI is not a main-window match", "Neither" in probe_text("Verdict")
      and [probe_text("Hold%d" % i) for i in range(3)] == ["Child", "Same GUI", "Changed"])
display(3, [511 - 128] + path[1:11] + [0, 17, 0, 0, 0, 0, 16, 3, 5, 6, 0, 0, 0])
look("CP24 - partial conversion")
check("partial conversion never counts failures as window misses", "17 of 21" in probe_text("Verdict")
      and probe_text("Converted2") == "17 / 17" and probe_text("Geometry2") == "16 / 17"
      and probe_text("Hold2") == "Failed")
display(3, [64] + [0] * 4 + [21] + [0] * 12 + [1, 1, 0, 0, 0, 0])
look("CP24 - API unavailable")
check("unavailable conversions are distinct from zero matches", probe_text("Raw2") == "0 / 21"
      and probe_text("Converted2") == "—" and probe_text("Raw3") == "No IsChild"
      and probe_text("Geometry0") == "No API" and probe_text("Hold1") == "No API"
      and "unavailable" in probe_text("Verdict"))
display(3, [15] + [0] * 23)
check("unobserved points have no class or round trip", probe_text("Geometry0") == "No reading"
      and probe_text("Geometry1") == "No reading" and probe_text("Geometry2") == "Not checked"
      and probe_text("Hold0") == "No data" and probe_text("Raw1") == "—")
display(1, connected[:21] + [0, 0, 0])
check("live metrics are shown independently", "Live  1 × 1" in probe_text("Guard"))
display(2, connected[:23] + [10000])
display(3, path[:5] + path[11:17] + path[5:11] + path[17:])
check("only raw hits are distinguished", "Only the raw" in probe_text("Verdict"))
display(3, path[:5] + path[11:17] + path[11:])
check("matching paths preserve independent screen readings", "Both paths hit" in probe_text("Verdict")
      and "Setup" in probe_text("Guard") and "Live" in probe_text("Guard") and "10.0 s" in probe_text("PathHeading0"))
tell(resultProbeMode=1)
display(2, connected[:21] + [31, 0, 0])
display(3, path[:21] + [15, 4, 5])
look("CP24 - manual reference")
check("manual first map point is distinct from Start", part("probeDrag0").isVisible()
      and [probe_text("Drag%d" % i) for i in range(3)] == ["Same GUI", "Other thread", "Exact"]
      and probe_text("Hold1") == "Main")
did("CP24 details never request another sample or send input")
tap("testBack"); tap("probeEntry"); tap("probeInfo")
check("preflight never borrows the saved path", not part("probePathSwitch").isVisible()
      and not part("probePath").isVisible())
did("only preflight checks run on entering setup", (10, 1))
tap("testBack"); tap("testBack")
tell(resultProbeMode=3)
tap("probeInfo")
check("the original saved path survives preflight", part("probePath").isVisible()
      and probe_text("Raw2") == "0 / 21" and probe_text("Converted2") == "21 / 21")
display(3, [0] * 24)
check("records without CP24 fields cannot inherit a comparison", not part("probePathSwitch").isVisible()
      and not part("probePath").isVisible() and part("probeChecks").isVisible())
tap("testBack"); tap("probeInfo")
check("older Screen check Details still opens Display", part("probeDisplay").isVisible())
display(1, [0] * 24); display(2, [0] * 24)
check("a legacy result cannot inherit a previous display comparison", not part("probeSwitch").isVisible()
      and not part("probeDisplay").isVisible() and part("probeChecks").isVisible())

# CP25. Guided swipes remain independent of the 1 x 1 Auto restriction.
tap("testBack"); tap("probeEntry"); did("one visit starts only a disconnected check", (10, 1))
preflight(3, flags=30, route=2, size=(1, 1))
tap("probeParked"); tap("probeManual"); tap("probeVisit")
check("switching to One visit invalidates consent", not probe_arm.isEnabled())
tap("probeParked"); tap("probeArm"); did("one visit arms without automatic input", (8, 4))
tell(testDuration=24, probeMode=4, testState=1, testElapsed=0, probeState=0, probeReason=0)
check("guided arm explains the hold and permits cancellation",
      "One visit" in part("testHint").property("text") and arm.isEnabled())
tap("testArm"); did("cancel an armed visit", (4, 0))
tell(testState=0, probeMode=0)
tap("probeEntry"); tap("probeParked"); tap("probeArm")
did("the guided trial is independent of SendInput capability", (10, 1), (8, 4))
tell(testState=1, probeMode=4)
tap("testBack")
tell(car=2, live=2, pictureWidth=748, pictureHeight=856, videoFps=42)
wait(550); look("One visit - hold")
check("one visit uses both native openings and hides ordinary tests",
      action.isVisible() and phase.isVisible() and not any(i.isVisible() for i in (badge,start,timer)))
point = QPoint(373, 470)
QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, point)
wait(1300)
QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, point)
tap("probeAction")
did("a long press outside Start neither starts nor records a direction", (3, 1), (3, 0))
hold_down(); wait(1300); hold_up()
did("one visit uses the original start point", (9, 2 + 82 + 1024 * 88))
tell(testState=2, probeState=3)
did("the baseline generates no input")
for step, cue in enumerate(("Hands off", "Swipe left", "Swipe right", "Swipe up", "2 short left swipes", "Hands off")):
    for offset in range(4):
        tell(probeState=3 if step in (0, 5) else 2, testElapsed=4*step+offset)
        check("phase %d at %d s" % (step, 4*step+offset),
              phase.property("text") == "%s · %d s" % (cue, 4-offset)
              and phase.width() < part("probeBadge").width() and part("probeActionLabel").property("text") == "STOP",
              (phase.property("text"), phase.width()))
        if offset == 0:
            look("One visit - phase %d" % step)
    if step == 1:
        for i, (dx,dy,bit) in enumerate(((-24,1,1),(120,32,2),(1,-110,4),(0,90,8),(24,24,16),(12,23,16),(0,0,16))):
            QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, point)
            QTest.mouseMove(view, point+QPoint(dx,dy))
            QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, point+QPoint(dx,dy))
            first = [(11,1 + point.x() + 1024 * point.y())] if not i else []
            did("only the first map point and direction bit precede each release", (3,1), *first, (12,bit), (3,0))
        QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, point)
        wait(1300)
        tell(testElapsed=8)
        QTest.mouseMove(view, point + QPoint(-100, 0))
        QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, point + QPoint(-100, 0))
        did("a held map swipe across a cue boundary releases once without restarting", (3,1), (12,1), (3,0))
        check("the cue advances at eight seconds even while held", phase.property("text") == "Swipe right · 4 s")
tap("probeAction"); did("STOP is still handled locally at 23 seconds", (9,0))
tell(probeState=6, probeReason=6)
tap("probeAction"); did("STOP cannot restart an ended session")
tell(probeMode=0, testState=3)
notice = part("visitStatus")
check("wait for the save result in the existing FPS opening",
      notice.isVisible() and "Saving" in notice.property("text") and not action.isVisible() and not badge.isVisible())
look("One visit - saving")
tell(resultProbeMode=4, resultProbeState=6, resultProbeReason=6, resultProbeDown=4, resultProbeRelease=4,
     resultProbeContacts=3, resultProbeForwarded=3, resultProbeNonzero=1, resultPages=3,
     resultMs=23109, resultSamples=23, resultPartial=1, testState=0)
check("partial storage is visible", notice.isVisible() and "Partial saved" in notice.property("text"))
tell(testError=1)
check("a failed disk write never claims a saved result", "Memory only" in notice.property("text"))
tell(testError=3)
check("a missing recording never claims a saved result", "Check results" in notice.property("text"))
tell(testError=0, resultPartial=0, resultProbeReason=13)
check("a press held at the deadline still shows stopped after a full 24 s",
      "Lift finger" in notice.property("text") and "Stopped" in notice.property("text"))
tell(resultProbeState=4, resultProbeReason=0)
check("the unplug message follows the disk result", "Saved" in notice.property("text"))
look("One visit - saved")
tap("visitStatus"); did("completion does not reserve an input target", (3,1), (3,0))
place(3); place(4)
check("the completion banner is cleared when leaving full view", not notice.isVisible() and badge.isVisible())
tell(live=0, car=1, videoFps=-1, pictureWidth=0, pictureHeight=0, resultPartial=1, resultProbeState=6, resultProbeReason=6)
tap("fpsTest"); look("One visit - stopped")
check("a stopped visit preserves the QR and stop reason", "Partial" in part("resultTitle").property("text")
      and "Stopped" in probe_text("Result") and "Stop pressed" in probe_text("ResultDetail") and qr.isEnabled())
tell(resultProbeState=4, resultProbeReason=0, resultProbeDown=5, resultProbeRelease=5,
     resultProbeContacts=5, resultProbeForwarded=4, resultMs=24000, resultSamples=24, resultPartial=0)
display(1, before); display(2, connected); display(3, path[:21]+[15,1,1])
look("One visit - recorded")
check("the saved counts do not claim a map response", "One visit" in probe_text("Result")
      and "presses  5" in probe_text("Outcome") and "Releases  5" in probe_text("Outcome")
      and "Forward calls  4" in probe_text("ResultDetail") and "all QR" in part("testWarning").property("text"))
tap("probeInfo")
check("the first manual point is shown even if no window was found",
      part("probePath").isVisible() and part("probeDrag0").isVisible() and probe_text("Drag0") == "None")
tap("probePathSwitch"); look("One visit - input")
check("return codes are labelled literally", "Nonzero returns  1" in probe_text("Release")
      and "No automatic input" in probe_text("Release"))
tap("testBack")
check_qr("testQr", 1)
check("the first page reminds drivers to preserve the border", "border" in part("qrGuide").property("text"))
check_qr("qrNext", 2); check_qr("qrNext", 3)
check("review before leaving", "Last page" in part("qrGuide").property("text"))
look("One visit - QR")

# CP30 is opt-in, with the checkbox on the live map separate from Start.
tap("testBack"); tap("probeEntry")
did("NAVER setup only requests a read-only check", (10, 1))
preflight(3, flags=30, route=2, size=(1, 1))
check("NAVER appears first but defaults to a guided session",
      part("probeAB").x() < part("probeVisit").x() and panel.property("probeChoice") == 4)
tap("probeParked"); tap("probeAB"); tap("probeArm")
did("switching to NAVER cannot reuse another selection's consent")
check("the plan lists the direction, distance, cadence and STOP",
      not probe_arm.isEnabled() and panel.property("probeChoice") == 5 and not part("probeInfo").isVisible()
      and "NAVER Map" in probe_text("Result") and "automatic drag" in probe_text("Result")
      and "3 s" in probe_text("PlanA") and "240 px to the right" in probe_text("PlanA")
      and "20 moves of 12 px" in probe_text("PlanB") and "50 ms" in probe_text("PlanB")
      and "top right" in probe_text("Guide") and "STOP" in probe_text("Guide"))
tap("probeParked"); look("NAVER - setup")
check("parked trial can be armed", probe_arm.isEnabled() and probe_arm.property("label") == "Arm NAVER drag")
tap("testBack"); tap("probeEntry")
check("back clears the selection and consent", panel.property("probeChoice") == 4 and not probe_arm.isEnabled())
preflight(3, flags=30, route=2, size=(1, 1))
tap("probeAB"); tap("probeParked"); tap("probeArm")
did("NAVER arms only after fresh confirmation", (10, 1), (8, 5))
tell(testDuration=10, probeMode=5, testElapsed=0, probeState=0, probeReason=0, testState=1)
check("the armed test explains the hold and allows cancellation",
      "NAVER Map" in part("testHint").property("text") and "1.2 s" in part("testHint").property("text") and arm.isEnabled())
tap("testBack")
check("the disconnected screen names the armed test", "NAVER drag armed" in says())
tell(car=2, live=2, pictureWidth=748, pictureHeight=856, videoFps=42)
wait(550); look("NAVER - confirm")
ab_timer, ab_badge = part("probeABTimer"), part("probeBadge")
consent, label = part("naverCheck"), part("naverConsent")
check("a separate parked and clear map confirmation fits in the FPS cutout",
      consent.isVisible() and not consent.property("checked") and not action.property("canStart")
      and "parked" in label.property("text") and "clear" in label.property("text")
      and ab_badge.boundingRect().contains(label.mapRectToItem(ab_badge, label.boundingRect()))
      and not any(i.isVisible() for i in (badge, start, timer, phase)))
tap("naverCheck"); tap("naverCheck"); tap("probeAction")
did("connecting and unchecking cannot start the test or touch the map")
tap("naverCheck"); tap("touch")
did("a manual map change is forwarded normally", (3, 1), (3, 0))
check("a new view of the map requires confirmation", not consent.property("checked"))
QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, QPoint(402, 484))
QTest.mouseMove(view, QPoint(420, 484))
QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, QPoint(420, 484))
did("moving the map before Start does not count QML moves", (3, 1), (3, 0))
tap("naverCheck"); tell(pictureHeight=855); tell(pictureHeight=856)
check("an interrupted session clears consent", not consent.property("checked"))
tap("naverCheck"); look("NAVER - ready")
check("the live checkbox enables only the hold", consent.property("checked") and action.property("canStart"))
tap("probeAction"); hold_down(); wait(1300)
did("neither a tap nor a held finger starts the test")
hold_up(); did("NAVER starts on release without a point report", (9, 1))
check("starting consumes the confirmation", not consent.property("checked"))
tell(testState=2, probeState=1, abCeStatus=0, abCeSent=0, abQtMask=4096)


def check_naver_cue(title, seconds):
    check(title + " fits the badge with STOP available",
          probe_text("Phase") == title and ab_timer.isVisible() and not consent.isVisible()
          and probe_text("ABTimer") == "Hands off · %d s left" % seconds
          and part("probeActionLabel").property("text") == "STOP" and all(
              ab_badge.boundingRect().contains(item.mapRectToItem(ab_badge, item.boundingRect()))
              for item in (phase, ab_timer)), (probe_text("Phase"), probe_text("ABTimer")))


for second in range(3):
    tell(testElapsed=second)
    check_naver_cue("Right drag in %d s" % (3 - second), 10 - second)
look("NAVER - countdown")
check("there is no slider on the map", part("localDragView") is None)
for positions in (1, 11, 21):
    tell(testElapsed=3, probeState=2, abCeStatus=2, abCeSent=positions, abCeMove=0)
    check_naver_cue("Requesting %d / 21 positions" % positions, 7)
look("NAVER - active")
tell(testElapsed=5, probeState=3, abCeStatus=3)
check_naver_cue("Requested · Watch map", 5)
for status, caption in ((4, "API missing"), (5, "Focus lost"), (8, "Stopped")):
    tell(abCeStatus=status)
    check_naver_cue(caption, 5)
did("the HUD issues no automatic commands")
hold_down(); did("STOP interrupts on press", (9, 0))
hold_up(); did("STOP cannot restart a trial")
tell(probeState=6, probeReason=6)
check("a stopped trial hides the countdown", "Stopped (6)" in probe_text("Phase") and not ab_timer.isVisible())
tell(probeMode=0, testState=3)
check("saving waits for disk status", notice.isVisible() and "Saving" in notice.property("text"))
tell(testState=0)
check("an earlier One visit result cannot report a saved NAVER run", "Check results" in notice.property("text"))
tell(resultProbeMode=5, resultProbeState=6, resultProbeReason=6, resultPartial=1, resultMs=5500, resultSamples=5,
     abQtMask=2048, abTouchReady=1, abTouchDown=1, abCeStatus=8, abCeSent=11, abCeDown=1, abCeMove=5, abCeRelease=0,
     abCeUp=1, abPanelContacts=2, abCeForwarded=3, abPanelZero=2, abPanelNonzero=1)
check("a partial NAVER result has the unplug cue", "Partial saved" in notice.property("text"))
tell(car=1, live=0, pictureWidth=0, pictureHeight=0, videoFps=-1, resultProbeAttempts=-1)
tap("fpsTest"); look("NAVER - stopped")
check("the stopped summary has the reason and QR", "NAVER drag" in probe_text("Result")
      and "Stop pressed" in probe_text("ResultDetail") and qr.isEnabled())
tap("probeInfo"); look("NAVER - details")
check("CP30 separates requested events from observed counts",
      part("probeNaverDetails").isVisible() and not part("probePanelDetails").isVisible()
      and not part("probeABDetails").isVisible()
      and [probe_text("Requested%d" % i) for i in range(5)] == ["Available", "Stopped", "Yes", "11 / 21", "Yes"]
      and [probe_text("Observed%d" % i) for i in range(7)] == ["1", "5", "0", "2", "3", "2", "1"])
tell(abTouchReady=0, abTouchDown=0, abCeStatus=4, abCeSent=0, abCeUp=0, resultProbeState=5, resultProbeReason=1)
check("missing mouse_event has no requests", [probe_text("Requested%d" % i) for i in range(5)] ==
      ["Missing", "API missing", "No", "0 / 21", "No"] and "mouse_event" in probe_text("ResultDetail"))
tell(abTouchReady=1, abTouchDown=1, abCeStatus=3, abCeSent=21, abCeUp=1, resultProbeState=4, resultProbeReason=0,
     abCeDown=0, abCeMove=0, abCeRelease=0, abPanelContacts=0, abCeForwarded=0, abPanelZero=0, abPanelNonzero=0,
     resultPartial=0, resultSamples=10, resultMs=10000)
look("NAVER - no observations")
check("a complete request can have no observed input", probe_text("Requested3") == "21 / 21"
      and all(probe_text("Observed%d" % i) == "0" for i in range(7)))
tap("testBack"); look("NAVER - result")
check("no claim of iPhone delivery", "Requested" in probe_text("Outcome")
      and "visually" in probe_text("ResultDetail") and "Qt moves 0" in probe_text("Outcome"))
check_qr("testQr", 1)
tap("testBack")

# The CP31 marker selects the new counters, preserving CP30's B fields.
def trace_values(side, rows):
    return [part("trace%s%d" % (side, i)).property("text") for i in range(rows)]


def verdict():
    return part("traceVerdict").property("text")


tell(abQtMask=4096, abCeMove=18, qmlMoves=16, abCeDown=1, abCeRelease=1, abCeCancel=0,
     diagFlags=1 | 2 | 4 | 8 | 16 | 32 | 128 | 512 | 1024 | 2048 | 4096,
     winDown=1, winMove=21, winUp=1, winCancel=0, cursorSamples=23, cursorChanges=21,
     keySamples=23, keyDowns=21, readAttempts=200, readOk=185, readFail=5, readBusy=10,
     readSkip=37, abPanelContacts=1, abCeForwarded=1, abPanelZero=1, abPanelNonzero=0)
look("CP31 - summary")
check("CP31 summary uses independent QML moves", "QML moves 16" in probe_text("Outcome"))
tap("probeInfo"); look("CP31 - overview")
check("CP31 lists requests separately from QML and DiPO", part("probeTrace").isVisible()
      and not part("probeNaverDetails").isVisible() and not part("probeABDetails").isVisible()
      and trace_values("Left", 5) == ["Available", "Requested", "Yes", "21 / 21", "Yes"]
      and trace_values("Right", 6) == ["1", "16", "1", "0", "1", "1"])
tap("traceTab1"); look("CP31 - Windows CE")
check("cursor changes and button samples stay separate",
      trace_values("Left", 6) == ["Available", "23", "21", "Valid", "Valid", "Different"]
      and trace_values("Right", 6) == ["Available", "23", "21", "Up", "Yes", "Up"])
tap("traceTab2"); look("CP31 - Qt and QML")
check("window events include unpressed moves while QML counts pressed moves",
      trace_values("Left", 6) == ["1", "21", "1", "0", "18", "Available"]
      and trace_values("Right", 4) == ["1", "16", "1", "0"])
tell(abCeDown=0, abCeRelease=0, abCeCancel=1, qmlMoves=0, winCancel=1)
check("an unmatched Qt press is distinct from a QML cancel", "QML recorded none" in verdict()
      and trace_values("Right", 4) == ["0", "0", "0", "1"] and trace_values("Left", 4)[3] == "1")
tell(abCeDown=1, abCeRelease=1, abCeCancel=0, qmlMoves=16, winCancel=0)
tap("traceTab3"); look("CP31 - DiPO")
check("busy and skipped reads stay distinct and returns are counts",
      trace_values("Left", 6) == ["Seen", "200", "185", "5", "10", "37"]
      and trace_values("Right", 5) == ["Yes", "1", "1", "1", "0"])
tell(abPanelZero=0, abPanelNonzero=1)
check("the return counters are independent", trace_values("Right", 5)[3:] == ["0", "1"])
tell(abCeForwarded=0, abPanelZero=0, abPanelNonzero=0)
check("contact does not imply forwarding", "No forward calls" in verdict())
tell(abPanelContacts=0)
check("successful idle reads can report zero contacts", "No contact observed" in verdict()
      and trace_values("Right", 5) == ["Yes", "0", "0", "—", "—"])
look("CP31 - idle")
tell(diagFlags=2)
check("reads outside the drag cannot validate the drag interval", "No successful reads during" in verdict())
tell(readAttempts=15, readOk=0)
check("failed and busy reads cannot establish idle", "No successful" in verdict()
      and trace_values("Right", 2) == ["No", "—"])
tell(readAttempts=0, readFail=0, readBusy=0)
check("ready without reads stays distinct from unavailable", "No reads attempted" in verdict())
tell(diagFlags=0, cursorSamples=0, cursorChanges=0, keySamples=0, keyDowns=0, abCeCancel=0,
     abTouchDown=0, abCeSent=0, abCeUp=0, abCeStatus=8, abCeDown=0, abCeRelease=0, qmlMoves=0,
     resultProbeState=6, resultProbeReason=2)
look("CP31 - unavailable")
check("unavailable DiPO is not idle", "never reported ready" in verdict())
tap("traceTab2")
check("missing filter never reports measured zeros", "unavailable" in verdict()
      and trace_values("Left", 6) == ["—"] * 5 + ["Missing"])
tell(diagFlags=1, winDown=0, winMove=0, winCancel=0, winUp=0, abCeMove=0)
check("a present but idle filter reports measured zeros", trace_values("Left", 6) == ["0"] * 5 + ["Available"])
tap("traceTab1"); look("CP31 - no OS readings")
check("unavailable APIs are not zero samples", trace_values("Left", 6) == trace_values("Right", 6) == ["Missing"] + ["—"] * 5)
tell(diagFlags=4 | 8 | 16 | 64 | 1024, keySamples=1, keyDowns=1, cursorSamples=1)
check("missing follow-up samples cannot imply release or unchanged cursor",
      trace_values("Left", 6) == ["Available", "1", "—", "Valid", "—", "—"]
      and trace_values("Right", 6) == ["Available", "1", "1", "Down", "—", "—"])
tell(diagFlags=4 | 8 | 16 | 32 | 256 | 1024 | 2048, keySamples=4, cursorSamples=4)
check("valid unchanged cursor and button down after the trial",
      trace_values("Left", 6) == ["Available", "4", "0", "Valid", "Valid", "Same"]
      and trace_values("Right", 6) == ["Available", "4", "1", "Up", "No", "Down"])
tap("testBack"); tap("probeInfo")
check("reopening always starts with the overview", part("probeTrace").property("tab") == 0)
tell(abTouchDown=0, abCeSent=0, abCeUp=0, abCeStatus=4, abTouchReady=0, resultProbeState=5, resultProbeReason=1)
check("a skipped drag is not a missed observation", verdict() == "No press requested.")
tell(abQtMask=2048)
check("legacy CP30 has no diagnostic tabs", not part("probeTrace").isVisible() and part("probeNaverDetails").isVisible())
tap("testBack"); tell(abQtMask=4096)
did("reviewing the CP31 diagnostics never sends commands")
check_qr("testQr", 1)
tap("testBack"); tap("testBack")

# Saved CP29 still uses the original local slider result, including constructor details.
tell(resultProbeMode=5, resultProbeState=6, resultProbeReason=6, resultPartial=1, resultMs=5500, resultSamples=5,
     abQtMask=1536, abQtStatus=4, abCeStatus=8, abCeSent=11, abCeDown=1, abCeMove=10, abCeRelease=0,
     abCeUp=0, abLocalPixels=120, abLocalCancel=1)
tap("fpsTest"); look("Qt and Local - stopped")
check("a stopped CP29 result keeps the reason and QR",
      "Qt + Local" in probe_text("Result") and "Stop pressed" in probe_text("ResultDetail") and qr.isEnabled())
tap("probeInfo"); look("Qt and Local - cancelled")
check("cancelling records progress without a release",
      [probe_text("LocalValue%d" % i) for i in range(8)] == ["Stopped", "11 / 21", "1", "10", "0", "1", "120 px", "No"])
tell(resultProbeState=4, resultProbeReason=0, resultPartial=0, resultSamples=10, resultMs=10000,
     abCeStatus=3, abCeSent=21, abCeMove=20, abCeRelease=1, abCeUp=1, abLocalPixels=240, abLocalCancel=0)
look("Qt and Local - details")
check("B can finish locally without A's Qt APIs",
      part("probePanelDetails").isVisible() and not part("probeABDetails").isVisible()
      and not part("probeQtCtors").isVisible()
      and [probe_text("QtApi%d" % i) for i in range(9)] == ["Missing"] * 3 + ["—"] * 6
      and [probe_text("LocalValue%d" % i) for i in range(9)] ==
      ["Done", "21 / 21", "1", "20", "1", "0", "240 px", "Yes", "App only"]
      and "1 / 20 / 1" in probe_text("PanelLine2") and "No input goes to the phone" in probe_text("PanelLine3"))

# The CP29 extension records six QMouseEvent lookups and the shell's choice.
def ctor_results():
    return [probe_text("QtCtor%d" % i) for i in range(6)]


tell(abQtCtors=512)
check("without Qt5Gui the six constructors are untested",
      part("probeQtCtors").isVisible() and ctor_results() == ["—"] * 6
      and probe_text("QtCtorChoice").endswith("None"))
tell(abQtMask=1536 | 7 | 8 | 64 | 256)
look("Qt and Local - missing constructors")
check("six absent exports are different from an absent library",
      ctor_results() == ["Missing"] * 6 and probe_text("QtApi5") == "Missing"
      and probe_text("QtCtorChoice").endswith("None"))
check("constructor rows distinguish the two flag types",
      [probe_text("QtCtorType%d" % i) for i in range(2)] == ["QFlags", "uint"])
for choice, label in enumerate(("QFlags · 1 point", "QFlags · 2 points", "QFlags · 3 points",
                                "uint · 1 point", "uint · 2 points", "uint · 3 points"), 1):
    tell(abQtMask=1536 | 2 | 32, abQtCtors=512 | (choice << 6) | (1 << (choice - 1)))
    check(label + " can be selected even when other APIs prevent sending",
          ctor_results() == ["Found" if i == choice else "Missing" for i in range(1, 7)]
          and probe_text("QtCtorChoice") == "Selected    " + label
          and probe_text("QtApi5") == "Found" and "No API" in probe_text("Outcome"))
look("Qt and Local - selected but unavailable")
tell(abQtMask=2047, abQtCtors=512 | (2 << 6) | 63, abQtStatus=3, abQtSent=21, abQtUp=1,
     abQtDown=1, abQtMove=20, abQtRelease=1, abQtContacts=1, abQtForwarded=22)
look("Qt and Local - all constructors")
check("the selected constructor, observed A counts and B slider remain separate",
      ctor_results() == ["Found"] * 6 and probe_text("QtCtorChoice").endswith("QFlags · 2 points")
      and "1 / 20 / 1" in probe_text("PanelLine0") and "contacts  1" in probe_text("PanelLine1")
      and "Forward calls  22" in probe_text("PanelLine1") and probe_text("LocalValue6") == "240 px")
tell(abQtMask=1536, abQtCtors=0, abQtStatus=4, abQtSent=0, abQtUp=0,
     abQtDown=0, abQtMove=0, abQtRelease=0, abQtContacts=0, abQtForwarded=0)
check("the original CP29 layout returns without stale lookup results",
      not part("probeQtCtors").isVisible() and "No input goes to the phone" in probe_text("PanelLine3"))
tap("testBack"); look("Qt and Local - result")
check("A and B have independent results", "No API" in probe_text("Outcome") and "B · Local" in probe_text("Outcome")
      and "Done" in probe_text("Outcome") and "App only" in probe_text("ResultDetail")
      and "240 px" in probe_text("ResultDetail") and "20 moves" in probe_text("ResultDetail"))
did("viewing local evidence sends no commands")
check_qr("testQr", 1)
tap("testBack")

# Saved CP26, CP27 and CP28 records must retain their original B semantics.
tell(resultProbeState=6, resultProbeReason=6, resultPartial=1, resultMs=9300, resultSamples=9,
     abQtMask=0, abQtStatus=3, abCeStatus=8,
     abQtSent=21, abQtUp=1, abQtDown=1, abQtMove=20, abQtRelease=1, abQtForwarded=22,
     abCeSent=21, abCeUp=1, abCeDown=1, abCeMove=18, abCeRelease=1, abCeForwarded=20, abCeHover=0)
look("AB - stopped")
check("stopped A/B preserves counts and the reason",
      "A/B test" in probe_text("Result") and "Stop pressed" in probe_text("ResultDetail")
      and "A · Qt" in probe_text("Outcome") and "B · CE" in probe_text("Outcome") and qr.isEnabled())
tell(resultProbeState=4, resultProbeReason=0, resultPartial=0, resultSamples=10, resultMs=10000, abCeStatus=3)
tap("probeInfo"); look("AB - comparison")
check("the A/B table is independent of prior input and display readings",
      part("probeABDetails").isVisible() and not any(part("probe" + key).isVisible()
      for key in ("Checks", "Display", "Switch", "Path", "Counts", "Info")))
check("Qt and CE evidence stays separate", [probe_text("ABQt%d" % i) for i in range(8)]
      == ["Events sent", "Direct", "21 / 21", "Yes", "1", "20", "1", "22"] and
      [probe_text("ABCe%d" % i) for i in range(8)] == ["Events sent", "Direct", "21 / 21", "Yes", "1", "18", "1", "20"])
tell(abCeStatus=7, abCeSent=1, abCeUp=0, abCeDown=0, abCeMove=0, abCeRelease=0, abCeForwarded=0)
check("rejected first CE press is a direct attempt even without a Qt event",
      [probe_text("ABCe%d" % i) for i in (0, 1, 2, 4)] == ["Rejected", "Direct", "1 / 21", "0"])
tell(abCeStatus=1, abCeSent=0, abCeHover=1)
check("CP26 hover-only results are retained", probe_text("ABCe0") == "Hover only" and probe_text("ABCe1") == "1 hover call")
tell(abCeStatus=6, abCeHover=2)
look("AB - no hover match")
check("CP26 unconfirmed hover leaves the drag unmeasured",
      probe_text("ABCe0") == "No hover match" and probe_text("ABCe1") == "2 hover calls"
      and all(probe_text("ABCe%d" % i) == "—" for i in range(2, 8)))
tell(abCeStatus=8, abCeHover=0, abCeDown=1)
check("an unexpected press remains visible before a skipped drag",
      probe_text("ABCe0") == "Interrupted" and probe_text("ABCe4") == "1"
      and all(probe_text("ABCe%d" % i) == "—" for i in (1, 2, 3, 5, 6, 7)))
tell(abQtStatus=10, abQtSent=1, abQtDown=0, abQtMove=0, abQtRelease=0, abQtForwarded=0, abCeStatus=9,
     abCeSent=9, abCeHover=0, resultProbeState=6, resultProbeReason=10)
check("missing local press and failed release are distinct",
      probe_text("ABQt0") == "No Qt press" and probe_text("ABQt4") == "0"
      and probe_text("ABCe0") == "Release failed" and probe_text("ABCe3") == "No")
tap("testBack"); look("AB - result")
check("release failure makes no assumption about retries", probe_text("ResultDetail").startswith("Release failed"))
tell(resultProbeState=4, resultProbeReason=0, abCeStatus=4, abCeSent=0, abCeDown=0)
check("results leave map motion to observation and preserve the QR",
      "visually" in probe_text("ResultDetail") and "all QR" in part("testWarning").property("text"))
tell(abQtMask=512 | 7 | 8 | 64 | 256, abQtStatus=4, abQtSent=0, abQtUp=0, abQtContacts=0,
     abPanelFlags=255, abWithheld=1, abPanelContacts=1, abCeStatus=3, abCeDown=1, abCeMove=66,
     abCeRelease=1, abCeForwarded=1, abPanelZero=1, abPanelNonzero=0)
look("Qt and DiPO - result")
check("CP28 result lists observation and API status without CE",
      "Qt + DiPO" in probe_text("Result") and "No API" in probe_text("Outcome")
      and "B · DiPO" in probe_text("Outcome") and "Forward called" in probe_text("Outcome")
      and "Contacts  1" in probe_text("ResultDetail") and qr.isEnabled())
tap("probeInfo")
look("Qt and DiPO - missing ctor")
check("CP28 shows individual Qt APIs and library availability",
      part("probePanelDetails").isVisible() and not part("probeABDetails").isVisible()
      and not part("probeQtCtors").isVisible()
      and [probe_text("QtApi%d" % i) for i in range(9)] ==
      ["Found", "Found", "Found", "Found", "Missing", "Missing", "Found", "Missing", "Found"])
check("DiPO readiness and manual evidence are independent of missing Qt",
      [probe_text("PanelApi%d" % i) for i in range(9)] == ["Found"] * 4 + ["Yes"] * 4 + ["1"]
      and "1 / 66 / 1" in probe_text("PanelLine2") and "Zero  1" in probe_text("PanelLine3"))
tell(abQtMask=512, abPanelFlags=0, abWithheld=0, abCeForwarded=0, abPanelContacts=0, abPanelZero=0)
look("Qt and DiPO - no libraries")
check("unavailable libraries never claim a child export was queried",
      [probe_text("QtApi%d" % i) for i in range(9)] == ["Missing"] * 3 + ["—"] * 6
      and "No contact" in probe_text("Outcome"))
tell(abQtMask=519, abPanelFlags=1, abCeStatus=8, resultProbeState=6, resultProbeReason=6)
look("Qt and DiPO - missing exports")
check("loaded libraries and absent exports remain distinct after STOP",
      [probe_text("QtApi%d" % i) for i in range(9)] == ["Found"] * 3 + ["Missing"] * 6
      and [probe_text("PanelApi%d" % i) for i in range(4)] == ["Found"] + ["Missing"] * 3
      and "Stopped" in probe_text("Outcome"))
tell(abQtMask=1023, abQtStatus=3, abQtDown=1, abQtMove=20, abQtRelease=1, abQtContacts=0,
     abCeStatus=3, abPanelFlags=63, abWithheld=1, abPanelContacts=1, resultProbeState=4, resultProbeReason=0)
look("Qt and DiPO - no forward")
check("contact alone does not imply a forwarding call", "Contact only" in probe_text("Outcome")
      and "1 / 20 / 1" in probe_text("PanelLine0") and "Forward calls  0" in probe_text("PanelLine1"))
tap("testBack")
did("reviewing results never sends more input")
check_qr("testQr", 1)
tap("testBack"); tell(resultProbeMode=0)
check("an ordinary result cannot reuse the A/B summary", not part("probeResult").isVisible() and part("resultTimes").isVisible())
view.engine().removeUrlInterceptor(image_url)
warnings = [w for w in warnings if "Injection of parameters" not in w]      # Qt 6 wants another way to write it, which Qt 5.1 does not know
check("no warnings from the page", not warnings, warnings)
sys.exit(1 if failed else 0)
