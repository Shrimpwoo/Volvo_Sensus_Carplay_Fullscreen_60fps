"""CP28. Resolve Qt names, observe physical swipes without the Qt press signal."""

AB_CASES = (
    "probe_ab_success", "probe_ab_qt_only", "probe_ab_panel_only", "probe_ab_panel_tap",
    "probe_ab_tap", "probe_ab_left", "probe_ab_idle", "probe_ab_nonzero", "probe_ab_short",
    "probe_ab_notify", "probe_ab_float", "probe_ab_no_notify", "probe_ab_no_dispatch",
    "probe_ab_no_qreal", "probe_ab_missing_qt", "probe_ab_missing_dtor", "probe_ab_missing_ipi",
    "probe_ab_no_press", "probe_ab_qt_reject", "probe_ab_qt_up", "probe_ab_held",
    "probe_ab_cancel", "probe_ab_stop_early", "probe_ab_stop_qt", "probe_ab_stop_before_panel",
    "probe_ab_stop_panel", "probe_ab_focus", "probe_ab_layout", "probe_ab_extra",
    "recordrecover26", "recordrecover27", "recordrecover28",
)


class ABInput:
    ctor = ("??0QMouseEvent@@QAA@W4Type@QEvent@@ABVQPointF@@1W4MouseButton@Qt@@"
            "V?$QFlags@W4MouseButton@Qt@@@@V?$QFlags@W4KeyboardModifier@Qt@@@@@Z")
    dtor = "??1QMouseEvent@@UAA@XZ"
    dispatch = "?sendEvent@QCoreApplication@@SA_NPAVQObject@@PAVQEvent@@@Z"
    notify = "?notifyInternal@QCoreApplication@@QAA_NPAVQObject@@PAVQEvent@@@Z"
    double, single = "?x@QQuickItem@@QBANXZ", "?x@QQuickItem@@QBAMXZ"
    qt = {ctor: "qt5gui.dll", dtor: "qt5gui.dll", dispatch: "qt5core.dll", notify: "qt5core.dll",
          double: "qt5quick.dll", single: "qt5quick.dll"}
    ipi = "?NotifyTouchEvent@IPI_DiPO@@SA?AW4IPI_RESULT@@EPAKK@Z"
    missing = {"probe_ab_missing_qt": (ctor,), "probe_ab_missing_dtor": (dtor,),
               "probe_ab_notify": (dispatch, double), "probe_ab_no_dispatch": (dispatch, notify),
               "probe_ab_float": (double,), "probe_ab_no_notify": (notify, single),
               "probe_ab_no_qreal": (double, single), "probe_ab_missing_ipi": (ipi,)}
    queried = set()
    local = []
    event = None

    @classmethod
    def qt_call(cls, api):
        assert current is gui and STORY in AB_CASES
        assert props["testState"] == 2
        if api == cls.ctor:
            assert cls.event is None and arg(0)
            kind = arg(1)
            pt = struct.Struct("<2f" if cls.double in cls.missing.get(STORY, ()) else "<2d")
            local = pt.unpack(uc.mem_read(arg(2), pt.size))
            screen = pt.unpack(uc.mem_read(arg(3), pt.size))
            i = len(cls.local)
            assert i <= 21 and kind in ((2,) if not i else (3,) if i == 21 else (3, 5))
            assert (arg(4), arg(5), arg(6)) == (int(kind != 5), int(kind != 3), 0)
            if kind != 3:
                assert local == (504 - i * 12, 484), (kind, local)
            else:
                assert local == (504 - (i - 1) * 12, 484), (kind, local)
            assert screen == (local[0] + 3, local[1] + 24), (local, screen)
            cls.event = arg(0)
            w32(cls.event, kind, *map(int, local))
            return cls.event
        if api == cls.dtor:
            assert arg(0) == cls.event
            cls.event = None
            return 0
        if STORY == "probe_ab_notify":
            assert api == cls.notify and arg(0) == PictureSignal.application
            assert arg(1) == PictureSignal.view and arg(2) == cls.event
        else:
            assert api == cls.dispatch and arg(0) == PictureSignal.view and arg(1) == cls.event
        assert not any(owner and owner[0] is gui for owner in locks.values()), "Qt dispatch under lock"
        kind = u32(cls.event)
        cls.local.append((now, kind))
        if (kind == 2 and STORY == "probe_ab_qt_reject") or (kind == 3 and STORY == "probe_ab_qt_up"):
            return 0
        # sendEvent is synchronous. Exercise the real ARM event filter and
        # QML command slot while the event is still alive in the Qt caller.
        PictureSignal.event(kind, cls.event)
        if kind != 5 and STORY != "probe_ab_no_press":
            press(3, int(kind == 2))
        if STORY == "probe_ab_nonzero":
            Car.touch(4, (i32(cls.event + 4), 484), final=kind == 3)
        return 1

