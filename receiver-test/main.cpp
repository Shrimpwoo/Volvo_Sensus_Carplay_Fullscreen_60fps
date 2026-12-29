/* SPDX-License-Identifier: GPL-3.0-or-later
 * Adapted for Drag Test on 2026-12-29 from klusekP's SensusCarPlay
 * src/main.cpp, including MIT-licensed host code (see NOTICE.txt).
 * This is the display and a single fixed gesture. The independently
 * installed receiver owns the iPhone connection and the event channel.
 */
#include "qt51.h"
enum { SCREEN_W = 768, SCREEN_H = 1024 };

void operator delete(void *) noexcept {}                 /* Qt objects here live as long as the process */
void operator delete(void *, unsigned int) noexcept {}

static wchar_t g_dir[260], g_base[260];                  /* "\HDD3\Qt\0x000000F4\app\" and the folder above it */
#include "shared.h"
#include "decoder.h"
#include "paint.h"
#include "input.h"
#include "receiver.h"
static QString text(const wchar_t *s) { return QString::fromWCharArray((const ushort_t *)s, (int)ihu_wcslen(s)); }

static struct {
  void (*construct)(void *);
  void (*will_done)(const void *, int);
  void (*did_done)(const void *, int);
  void (*full_screen)(const void *);
  void (*describe)(void *, void *name, void *spoken, void *icon, int slider, unsigned, unsigned, unsigned, int);
} ivi;
class SystemUi { public: Layout layout() const; };       /* only to get a method call that returns a struct */
typedef Layout (SystemUi::*LayoutFn)() const;
static LayoutFn ivi_layout;
static void *sysui;

static bool load_ivi()
{
  HANDLE dll = LoadLibraryW(L"IVIExtension.dll");
  if (!dll) { ihu_log(L"[host] IVIExtension.dll: error %u", GetLastError()); return false; }
  void *layout = 0;
  const struct { void **to; const wchar_t *name; } want[] = {
    { (void **)&ivi.construct, L"??0QIVIBuiltInSystemUI@@QAA@XZ" },
    { &layout, L"?getWidgetAttribute@QIVIBuiltInSystemUI@@QBA?AUSystemUI_LayoutInfo@@XZ" },
    { (void **)&ivi.will_done, L"?reportWillSetWidgetStateCompleted@QIVIBuiltInSystemUI@@QBAXW4PausingResult@1@@Z" },
    { (void **)&ivi.did_done, L"?reportDidSetWidgetStateCompleted@QIVIBuiltInSystemUI@@QBAXW4DrawingResult@1@@Z" },
    { (void **)&ivi.full_screen, L"?requestFullScreenView@QIVIBuiltInSystemUI@@QBAXXZ" },
    { (void **)&ivi.describe, L"?registerAppDescriptions@QIVIBuiltInSystemUI@@QAAXVQString@@00W4SliderType@1@III_N@Z" },
  };
  for (unsigned i = 0; i < sizeof want / sizeof *want; i++)
    if (!(*want[i].to = GetProcAddressW(dll, want[i].name))) { ihu_log(L"[host] IVIExtension.dll has no %s", want[i].name); return false; }
  static_assert(sizeof ivi_layout == sizeof layout, "a plain method pointer");
  memcpy(&ivi_layout, &layout, sizeof layout);
  sysui = ihu_alloc(1024);                               /* the real object is far smaller */
  ivi.construct(sysui);
  return true;
}

/* The collapsed tile shows a name and picture that the app gives. The unit would draw them over the open app too, so
 * there they are cleared. The called function takes over the three strings and frees them. */
static void describe(bool collapsed)
{
  wchar_t icon[300];
  void *s[3];
  wsprintfW(icon, L"%stile_icon.png", g_dir);
  new (&s[0]) QString(text(collapsed ? L"Drag Test" : L""));
  new (&s[1]) QString(text(L""));
  new (&s[2]) QString(text(collapsed ? icon : L""));
  ivi.describe(sysui, &s[0], &s[1], &s[2], 0, 0, 0, 0, 0);
}

