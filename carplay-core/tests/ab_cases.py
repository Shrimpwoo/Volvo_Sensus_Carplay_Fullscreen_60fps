"""CP26. Separate local Qt delivery, CE acceptance, and panel / DiPO evidence."""

AB_CASES = (
    "probe_ab_success", "probe_ab_qt_only", "probe_ab_qml_hover", "probe_ab_float", "probe_ab_nonzero",
    "probe_ab_notify", "probe_ab_no_dispatch", "probe_ab_no_qreal",
    "probe_ab_missing_qt", "probe_ab_missing_ce", "probe_ab_no_press", "probe_ab_ce_no_press",
    "probe_ab_unconfirmed", "probe_ab_wrong_hover", "probe_ab_late_hover", "probe_ab_reject_hover",
    "probe_ab_qt_reject", "probe_ab_qt_up", "probe_ab_foreign", "probe_ab_held", "probe_ab_ce_held", "probe_ab_cancel",
    "probe_ab_reject_down", "probe_ab_reject_move", "probe_ab_retry_up", "probe_ab_reject_up",
    "probe_ab_stop_early", "probe_ab_stop_qt", "probe_ab_stop_hover", "probe_ab_stop_ce",
    "probe_ab_focus", "probe_ab_stall", "probe_ab_layout", "probe_ab_extra", "recordrecover26",
)


class ABInput:
    ctor = ("??0QMouseEvent@@QAA@W4Type@QEvent@@ABVQPointF@@1W4MouseButton@Qt@@"
            "V?$QFlags@W4MouseButton@Qt@@@@V?$QFlags@W4KeyboardModifier@Qt@@@@@Z")
    dtor = "??1QMouseEvent@@UAA@XZ"
    dispatch = "?sendEvent@QCoreApplication@@SA_NPAVQObject@@PAVQEvent@@@Z"
    notify = "?notifyInternal@QCoreApplication@@QAA_NPAVQObject@@PAVQEvent@@@Z"
    x, y = "?x@QMouseEvent@@QBAHXZ", "?y@QMouseEvent@@QBAHXZ"
    double, single = "?x@QQuickItem@@QBANXZ", "?x@QQuickItem@@QBAMXZ"
    qt = {ctor: "qt5gui.dll", dtor: "qt5gui.dll", dispatch: "qt5core.dll", notify: "qt5core.dll",
          x: "qt5gui.dll", y: "qt5gui.dll", double: "qt5quick.dll", single: "qt5quick.dll"}
    missing = {"probe_ab_missing_qt": (ctor,), "probe_ab_missing_ce": ("SendInput",),
               "probe_ab_notify": (dispatch, double), "probe_ab_no_dispatch": (dispatch, notify),
               "probe_ab_no_qreal": (double, single),
               "probe_ab_float": (double,), "probe_ab_qml_hover": (x, y)}
    local = []
    event = None
    started = None
    hovers = confirmations = 0

    @classmethod
    def qt_call(cls, api):
        assert current is gui and STORY in AB_CASES
        if api in (cls.x, cls.y):
            assert u32(arg(0)) == 5
            return i32(arg(0) + (4 if api == cls.x else 8))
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

    @classmethod
    def hover(cls, x, y):
        if STORY == "probe_ab_unconfirmed": return
        if STORY == "probe_ab_wrong_hover" and cls.hovers == 2:
            x += 12  # inside the 32 px radius but an inconsistent displacement
        elif STORY not in ("probe_ab_late_hover", "probe_ab_stop_hover"):
            cls.confirmations += 1
        if STORY == "probe_ab_qml_hover":
            press(13, 1 + (x - 3) + 1024 * (y - 24))
        else:
            event = SCRATCH + 160
            w32(event, 5, x, y)
            PictureSignal.event(5, event)

    @classmethod
    def send_input(cls, x, y, flags):
        p = ProbeInput
        assert cls.started is not None and now - cls.started >= 6000
        assert p.up not in p.accepted
        hover = p.down not in p.accepted and flags == p.move
        if flags == p.up:
            assert x == y == 0 and p.down in p.accepted
            retries = sum(f == p.up for _, f, _ in p.attempts)
            assert retries < 2
            ok = STORY != "probe_ab_reject_up" and (STORY != "probe_ab_retry_up" or retries == 1)
        else:
            assert current is gui and Car.phone() and p.window == 0x123
            if hover:
                assert cls.hovers == cls.confirmations < 2
                px = (504, 264)[cls.hovers]
                cls.hovers += 1
                ok = STORY != "probe_ab_reject_hover"
            else:
                i = len(p.attempts) - cls.hovers
                assert cls.confirmations == 2 and 0 <= i <= 20
                assert flags == (p.move if i else p.down)
                px = 264 + i * 12
                ok = not ((i == 0 and STORY == "probe_ab_reject_down") or
                          (i == 5 and STORY == "probe_ab_reject_move"))
            assert (x, y) == (round(px * 65535 / 767), round(484 * 65535 / 1023)), (x, y, px)
        p.attempts.append((now, flags, current is gui))
        if not ok: return 0
        p.accepted.append(flags)
        # CE delivery is asynchronous. Success does not imply a MouseArea
        # press, a real panel contact or a successful routing call.
        if hover:
            delay = 301 if STORY == "probe_ab_late_hover" else 1
            soon_done.append((now + delay, lambda: cls.hover(px, 484)))
        elif STORY != "probe_ab_ce_no_press":
            feedback = {p.down: lambda: press(3, 1), p.move: lambda: PictureSignal.event(5),
                        p.up: lambda: press(3, 0)}
            soon_done.append((now + 1, feedback[flags]))
            if STORY in ("probe_ab_success", "probe_ab_nonzero"):
                Car.touch(5, (504 if flags == p.up else px, 484), final=flags == p.up)
        return 1