def ab_summary(qt, ce):
    for key, sample in (("abQt", qt), ("abCe", ce)):
        names = ("Status", "Sent", "Up", "Down", "Move", "Release", "Forwarded")
        check(key + " result shows the last measured counters",
              now_is(*(key + name for name in names)) == sample[:6] + (sample[8],), (sample, props))
    if qt[11] & 512:
        check("the Qt diagnostic and independent panel results reach Details",
              now_is("abQtMask", "abQtContacts", "abPanelContacts", "abPanelFlags",
                     "abWithheld", "abPanelZero", "abPanelNonzero") ==
              (qt[11], qt[7], ce[7], ce[11], ce[12], ce[9], ce[10]), (qt, ce, props))
    else:
        check("legacy results retain hover calls and no CP28 marker",
              now_is("abQtMask", "abCeHover") == (0, ce[11]), (qt, ce))


def recordrecover26():
    """Restore the prior A/B or Qt + DiPO backup despite a corrupt newer slot."""
    magic = ("CP" + STORY[-2:]).encode()
    combined = magic == b"CP28"
    width = RECORD_WIDTH[magic]
    layout = struct.Struct(f"<{width}i")
    block = bytearray(32 + 121 * layout.size)
    row = [0] * width
    row[0], row[68], row[69] = 1800, -1, -1
    row[152:156] = [5, 1, 0, 235]
    row[168:173] = [959, 30, 2, 1, 1]
    if combined:
        row[155], row[168], row[259], row[275] = 234, 958, 1023, 31
    layout.pack_into(block, 32, *row)
    for i in (1, 3): layout.pack_into(block, 32 + i * layout.size, 3000, *([-1] * (width - 1)))
    row[0] = 2000
    row[153:155] = [6, 6]
    row[158:161] = [1, 20, 1]
    row[248:264] = [3, 21, 1, 1, 20, 1, 0, 0, 0, 0, 0, 0, 0, 2000, 2420, 22]
    hovers = 2 if magic == b"CP26" else 0
    row[264:] = [3, 21, 1, 0, 0, 0, 0, 0, 0, 0, 0, hovers, hovers, 6000, 6450, 22 + hovers]
    if combined:
        row[158:164] = [2, 24, 2, 0, 1, 1]
        row[259] = 1023
        row[264:] = [8, 0, 0, 1, 4, 1, 0, 1, 1, 1, 0, 255, 1, 5000, 6800, 0]
    for seq in (4, 5):
        struct.pack_into("<4s5I2i", block, 0, magic, seq, 10, 0, 4, 0, -1, -1)
        saved = row[:]
        if seq == 5:
            saved[154] = 8
            if combined: saved[265] = 1  # B never issues a synthetic input call.
            elif magic == b"CP26": saved[263] = 23  # More accepted calls than attempts in A.
            else: saved[275:277] = [2, 2]  # CP27 never submits hover calls.
        layout.pack_into(block, 32 + 2 * layout.size, *saved)
        put(HOME + f"data\\fps-{seq & 1}.bin", block + struct.pack("<I", zlib.crc32(block)))
    start(); place(4); advance(1000)
    check(f"restore the prior {magic.decode()} result across gaps without rearming",
          now_is("testState", "resultPartial", "resultSamples", "resultMs", "resultProbeMode",
                 "resultProbeState", "resultProbeReason") == (0, 1, 4, 9800, 5, 6, 6)
          and not (ProbeInput.attempts or ABInput.local), props)
    ab_summary(tuple(row[248:264]), tuple(row[264:]))
    export_qr()


recordrecover27 = recordrecover28 = recordrecover26


