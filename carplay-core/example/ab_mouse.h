/* Optional Qt 5.1 exports. The A/B test must not add a startup import.
 * Qt constructs and destroys its own QMouseEvent. Select the QPointF ABI
 * from a qreal export instead of assuming how the head unit built Qt. */
class AbMouse {
  typedef void *(*Construct)(void *, int, const void *, const void *, int, int, int);
  typedef void (*Destroy)(void *);
  typedef bool (*Send)(QObject *, QEvent *);
  typedef bool (*Notify)(QGuiApplication *, QObject *, QEvent *);
  typedef int (*Coord)(const QEvent *);
  Construct construct = 0;
  Destroy destroy = 0;
  Send send = 0;
  Notify notify = 0;
  Coord x = 0, y = 0;
  bool loaded = false, wide = false, known = false;

public:
  void load()
  {
    if (loaded) return;
    loaded = true;
    HANDLE core = LoadLibraryW(L"Qt5Core.dll"), gui = LoadLibraryW(L"Qt5Gui.dll");
    HANDLE quick = LoadLibraryW(L"Qt5Quick.dll");
    if (quick) {
      wide = GetProcAddressW(quick, L"?x@QQuickItem@@QBANXZ") != 0;
      known = wide || GetProcAddressW(quick, L"?x@QQuickItem@@QBAMXZ");
    }
    if (!gui || !core) return;
    x = (Coord)GetProcAddressW(gui, L"?x@QMouseEvent@@QBAHXZ");
    y = (Coord)GetProcAddressW(gui, L"?y@QMouseEvent@@QBAHXZ");
    construct = (Construct)GetProcAddressW(gui,
        L"??0QMouseEvent@@QAA@W4Type@QEvent@@ABVQPointF@@1W4MouseButton@Qt@@V?$QFlags@W4MouseButton@Qt@@@@V?$QFlags@W4KeyboardModifier@Qt@@@@@Z");
    destroy = (Destroy)GetProcAddressW(gui, L"??1QMouseEvent@@UAA@XZ");
    send = (Send)GetProcAddressW(core, L"?sendEvent@QCoreApplication@@SA_NPAVQObject@@PAVQEvent@@@Z");
    if (!send) notify = (Notify)GetProcAddressW(core, L"?notifyInternal@QCoreApplication@@QAA_NPAVQObject@@PAVQEvent@@@Z");
  }

  bool ready() const { return known && construct && destroy && (send || notify); }

  void hover(QEvent *e) const
  {
    if (x && y) carplay_ab_hover(x(e), y(e));
  }

  bool deliver(QObject *window, int type, int px, int py, int ox, int oy) const
  {
    alignas(8) unsigned char storage[256] = {};
    double localD[2] = {double(px), double(py)}, globalD[2] = {double(px + ox), double(py + oy)};
    float localF[2] = {float(px), float(py)}, globalF[2] = {float(px + ox), float(py + oy)};
    /* button is NoButton on MOVE. buttons is NoButton on RELEASE. */
    construct(storage, type, wide ? (void *)localD : (void *)localF,
              wide ? (void *)globalD : (void *)globalF,
              type == QEvent::MouseMove ? 0 : 1, type == QEvent::MouseButtonRelease ? 0 : 1, 0);
    QEvent *e = reinterpret_cast<QEvent *>(storage);
    bool handled = send ? send(window, e) : notify(app_instance, window, e);
    destroy(storage);
    return handled;
  }
};
