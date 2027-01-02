/* shell.cpp - the app's dealings with the unit's HMI: where on the screen it may draw, and when. Also what goes
 * between the page (qml/) and the rest: the buttons, and how things stand.
 *
 * From SPAppstore, view/shell.cpp, by way of SensusAuto and SensusMirror. The sequence follows sls13n's sensus-sdk.
 *
 * Built with ihu/toolchain.py and no Qt headers, so the object that receives Qt signals has its
 * meta-object written out by hand below (what moc would generate for a class with a signal and ten slots). */
#include "view.h"
#include "fps_test.h"

/* ---- meta-object of ViewShell ------------------------------------------------ */

static const struct {
  QByteArrayData data[13];
  char chars[100];
} shell_strings = {
  { /* offset = where the text starts, counted from its own entry */
    { -1, 9, 0, 13 * 16 - 0 * 16 + 0 },       /* 0 "ViewShell" */
    { -1, 6, 0, 13 * 16 - 1 * 16 + 10 },      /* 1 "onWill" */
    { -1, 0, 0, 13 * 16 - 2 * 16 + 17 },      /* 2 "" */
    { -1, 5, 0, 13 * 16 - 3 * 16 + 18 },      /* 3 "onDid" */
    { -1, 7, 0, 13 * 16 - 4 * 16 + 24 },      /* 4 "onFrame" */
    { -1, 6, 0, 13 * 16 - 5 * 16 + 32 },      /* 5 "onFull" */
    { -1, 9, 0, 13 * 16 - 6 * 16 + 39 },      /* 6 "onCommand" */
    { -1, 6, 0, 13 * 16 - 7 * 16 + 49 },      /* 7 "onDraw" */
    { -1, 4, 0, 13 * 16 - 8 * 16 + 56 },      /* 8 "came" */
    { -1, 9, 0, 13 * 16 - 9 * 16 + 61 },      /* 9 "onPicture" */
    { -1, 9, 0, 13 * 16 - 10 * 16 + 71 },     /* 10 "onRelease" */
    { -1, 6, 0, 13 * 16 - 11 * 16 + 81 },     /* 11 "onSync" */
    { -1, 11, 0, 13 * 16 - 12 * 16 + 88 },    /* 12 "onAfterSync" */
  },
  "ViewShell\0onWill\0\0onDid\0onFrame\0onFull\0onCommand\0onDraw\0came\0onPicture\0onRelease\0onSync\0onAfterSync"
};

static const unsigned shell_data[] = {
  7,        /* revision */
  0,        /* class name */
  0, 0,     /* class info */
  11, 14,   /* methods: count, offset */
  0, 0,     /* properties */
  0, 0,     /* enums */
  0, 0,     /* constructors */
  0,        /* flags */
  1,        /* signal count */
  /* the signal, which has to be first: name, argc, parameters, tag, flags (public signal) */
  8, 0, 69, 2, 0x06,
  /* slots: the same, flags (public slot) */
  1, 0, 70, 2, 0x0a,
  3, 0, 71, 2, 0x0a,
  4, 0, 72, 2, 0x0a,
  5, 0, 73, 2, 0x0a,
  6, 0, 74, 2, 0x0a,
  7, 0, 75, 2, 0x0a,
  9, 0, 76, 2, 0x0a,
  10, 0, 77, 2, 0x0a,
  11, 0, 78, 2, 0x0a,
  12, 0, 79, 2, 0x0a,
  /* parameters: return type only (QMetaType::Void) */
  43, 43, 43, 43, 43, 43, 43, 43, 43, 43, 43,
  0
};

class ViewShell;
static void shell_static_metacall(QObject *o, QMetaObject::Call c, int id, void **a);
static QMetaObject shell_meta = { { 0 /* QObject's, set at start */, &shell_strings, shell_data, shell_static_metacall, 0, 0 } };

/* ---- the collapsed tile ----------------------------------------------------------- */

/* What the home screen shows while the app's tile is collapsed, or another app is in it, is what the app itself
 * registers: a name and a picture (QIVIBuiltInSystemUI::registerAppDescriptions). The manifest's icons are for the
 * menu. The unit draws the last description over the open app too, so there it has to be empty. (As in sls13n's
 * sensus-capture, MIT licence, whose tile shows both on a car.)
 * The three strings are passed as addresses, and the function called destroys them. Each text has room for 63 bytes. */
typedef void (*register_fn)(void *ui, void *name, void *spoken, void *picture, int slider, unsigned, unsigned, unsigned, int);
static register_fn register_app;
static wchar_t tile_picture[320];

static void put_text(void *at, const wchar_t *s) { new (at) QString(QString::fromWCharArray((const ushort_t *)s, (int)ihu_wcslen(s))); }

static void describe(QIVIBuiltInSystemUI *ui, bool collapsed)
{
  void *text[3];
  if (!register_app) return;
  put_text(&text[0], collapsed ? L"" APP_NAME : L"");
  put_text(&text[1], L"");
  put_text(&text[2], collapsed ? tile_picture : L"");
  register_app(ui, &text[0], &text[1], &text[2], 0, 0, 0, 0, 0);
  LOG("[view] tile: %s", collapsed ? "name and picture given" : "cleared, the app is open");
}

static bool same(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return *a == *b; }

/* Without anti-aliasing the unit has much less to draw. All apps so far have it on, so it may be that no window comes up without. Hence the
 * mark data\\plain-try, made when the window is first shown and gone with the first frame: a start that finds it has anti-aliasing on again,
 * and leaves the mark for all that follow. */
static bool plain;
static wchar_t plain_mark[300];
bool shell_plain()
{
  wsprintfW(plain_mark, L"%splain-try", g_data);
  plain = GetFileAttributesW(plain_mark) == 0xFFFFFFFFu;
  LOG("[view] anti-aliasing: %s", plain ? "off" : "on, as nothing was drawn without it");
  return plain;
}

/* ---- the handshake --------------------------------------------------------------- */

class ViewShell : public QObject {
public:
  QQuickView *const view;

  ViewShell(QQuickView *v, QIVIBuiltInSystemUI *ui)
    : QObject(0), view(v), sysui(ui), timer(0), ticks(0), changing(false), allowed(false), loaded(false), frames(0), blank(0), beat(0),
      described(0), beats(0), seen(0), shown(0), last() {}

  const QMetaObject *metaObject() const override { return &shell_meta; }
  void *qt_metacast(const char *name) override { return name && same(name, "ViewShell") ? this : QObject::qt_metacast(name); }
  int qt_metacall(QMetaObject::Call c, int id, void **a) override
  {
    id = QObject::qt_metacall(c, id, a);
    if (id < 0) return id;
    if (c == QMetaObject::InvokeMetaMethod) {
      if (id < 11) shell_static_metacall(this, c, id, a);
      id -= 11;
    }
    return id;
  }

  QObject *root() { return reinterpret_cast<QObject *>(view->rootObject()); }
  void set(const char *name, int v) { if (root()) root()->setProperty(name, QVariant(v)); }
  /* The HMI is about to change this app's place, or the user has begun to swipe to another pane: say "go
   * ahead" and stay on the screen, as Volvo's own apps do. onDid says how it ended. */
  void onWill()
  {
    LOG("[view] notifyWillSetWidgetState");
    changing = true;
    if (probeActive()) probeBeat(GetTickCount(), 12);
    described = 0;                                     /* given anew after every change, as the unit may have shown another app */
    watch();
    sysui->reportWillSetWidgetStateCompleted(QIVIBuiltInSystemUI::PausingResultNoCapture);
  }

  /* the change is done: take the new place and report at once */
  void onDid()
  {
    LOG("[view] notifyDidSetWidgetState");
    changing = false;
    applyLayout();
    sysui->reportDidSetWidgetStateCompleted(QIVIBuiltInSystemUI::DrawingResultFirstDrawCompleted);
    watch();
  }

