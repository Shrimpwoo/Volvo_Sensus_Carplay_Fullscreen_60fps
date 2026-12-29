"""CP29. Run the optional Qt drag and the independent app-local drag on ARM."""

# Available constructor bits and the expected one-based choice. Exercise
# every adjacent preference in 2, 3, 5, 6, 1, 4 as well as each lone export.
CTOR_CASES = {
    "probe_ab_ctor_q1": (0x01, 1), "probe_ab_ctor_q2": (0x02, 2), "probe_ab_ctor_q3": (0x04, 3),
    "probe_ab_ctor_u1": (0x08, 4), "probe_ab_ctor_u2": (0x10, 5), "probe_ab_ctor_u3": (0x20, 6),
    "probe_ab_ctor_u1_double": (0x08, 4),
    "probe_ab_ctor_727": (0x3d, 3), "probe_ab_ctor_mix_u2": (0x39, 5),
    "probe_ab_ctor_mix_u3": (0x29, 6), "probe_ab_ctor_mix_q1": (0x09, 1),
    "probe_ab_ctor_none": (0, 0), "probe_ab_missing_qt": (0, 0),
}

AB_CASES = (
    "probe_ab_success", "probe_ab_qt_contact", *CTOR_CASES,
    "probe_ab_notify", "probe_ab_float", "probe_ab_no_notify", "probe_ab_no_dispatch",
    "probe_ab_no_qreal", "probe_ab_missing_dtor", "probe_ab_missing_ipi",
    "probe_ab_no_press", "probe_ab_qt_reject", "probe_ab_qt_up", "probe_ab_held", "probe_ab_held_local",
    "probe_ab_cancel", "probe_ab_stop_early", "probe_ab_stop_qt", "probe_ab_stop_before_local",
    "probe_ab_stop_local", "probe_ab_stop_after_local", "probe_ab_focus", "probe_ab_layout",
    "probe_ab_extra", "probe_ab_extra_touch", "probe_ab_extra_qt",
    "recordrecover26", "recordrecover27", "recordrecover28", "recordrecover29", "probe_ab_recover29",
)


class ABInput:
    ctors = tuple(
        f"??0QMouseEvent@@QAA@W4Type@QEvent@@ABVQPointF@@{repeat}W4MouseButton@Qt@@{flags}@Z"
        for flags in ("V?$QFlags@W4MouseButton@Qt@@@@V?$QFlags@W4KeyboardModifier@Qt@@@@", "II")
        for repeat in ("", "1", "11"))
    dtor = "??1QMouseEvent@@UAA@XZ"
    dispatch = "?sendEvent@QCoreApplication@@SA_NPAVQObject@@PAVQEvent@@@Z"
    notify = "?notifyInternal@QCoreApplication@@QAA_NPAVQObject@@PAVQEvent@@@Z"
    double, single = "?x@QQuickItem@@QBANXZ", "?x@QQuickItem@@QBAMXZ"
    qt = {**dict.fromkeys((*ctors, dtor), "qt5gui.dll"), dispatch: "qt5core.dll", notify: "qt5core.dll",
          double: "qt5quick.dll", single: "qt5quick.dll"}
    ipi = "?NotifyTouchEvent@IPI_DiPO@@SA?AW4IPI_RESULT@@EPAKK@Z"
    missing = {"probe_ab_missing_dtor": (dtor,),
               "probe_ab_notify": (dispatch, double), "probe_ab_no_dispatch": (dispatch, notify),
               "probe_ab_float": (double,), "probe_ab_no_notify": (notify, single),
               "probe_ab_no_qreal": (double, single), "probe_ab_missing_ipi": (ipi,),
               "probe_ab_ctor_727": (double, notify), "probe_ab_ctor_none": (double, notify),
               "probe_ab_ctor_mix_q1": (double,),
               "probe_ab_ctor_u1": (double,), "probe_ab_ctor_u2": (double,), "probe_ab_ctor_u3": (double,)}
    queried = []
    constructed = []
    qt_events = []
    track = {k: [] for k in ("abCeDown", "abLocalPixels", "abCeRelease", "abLocalCancel")}
    event = None

    @classmethod
    def qt_call(cls, api):
        assert current is gui and STORY in AB_CASES
        assert props["testState"] == 2
        if api in cls.ctors:
            assert cls.event is None and arg(0)
            assert not (arg(0) % 8 or uc.reg_read(UC_ARM_REG_SP) % 8)
            choice = cls.ctors.index(api) + 1
            assert choice == CTOR_CASES.get(STORY, (0x3f, 2))[1], (STORY, choice)
            count = 1 + (choice - 1) % 3
            kind = arg(1)
            cls.constructed.append(kind)
            pt = struct.Struct("<2f" if cls.double in cls.missing.get(STORY, ()) else "<2d")
            # arg() reads r0..r3 followed by words on the ARM stack. The
            # first button is in r3, [sp] or [sp+4] depending on the overload.
            points = [pt.unpack(uc.mem_read(arg(j), pt.size)) for j in range(2, 2 + count)]
            buttons = tuple(arg(j) for j in range(2 + count, 5 + count))
            i = len(cls.qt_events)
            assert i <= 21 and kind in ((2,) if not i else (3,) if i == 21 else (3, 5))
            assert buttons == (int(kind != 5), int(kind != 3), 0), (choice, kind, buttons)
            local = (504 - (i - int(kind == 3)) * 12, 484)
            screen = (local[0] + 3, local[1] + 24)
            assert points == ([local], [local, screen], [local, local, screen])[count - 1], (choice, kind, points)
            cls.event = arg(0)
            w32(cls.event, kind, *map(int, points[0]))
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
        cls.qt_events.append((now, kind))
        if (kind == 2 and STORY == "probe_ab_qt_reject") or (kind == 3 and STORY == "probe_ab_qt_up"):
            return 0
        # sendEvent is synchronous. Exercise the real ARM event filter and
        # QML command slot while the event is still alive in the Qt caller.
        PictureSignal.event(kind, cls.event)
        if kind != 5 and STORY != "probe_ab_no_press":
            press(3, int(kind == 2))
        if STORY == "probe_ab_qt_contact":
            Car.touch(4, (i32(cls.event + 4), 484), final=kind == 3)
        return 1