// ---- the middle screen's way into the decoder
static hw::Counter watching;                             // the app has the whole screen, and a session is on
alignas(8) static unsigned char work[projection::LiveInput::Room+projection::Queue::Capacity];
static projection::LiveInput input(work);
static hw::Counter resume;
static bool never() { return false; }
static bool mainPaused() { if(watching.get()) return false; resume.put(1); return true; }
static void mainWant() {
  static hw::Counter requested;
  unsigned now=GetTickCount();
  if(watching.get() && now-requested.get()>=1000 && shared::area) {
    __atomic_store_n(&shared::area->wantMain,1u,__ATOMIC_RELEASE);
    requested.put(now);
  }
}
static const hw::Byte *mainPeek(hw::U &n,hw::U &w,hw::U &h,bool) {
  if(resume.take()) { input.attach(shared::area); mainWant(); }
  if(!input.step(GetTickCount())) return 0;
  n=input.size;
  if(projection::inspect(input.data,n).mask&projection::NalSps) { w=(unsigned)input.w; h=(unsigned)input.h; }
  return input.data;
}
static void mainPop() { input.prepared=false; }
static void startDecoder() {
  hw::ended.put(0); hw::broken.put(0); resume.put(1);
  hw::source={never,mainPaused,mainPeek,mainPop,mainWant};
  HANDLE h=CreateThread(0,0,hw::run,0,0,0);
  if(h) CloseHandle(h); else { ihu_log(L"[host] no thread for the decoder, error %u",GetLastError()); hw::ended.put(0x10000|116); }
}

/* ---- the object that gets Qt's signals ---- */

// Qt 5.1 metadata: last two slots take an int and no arguments respectively.
#define NAMES "TileShell\0onWill\0\0onDid\0onFrame\0onFull\0onProbe\0onDraw"
#define ENTRY(i, at, n) { -1, n, 0, 8 * 16 - i * 16 + at }
static const struct { QByteArrayData d[8]; char s[sizeof NAMES]; } tile_strings = {
  { ENTRY(0,0,9), ENTRY(1,10,6), ENTRY(2,17,0), ENTRY(3,18,5), ENTRY(4,24,7), ENTRY(5,32,6), ENTRY(6,39,7), ENTRY(7,47,6) }, NAMES };
static const unsigned tile_data[] = {
  7,0,0,0,6,14,0,0,0,0,0,0,0,0,
  1,0,44,2,0x0a, 3,0,45,2,0x0a, 4,0,46,2,0x0a, 5,0,47,2,0x0a,
  6,1,48,2,0x0a, 7,0,51,2,0x0a,
  43,43,43,43,43,2,2,43,0 };
static void tile_metacall(QObject *o, QMetaObject::Call c, int id, void **a);
extern const QMetaObject *const object_meta __asm__("__imp_?staticMetaObject@QObject@@2UQMetaObject@@B");
static QMetaObject tile_meta = { 0, &tile_strings, tile_data, tile_metacall, 0, 0 };

enum { COLLAPSED = 2, TILE = 3, FULL = 4 };              /* Layout.state */

class TileShell : public QObject {
public:
  explicit TileShell(QQuickView *v) : QObject(0), view(v), last(), shown(false), described(0), frames(0) {}
  const QMetaObject *metaObject() const override { return &tile_meta; }
  int qt_metacall(QMetaObject::Call c, int id, void **a) override
  {
    id = QObject::qt_metacall(c, id, a);
    if (id >= 0 && c == QMetaObject::InvokeMetaMethod) { if (id < 6) tile_metacall(this, c, id, a); id -= 6; }
    return id;
  }