  /* No coordinates or finger IDs. Include a short tail for Qt delivery. */
  bool touchWindow(unsigned now)
  {
    if (released && now - touchEnd > 150) released = false;
    return pressed || released;
  }

  /* MouseArea still owns the gesture. When the GUI is delivering movement
   * ahead of a queued picture or timer, use that turn for the newest buffer. */
  bool eventFilter(QObject *watched, QEvent *e) override
  {
    if (!eventType) return false;
    bool trace = probeMode == PROBE_AB && probeActive();
    bool delivery = pressed && !changing && allowed && shown && last.layoutState == 4 &&
                    (fps_status()->state == FPS_ACTIVE || seen != video_buffered());
    if ((!trace && !delivery) || watched != view->object()) return false;
    QEvent::Type type = eventType(e);
    // Pre-QML events include synthesized mouse events and unpressed motion.
    // Do not turn them into extra presses or adjust video scheduling.
    if (trace) {
      switch (type) {
        case QEvent::MouseButtonPress: case QEvent::MouseButtonDblClick: case QEvent::TouchBegin:
          carplay_probe_observe(PROBE_PRESS); break;
        case QEvent::MouseMove: case QEvent::TouchUpdate: carplay_probe_observe(PROBE_MOVE); break;
        case QEvent::MouseButtonRelease: case QEvent::TouchEnd: carplay_probe_observe(PROBE_RELEASE); break;
        case QEvent::TouchCancel: carplay_probe_observe(PROBE_CANCEL); break;
        default: break;
      }
    }
    if (delivery) {
      if (type == QEvent::MouseMove || type == QEvent::TouchUpdate) {
        ++moves;
        if (probeActive()) carplay_probe_note(PROBE_MOVE);
        if (!(activeProfile() & 1) && seen != video_buffered()) requestLatest(REQUEST_MOVE);
      }
    }
    return false;
  }

  void watchMovement()
  {
    /* Compare locally. Never store or export the underlying thread IDs. */
    HANDLE ce = LoadLibraryW(L"coredll.dll");
    if (ce) threadId = (ThreadId)GetProcAddressW(ce, L"GetCurrentThreadId");
    /* Qt 5 on Windows exposes the Windows thread ID. Some CE builds
     * implement the SDK function inline and export no named entry.
     * Resolve the optional ARM32 member against the same QtGui as the
     * view and never substitute the foreground HWND as our own. */
    HANDLE gui = LoadLibraryW(L"Qt5Gui.dll");
    if (gui) {
      winId = (WinId)GetProcAddressW(gui, L"?winId@QWindow@@QBAIXZ");
      if (!winId) winId = (WinId)GetProcAddressW(gui, L"?winId@QWindow@@QBAKXZ");
      windowBox[0] = (WindowInt)GetProcAddressW(gui, L"?x@QWindow@@QBAHXZ");
      windowBox[1] = (WindowInt)GetProcAddressW(gui, L"?y@QWindow@@QBAHXZ");
      windowBox[2] = (WindowInt)GetProcAddressW(gui, L"?width@QWindow@@QBAHXZ");
      windowBox[3] = (WindowInt)GetProcAddressW(gui, L"?height@QWindow@@QBAHXZ");
    }
    /* Keep all Qt exports optional. Older builds never had to import
     * them to start, and the queued signal and timer work without them. */
    typedef void (*Install)(QObject *, QObject *);
    HANDLE core = LoadLibraryW(L"Qt5Core.dll");
    if (core) {
      qtThreadId = (ThreadId)GetProcAddressW(core, L"?currentThreadId@QThread@@SAPAXXZ");
      if (!qtThreadId) qtThreadId = (ThreadId)GetProcAddressW(core, L"?currentThreadId@QThread@@SAKXZ");
      if (!qtThreadId) qtThreadId = (ThreadId)GetProcAddressW(core, L"?currentThreadId@QThread@@SAIXZ");
    }
    guiId = currentThread();
    if (!core) return;
    Install install = (Install)GetProcAddressW(core, L"?installEventFilter@QObject@@QAAXPAV1@@Z");
    eventType = (EventType)GetProcAddressW(core, L"?type@QEvent@@QBA?AW4Type@1@XZ");
    if (install && eventType) install(view->object(), this);
    else eventType = 0;
    LOG("[view] movement updates: %s", install && eventType ? "enabled" : "unavailable");
  }

  unsigned currentThread() const
  {
    unsigned ce = threadId ? threadId() : 0;
    return ce ? ce : (qtThreadId ? qtThreadId() : 0);
  }

  probe_identity probeIdentity() const
  {
    probe_identity id = {};
    id.apis = (threadId ? PROBE_CE_ID : 0) | (qtThreadId ? PROBE_QT_ID : 0) |
              (winId ? PROBE_WIN_ID : 0) | (eventType ? PROBE_FILTER : 0);
    id.ce_id = threadId ? threadId() : 0;
    id.qt_id = qtThreadId ? qtThreadId() : 0;
    if (winId) id.own_window = winId(view->window());
    return id;
  }

  void readDisplay(const probe_identity &id, const probe_info *before, unsigned elapsed, int *out, int *path = 0)
  {
    display_boxes boxes = {};
    if (windowBox[0] && windowBox[1] && windowBox[2] && windowBox[3]) {
      boxes.qt_available = 1;
      for (int i = 0; i < 4; ++i) boxes.qt[i] = windowBox[i](view->window());
    }
    /* The no-SystemUI build uses a synthetic placement. Never report it. */
    if (sysui && last.layoutState == 4) {
      boxes.layout_available = 1;
      boxes.layout[0] = last.x; boxes.layout[1] = last.y;
      boxes.layout[2] = last.width; boxes.layout[3] = last.height;
    }
    carplay_probe_display(&id, &boxes, before, elapsed, out, path);
  }

  void publishDisplay(int bank, const int *values)
  {
    /* A one-based tag in the upper bits keeps consecutive zero values
     * observable through the existing QVariant(int) bridge. */
    for (int i = 0; i < DISPLAY_FIELDS; ++i)
      set("displayWord", ((1 + bank * DISPLAY_FIELDS + i) << 20) | values[i]);
  }

  void preflight()
  {
    probe_identity id = probeIdentity();
    probe_info d;
    carplay_probe_preflight(&id, &d);
    int display[DISPLAY_FIELDS];
    readDisplay(id, &d, 0, display);
    publishDisplay(0, display);
    set("preflightApis", d.apis);
    set("preflightChecks", d.checks | (sawSyncId || __atomic_load_n(&syncThreads, __ATOMIC_RELAXED) ? 8 : 0));
    set("preflightRoute", d.route);
    set("preflightWidth", d.width);
    set("preflightHeight", d.height);
    set("preflightReason", d.reason);  /* publish last, including a repeated result */
  }

  /* Signal, timer and movement share the GUI's generation gate. Only
   * onPicture consumes the notification, even when another path wins. */
  unsigned activeProfile() const { return fps_status()->state == FPS_ACTIVE ? profile : 0; }

  void cancelReminder()
  {
    if (reminderTimer) killTimer(reminderTimer);
    reminderTimer = 0;
    reminderTicket = 0;
  }

  void issueUpdate(unsigned source, int action, bool touching)
  {
    ++origins[(action == UPDATE_FIRST ? 0 : 3) + source - 1];
    if (action != UPDATE_FIRST) {
      ++retries;
      if (action == UPDATE_EARLY) ++early;
      if (touching) ++touchRetries;
    }
    ++pictureRequests;
    if (source == REQUEST_TIMER) ++rescued;
    unsigned start = GetTickCount();
    view->quickWindow()->update();
    unsigned elapsed = GetTickCount() - start;
    ++updates;
    updateMs += elapsed;
    if (elapsed > updateMax) updateMax = elapsed;
  }