def ab_summary(qt, ce):
    for key, sample in (("abQt", qt), ("abCe", ce)):
        names = ("Status", "Sent", "Up", "Down", "Move", "Release", "Forwarded")
        check(key + " result shows the last measured counters",
              now_is(*(key + name for name in names)) == sample[:6] + (sample[8],), (sample, props))
    check("Hover calls include rejected or unconfirmed moves", props["abCeHover"] == ce[11], ce)


def recordrecover26():
    """Skip a newer, CRC-correct record with an impossible accepted count."""
    width = RECORD_WIDTH[b"CP26"]
    layout = struct.Struct(f"<{width}i")
    block = bytearray(32 + 121 * layout.size)
    row = [0] * width
    row[0], row[68], row[69] = 1000, -1, -1
    row[152:156] = [5, 1, 0, 235]
    row[168:173] = [959, 30, 2, 1, 1]
    layout.pack_into(block, 32, *row)
    for i in (1, 3): layout.pack_into(block, 32 + i * layout.size, 3000, *([-1] * (width - 1)))
    row[153:155] = [6, 6]
    row[158:161] = [1, 20, 1]
    row[248:264] = [3, 21, 1, 1, 20, 1, 0, 0, 0, 0, 0, 0, 0, 2000, 2420, 22]
    for seq in (4, 5):
        struct.pack_into("<4s5I2i", block, 0, b"CP26", seq, 10, 0, 4, 0, -1, -1)
        row[263] = 22 if seq == 4 else 23
        layout.pack_into(block, 32 + 2 * layout.size, *row)
        put(HOME + f"data\\fps-{seq & 1}.bin", block + struct.pack("<I", zlib.crc32(block)))
    start(); place(4); advance(1000)
    check("restore the prior CP26 result across gaps without rearming",
          now_is("testState", "resultPartial", "resultSamples", "resultMs", "resultProbeMode",
                 "resultProbeState", "resultProbeReason") == (0, 1, 4, 8000, 5, 6, 6)
          and not (ProbeInput.attempts or ABInput.local), props)
    ab_summary(tuple(row[248:264]), tuple(row[264:]))
    export_qr()