for case, (found, _) in CTOR_CASES.items():
    ABInput.missing[case] = ABInput.missing.get(case, ()) + tuple(
        name for bit, name in enumerate(ABInput.ctors) if not found & (1 << bit))


def ab_summary(qt, ce):
    check("Details preserves CP29 constructor diagnostics and clears them for older records",
          props.get("abQtCtors") == qt[12], (qt, props.get("abQtCtors")))
    for key, sample in (("abQt", qt), ("abCe", ce)):
        names = ("Status", "Sent", "Up", "Down", "Move", "Release", "Forwarded")
        check(key + " result shows the last measured counters",
              now_is(*(key + name for name in names)) == sample[:6] + (sample[8],), (sample, props))
    if qt[11] & 1024:
        check("Details shows the receiver displacement and cancellation separately from panel and CE data",
              now_is("abQtMask", "abQtContacts", "abLocalPixels", "abLocalCancel", "abCeHover",
                     "abPanelFlags", "abPanelContacts", "abWithheld", "abPanelZero", "abPanelNonzero") ==
              (qt[11], qt[7], ce[11], ce[6], 0, 0, 0, 0, 0, 0), (qt, ce, props))
        return
    check("old recordings do not produce an app-local gesture",
          now_is("abLocalPixels", "abLocalCancel") == (0, 0), props)
    if qt[11] & 512:
        check("the Qt diagnostic and independent panel results reach Details",
              now_is("abQtMask", "abQtContacts", "abPanelContacts", "abPanelFlags",
                     "abWithheld", "abPanelZero", "abPanelNonzero") ==
              (qt[11], qt[7], ce[7], ce[11], ce[12], ce[9], ce[10]), (qt, ce, props))
    else:
        check("legacy results retain hover calls and no CP28 marker",
              now_is("abQtMask", "abCeHover") == (0, ce[11]), (qt, ce))