  void requestLatest(unsigned source)
  {
    bool fromTimer = source == REQUEST_TIMER;
    if (fromTimer && screen_cleanup_requested()) view->quickWindow()->update();
    if (!shown || !allowed) return;
    unsigned generation = video_buffered();
    if (seen != generation) {
      seen = generation;
      unsigned now = GetTickCount();
      bool touching = last.layoutState == 4 && touchWindow(now);
      unsigned ticket, delay;
      int action = screen_requested(touching, source, activeProfile() & 2, &ticket, &delay);
      if (reminderTimer && reminderTicket != ticket) cancelReminder();
      if (action == UPDATE_HELD) {
        ++held;
        if (touching) ++touchHeld;
        if (ticket && !reminderTimer && !changing) {
          reminderTicket = ticket;
          reminderTimer = startTimer((int)delay, Qt::PreciseTimer);
        }
        return;
      }
      issueUpdate(source, action, touching);
    }
  }

  void onPicture()
  {
    unsigned sent = __atomic_exchange_n(&coming, 0u, __ATOMIC_ACQ_REL);
    if (sent && counting && (!manualTest(FPS_ACTIVE) || (int)(sent - testStarted) >= 0)) {
      unsigned now = GetTickCount(), delay = now - sent;
      if (delay < 2500) {
        queueTotal += delay; ++queueCount;
        if (delay > queueMax) queueMax = delay;
        if (touchWindow(now)) {
          ++touchSignals; touchQueue += delay;
          if (delay > touchMax) touchMax = delay;
        }
      }
    }
    requestLatest(REQUEST_SIGNAL);
  }

  /* Only delivery of the actual signal may clear its pending timestamp. */
  void came() {
    unsigned empty = 0, t = GetTickCount();
    if (__atomic_compare_exchange_n(&coming, &empty, t ? t : 1u, 0, __ATOMIC_RELEASE, __ATOMIC_RELAXED))
      QMetaObject::activate(this, &shell_meta, 0, 0);
    else
      __atomic_add_fetch(&merged, 1u, __ATOMIC_RELAXED);
  }

  /* Direct on the render thread. Keep the file operation and Qt objects on the GUI thread. */
  void onFrame() {
    screen_swapped();
    __atomic_add_fetch(&frames, 1u, __ATOMIC_RELAXED);
  }
  void onSync() {
    screen_sync();
    unsigned id = currentThread();
    if (id) __atomic_fetch_or(&syncThreads, !guiId ? 8u : id == guiId ? 2u : 4u, __ATOMIC_RELAXED);
  }
  unsigned frameCount() const { return __atomic_load_n(&frames, __ATOMIC_RELAXED); }

  void onFull()
  {
    if (!carplay_allow_full_request()) return;           /* opening timer or tile tap underneath a camera */
    LOG("[view] full screen asked for");
    if (sysui) sysui->requestFullScreenView();
  }

  void resumeAfterCamera()
  {
    if (!sysui || changing || !carplay_camera_ready()) return;
    /* A long camera session can outlast the normal six-second layout watch.
     * Refresh before deciding and let a Home transition settle. Never raise
     * a closed app, retry a declined request or force a window activation. */
    applyLayout();
    if (changing || !carplay_camera_consume()) return;
    if (!allowed || !shown || carplay_link != LINK_PHONE || carplay_live != LIVE_YES ||
        carplay_w != FULL_W || carplay_h != FULL_H) return;
    if (last.layoutState == 4) {
      view->quickWindow()->update();
    } else if (last.layoutState == 3 && last.width > 0 && last.height > 0) {
      LOG("[view] camera ended, video resumed in tile: requesting full view once");
      sysui->requestFullScreenView();
      watch();                                         /* a grant may also arrive without a widget signal */
    }
  }

  bool manualTest(int state) const
  {
    const fps_view *v = fps_status();
    return (v->duration == FPS_MANUAL_SECONDS || v->duration == FPS_PROBE_SECONDS ||
            v->duration == FPS_VISIT_SECONDS) && v->state == state;
  }

  bool probeActive() const
  {
    return probeMode && fps_status()->state == FPS_ACTIVE &&
           fps_status()->duration == (probeMode == PROBE_VISIT ? FPS_VISIT_SECONDS : FPS_PROBE_SECONDS);
  }

  int abCache[43] = {};

  void publishAB(const int *ab)
  {
    // Legacy records keep their original meanings. CP30 counts
    // submitted coordinates and independently observed events.
    enum { both, legacy, local, touch, observed, diag, originalA };
    static const struct { const char *name; unsigned char index, scope; } fields[] = {
        {"abQtStatus",0,originalA}, {"abQtSent",1,originalA}, {"abQtUp",2,originalA}, {"abQtDown",3,originalA},
        {"abQtMove",4,originalA}, {"abQtRelease",5,originalA}, {"abQtForwarded",8,originalA},
        {"abCeStatus",16,both}, {"abCeSent",17,both}, {"abCeUp",18,both}, {"abCeDown",19,both},
        {"abCeMove",20,both}, {"abCeRelease",21,both}, {"abCeForwarded",24,observed}, {"abCeHover",27,legacy},
        {"abQtMask",11,both}, {"abQtContacts",7,originalA}, {"abPanelContacts",23,observed}, {"abPanelFlags",27,legacy},
        {"abWithheld",28,legacy}, {"abPanelZero",25,observed}, {"abPanelNonzero",26,observed},
        {"abTouchReady",28,touch}, {"abTouchDown",31,touch},
        {"abLocalPixels",27,local}, {"abLocalCancel",22,local}, {"abQtCtors",12,local},
        {"winDown",0,diag}, {"winMove",1,diag}, {"winUp",2,diag}, {"winCancel",3,diag},
        {"qmlMoves",4,diag}, {"readAttempts",5,diag}, {"readOk",6,diag}, {"readFail",7,diag},
        {"readBusy",8,diag}, {"readSkip",9,diag}, {"diagFlags",10,diag}, {"cursorSamples",12,diag},
        {"cursorChanges",13,diag}, {"keySamples",14,diag}, {"keyDowns",15,diag}, {"abCeCancel",22,diag} };
    static_assert(sizeof fields / sizeof *fields == sizeof abCache / sizeof *abCache, "combined test fields");
    bool cp31 = ab[11] == CP31_MARKER;
    int scope = (cp31 || ab[11] == 2048) ? touch : (ab[11] & 1024) ? local : legacy;
    for (unsigned i = 0; i < sizeof fields / sizeof *fields; ++i) {
      bool used = fields[i].scope == both || fields[i].scope == scope ||
                  (fields[i].scope == observed && scope != local) ||
                  (fields[i].scope == diag && cp31) || (fields[i].scope == originalA && !cp31);
      updateProperty(fields[i].name, used ? ab[fields[i].index] : 0, abCache[i]);
    }
  }

  void probeBeat(unsigned now, int stop = 0)
  {
    if (!probeActive()) return;
    if (!stop && (changing || !allowed || !counting || !shown || last.layoutState != 4)) stop = 12;
    int p[24];
    if (probeMode == PROBE_AB) {
      carplay_ab_tick(now, stop);
      int ab[32];
      carplay_probe_snapshot(p, ab);
      publishAB(ab);
    } else {
      carplay_probe_tick(now, stop);
      carplay_probe_snapshot(p, 0);
    }
    updateProperty("probeReason", p[2], probeReason);
    updateProperty("probeState", p[1], probeState);
  }

  /* Preserve the last interval even on an early STOP. Leave the other
   * ten-second probes' recording and recovery semantics unchanged. */
  void finishStoppedVisit(unsigned now)
  {
    if ((probeMode != PROBE_VISIT && probeMode != PROBE_AB) || !probeActive() || probeState != 6) return;
    unsigned dt = now - sampleTime;
    if (!dt) dt = 1;
    readSample(now, dt <= 2500 ? dt : 0, dt);
    fps_finish();
    publishTest();
  }