  void onWill() {
    changing=true;
    leave();
    described=0;
    ivi.will_done(sysui,1);
  }
  void onDid() {
    changing=false;
    look();
    ivi.did_done(sysui,0);
  }
  void onFrame() { if(!frames++) ihu_log(L"[drag] first frame"); }
  void onFull() { if(sysui && last.state==TILE) ivi.full_screen(sysui); }
  void onProbe(int action) {
    if(action<1 || action>3) return;
    advance(action);
  }
  void begin() {
    set("nativeHost",1);
    HANDLE gui=LoadLibraryW(L"Qt5Gui.dll"),ce=LoadLibraryW(L"coredll.dll");
    if(gui) {
      win=(Window)GetProcAddressW(gui,L"?winId@QWindow@@QBAIXZ");
      if(!win) win=(Window)GetProcAddressW(gui,L"?winId@QWindow@@QBAKXZ");
    }
    if(ce) fore=(Foreground)GetProcAddressW(ce,L"GetForegroundWindow");
    if(shared::open()) startDecoder();
    look();
    startTimer(20,Qt::PreciseTimer);
  }
  void leave() {
    gesture.cancel(port);
    feed.active=false;
    watching.put(0);
    hw::motion.takes.put(0);
    if(gesture.phase==trial::Ready) gesture.phase=trial::Waiting;
    publish(GetTickCount(),trial::NoView);
    view->as<QQuickWindow>()->update();
  }
protected:
  void timerEvent(QTimerEvent *) override {
    if(changing) return;
    if(++ticks%12==0) look();
    advance(0);
  }
private:
  using Window = HWND(*)(QWindow *);
  using Foreground = HWND(*)();
  Window win=nullptr;
  Foreground fore=nullptr;
  trial::Gesture gesture;
  trial::Port port;
  trial::Feed feed;
  unsigned ticks=0, lastDraw=0, drawCount=0;
  bool changing=false;
  int lastPhase=-1, lastMoves=-1, lastWait=-1, lastSeconds=-1;
  bool foreground() const {
    if(!shown || changing || !win || !fore || last.state!=FULL || !frames ||
       last.w!=748 || last.h!=856 || last.x<0 || last.y<0 ||
       last.x>SCREEN_W-748 || last.y>SCREEN_H-856) return false;
    HWND own=win(view->as<QWindow>());
    return own && own==fore();
  }
  void advance(int action) {
    bool front=foreground();
    unsigned now=GetTickCount();
    auto snapshot=trial::sample(now,front,!hw::ended.get() && !hw::broken.get());
    bool resetFeed=!feed.active || feed.run!=snapshot.state.run || feed.session!=snapshot.state.session;
    feed.update(snapshot,now,hw::motion.drawn.get());
    if(feed.active && resetFeed) { resume.put(1); lastDraw=now; }
    // A parked, stationary map may be silent. Ask for a fresh frame,
    // retaining the same freshness check even when the phone is idle.
    if(feed.active) {
      unsigned drawn=hw::motion.drawn.get();
      if(drawCount!=drawn) { drawCount=drawn; lastDraw=now; }
      if(now-lastDraw>=800) mainWant();
    }
    if(watching.get()!=unsigned(feed.active)) {
      watching.put(feed.active); hw::motion.takes.put(feed.active);
      view->as<QQuickWindow>()->update();
    }
    if(feed.active && hw::motion.ready.get()) view->as<QQuickWindow>()->update();
    gesture.process(now,snapshot.state,action,port);
    publish(now,snapshot.reason);
  }
  void publish(unsigned now,unsigned wait) {
    if(lastWait!=int(wait)) {
      set("waitReason",lastWait=int(wait));
      if(gesture.phase==trial::Waiting) ihu_log(L"[drag] waiting %u, pictures drawn %u",wait,hw::motion.drawn.get());
    }
    if(lastMoves!=int(gesture.moves)) set("moves",lastMoves=int(gesture.moves));
    if(lastSeconds!=gesture.seconds(now)) set("secondsLeft",lastSeconds=gesture.seconds(now));
    if(lastPhase!=gesture.phase) {
      set("phase",lastPhase=gesture.phase);
      ihu_log(L"[drag] phase %d, moves %u, view %u",lastPhase,gesture.moves,wait);
    }
  }
  void set(const char *name,int v) {
    auto root=reinterpret_cast<QObject *>(view->rootObject());
    if(root) root->setProperty(name,QVariant(v));
  }
  void look() {
    Layout l=(reinterpret_cast<SystemUi *>(sysui)->*ivi_layout)();
    int next=l.state==COLLAPSED ? 1 : 2;
    if(described!=next) { described=next; describe(next==1); }
    bool visible=(l.state==TILE || l.state==FULL) && l.w>0 && l.h>0;
    if(memcmp(&l,&last,sizeof l)) {
      leave();
      last=l;
      if(visible) {
        int banner=(l.state==TILE && l.free_y>l.y && l.free_y<l.y+l.h) ? l.free_y-l.y : 0;
        set("placeX",l.x); set("placeY",l.y+banner);
        set("placeWidth",l.w); set("placeHeight",l.h-banner);
        hw::where=hw::Rect{l.x+104,SCREEN_H-l.y-108-618,540,618};
      }
      set("full",l.state==FULL);
      set("activePane",visible);
    }
    if(visible==shown) return;
    shown=visible;
    if(!shown) { view->as<QWindow>()->hide(); return; }
    view->as<QWindow>()->show();
    view->as<QWindow>()->requestActivate();
  }
  QQuickView *view;
  Layout last;
  bool shown;
  int described;
  unsigned frames;
};

static void tile_metacall(QObject *o, QMetaObject::Call c, int id, void **a)
{
  TileShell *t = static_cast<TileShell *>(o);
  if (c != QMetaObject::InvokeMetaMethod) return;
  switch (id) {
    case 0: t->onWill(); break;
    case 1: t->onDid(); break;
    case 2: t->onFrame(); break;
    case 3: t->onFull(); break;
    case 4: t->onProbe(*(int*)a[1]); break;
    case 5: if(const unsigned e=hw::paint()) if(!hw::broken.get()) { hw::broken.put(e); ihu_log(L"[host] the picture cannot be drawn: %u",e); } break;
  }
}

