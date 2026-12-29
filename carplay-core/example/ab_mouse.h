/* Optional Qt 5.1 exports. The A/B test must not add a startup import.
 * Qt constructs and destroys its own QMouseEvent. Select the QPointF ABI
 * from a qreal export instead of assuming how the head unit built Qt. */
class AbMouse {
  typedef void (*Destroy)(void *);
  typedef bool (*Send)(QObject *, QEvent *);
  typedef bool (*Notify)(QGuiApplication *, QObject *, QEvent *);
  void *construct = 0;
  int choice = 0;
  Destroy destroy = 0;
  Send send = 0;
  Notify notify = 0;
  bool loaded = false, wide = false, known = false;

  // Pass only the parameters of the selected overload. Our receiver is the
  // top-level QQuickView, so the local and window positions are identical.
  template <class Buttons, class Modifiers>
  void create(void *storage, QEvent::Type type, const void *local, const void *global,
              Qt::MouseButton button, Buttons held, Modifiers mods) const
  {
    using One = void *(*)(void *, QEvent::Type, const void *, Qt::MouseButton, Buttons, Modifiers);
    using Two = void *(*)(void *, QEvent::Type, const void *, const void *, Qt::MouseButton, Buttons, Modifiers);
    using Three = void *(*)(void *, QEvent::Type, const void *, const void *, const void *,
                            Qt::MouseButton, Buttons, Modifiers);
    switch (choice) {
    case 1: case 4: ((One)construct)(storage, type, local, button, held, mods); break;
    case 2: case 5: ((Two)construct)(storage, type, local, global, button, held, mods); break;
    case 3: case 6: ((Three)construct)(storage, type, local, local, global, button, held, mods); break;
    }
  }

public:
  // CP28 and later record each resolution, including alternatives we did not use.
  // Keep the marker even when none of the optional libraries loaded.
  int apiMask = 512, ctorRecord = 512;
  void load()
  {
    if (loaded) return;
    loaded = true;
    HANDLE core = LoadLibraryW(L"Qt5Core.dll"), gui = LoadLibraryW(L"Qt5Gui.dll");
    HANDLE quick = LoadLibraryW(L"Qt5Quick.dll");
    if (quick) {
      wide = GetProcAddressW(quick, L"?x@QQuickItem@@QBANXZ") != 0;
      bool narrow = GetProcAddressW(quick, L"?x@QQuickItem@@QBAMXZ") != 0;
      known = wide || narrow;
      apiMask |= 4 | (wide ? 8 : 0) | (narrow ? 16 : 0);
    }
    if (gui) {
      // Keep the query order in sync with the CP29 constructor IDs.
      static const wchar_t *const names[] = {
        L"??0QMouseEvent@@QAA@W4Type@QEvent@@ABVQPointF@@W4MouseButton@Qt@@V?$QFlags@W4MouseButton@Qt@@@@V?$QFlags@W4KeyboardModifier@Qt@@@@@Z",
        L"??0QMouseEvent@@QAA@W4Type@QEvent@@ABVQPointF@@1W4MouseButton@Qt@@V?$QFlags@W4MouseButton@Qt@@@@V?$QFlags@W4KeyboardModifier@Qt@@@@@Z",
        L"??0QMouseEvent@@QAA@W4Type@QEvent@@ABVQPointF@@11W4MouseButton@Qt@@V?$QFlags@W4MouseButton@Qt@@@@V?$QFlags@W4KeyboardModifier@Qt@@@@@Z",
        L"??0QMouseEvent@@QAA@W4Type@QEvent@@ABVQPointF@@W4MouseButton@Qt@@II@Z",
        L"??0QMouseEvent@@QAA@W4Type@QEvent@@ABVQPointF@@1W4MouseButton@Qt@@II@Z",
        L"??0QMouseEvent@@QAA@W4Type@QEvent@@ABVQPointF@@11W4MouseButton@Qt@@II@Z",
      };
      void *symbols[6];
      static_assert(sizeof names / sizeof *names == 6, "Qt constructor count");
      unsigned found = 0;
      for (unsigned i = 0; i < 6; ++i) {
        symbols[i] = GetProcAddressW(gui, names[i]);
        if (symbols[i]) found |= 1u << i;
      }
      choice = qt_ctor_choice(found);
      ctorRecord = qt_ctor_record(found);
      if (choice) construct = symbols[choice - 1];
      destroy = (Destroy)GetProcAddressW(gui, L"??1QMouseEvent@@UAA@XZ");
      apiMask |= 2 | (construct ? 32 : 0) | (destroy ? 64 : 0);
    }
    if (core) {
      send = (Send)GetProcAddressW(core, L"?sendEvent@QCoreApplication@@SA_NPAVQObject@@PAVQEvent@@@Z");
      notify = (Notify)GetProcAddressW(core, L"?notifyInternal@QCoreApplication@@QAA_NPAVQObject@@PAVQEvent@@@Z");
      apiMask |= 1 | (send ? 128 : 0) | (notify ? 256 : 0);
    }
  }

  bool ready() const { return known && construct && destroy && (send || notify); }

  bool deliver(QObject *window, int type, int px, int py, int ox, int oy) const
  {
    if (!window || !ready()) return false;
    alignas(8) unsigned char storage[256] = {};
    double localD[2] = {double(px), double(py)}, globalD[2] = {double(px + ox), double(py + oy)};
    float localF[2] = {float(px), float(py)}, globalF[2] = {float(px + ox), float(py + oy)};
    /* button is NoButton on MOVE. buttons is NoButton on RELEASE. */
    const void *local = wide ? (const void *)localD : (const void *)localF;
    const void *global = wide ? (const void *)globalD : (const void *)globalF;
    Qt::MouseButton button = type == QEvent::MouseMove ? Qt::NoButton : Qt::LeftButton;
    unsigned held = type == QEvent::MouseButtonRelease ? Qt::NoButton : Qt::LeftButton;
    if (choice <= 3)
      create(storage, QEvent::Type(type), local, global, button,
             QFlags<Qt::MouseButton>(held), QFlags<Qt::KeyboardModifier>(Qt::NoModifier));
    else
      create(storage, QEvent::Type(type), local, global, button, held, 0u);
    QEvent *e = reinterpret_cast<QEvent *>(storage);
    bool handled = send ? send(window, e) : notify(app_instance, window, e);
    destroy(storage);
    return handled;
  }
};