  void publishTest()
  {
    const fps_view *v = fps_status();
    if (v->state != FPS_ARMED && v->state != FPS_ACTIVE && probeMode) {
      carplay_probe_finish();
      probeMode = 0;
    }
    if (hasProbe) {
      set("probeMode", probeMode);
      if (!probeActive()) {
        updateProperty("probeReason", 0, probeReason);
        updateProperty("probeState", 0, probeState);
      }
      if (v->state == FPS_IDLE && v->probe_mode == PROBE_AB) publishAB(v->ab);
      set("resultProbeMode", v->probe_mode);
      set("resultProbeState", v->probe_state);
      set("resultProbeReason", v->probe_reason);
      set("resultProbeSent", v->probe_sent);
      set("resultProbeUp", v->probe_up);
      set("resultProbeDown", v->probe_down);
      set("resultProbeRelease", v->probe_release);
      set("resultProbeContacts", v->probe_contacts);
      set("resultProbeForwarded", v->probe_forwarded);
      set("resultProbeNonzero", v->probe_nonzero);
      set("resultProbeApis", v->probe_apis);
      set("resultProbeChecks", v->probe_checks);
      set("resultProbeRoute", v->probe_route);
      set("resultProbeWidth", v->probe_width);
      set("resultProbeHeight", v->probe_height);
      set("resultProbeAttempts", v->probe_attempts);
      set("resultProbeUpAttempts", v->probe_up_attempts);
      set("resultProbeRejected", v->probe_rejected);
      if (v->state == FPS_IDLE && (v->probe_mode || publishedDisplay)) {
        publishDisplay(1, v->display);
        publishDisplay(2, v->display + DISPLAY_FIELDS);
        static_assert(PATH_FIELDS == DISPLAY_FIELDS, "displayWord bank size");
        publishDisplay(3, v->path);
        publishedDisplay = v->probe_mode != 0;
      }
    }
    set("testDuration", v->duration);
    set("testRemaining", v->remaining);
    if (hasStart && !manualTest(FPS_ACTIVE)) updateProperty("testElapsed", 0, timerSeconds);
    set("testHidden", v->hidden);
    set("resultMs", v->elapsed);
    set("resultSamples", v->samples);
    set("resultAvg10", v->avg10);
    set("resultMin", v->low);
    set("resultMax", v->high);
    set("resultP95", v->p95);
    set("resultP99", v->p99);
    set("resultLowMs", v->low_ms);
    set("resultHighMs", v->high_ms);
    set("resultGaps", v->gaps);
    set("resultPartial", v->partial);
    set("resultPages", v->pages);
    set("testError", v->error);
    set("qrReady", v->ready);
    set("testState", v->state);
    int hud = v->hidden ? 0 : HUD_FPS;
    if (manualTest(FPS_ARMED)) hud = HUD_START | HUD_FPS;
    if (probeActive()) hud = HUD_START | HUD_FPS;
    else if (manualTest(FPS_ACTIVE)) hud |= HUD_TIMER;
    screen_fps_corner(counting ? hud : 0);
  }

  /* command(int what, int value) of main.qml */
  /* The optional press observation is a transient point in the QML
   * window, encoded as x + 1024*y. Keep Start separate from the map.
   * No point supplied by QML enters the input path or the log. */
  static bool localPoint(int point, bool start)
  {
    int x = point & 1023, y = point >> 10;
    if (x < FULL_X || x >= FULL_X + FULL_W || y < FULL_Y || y >= FULL_Y + FULL_H) return false;
    return start == (x < FULL_X + 144 && y < FULL_Y + 64);
  }

  void onCommand(void **a)
  {
    if (!a || !a[1] || !a[2]) return;
    int what = *(int *)a[1], v = *(int *)a[2];
    if (what != 3 && what != 9 && what != 11 && what != 12 && what != 13 && what != 14) LOG("[view] command %d, %d", what, v);
    if (what == 1 && v == 1) {
      carplay_resize();                                /* worker checks the disconnected state again */
      lastRestore = carplay_restore_status();
      set("restoreStatus", lastRestore);
    }
    else if (what == 2) carplay_show(v);
    else if (what == 3) {
      if (v == 1 && !screen_direct_status()) {
        // Unexpected presses interrupt the parked test.
        bool passPress = !probeActive() || carplay_probe_note(PROBE_PRESS);
        pressed = true;
        released = false;
        ++touchCount;
        if (passPress) carplay_press();
      } else if ((!v || v == 2) && pressed) {
        if (probeActive()) carplay_probe_note(v == 2 ? PROBE_CANCEL : PROBE_RELEASE);
        pressed = false;
        released = true;
        touchEnd = GetTickCount();
      }
    }
    else if (what == 14 && v == 1 && probeMode == PROBE_AB && probeActive() && pressed) {
      carplay_probe_observe(PROBE_QML_MOVE);
    }
    else if (what == 12 && probeMode == PROBE_VISIT && probeActive() && pressed) {
      carplay_probe_direction(v);
    }
    else if (what == 11 && v > 0 && (probeMode == 1 || probeMode == PROBE_VISIT) &&
             probeActive() && pressed && !livePath[21] &&
             !changing && allowed && shown && last.layoutState == 4 && !screen_direct_status() &&
             carplay_link == LINK_PHONE && carplay_live == LIVE_YES && localPoint(v - 1, false)) {
      /* QML already delivered the ordinary map press. Observe only the
       * first held press in the manual drag phase, never a later retry. */
      int sample[24];
      carplay_probe_snapshot(sample, 0);
      if ((sample[1] == 2 || (probeMode == PROBE_VISIT && sample[1] == 3)) && sample[6] == 1 && sample[14]) {
        probe_identity id = probeIdentity();
        carplay_probe_compare(&id, (v - 1) & 1023, (v - 1) >> 10, livePath + 21);
      }
    }
    else if (what == 7 && v >= 0 && v < 16 && open() && carplay_link == LINK_READY &&
             carplay_live <= LIVE_NO && fps_status()->state == FPS_IDLE) {
      /* Set immediately before arming. Frozen across Start, reconnect and save. */
      profile = (unsigned)v & 3u;
      hudMode = v >> 2;
    }
    else if (what == 10 && v == 1 && hasProbe && last.layoutState == 4 && !changing &&
             carplay_link == LINK_READY && carplay_live <= LIVE_NO && fps_status()->state == FPS_IDLE) {
      preflight();
    }
    else if (what == 8 && (v == 1 || v == PROBE_SCREEN || v == PROBE_VISIT || v == PROBE_AB) && hasProbe && last.layoutState == 4 &&
             !changing && carplay_link == LINK_READY && carplay_live <= LIVE_NO && fps_status()->state == FPS_IDLE) {
      /* Separate reservation from the ordinary duration and Start commands.
       * The local hold-to-start is required once more on the connected map. */
      fps_command(4, v == PROBE_VISIT ? FPS_VISIT_SECONDS : FPS_PROBE_SECONDS, carplay_size == 1 || carplay_size == 2);
      if (fps_status()->state == FPS_ARMED) {
        /* A previous Refresh can belong to a different connection. */
        probe_identity id = probeIdentity();
        probe_info d;
        carplay_probe_preflight(&id, &d);
        readDisplay(id, &d, 0, beforeDisplay);
        profile = 0;
        hudMode = 0;
        probeMode = v;
      }
      publishTest();
    }
    else if (what == 9 && !v && probeActive()) {
      unsigned now = GetTickCount();
      probeBeat(now, 6);
      finishStoppedVisit(now);
    }
    else if ((what == 4 || what == 5) && open() && carplay_link == LINK_READY && carplay_live <= LIVE_NO) {
      if (what == 4 && (v == FPS_PROBE_SECONDS || v == -FPS_PROBE_SECONDS ||
                        v == FPS_VISIT_SECONDS || v == -FPS_VISIT_SECONDS)) return;
      bool manual = v == FPS_MANUAL_SECONDS || v == -FPS_MANUAL_SECONDS;
      fps_command(what, v, hasCounter && (!manual || hasStart) && (carplay_size == 1 || carplay_size == 2));
      publishTest();
    }
    else if (((what == 6 && !probeMode) || (what == 9 && probeMode && !pressed && hasProbe)) &&
             (v == 1 || (what == 9 && probeMode != PROBE_AB && v > 1 && localPoint(v - 2, true))) &&
             hasStart && counting && allowed && shown && !changing &&
             last.layoutState == 4 && carplay_link == LINK_PHONE && carplay_live == LIVE_YES &&
             carplay_w == FULL_W && carplay_h == FULL_H && carplay_allow_full_request() &&
             (!probeMode || !screen_direct_status()) && fps_begin(1)) {
      /* Discard the waiting window. A repeated Start cannot reset the baseline. */
      testStarted = GetTickCount();
      pressed = released = false;
      if (probeMode) {
        probe_identity id = probeIdentity();
        if (probeMode == PROBE_AB) fps_begin_ab();
        probeSyncId = false;
        carplay_probe_begin(probeMode, testStarted, &id);
        readDisplay(id, 0, 0, liveDisplay, livePath);
        for (int i = 18; i < PATH_FIELDS; ++i) livePath[i] = 0;
        if (v > 1) carplay_probe_compare(&id, (v - 2) & 1023, (v - 2) >> 10, livePath + 18);
        recordedStart = false;
        probeBeat(GetTickCount());
      }
      readSample(testStarted, 0);
      publishTest();
      view->quickWindow()->update();
    }
  }