static void link(void *from, const char *signal, TileShell *to, const char *slot)
{
  /* "2" and "1" are what Qt's SIGNAL and SLOT macros put in front */
  QMetaObject::Connection c = QObject::connect(reinterpret_cast<QObject *>(from), signal, to, slot, Qt::AutoConnection);
  if (!c.d) {
    wchar_t w[64];
    int i = 0;
    for (; signal[i] && i < 63; i++) w[i] = signal[i];
    w[i] = 0;
    ihu_log(L"[host] NOT connected: %s", w);
  }
}

static void on_qt_message(QtMsgType kind, const QMessageLogContext &, const QString &s) { ihu_log(L"[qt %d] %s", (int)kind, (const wchar_t *)s.utf16()); }

/* ---- start ---- */

/* QtArbiter passes the ID of this run and the package ID. Qt reads them to register the process with the unit, so they
 * must reach it; CE leaves the program's name out of the command line, and it is put back in front. */
static char *g_argv[18];
static int g_argc;
static void read_arguments()
{
  static char buf[1200];
  int o = 0;
  bool quoted = false;
  g_argv[g_argc++] = buf;
  const char *name = "DragTest.exe";
  while ((buf[o++] = *name++)) {}
  for (const wchar_t *c = ihu_cmdline; c && *c && g_argc < 17 && o < 1190;) {
    if (*c == ' ' || *c == '\t') { c++; continue; }
    g_argv[g_argc++] = buf + o;
    for (; *c && o < 1190 && (quoted || (*c != ' ' && *c != '\t')); c++) {
      if (*c == '"') quoted = !quoted;
      else buf[o++] = *c < 128 ? (char)*c : '?';
    }
    buf[o++] = 0;
  }
}

extern "C" int ihu_main(void)
{
  wchar_t path[320];
  int n = (int)GetModuleFileNameW(0, g_dir, 260);
  while (n > 0 && g_dir[n - 1] != L'\\') n--;
  g_dir[n] = 0;
  for (n--; n > 0 && g_dir[n - 1] != L'\\'; n--) {}
  for (int i = 0; i < n; i++) g_base[i] = g_dir[i];
  wsprintfW(path, L"%sdata", g_base);
  CreateDirectoryW(path, 0);
  wsprintfW(path, L"%sdata\\view.log", g_base);
  // A few runs in one file: the radio ends the app and starts it again as it likes.
  HANDLE old = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, 0, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, 0);
  if (old != INVALID_HANDLE_VALUE) { const DWORD size = GetFileSize(old, 0); CloseHandle(old); if (size > 150000) DeleteFileW(path); }
  ihu_log_to_file(path);
  ihu_log(L"[host] Drag Test 0.1.30");
  read_arguments();

  qInstallMessageHandler(on_qt_message);
  new (ihu_alloc(1024)) QGuiApplication(g_argc, g_argv, 0x050100);
  QQuickView *view = new (ihu_alloc(1024)) QQuickView(0);
  view->setResizeMode(QQuickView::SizeRootObjectToView);
  view->as<QWindow>()->resize(SCREEN_W, SCREEN_H);
  view->as<QQuickWindow>()->setColor(QColor(Qt::transparent));

  bool hmi = load_ivi();
  tile_meta.superdata = object_meta;
  TileShell *shell = new (ihu_alloc(sizeof(TileShell) + 64)) TileShell(view);

  link(view, "2frameSwapped()", shell, "1onFrame()");
  if (hmi) {
    link(sysui, "2notifyWillSetWidgetState()", shell, "1onWill()");
    link(sysui, "2notifyDidSetWidgetState()", shell, "1onDid()");
  } else sysui = 0;
  wsprintfW(path, L"%sqml\\main.qml", g_dir);
  view->setSource(QUrl::fromLocalFile(text(path)));
  if (view->rootObject()) link(view->rootObject(), "2wantsFullScreen()", shell, "1onFull()");
  else return 1;
  link(view->rootObject(),"2probe(int)",shell,"1onProbe(int)");
  // Before the pictures are swapped, on the thread that draws.
  QObject::connect(reinterpret_cast<QObject*>(view),"2afterRendering()",shell,"1onDraw()",Qt::DirectConnection);
  if (!hmi) return 2;
  shell->begin();
  ihu_log(L"[host] running");
  int code=QGuiApplication::exec();
  shell->leave();
  return code;
}