def ab_exercise(started):
    """Interrupt at a known instruction boundary, between two GUI turns."""
    p, a = ProbeInput, ABInput
    if STORY == "probe_ab_stop_early":
        press(9, 0)
    elif STORY in ("probe_ab_stop_qt", "probe_ab_layout"):
        check("A is mid-drag", until(lambda: len(a.local) >= 3, 1300), a.local)
        n = len(a.local)
        if STORY == "probe_ab_layout": place(3)
        else: press(9, 0)
        advance(100)
        check("A releases exactly once, without further movement",
              len(a.local) == n + 1 and a.local[-1][1] == 3, a.local)
    elif STORY == "probe_ab_extra":
        Car.touch(8, (450, 490), (450, 490))
    else:
        advance(started + 4000 - now)
        press(9, 1); press(8, 5); press(6, 1)
        if STORY == "probe_ab_stop_before_panel":
            press(9, 0)
            return
        advance(started + 5200 - now)
        if STORY in ("probe_ab_qt_up", "probe_ab_held"):
            check("A stopped the run before B could open",
                  now_is("testState", "abCeStatus", "abPanelContacts") == (0, 8, 0), props)
            return
        check("B opens at 5 s with no synthetic contact or follow-up Qt call",
              props["abCeStatus"] == 2 and not p.attempts and not props["abPanelContacts"], props)
        if STORY == "probe_ab_stop_panel": press(9, 0)
        elif STORY == "probe_ab_focus": p.window += 1
        elif STORY == "probe_ab_cancel":
            press(3, 1); advance(30); press(3, 2)
        elif STORY != "probe_ab_idle":
            # Model the panel and Qt independently. One Qt press may not forward
            # even a real stationary contact. The swipe threshold is > 24 px.
            qt = STORY not in ("probe_ab_panel_only", "probe_ab_panel_tap")
            tap = STORY in ("probe_ab_tap", "probe_ab_panel_tap")
            step = -12 if STORY == "probe_ab_left" else 12
            count = 0 if tap else 2 if STORY == "probe_ab_short" else 20
            points = [(384 + i * step, 484) for i in range(count + 1)]
            if STORY != "probe_ab_qt_only": Car.touch(5, *points, points[-1])
            advance(2)
            if qt: press(3, 1)
            for i in range(count):
                advance(10)
                if qt: PictureSignal.event(5)
            advance(10)
            if qt: press(3, 0)


def ab_run(started):
    p, a = ProbeInput, ABInput
    check("A also waits through countdown", not a.local, a.local)
    ab_exercise(started)
    advance(started + 8100 - now)
    n = len(a.local), len(p.attempts)
    press(9, 1); press(8, 5); press(6, 1)
    advance(started + 11100 - now)
    check("one arm permits one A/B run, including an interrupted run",
          now_is("testState", "probeMode", "testError") == (0, 0, 0) and
          n == (len(a.local), len(p.attempts)) and a.event is None, props)
    egl_disconnect()
    rows = record_rows(10, b"CP28")
    last = rows[-1]
    qt, panel = last[248:264], last[264:]
    ab_summary(qt, panel)
    reasons = {"probe_ab_stop_early": 6, "probe_ab_stop_qt": 6, "probe_ab_stop_before_panel": 6,
               "probe_ab_stop_panel": 6, "probe_ab_focus": 4, "probe_ab_layout": 12,
               "probe_ab_extra": 7, "probe_ab_qt_up": 10, "probe_ab_held": 13, "probe_ab_cancel": 11}
    reason = reasons.get(STORY, 0)
    check("completion or interruption is consistent on screen and in CP28",
          now_is("resultProbeMode", "resultProbeState", "resultProbeReason") ==
          last[152:155] == (5, 6 if reason else 4, reason)
          and props["resultPartial"] == int(bool(reason)), (last[152:176], props))
    check("capture span matches the actual end",
          sum(r[0] for r in rows) == props["resultMs"] and
          (props["resultMs"] < 8000 if reason else 10000 <= props["resultMs"] <= 10100), props)
    check("1 x 1 metrics and GDI, full-size Qt client, NULL hits",
          last[177:189] == last[201:213] == (1, 1, 1, 1, 32768, 32768, 774, 1051, 32771, 32792, 768, 1024)
          and last[221:223] == (31, 0) and last[224:242] ==
          (511, 768, 1024, 32771, 32792) + (21, 0, 0, 0, 0, 0) * 2 + (21,)
          and p.requests == p.releases and not p.dc, last[176:248])
    resolved = (a.double, a.single, a.ctor, a.dtor, a.dispatch, a.notify)
    mask = 512 | 7 | sum(8 << i for i, name in enumerate(resolved) if name not in a.missing.get(STORY, ()))
    check("each Qt variant was queried and the same mask is recorded from the very first sample",
          a.queried == set(resolved) and all(r[259:261] == (mask, 0) for r in rows),
          (a.queried, mask, [r[259:261] for r in rows]))
    check("there was no CE injection and B has no synthetic event counts",
          all(not (r[155] & 1 or r[168] & 1 or r[265] or r[266] or r[279]) for r in rows)
          and not p.attempts, last[152:])
    check("no packed positions in the log and no legacy Auto or press data",
          not re.search(r"\[view\] command (?:9|11|13), \d{3,}", the_log())
          and all(not r[112] and not any(r[156:158] + r[164:166] + (r[167],) +
                                         r[173:176] + r[242:248]) for r in rows), last[152:248])
    check("both sets of cumulative feedback counters reproduce the totals",
          all(r[158:164] == tuple(r[i] + r[i + 16] for i in range(251, 257)) for r in rows)
          and all(l[i] <= r[i] for l, r in zip(rows, rows[1:])
                  for i in (*range(249, 264), *range(265, 280))), [r[248:] for r in rows])
    ab_qt_result(started, qt)
    ab_panel_result(panel, reason)
    export_qr()