def ab_interrupt(started):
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
        # Stale coordinates from a previous local event do not confirm B.
        for x in (504, 264): press(13, 1 + x + 1024 * 484)
        advance(started + 5990 - now)
        check("no CE event during A or the pause", not p.attempts, p.attempts)
        if STORY == "probe_ab_stop_hover":
            while not p.attempts and now < started + 6150: advance(1)
            check("first hover only", len(p.attempts) == 1, p.attempts)
            press(9, 0)
        elif STORY in ("probe_ab_stop_ce", "probe_ab_stall", "probe_ab_focus", "probe_ab_cancel"):
            check("B is mid-drag", until(lambda: len(p.attempts) >= 5, 1000), p.attempts)
            n = len(p.attempts)
            if STORY == "probe_ab_stop_ce": press(9, 0)
            elif STORY == "probe_ab_cancel": press(3, 2)
            elif STORY == "probe_ab_focus": p.window += 1
            else:
                for timer in timers.values():
                    if timer[0] == 20: timer[1] = now + 500
                advance(250)
                check("a stalled GUI cannot delay the independent worker UP",
                      p.attempts[-1][1:] == (p.up, False), p.attempts)
            advance(100)
            check("interruption permits only the release of the CE button",
                  len(p.attempts) == n + 1 and p.attempts[-1][1] == p.up, p.attempts)


def ab_run(started):
    p, a = ProbeInput, ABInput
    a.started = started
    check("A also waits through countdown", not a.local, a.local)
    ab_interrupt(started)
    advance(started + 8100 - now)
    n = len(a.local), len(p.attempts)
    press(9, 1); press(8, 5); press(6, 1)
    advance(started + 11100 - now)
    check("one arm permits one A/B run, including an interrupted run",
          now_is("testState", "probeMode", "testError") == (0, 0, 0) and
          n == (len(a.local), len(p.attempts)) and a.event is None, props)
    egl_disconnect()
    rows = record_rows(10, b"CP26")
    last = rows[-1]
    qt, ce = last[248:264], last[264:]
    ab_summary(qt, ce)
    reasons = {"probe_ab_stop_early": 6, "probe_ab_stop_qt": 6, "probe_ab_stop_hover": 6,
               "probe_ab_stop_ce": 6, "probe_ab_layout": 12, "probe_ab_focus": 4,
               "probe_ab_stall": 8, "probe_ab_extra": 7, "probe_ab_reject_up": 10,
               "probe_ab_qt_up": 10, "probe_ab_foreign": 4, "probe_ab_held": 13, "probe_ab_ce_held": 13, "probe_ab_cancel": 11}
    reason = reasons.get(STORY, 0)
    check("completion or interruption is consistent on screen and in CP26",
          now_is("resultProbeMode", "resultProbeState", "resultProbeReason") ==
          last[152:155] == (5, 6 if reason else 4, reason)
          and props["resultPartial"] == int(bool(reason)), (last[152:176], props))
    check("capture span matches the actual end",
          sum(r[0] for r in rows) == props["resultMs"] and
          (props["resultMs"] < 8000 if reason else 10000 <= props["resultMs"] <= 10100), props)
    check("1 x 1 metrics and GDI, full Qt client, NULL hits and exact client round trips",
          last[177:189] == last[201:213] == (1, 1, 1, 1, 32768, 32768, 774, 1051, 32771, 32792, 768, 1024)
          and last[221:223] == (31, 0) and last[224:242] ==
          (511, 768, 1024, 32771, 32792) + (21, 0, 0, 0, 0, 0) * 2 + (21,)
          and p.requests == p.releases and not p.dc, last[176:248])
    check("no packed positions in the log and no legacy Auto or press data",
          not re.search(r"\[view\] command (?:9|11|13), \d{3,}", the_log())
          and all(not r[112] and not any(r[156:158] + r[164:166] + (r[167],) +
                                         r[173:176] + r[242:248]) for r in rows), last[152:248])
    check("both sets of cumulative feedback counters reproduce the totals",
          all(r[158:164] == tuple(r[i] + r[i + 16] for i in range(251, 257)) for r in rows)
          and all(l[i] <= r[i] for l, r in zip(rows, rows[1:])
                  for i in (*range(249, 264), *range(265, 280))), [r[248:] for r in rows])
    ab_qt_result(started, qt)
    ab_ce_result(started, ce)
    export_qr()