  /* the QML is there: show the window if the unit already gave the app its place */
  bool swapConnected = false;
  void start()
  {
    loaded = true;
    /* Opt in only on a page with the badge and a working swap callback. */
    hasCounter = swapConnected && root() && root()->setProperty("inputFps", QVariant(-1))
                 && root()->setProperty("videoFps", QVariant(-1));
    hasStart = hasCounter && root()->setProperty("testElapsed", QVariant(0));
    hasProbe = hasStart && root()->setProperty("probeMode", QVariant(0));
    fps_init();
    publishTest();
    /* The existing GUI timer also covers delayed queued notifications. */
    beat = startTimer(video_came ? 20 : 10, Qt::CoarseTimer);
    if (!sysui) {                                      /* no way to ask the unit: just show it */
      last.x = 10; last.y = 56; last.width = 748; last.height = 856; last.layoutState = 4;
      place(last);
      render(true);
      return;
    }
    applyLayout();
    watch();
  }

  /* The window covers the whole screen and stays there; the app moves inside it (qml/main.qml). */
  void applyLayout()
  {
    if (!sysui) return;
    SystemUI_LayoutInfo l = sysui->getWidgetAttribute();
    int now = l.layoutState == 2 ? 1 : 2;
    if (described != now) { described = now; describe(sysui, now == 1); }
    if (changing && l.layoutState != 3 && l.layoutState != 4) return;      /* on its way out: as it is until onDid */
    if (l.x != last.x || l.y != last.y || l.width != last.width || l.height != last.height || l.secondaryY != last.secondaryY || l.layoutState != last.layoutState) {
      last = l;
      LOG("[view] layout x=%d y=%d w=%d h=%d free from %d,%d state=%u", l.x, l.y, l.width, l.height, l.secondaryX, l.secondaryY, l.layoutState);
      place(l);
    }
    render(l.layoutState == 3 || l.layoutState == 4);    /* on the home screen, full screen */
  }

  /* Where the part of the tile begins in which touches are the app's. The unit takes those in the strip above, but shows what is drawn there. */
  static int tile_top(const SystemUI_LayoutInfo &l) { return l.layoutState == 3 && l.secondaryY > l.y && l.secondaryY < l.y + l.height - 100 ? l.secondaryY : l.y; }

  void place(const SystemUI_LayoutInfo &l)
  {
    int top = tile_top(l);
    set("safeX", l.x); set("safeY", l.y); set("safeWidth", l.width); set("safeHeight", l.height); set("freeY", top); set("layoutState", (int)l.layoutState);
    show();
  }

  bool open() { return last.layoutState == 3 || last.layoutState == 4; }

  /* the phone's picture: in its own size in full view; in the tile on the home screen its lower part, as wide as that: there are the dock, and in a
   * map the car and the time of arrival. The iPhone has only one
   * size for each connection, and the car's CarPlay program cannot tell it another one meanwhile */
  void show()
  {
    bool full = last.layoutState == 4;
    bool there = carplay_place(full ? PLACE_FULL : open() ? PLACE_TILE : PLACE_NONE, last.x, last.y, last.width, last.height);
    shown = there ? carplay_w * 4096 + carplay_h : 0;
    updateProperty("live", carplay_live, lastLive);
    set("pictureWidth", shown ? carplay_w : 0);
    set("pictureHeight", shown ? carplay_h : 0);
    bool counter = hasCounter && full && there && last.x == FULL_X && last.y == FULL_Y
                   && last.width == FULL_W && last.height == FULL_H && carplay_w == FULL_W && carplay_h == FULL_H;
    if (counter != counting) {
      if (!counter && fps_status()->state == FPS_ACTIVE) {
        unsigned now = GetTickCount(), dt = now - sampleTime;
        if (probeActive()) {
          probeBeat(now, 12);
          if (!dt) dt = 1;
        }
        if (dt >= 250 || probeActive()) readSample(now, dt <= 2500 ? dt : 0, dt);
        fps_finish();
      }
      counting = counter;
      pressed = released = false;
      startSample();
      if (counting) fps_begin(0);
      publishTest();
    }
    view->quickWindow()->update();
  }

protected:
  /* right after a change the unit may not have settled the place yet: ask again for six seconds */
  void timerEvent(QTimerEvent *e) override
  {
    if (e->timerId() == beat) { onBeat(); return; }
    if (reminderTimer && e->timerId() == reminderTimer) {
      unsigned ticket = reminderTicket;
      cancelReminder();
      if (shown && allowed && !changing && last.layoutState == 4 && carplay_live == LIVE_YES &&
          carplay_link == LINK_PHONE && !(activeProfile() & 2) && touchWindow(GetTickCount())) {
        int action = screen_touch_retry(ticket);
        if (action != UPDATE_HELD) issueUpdate(REQUEST_TIMER, action, true);
      }
      return;
    }
    if (!timer || e->timerId() != timer) return;
    applyLayout();
    /* shown for two seconds and nothing drawn: the window is hidden and shown again, which brought the first frame of SPAppstore's early versions */
    if (allowed && !frameCount() && ++blank % 8 == 0) {
      LOG("[view] no frame drawn yet: the window is shown again");
      view->window()->hide();
      view->window()->show();
      view->window()->requestActivate();
      if (blank < 40) ticks = 24;
    }
    if (--ticks <= 0 && timer) { killTimer(timer); timer = 0; LOG("[view] settled: state %u, %u frames drawn", last.layoutState, frameCount()); }
  }

private:
  void updateProperty(const char *name, int value, int &saved)
  {
    if (value != saved && root()) { set(name, value); saved = value; }
  }

  /* The previous sample and the published value can differ for many
   * windows. Only count actual changes suppressed while hidden. */
  struct HudValue { int sample = -2, visible = -2; };
  void hudProperty(int group, const char *name, int value, HudValue &cache)
  {
    bool changed = cache.sample != value;
    cache.sample = value;
    if (fps_status()->state == FPS_ACTIVE &&
        (probeActive() || fps_status()->hidden || (group >= 0 && group != hudMode))) {
      if (changed) ++hudSaved;
      return;
    }
    if (cache.visible != value) {
      updateProperty(name, value, cache.visible);
      ++hudWrites;
    }
  }