def ab_qt_result(started, qt):
    a = ABInput
    expected = {"probe_ab_missing_qt": 4, "probe_ab_missing_dtor": 4, "probe_ab_no_press": 10, "probe_ab_stop_early": 8,
                "probe_ab_no_dispatch": 4, "probe_ab_no_qreal": 4,
                "probe_ab_qt_reject": 7, "probe_ab_qt_up": 9,
                "probe_ab_stop_qt": 8, "probe_ab_held": 8, "probe_ab_layout": 8, "probe_ab_extra": 8}.get(STORY, 3)
    events = [kind for _, kind in a.local]
    routed = int(STORY == "probe_ab_nonzero")
    check("A records Qt dispatch, release and acceptance separately",
          qt[:3] == (expected, len(events) - events.count(3), events.count(3) - int(expected == 9))
          and qt[15] == len(events) - int(expected in (7, 9)) and qt[12] == 0, (qt, events))
    if expected == 3:
        check("A sends one leftward drag to the view at 2 s",
              events == [2] + [5] * 20 + [3] and qt[3:11] == (1, 20, 1, 0, routed, routed, routed, 0)
              and 2000 <= a.local[0][0] - started <= 2020
              and all(16 <= r[0] - l[0] <= 150 for l, r in zip(a.local, a.local[1:])), (qt, a.local))
    elif expected in (7, 10):
        check("lack of a local press permits only release",
              events == [2, 3] and not any(qt[3:7]), (qt, events))
    elif expected == 9:
        check("Qt delivery failed on UP and B is blocked",
              events == [2] + [5] * 20 + [3] and not qt[2] and not qt[5], qt)
    elif STORY not in ("probe_ab_stop_qt", "probe_ab_layout"):
        check("A stopped before the first event", not a.local, a.local)


def ab_panel_result(panel, reason):
    active = STORY in ("probe_ab_stop_panel", "probe_ab_cancel", "probe_ab_focus") or not reason
    status = (5 if reason == 4 else 8) if reason else 3
    check("panel observation never reports injection, including on STOP",
          panel[0] == status and (5000 <= panel[13] <= 5020 if active else panel[13] == 0)
          and panel[14] >= panel[13], panel)
    if reason:
        if STORY == "probe_ab_cancel":
            check("cancelled physical input is not a release",
                  panel[3:9] == (1, 0, 0, 1, 0, 0) and panel[12] == 1, panel)
        else:
            check("early abort or focus loss produces no B input", not any(panel[3:11]) and not panel[12], panel)
        return
    qt = int(STORY not in ("probe_ab_idle", "probe_ab_panel_only", "probe_ab_panel_tap"))
    contact = int(STORY not in ("probe_ab_idle", "probe_ab_qt_only", "probe_ab_missing_ipi"))
    tap = STORY in ("probe_ab_tap", "probe_ab_panel_tap")
    moves = 0 if tap else 2 if STORY == "probe_ab_short" else 20
    route = contact if moves > 2 else 0
    nonzero = int(STORY == "probe_ab_nonzero")
    flags = 7 if STORY == "probe_ab_missing_ipi" else 63
    if route: flags |= 64 if STORY == "probe_ab_left" else 192
    check("press is observed and withheld, including Qt-only and stationary contacts",
          panel[3:7] == (qt, qt * moves, qt, 0) and panel[12] == qt, panel)
    check("panel records only the actual contact, qualifying swipe and DiPO call",
          panel[7:12] == (contact, route, route - nonzero, nonzero, flags), panel)
    check("a single qualifying swipe forwards the original finger and all samples",
          Car.fingers == ([4] if nonzero else []) + ([5] if route else []), Car.fingers)
    if route:
        step = -12 if STORY == "probe_ab_left" else 12
        actual = [(1, 374 + i * step, 428) for i in range(moves + 1)] + [(0, 374 + moves * step, 428)]
        check("the mock receiver sees the swipe from first down through release",
              Car.touches[-len(actual):] == actual, Car.touches)
    else:
        check("no swipe means no delivery, even when the UI saw a press",
              not Car.touches, Car.touches)