def ab_qt_result(started, qt):
    a = ABInput
    expected = {"probe_ab_missing_qt": 4, "probe_ab_no_press": 10, "probe_ab_stop_early": 8,
                "probe_ab_no_dispatch": 4, "probe_ab_no_qreal": 4,
                "probe_ab_qt_reject": 7, "probe_ab_qt_up": 9,
                "probe_ab_stop_qt": 8, "probe_ab_held": 8, "probe_ab_layout": 8, "probe_ab_extra": 8}.get(STORY, 3)
    events = [kind for _, kind in a.local]
    routed = int(STORY == "probe_ab_nonzero")
    check("A records Qt dispatch, release and acceptance separately",
          qt[:3] == (expected, len(events) - events.count(3), events.count(3) - int(expected == 9))
          and qt[15] == len(events) - int(expected in (7, 9)) and not any(qt[11:13]), (qt, events))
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


def ab_ce_result(started, ce):
    p, a = ProbeInput, ABInput
    expected = {"probe_ab_missing_ce": 4, "probe_ab_unconfirmed": 6, "probe_ab_wrong_hover": 6,
                "probe_ab_reject_hover": 7, "probe_ab_reject_down": 7, "probe_ab_reject_move": 7,
                "probe_ab_late_hover": 6, "probe_ab_reject_up": 9, "probe_ab_focus": 5,
                "probe_ab_qt_up": 8, "probe_ab_foreign": 5, "probe_ab_held": 8, "probe_ab_ce_held": 8, "probe_ab_cancel": 8,
                "probe_ab_stall": 8, "probe_ab_extra": 8, "probe_ab_layout": 8}
    status = 8 if STORY.startswith("probe_ab_stop_") else expected.get(STORY, 3)
    calls = [flag for _, flag, _ in p.attempts]
    ups = calls.count(p.up)
    check("B distinguishes attempted, accepted and confirmed events",
          ce[:3] == (status, len(calls) - ups - a.hovers, int(p.up in p.accepted))
          and ce[11:13] == (a.hovers, a.confirmations) and ce[15] == len(p.accepted),
          (ce, calls, p.accepted))
    if p.attempts:
        check("CE positioning starts at 6 s", 6000 <= p.attempts[0][0] - started <= 6020, p.attempts)
    if status == 3:
        feedback = (0, 0, 0, 0) if STORY == "probe_ab_ce_no_press" else (1, 20, 1, 0)
        check("two confirmed hovers precede one rightward drag and one accepted UP",
              p.accepted == [p.move] * 2 + [p.down] + [p.move] * 20 + [p.up] and
              ups == 1 + int(STORY == "probe_ab_retry_up") and ce[3:7] == feedback
              and all(16 <= r[0] - l[0] <= 150 for l, r in zip(p.attempts[2:23], p.attempts[3:24])),
              (ce, p.attempts))
    elif STORY in ("probe_ab_unconfirmed", "probe_ab_wrong_hover", "probe_ab_reject_hover",
                   "probe_ab_stop_hover", "probe_ab_late_hover"):
        check("a rejected or unconfirmed hover cannot authorize DOWN",
              calls == [p.move] * (2 if STORY == "probe_ab_wrong_hover" else 1), calls)
    elif STORY == "probe_ab_reject_down":
        check("a rejected DOWN cannot schedule movement or UP", calls == [p.move, p.move, p.down], calls)
    elif STORY == "probe_ab_reject_move":
        check("a rejected drag move triggers immediate UP", calls == [p.move] * 2 + [p.down] + [p.move] * 5 + [p.up], calls)
    elif STORY == "probe_ab_reject_up":
        check("both UP attempts failed and retries stopped", calls[-2:] == [p.up, p.up] and not ce[2], calls)
    elif STORY == "probe_ab_foreign":
        check("a positive foreign hit overrides confirmed hovers", calls == [p.move, p.move], calls)
    elif STORY == "probe_ab_cancel":
        check("a Qt cancellation is not counted as a normal release", ce[5:7] == (0, 1), ce)
    elif STORY not in ("probe_ab_stop_ce", "probe_ab_stall", "probe_ab_focus"):
        check("no CE call after an early interruption or a missing API", not calls, calls)
    nonzero = int(STORY == "probe_ab_nonzero")
    routed = int(STORY == "probe_ab_success") + nonzero
    check("only observed panel input has contact and DiPO evidence",
          ce[7:11] == (routed, routed, routed - nonzero, nonzero) and len(Car.fingers) == routed + nonzero
          and bool(Car.touches) == bool(routed), (ce, Car.fingers, Car.touches))