  static int meanMs(unsigned total, unsigned count)
  {
    return count ? (int)((total + count / 2) / count) : -1;
  }

  /* Read all stages first, then update QML. These are rates over one common
   * interval, not identities of individual frames. GUI requests can coalesce. */
  void readSample(unsigned now, unsigned elapsed, unsigned window = 0)
  {
    static const char *const names[6] = { "inputFps", "decodeFps", "bufferFps", "requestFps", "drawFps", "videoFps" };
    const bool recording = window && fps_status()->state == FPS_ACTIVE;
    unsigned mergedCount = __atomic_exchange_n(&merged, 0u, __ATOMIC_RELAXED);
    unsigned threads = __atomic_exchange_n(&syncThreads, 0u, __ATOMIC_RELAXED);
    if (threads) sawSyncId = true;
    if (threads && recording && probeActive()) probeSyncId = true;
    int maxInput = -1, longInputs = 0;
    const unsigned inputs = recording ? fps_input_sample(&maxInput, &longInputs) : carplay_inputs();
    const unsigned totals[6] = { inputs, video_decoded(), video_buffered(), pictureRequests,
                                 screen_fresh_draws(), screen_fresh_swaps() };
    unsigned stalls = carplay_queue_stalls();
    screen_timing s;
    screen_read_timing(&s, recording && !elapsed ? -1 : (elapsed && !manualTest(FPS_ARMED)));
    unsigned transfer[12] = {};
    if (!window || recording) video_transfer(transfer);
    sampleTime = now;
    int rates[6];
    for (int i = 0; i < 6; ++i) {
      unsigned delta = totals[i] - sampleFrames[i];
      sampleFrames[i] = totals[i];
      rates[i] = elapsed ? (int)((delta * 1000u + elapsed / 2) / elapsed) : -1;
      hudProperty(i == 5 ? -1 : 0, names[i], rates[i], lastFps[i]);
    }
    hudProperty(0, "queueBlocked", elapsed && stalls != sampleStalls, lastBlocked);
    static const char *const timingNames[5] = { "queueMs", "waitMs", "uploadMs", "submitMs", "swapMs" };
    const unsigned uploads = s.direct + s.copies;
    const int ms[5] = { meanMs(queueTotal, queueCount), meanMs(s.wait, s.waits),
                        meanMs(s.upload, uploads), meanMs(s.submit, s.swaps), meanMs(s.swap, s.swaps) };
    for (int i = 0; i < 5; ++i)
      hudProperty(1, timingNames[i], elapsed ? ms[i] : -1, lastMs[i]);
    static const char *const transferNames[5] = { "ageMs", "copyMs", "yMs", "uvMs", "pairCount" };
    const int path[5] = { meanMs(s.age, s.swaps), meanMs(s.copy, s.copies), meanMs(s.y, uploads),
                          meanMs(s.uv, uploads), uploads ? (int)s.pairs : -1 };
    for (int i = 0; i < 5; ++i)
      hudProperty(2, transferNames[i], elapsed ? path[i] : -1, lastTransfer[i]);
    hudProperty(2, "directFrames", elapsed ? (int)s.direct : 0, lastDirect);
    hudProperty(2, "otherFrames", elapsed ? (int)(s.shared + s.imported) : 0, lastOther);
    hudProperty(2, "transferReason", elapsed && s.swaps ? (int)s.path : 0, lastReason);
    unsigned counts[4];
    video_skip_counts(counts);
    const unsigned skipped = counts[0] + counts[1] + counts[2] + counts[3], replaced = video_replaced();
    static const char *const loadNames[5] = { "skippedRate", "replacedRate", "beatMaxMs", "cpuMs", "wallMs" };
    const int load[5] = {
      elapsed ? (int)(((skipped - lastSkipped) * 1000u + elapsed / 2) / elapsed) : -1,
      elapsed ? (int)(((replaced - lastReplaced) * 1000u + elapsed / 2) / elapsed) : -1,
      maxBeatGap ? (int)maxBeatGap : -1, meanMs(s.cpu_ms, s.cpu_samples), meanMs(s.cpu_wall, s.cpu_samples)
    };
    for (int i = 0; i < 5; ++i)
      hudProperty(3, loadNames[i], elapsed ? load[i] : -1, lastLoad[i]);
    lastSkipped = skipped;
    lastReplaced = replaced;
    if (recording) {
      /* One whitelisted numeric snapshot, using exactly the HUD's counters.
       * Long UI pauses get a duration-only gap rather than zero FPS. */
      int values[FPS_FIELDS] = {
        (int)(window > 3600000 ? 3600000 : window),
        rates[0], rates[1], rates[2], rates[3], rates[4], rates[5],
        ms[0], ms[1], ms[2], ms[3], ms[4],
        path[0], path[1], path[2], path[3], path[4], (int)s.direct, (int)s.copies, (int)s.path,
        load[0], load[1], load[2], load[3], load[4], (int)s.cpu_samples,
        (int)(stalls - sampleStalls), (int)rescued, (int)queueMax, (int)queueCount, (int)s.waits, (int)s.swaps,
        /* CP13: decoder layout, transfer counts and path-specific mean times,
         * input/swap intervals, capability flags and direct upload mean. */
        -1, -1, -1, -1, -1, (int)s.wide_direct, (int)s.bulk,
        meanMs(s.bulk_copy, s.bulk), meanMs(s.copy - s.bulk_copy, s.copies - s.bulk),
        maxInput, (int)s.max_swap_ms, longInputs, (int)s.swap_long,
        upload_clock_state(), (int)s.unpack_rows, meanMs(s.direct_upload, s.direct)
      };
      video_layout(values + 32);
      /* CP14. The four worker totals include copies superseded before draw.
       * Compare them to the baseline taken at Start. The other values are
       * snapshots of decisions that may have happened while waiting. */
      for (int i = 0; i < 11; ++i)
        values[48 + i] = i >= 3 && i < 7 ? (int)(transfer[i] - priorTransfer[i - 3]) : (int)transfer[i];
      for (int i = 0; i < 13; ++i) values[59 + i] = s.trial[i];
      /* CP17 keeps CP16's per-window EGL counts and extends the flags. */
      values[72] = (int)s.shared;     values[73] = (int)s.imported;
      values[74] = (int)s.egl_state;  values[75] = (int)s.egl_reason;
      values[76] = (int)transfer[11]; values[77] = (int)s.egl_flags;
      values[78] = (int)s.pre_shared; values[79] = (int)s.pre_imported;
      /* CP18. Use sample counts and totals, including short windows. */
      values[80] = (int)s.create_n;    values[81] = (int)s.create_ms;
      values[82] = (int)s.destroy_n;   values[83] = (int)s.destroy_ms;
      values[84] = (int)s.reuse_n;     values[85] = (int)s.finish_n;
      values[86] = (int)s.finish_ms;   values[87] = (int)s.finish_max;
      values[88] = (int)touchCount;    values[89] = (int)touchSignals;
      values[90] = (int)touchQueue;    values[91] = (int)touchMax;
      values[92] = (int)s.touch_waits; values[93] = (int)s.touch_wait;
      values[94] = (int)s.touch_wait_max; values[95] = (int)s.cached;
      /* CP19. A merged notification can still result in an update through
       * the timer or input filter. Split WAIT only for matched syncs. */
      values[96] = (int)mergedCount;    values[97] = (int)held;
      values[98] = (int)retries;        values[99] = (int)touchHeld;
      values[100] = (int)touchRetries;  values[101] = (int)updates;
      values[102] = (int)updateMs;      values[103] = (int)updateMax;
      values[104] = (int)s.sync_n;      values[105] = (int)s.sync_ms;
      values[106] = (int)s.sync_max;    values[107] = (int)s.render_ms;
      values[108] = (int)s.render_max;  values[109] = (int)s.touch_sync_n;
      values[110] = (int)s.touch_sync_ms; values[111] = (int)s.touch_render_ms;
      /* CP20. Issued updates and completed waits have different boundaries. */
      values[112] = (int)profile;
      values[113] = (int)((threads & 6u) | (eventType ? 1u : 0u));
      values[114] = (int)moves;
      for (int i = 0; i < 6; ++i) values[115 + i] = (int)origins[i];
      values[121] = (int)early;
      for (int i = 0; i < 4; ++i) values[122 + i] = (int)(counts[i] - skipBase[i]);
      values[126] = (int)hudSaved; values[127] = (int)hudWrites;
      for (int i = 0; i < 3; ++i) {
        values[128 + 2*i] = (int)s.by_source[i][0];
        values[129 + 2*i] = (int)s.by_source[i][1];
      }
      values[134] = (int)s.sync_gt16; values[135] = (int)s.sync_gt40;
      for (int i = 0; i < 16; ++i) values[136 + i] = (int)s.gap[i];
      if (probeActive()) {
        carplay_probe_snapshot(values + 152, (probeMode == PROBE_VISIT || probeMode == PROBE_AB) ? values + 248 : 0);
        if (probeMode == PROBE_VISIT) {
          values[262] = s.after_n;
          values[263] = s.sync_body;
          values[264] = s.sync_body_max;
          values[265] = s.post_sync;
          values[266] = s.post_sync_max;
          values[267] = s.gap_after_age;
          for (int i = 0; i < 12; ++i) values[268+i] = s.extra_gaps[i/6][i%6];
        }
        if (probeSyncId) values[169] |= 8;
        /* Preserve Start. Repeat the read-only path checks during rest
         * windows, keeping them off the guided swipe and Qt paths. */
        if ((probeMode == PROBE_SCREEN || (probeMode == PROBE_VISIT &&
             (now - testStarted < 4000 || now - testStarted >= 20000))) && recordedStart &&
            (values[153] == 3 || values[153] == 4) && elapsed &&
            !changing && shown && last.layoutState == 4 &&
            carplay_link == LINK_PHONE && carplay_live == LIVE_YES)
          readDisplay(probeIdentity(), 0, now - testStarted, liveDisplay, livePath);
        if (elapsed) recordedStart = true;
        static_assert(FPS_FIELDS == 176 + 2 * DISPLAY_FIELDS + PATH_FIELDS + 32, "CP25");
        for (int i = 0; i < DISPLAY_FIELDS; ++i) {
          values[176 + i] = beforeDisplay[i];
          values[176 + DISPLAY_FIELDS + i] = liveDisplay[i];
        }
        for (int i = 0; i < PATH_FIELDS; ++i) values[224 + i] = livePath[i];
      }
      fps_capture(values);
      if (fps_status()->state == FPS_ACTIVE) set("testRemaining", fps_status()->remaining);
      else publishTest();
    }
    if (elapsed) {
      LOGD("[load] skip=%d replaced=%d beatmax=%d cpu=%d wall=%d samples=%u reason=%u",
           load[0], load[1], load[2], load[3], load[4], s.cpu_samples, s.path);
      LOGD("[transfer] age=%d copy=%d y=%d uv=%d pairs=%d direct=%u packed=%u",
           path[0], path[1], path[2], path[3], path[4], s.direct, s.copies);
      LOGD("[pipeline] span=%u in=%d dec=%d buf=%d ui=%d gl=%d fps=%d stalls=%u timer=%u",
           elapsed, rates[0], rates[1], rates[2], rates[3], rates[4], rates[5], stalls - sampleStalls, rescued);
      LOGD("[timing] queue=%d peak=%u beatmax=%u wait=%d upload=%d submit=%d swap=%d signals=%u waits=%u swaps=%u",
           ms[0], queueMax, maxBeatGap, ms[1], ms[2], ms[3], ms[4], queueCount, s.waits, s.swaps);
    }
    if (!window || recording)
      for (int i = 0; i < 4; ++i) priorTransfer[i] = transfer[3 + i];
    queueCount = queueTotal = queueMax = rescued = maxBeatGap = 0;
    touchCount = touchSignals = touchQueue = touchMax = 0;
    held = retries = touchHeld = touchRetries = updates = updateMs = updateMax = 0;
    for (int i = 0; i < 4; ++i) skipBase[i] = counts[i];
    for (int i = 0; i < 6; ++i) origins[i] = 0;
    moves = early = hudSaved = hudWrites = 0;
    lastBeat = now;
    sampleStalls = stalls;
  }