def recordrecover26():
    """Restore the previous A/B backup despite a CRC-valid but inconsistent newer slot."""
    magic = ("CP" + STORY[-2:]).encode()
    panel, local = magic == b"CP28", magic == b"CP29"
    width = RECORD_WIDTH[magic]
    layout = struct.Struct(f"<{width}i")
    block = bytearray(32 + 121 * layout.size)
    row = [0] * width
    row[0], row[68], row[69] = 1800, -1, -1
    row[152:156] = [5, 1, 0, 235]
    row[168:173] = [959, 30, 2, 1, 1]
    if panel or local:
        row[155], row[168] = 234, 958
        row[259], row[275] = (2047, 0) if local else (1023, 31)
    # The first CP29 prototype stored zero here. A later record includes
    # all six exports and the preferred two-point QFlags constructor.
    if STORY == "probe_ab_recover29": row[260] = 703
    layout.pack_into(block, 32, *row)
    for i in (1, 3): layout.pack_into(block, 32 + i * layout.size, 3000, *([-1] * (width - 1)))
    row[0] = 2000
    row[153:155] = [6, 6]
    row[158:161] = [1, 20, 1]
    row[248:264] = [3, 21, 1, 1, 20, 1, 0, 0, 0, 0, 0, row[259], row[260], 2000, 2420, 22]
    hovers = 2 if magic == b"CP26" else 0
    row[264:] = [3, 21, 1, 0, 0, 0, 0, 0, 0, 0, 0, hovers, hovers, 6000, 6450, 22 + hovers]
    if local:
        row[0] = 440
        row[264:] = [8, 5, 0, 1, 4, 0, 1, 0, 0, 0, 0, 48, 0, 5000, 5240, 5]
    elif panel:
        row[158:164] = [2, 24, 2, 0, 1, 1]
        row[264:] = [8, 0, 0, 1, 4, 1, 0, 1, 1, 1, 0, 255, 1, 5000, 6800, 0]
    for seq in (4, 5):
        struct.pack_into("<4s5I2i", block, 0, magic, seq, 10, 0, 4, 0, -1, -1)
        saved = row[:]
        if seq == 5:
            saved[154] = 8
            if STORY == "probe_ab_recover29":
                # Invalid seventh constructor, consistent across the gap.
                saved[260] = 1023
                struct.pack_into("<i", block, 32 + 260 * 4, saved[260])
            elif local: saved[275] += 1  # Four accepted steps cannot move the widget by 49 px.
            elif panel: saved[265] = 1  # CP28 never issues a synthetic input call in B.
            elif magic == b"CP26": saved[263] = 23  # More accepted calls than attempts in A.
            else: saved[275:277] = [2, 2]  # CP27 never submits hover calls.
        layout.pack_into(block, 32 + 2 * layout.size, *saved)
        put(HOME + f"data\\fps-{seq & 1}.bin", block + struct.pack("<I", zlib.crc32(block)))
    start(); place(4); advance(1000)
    check(f"restore the prior {magic.decode()} result across gaps without rearming",
          now_is("testState", "resultPartial", "resultSamples", "resultMs", "resultProbeMode",
                 "resultProbeState", "resultProbeReason") == (0, 1, 4, 7800 + row[0], 5, 6, 6)
          and not (ProbeInput.attempts or ABInput.qt_events or any(ABInput.track.values())), props)
    ab_summary(tuple(row[248:264]), tuple(row[264:]))
    export_qr()


recordrecover27 = recordrecover28 = recordrecover29 = probe_ab_recover29 = recordrecover26


def ab_exercise(started):
    """Interrupt between GUI turns. No extra input is needed to complete B."""
    p, a = ProbeInput, ABInput
    p.held = STORY == "probe_ab_held"
    if STORY == "probe_ab_stop_early":
        press(9, 0)
    elif STORY in ("probe_ab_stop_qt", "probe_ab_layout", "probe_ab_cancel"):
        check("A is mid-drag", until(lambda: len(a.qt_events) >= 3, 1300), a.qt_events)
        n = len(a.qt_events)
        if STORY == "probe_ab_layout": place(3)
        elif STORY == "probe_ab_cancel": press(3, 2)
        else: press(9, 0)
        advance(100)
        check("A releases exactly once, without further movement",
              len(a.qt_events) == n + 1 and a.qt_events[-1][1] == 3, a.qt_events)
    elif STORY == "probe_ab_extra":
        Car.touch(8, (450, 490), (450, 490))
    else:
        advance(started + 4000 - now)
        press(9, 1); press(8, 5); press(6, 1)
        if STORY == "probe_ab_stop_before_local":
            press(9, 0)
            return
        advance(started + 4980 - now)
        if STORY in ("probe_ab_qt_up", "probe_ab_held"):
            check("A stopped the run before B could open",
                  now_is("testState", "abCeStatus", "abPanelContacts") == (0, 8, 0), props)
            return
        check("B waits for the five-second mark",
              now_is("testState", "abCeStatus", "abCeSent", "abLocalPixels") == (2, 0, 0, 0)
              and not any(a.track.values()), props)
        before = len(a.qt_events), len(Car.fingers), len(Car.touches), len(Car.written)
        p.held = STORY == "probe_ab_held_local"
        advance(started + 5200 - now)
        if p.held:
            check("a held button blocks B even after A has finished",
                  now_is("testState", "abQtStatus", "abCeStatus") == (0, 3, 8), props)
            return
        check("the local receiver is moving without panel input",
              now_is("abCeStatus", "abCeDown", "abCeRelease", "abLocalCancel") == (2, 1, 0, 0)
              and 0 < props["abCeMove"] < 20 and props["abLocalPixels"] == 12 * props["abCeMove"], props)
        if STORY == "probe_ab_stop_local": press(9, 0)
        elif STORY == "probe_ab_focus": p.window += 1
        elif STORY == "probe_ab_extra_touch":
            # Keep swiping in the mock after the abort. The entire stray gesture must stay local.
            Car.touch(5, *[(384 + i * 12, 484) for i in range(21)], (624, 484))
        elif STORY == "probe_ab_extra_qt": press(3, 1)
        advance(started + 6700 - now)
        check("B makes no Qt dispatch, CE input call, phone touch or cross-process write",
              before == (len(a.qt_events), len(Car.fingers), len(Car.touches), len(Car.written))
              and not p.attempts, (before, a.qt_events, Car.fingers, Car.touches, Car.written))
        if STORY == "probe_ab_extra_qt": press(3, 0)
        if STORY == "probe_ab_stop_after_local": press(9, 0)