  void startSample() { readSample(GetTickCount(), 0); }

  void sampleFps()
  {
    unsigned now = GetTickCount(), elapsed = now - sampleTime;
    if (elapsed < 1000) return;
    readSample(now, elapsed > 2500 ? 0 : elapsed, elapsed);
  }

  /* Use the existing GUI beat even on a static picture. GetTickCount is also
   * the sample clock, so late beats skip ahead instead of accumulating drift. */
  void manualBeat(unsigned now)
  {
    const unsigned end = (unsigned)fps_status()->duration * 1000u;
    unsigned since = now - testStarted, elapsed = now - sampleTime;
    if (since < end) {
      if (since >= (timerSeconds + 1u) * 1000u) updateProperty("testElapsed", (int)(since / 1000u), timerSeconds);
      /* Fold a short tail into the final sample and stop on the first beat
       * at the deadline, even when the GUI missed a tick. */
      if (elapsed < 1000 || end - since < 250) return;
    }
    readSample(now, elapsed > 2500 ? 0 : elapsed, elapsed);
  }

  void onBeat()
  {
    if (!firstReported && frameCount()) {
      firstReported = true;
      LOG("[view] first frame drawn");
      if (plain) DeleteFileW(plain_mark);
    }
    if (shown != (open() && carplay_live == LIVE_YES ? carplay_w * 4096 + carplay_h : 0)) show();
    if (counting) {
      unsigned now = GetTickCount(), gap = now - lastBeat;
      if (gap > maxBeatGap) maxBeatGap = gap;
      lastBeat = now;
      if (fps_status()->state == FPS_ACTIVE) screen_beat(now);
      if (probeActive()) {
        probeBeat(now);
        finishStoppedVisit(now);
      }
      if (manualTest(FPS_ACTIVE)) manualBeat(now);
    }
    requestLatest(REQUEST_TIMER);
    if (beats++ % (video_came ? 10u : 20u)) return;
    resumeAfterCamera();
    if (fps_poll()) publishTest();
    if (counting && !manualTest(FPS_ACTIVE)) sampleFps();
    updateProperty("car", carplay_link, lastCar);
    updateProperty("size", carplay_size, lastSize);
    updateProperty("live", carplay_live, lastLive);
    updateProperty("restoreStatus", carplay_restore_status(), lastRestore);
    updateProperty("directStatus", shown ? screen_direct_status() : 0, lastDirectStatus);
  }

  void watch()
  {
    ticks = 24;
    if (!timer) timer = startTimer(250, Qt::CoarseTimer);
  }

  void render(bool on)
  {
    if (on == allowed || (on && !loaded)) return;
    allowed = on;
    LOG("[view] window %s", on ? "shown" : "hidden");
    if (!on) { cancelReminder(); view->window()->hide(); return; }
    if (plain && !frameCount()) {
      HANDLE h = CreateFileW(plain_mark, GENERIC_WRITE, 0, 0, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, 0);
      if (h != INVALID_HANDLE_VALUE) CloseHandle(h);
    }
    view->window()->show();
    view->window()->requestActivate();
  }

  QIVIBuiltInSystemUI *sysui;
  int timer, ticks;
  bool changing, allowed, loaded;
  unsigned frames, blank;
  bool firstReported = false;
  bool hasCounter = false, hasStart = false, counting = false;
  bool hasProbe = false;
  int probeMode = 0, probeState = 0, probeReason = 0;
  unsigned testStarted = 0;
  bool pressed = false, released = false;
  unsigned touchEnd = 0, touchCount = 0, touchSignals = 0, touchQueue = 0, touchMax = 0;
  typedef QEvent::Type (*EventType)(const QEvent *);
  EventType eventType = 0;
  typedef DWORD (*ThreadId)();
  typedef HWND (*WinId)(const QWindow *);
  typedef int (*WindowInt)(const QWindow *);
  WindowInt windowBox[4] = {};
  int beforeDisplay[DISPLAY_FIELDS] = {}, liveDisplay[DISPLAY_FIELDS] = {};
  int livePath[PATH_FIELDS] = {};
  bool publishedDisplay = false, recordedStart = false;
  ThreadId threadId = 0, qtThreadId = 0;
  WinId winId = 0;
  bool sawSyncId = false, probeSyncId = false;
  unsigned guiId = 0, syncThreads = 0;
  unsigned profile = 0, moves = 0, origins[6] = {}, early = 0, skipBase[4] = {};
  int hudMode = 0;
  unsigned hudSaved = 0, hudWrites = 0;
  unsigned merged = 0, held = 0, retries = 0, touchHeld = 0, touchRetries = 0;
  unsigned updates = 0, updateMs = 0, updateMax = 0;
  int timerSeconds = 0;
  unsigned sampleTime = 0, sampleFrames[6] = {}, pictureRequests = 0, sampleStalls = 0;
  unsigned priorTransfer[4] = {};
  unsigned lastBeat = 0, maxBeatGap = 0, rescued = 0, queueCount = 0, queueTotal = 0, queueMax = 0;
  HudValue lastMs[5], lastTransfer[5], lastDirect, lastOther;
  unsigned lastSkipped = 0, lastReplaced = 0;
  HudValue lastLoad[5], lastReason, lastFps[6], lastBlocked;
  int lastCar = -99, lastSize = -99, lastLive = -99, lastRestore = -99;
  int lastDirectStatus = 0;
  int beat;                                            /* the timer of onBeat */
  int reminderTimer = 0;
  unsigned reminderTicket = 0;
  int described;                                       /* the tile: 0 to be given, 1 name and picture, 2 empty */
  unsigned beats, seen;
  unsigned coming = 0;                                 /* timestamp of outstanding notification, 0 if none */
  int shown;                                           /* the size of the picture that is on the screen, 0: none */
  SystemUI_LayoutInfo last;
};

static void shell_static_metacall(QObject *o, QMetaObject::Call c, int id, void **a)
{
  ViewShell *s = static_cast<ViewShell *>(o);
  if (c != QMetaObject::InvokeMetaMethod) return;
  if (id == 1) s->onWill();
  else if (id == 2) s->onDid();
  else if (id == 3) s->onFrame();
  else if (id == 4) s->onFull();
  else if (id == 5) s->onCommand(a);
  else if (id == 6) screen_draw();                     /* on Qt's drawing thread: touches nothing of the object */
  else if (id == 7) s->onPicture();
  else if (id == 8) screen_release();
  else if (id == 9) s->onSync();
  else if (id == 10) screen_after_sync();
  else if (id == 0) QMetaObject::activate(o, &shell_meta, 0, 0);
}

static ViewShell *the_shell;
static void picture_came() { the_shell->came(); }

static bool link_signal(QObject *sender, const char *signal, QObject *receiver, const char *slot, const char *what, Qt::ConnectionType how = Qt::AutoConnection)
{
  /* "2" and "1" are what Qt's SIGNAL() and SLOT() macros put in front */
  QMetaObject::Connection c = QObject::connect(sender, signal, receiver, slot, how);
  LOG("[view] connect %s: %s", what, c.d_ptr ? "ok" : "FAILED");
  return c.d_ptr != 0;
}

/* ---- IVIExtension.dll, loaded while running ------------------------------------------ */

struct LateImport { void **slot; const char *name; };
extern "C" LateImport late_IVIExtension[];                /* made by ihu/toolchain.py from qt.imports */

static bool load_ivi()
{
  HANDLE m = LoadLibraryW(L"IVIExtension.dll");
  if (!m) { LOG("[view] IVIExtension.dll cannot be loaded, error %u", GetLastError()); return false; }
  for (LateImport *f = late_IVIExtension; f->slot; f++) {
    wchar_t w[200];
    int i = 0;
    for (; f->name[i] && i < 199; i++) w[i] = (wchar_t)f->name[i];
    w[i] = 0;
    *f->slot = GetProcAddressW(m, w);
    if (!*f->slot) { LOG("[view] IVIExtension.dll has no %s", f->name); return false; }
  }
  register_app = (register_fn)GetProcAddressW(m, L"?registerAppDescriptions@QIVIBuiltInSystemUI@@QAAXVQString@@00W4SliderType@1@III_N@Z");
  if (!register_app) LOG("[view] IVIExtension.dll cannot register a name for the tile");
  wsprintfW(tile_picture, L"%sapp\\tile_icon.png", g_base);
  LOG("[view] IVIExtension.dll loaded");
  return true;
}

/* ---- setting it up ------------------------------------------------------------------- */

ViewShell *shell_start(QQuickView *view)
{
  QIVIBuiltInSystemUI *sysui = load_ivi() ? new (ihu_alloc(1024)) QIVIBuiltInSystemUI() : 0;
  shell_meta.d.superdata = qobject_meta_import;
  ViewShell *shell = new (ihu_alloc(sizeof(ViewShell) + 64)) ViewShell(view, sysui);
  the_shell = shell;
  shell->watchMovement();
  if (link_signal(shell, "2came()", shell, "1onPicture()", "a new picture", Qt::QueuedConnection)) video_came = picture_came;      /* queued: from the decoder's thread to the window's */
  shell->swapConnected = link_signal(view->object(), "2frameSwapped()", shell, "1onFrame()", "frameSwapped", Qt::DirectConnection);
  if (screen_start()) {
    bool release = link_signal(view->object(), "2sceneGraphInvalidated()", shell, "1onRelease()", "sceneGraphInvalidated", Qt::DirectConnection);
    screen_lifecycle(release && shell->swapConnected);
    link_signal(view->object(), "2beforeSynchronizing()", shell, "1onSync()", "beforeSynchronizing", Qt::DirectConnection);
    link_signal(view->object(), "2afterSynchronizing()", shell, "1onAfterSync()", "afterSynchronizing", Qt::DirectConnection);
    link_signal(view->object(), "2afterRendering()", shell, "1onDraw()", "afterRendering", Qt::DirectConnection);
  }
  if (sysui) {
    link_signal(sysui->object(), "2notifyWillSetWidgetState()", shell, "1onWill()", "notifyWillSetWidgetState");
    link_signal(sysui->object(), "2notifyDidSetWidgetState()", shell, "1onDid()", "notifyDidSetWidgetState");
    SystemUI_StartUpInfo st = sysui->requestGetStartUpInformation();
    LOG("[view] start-up info: resume=%u category=%u audio=%u", st.isResume, st.appCategory, st.audioPriority);
    sysui->requestSwitchImageOperationOnTile(true);
  }
  return shell;
}

void shell_qml_loaded(ViewShell *shell)
{
  QObject *root = reinterpret_cast<QObject *>(shell->view->rootObject());
  if (root) {
    link_signal(root, "2fullScreenAsked()", shell, "1onFull()", "fullScreenAsked");
    link_signal(root, "2command(int,int)", shell, "1onCommand()", "command");
  }
  else LOG("[view] the QML did not load");
  shell->start();
}