def ab_run(started):
    p, a = ProbeInput, ABInput
    check("both gestures wait through countdown", not a.qt_events and not any(a.track.values()), props)
    ab_exercise(started)
    advance(started + 8100 - now)
    n = len(a.qt_events), len(p.attempts)
    press(9, 1); press(8, 5); press(6, 1)
    advance(started + 11100 - now)
    check("one arm permits one A/B run, including an interrupted run",
          now_is("testState", "probeMode", "testError") == (0, 0, 0) and
          n == (len(a.qt_events), len(p.attempts)) and a.event is None, props)
    egl_disconnect()
    rows = record_rows(10, b"CP29")
    last = rows[-1]
    qt, local = last[248:264], last[264:]
    ab_summary(qt, local)
    reasons = {"probe_ab_stop_early": 6, "probe_ab_stop_qt": 6, "probe_ab_stop_before_local": 6,
               "probe_ab_stop_local": 6, "probe_ab_stop_after_local": 6, "probe_ab_focus": 4,
               "probe_ab_layout": 12, "probe_ab_extra_touch": 7, "probe_ab_extra_qt": 7,
               "probe_ab_extra": 7, "probe_ab_qt_up": 10, "probe_ab_held": 13,
               "probe_ab_held_local": 13, "probe_ab_cancel": 11}
    reason = reasons.get(STORY, 0)
    check("completion or interruption is consistent on screen and in CP29",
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
    found, choice = CTOR_CASES.get(STORY, (0x3f, 2))
    ctors = 512 | found | (choice << 6)
    options = ((8, a.double), (16, a.single), (64, a.dtor), (128, a.dispatch), (256, a.notify))
    mask = 1024 | 512 | 7 | (32 if found else 0)
    mask |= sum(bit for bit, name in options if name not in a.missing.get(STORY, ()))
    check("all Qt variants were queried once and both masks are stable from the first sample",
          sorted(a.queried) == sorted(a.qt) and all(r[259:261] == (mask, ctors) for r in rows),
          (a.queried, mask, ctors, [r[259:261] for r in rows]))
    if STORY in ("probe_ab_ctor_727", "probe_ab_ctor_none"):
        check("the CP28 mask 727 gains a constructor bit only when a fallback exists",
              qt[11] == (1024 | 727 | (32 if STORY == "probe_ab_ctor_727" else 0)), qt)
    check("CE input stays disabled, and the B panel and routing slots stay empty",
          all(not (r[155] & 1 or r[168] & 1 or any(r[271:275]) or r[276]) for r in rows)
          and not p.attempts, last[152:])
    check("no packed positions in the log and no legacy Auto or press data",
          not re.search(r"\[view\] command (?:9|11|13), \d{3,}", the_log())
          and all(not r[112] and not any(r[156:158] + r[164:166] + (r[167],) +
                                         r[173:176] + r[242:248]) for r in rows), last[152:248])
    extra = (int(STORY == "probe_ab_extra_qt"), 0, 0, 0, int(STORY == "probe_ab_extra_touch"), 0)
    check("B never adds to Qt and panel totals, even when external input aborts it",
          all(r[158:164] == r[251:257] for r in rows[:-1])
          and tuple(x - y for x, y in zip(last[158:164], qt[3:9])) == extra,
          [(r[158:164], r[251:257]) for r in rows])
    check("both sets of cumulative counters are monotonic",
          all(l[i] <= r[i] for l, r in zip(rows, rows[1:])
              for i in (*range(249, 264), *range(265, 280))), [r[248:] for r in rows])
    ab_qt_result(started, qt)
    ab_local_result(started, [r[264:] for r in rows], reason)
    export_qr()


def ab_qt_result(started, qt):
    times = ABInput.qt_events
    expected = {"probe_ab_missing_qt": 4, "probe_ab_missing_dtor": 4, "probe_ab_no_press": 10, "probe_ab_stop_early": 8,
                "probe_ab_no_dispatch": 4, "probe_ab_no_qreal": 4, "probe_ab_ctor_none": 4,
                "probe_ab_cancel": 8, "probe_ab_qt_reject": 7, "probe_ab_qt_up": 9,
                "probe_ab_stop_qt": 8, "probe_ab_held": 8, "probe_ab_layout": 8, "probe_ab_extra": 8}.get(STORY, 3)
    events = [kind for _, kind in times]
    routed = int(STORY == "probe_ab_qt_contact")
    check("A constructs each event once, including a rejected press or failed release",
          ABInput.constructed == events and
          qt[:3] == (expected, len(events) - events.count(3), events.count(3) - int(expected == 9))
          and qt[15] == len(events) - int(expected in (7, 9)), (qt, events, ABInput.constructed))
    if expected == 3:
        check("A sends one leftward drag to the view at 2 s",
              events == [2] + [5] * 20 + [3] and qt[3:11] == (1, 20, 1, 0, routed, routed, routed, 0)
              and 2000 <= times[0][0] - started <= 2020
              and all(16 <= r[0] - l[0] <= 150 for l, r in zip(times, times[1:])), (qt, times))
    elif expected in (7, 10):
        check("lack of a local press permits only release",
              events == [2, 3] and not any(qt[3:7]), (qt, events))
    elif expected == 9:
        check("Qt delivery failed on UP and B is blocked",
              events == [2] + [5] * 20 + [3] and not qt[2] and not qt[5], qt)
    elif STORY == "probe_ab_cancel":
        check("a cancelled Qt press is counted separately from release", qt[5:7] == (0, 1), qt)
    elif STORY not in ("probe_ab_stop_qt", "probe_ab_layout"):
        check("A stopped before the first event", not times, times)


def ab_local_result(started, samples, reason):
    b = samples[-1]
    trace = ABInput.track
    check("B records accepted down, movement and release independently of cancellation",
          all(r[1] == r[3] + r[4] and r[2] == r[5] and r[5] + r[6] <= r[3]
              and r[11] == 12 * r[4] and r[15] == sum(r[3:6]) for r in samples), samples)
    check("no phone touch except the simulated panel contact during A",
          Car.fingers == ([4] if STORY == "probe_ab_qt_contact" else []), Car.fingers)
    interrupted = STORY in ("probe_ab_stop_local", "probe_ab_focus", "probe_ab_extra_qt", "probe_ab_extra_touch")
    if reason and not interrupted and STORY != "probe_ab_stop_after_local":
        check("an abort before B leaves the receiver untouched",
              b[0] == 8 and not any(b[1:14] + b[15:]) and not any(trace.values()), (b, trace))
        return

    down, steps = trace["abCeDown"], trace["abLocalPixels"]
    up, cancel = trace["abCeRelease"], trace["abLocalCancel"]
    check("the widget starts at 5 s, then moves right by 12 px per accepted step",
          5000 <= b[13] <= 5020 and len(down) == 1 and down[0][1] == 1
          and abs(down[0][0] - started - b[13]) < 2
          and [v for _, v in steps] == list(range(12, b[11] + 1, 12)), (b, trace))
    ticks = [t for t, _ in down + steps + up]
    check("the pointer advances once every 50 to 70 ms",
          all(50 <= right - left <= 70 for left, right in zip(ticks, ticks[1:])), ticks)
    if interrupted:
        check("an interrupted B cancels exactly once with no release or subsequent movement",
              b[0] == (5 if reason == 4 else 8) and b[2:4] == (0, 1) and 0 < b[4] < 20
              and b[5:7] == (0, 1) and 5200 <= b[14] <= 5250 and not up
              and len(cancel) == 1 and cancel[0][1] == 1 and steps and steps[-1][0] <= cancel[0][0], (b, trace))
    else:
        check("B completes one 240 px drag, and the result survives the remaining observation time",
              b[:7] == (3, 21, 1, 1, 20, 1, 0) and b[11] == 240 and b[15] == 22
              and 1050 <= b[14] - b[13] <= 1470 and not cancel and len(up) == 1 and up[0][1] == 1
              and abs(up[0][0] - started - b[14]) < 2, (b, trace))
