"""CP30. One CE touch request series, with independent ARM-only GUI and panel doubles."""

AB_CASES = (
    "probe_ab_success", "probe_ab_no_feedback", "probe_ab_qt_only", "probe_ab_nonzero",
    "probe_ab_hit", "probe_ab_plain", "probe_ab_missing", "probe_ab_bad_window",
    "probe_ab_stop_early", "probe_ab_stop", "probe_ab_stop_after", "probe_ab_focus",
    "probe_ab_client", "probe_ab_owner", "probe_ab_blocked", "probe_ab_mapped",
    "probe_ab_session", "probe_ab_held", "probe_ab_late", "probe_ab_cancel", "probe_ab_layout",
    "probe_ab_extra", "probe_ab_extra_touch", "probe_ab_extra_qt", "probe_ab_preempt",
    "recordrecover26", "recordrecover27", "recordrecover28", "recordrecover29", "probe_ab_recover29", "recordrecover30",
)


class ABInput:
    missing = {"probe_ab_missing": ("mouse_event",)}
    calls = []
    queries = 0
    track = {k: [] for k in ("abTouchDown", "abCeSent", "abCeUp")}

    @staticmethod
    def receive(kind):
        PictureSignal.event(kind)
        if kind != 5: press(3, int(kind == 2))

    @classmethod
    def mouse_event(cls):
        # A coredll stub, never connected to a host input function. The
        # fifth DWORD comes from the ARM stack. The return value is void.
        flags, nx, ny, data, extra = (arg(i) for i in range(5))
        assert STORY in AB_CASES and props["testState"] == 2
        cls.calls.append((now, flags, nx, ny, data, extra))
        if flags == 4:
            assert not (nx or ny or data or extra)
            return 0
        assert current is gui and flags in (0x100000, 0x8003, 0x8005)
        if len(cls.calls) == 1:
            if STORY == "probe_ab_preempt": ProbeInput.window += 1
            return 0
        # The doubles explicitly supply feedback only in selected tests.
        # Neither a request nor a return from mouse_event implies receipt.
        kind = {0x8003: 2, 0x100000: 5, 0x8005: 3}[flags]
        if cls.panel:
            Car.touch(4, (round(nx * 767 / 65535), round(ny * 1023 / 65535)), final=kind == 3)
        if cls.qt:
            soon_done.append((now + 1, lambda: cls.receive(kind)))
        return 0


def ab_summary(qt, ce):
    if qt[11] == 2048:
        check("Details distinguishes CE requests, Qt feedback, contacts and forwarding",
              now_is("abQtMask", "abCeStatus", "abCeSent", "abCeUp", "abCeDown", "abCeMove",
                     "abCeRelease", "abCeForwarded", "abPanelContacts", "abPanelZero", "abPanelNonzero",
                     "abTouchReady", "abTouchDown") ==
              (2048, *ce[:6], ce[8], ce[7], ce[9], ce[10], ce[12], ce[15]), (ce, props))
        return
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
    panel, local, touch = magic == b"CP28", magic == b"CP29", magic == b"CP30"
    width = RECORD_WIDTH[magic]
    layout = struct.Struct(f"<{width}i")
    block = bytearray(32 + 121 * layout.size)
    row = [0] * width
    row[0], row[68], row[69] = 1800, -1, -1
    row[152:156] = [5, 1, 0, 235]
    row[168:173] = [959, 30, 2, 1, 1]
    if panel or local or touch:
        row[155], row[168] = 234, 958
        row[259], row[275] = (2047, 0) if local else (1023, 31)
    if touch: row[259], row[275], row[276] = 2048, 0, 1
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
    if touch:
        row[158:164] = [1, 20, 1, 0, 1, 1]
        row[248:264] = [0] * 11 + [2048] + [0] * 4
        row[264:] = [3, 21, 1, 1, 20, 1, 0, 1, 1, 1, 0, 240, 1, 3010, 4270, 1]
    elif local:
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
            elif touch: saved[279] = 0  # Requested a release but no press.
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
          and not (ProbeInput.attempts or ABInput.queries or ABInput.calls or any(ABInput.track.values())), props)
    ab_summary(tuple(row[248:264]), tuple(row[264:]))
    export_qr()


recordrecover27 = recordrecover28 = recordrecover29 = recordrecover30 = probe_ab_recover29 = recordrecover26


def ab_exercise(started):
    """Interrupt during countdown, press, drag or observation."""
    p, a = ProbeInput, ABInput
    advance(started + 2980 - now)
    check("the first three seconds do not request input", not a.calls, a.calls)
    if STORY == "probe_ab_held": p.held = True
    elif STORY == "probe_ab_stop_early": press(9, 0)
    elif STORY == "probe_ab_extra": Car.touch(8, (450, 490), (450, 490))
    advance(started + 3220 - now)
    if STORY == "probe_ab_stop": press(9, 0)
    elif STORY == "probe_ab_layout": place(3)
    elif STORY == "probe_ab_cancel": press(3, 2)
    elif STORY == "probe_ab_focus": p.window += 1
    elif STORY == "probe_ab_client": p.bad_client = True
    elif STORY == "probe_ab_owner": p.wrong_owner = True
    elif STORY in ("probe_ab_blocked", "probe_ab_mapped"): p.blocked = True
    elif STORY == "probe_ab_extra_touch": Car.touch(5, (401, 388), (406, 388))
    elif STORY == "probe_ab_extra_qt": press(3, 1)
    elif STORY == "probe_ab_session":
        Car.status_unavailable = True
        advance(200)
        Car.status_unavailable = False
    elif STORY == "probe_ab_late":
        for t in timers.values(): t[1] = max(t[1], now + 210)
    advance(started + 5500 - now)
    if STORY == "probe_ab_extra_qt": press(3, 0)
    if STORY == "probe_ab_stop_after": press(9, 0)


def ab_run(started):
    p, a = ProbeInput, ABInput
    a.panel = STORY in ("probe_ab_success", "probe_ab_nonzero")
    a.qt = a.panel or STORY in ("probe_ab_qt_only", "probe_ab_extra_qt", "probe_ab_cancel")
    ab_exercise(started)
    n = len(a.calls)
    press(9, 1); press(8, 5); press(6, 1)
    advance(started + 11100 - now)
    check("one arm permits one CE attempt, including after a cancellation",
          now_is("testState", "probeMode", "testError") == (0, 0, 0) and
          n == len(a.calls) and a.queries == 1 and not p.attempts, (a.queries, a.calls))
    egl_disconnect()
    rows = record_rows(10, b"CP30")
    valid = [row for row in rows if row[0] <= 2500]
    last = valid[-1]
    qt, b = last[248:264], last[264:]
    ab_summary(qt, b)
    reasons = {"probe_ab_stop_early": 6, "probe_ab_stop": 6, "probe_ab_stop_after": 6,
               "probe_ab_missing": 1, "probe_ab_session": 5, "probe_ab_held": 13,
               "probe_ab_late": 8, "probe_ab_layout": 12, "probe_ab_cancel": 11,
               "probe_ab_extra": 7, "probe_ab_extra_qt": 7, "probe_ab_extra_touch": 7,
               "probe_ab_focus": 4, "probe_ab_owner": 4, "probe_ab_bad_window": 4,
               "probe_ab_preempt": 4, "probe_ab_client": 4, "probe_ab_blocked": 4, "probe_ab_mapped": 4}
    reason = reasons.get(STORY, 0)
    check("completion or interruption is consistent on screen and in CP30",
          now_is("resultProbeMode", "resultProbeState", "resultProbeReason") ==
          last[152:155] == (5, 6 if reason else 4, reason)
          and props["resultPartial"] == int(bool(reason)), (last[152:176], b, a.calls))
    check("capture span matches the actual end",
          sum(r[0] for r in rows) == props["resultMs"] and
          (props["resultMs"] < 8000 if reason else 10000 <= props["resultMs"] <= 10100), props)
    if STORY == "probe_ab_success":
        check("IHU metrics 1 x 1, 768 x 1024 client, frame 774 x 1051, +3/+24, NULL hits",
              last[177:189] == last[201:213] == (1, 1, 1, 1, 32768, 32768, 774, 1051, 32771, 32792, 768, 1024)
              and last[221:223] == (31, 0) and last[224:242] ==
              (511, 768, 1024, 32771, 32792) + (21, 0, 0, 0, 0, 0) * 2 + (21,)
              and p.requests == p.releases and not p.dc, last[176:248])
    check("request counters, API discovery and observed input agree at each sample",
          all(not r[112] and r[248:264] == (0,) * 11 + (2048,) + (0,) * 4 and
              0 <= r[265] <= 21 and r[266] <= r[279] == int(r[265] > 0) and
              r[275] == 12 * max(0, r[265] - 1) and r[276] == int(reason != 1) and
              r[272] == r[273] + r[274] and r[267:273] == r[158:164] for r in valid),
          [(r[158:164], r[248:]) for r in valid])
    complete = not reason or STORY == "probe_ab_stop_after"
    early = STORY in ("probe_ab_missing", "probe_ab_stop_early", "probe_ab_extra",
                      "probe_ab_held", "probe_ab_bad_window", "probe_ab_preempt")
    status = 3 if complete else 4 if reason == 1 else 5 if reason == 4 else 8
    sent = b[1]
    check("countdown failures never press, interrupted drags stop short, all presses release once",
          b[0] == status and b[2] == b[15] == int(not early) and
          (sent == 21 if complete else sent == 0 if early else 1 < sent < 21), (b, a.calls))

    def point(i, flags):
        return flags, round((264 + i * 12) * 65535 / 767), round(484 * 65535 / 1023), 0, 0

    expected = []
    if sent or STORY == "probe_ab_preempt": expected.append(point(0, 0x100000))
    if sent:
        expected.append(point(0, 0x8003))
        expected.extend(point(i, 0x100000) for i in range(1, sent))
        expected.append(point(20, 0x8005) if complete else (4, 0, 0, 0, 0))
    check("isolated touch positions with separate absolute transitions or one zeroed cleanup",
          [c[1:] for c in a.calls] == expected, (a.calls, expected))
    if sent:
        times = [c[0] for c in a.calls[1:]]  # down, moves, release
        check("normal steps stay 50 to 150 ms apart and never start during countdown",
              3000 <= a.calls[0][0] - started <= 3150 and times[0] == a.calls[0][0] and
              all(50 <= y - x <= 150 for x, y in zip(times, times[1:] if complete else times[1:-1]))
              and times[0] - started == b[13] and times[-1] - started == b[14], (times, started, b))
    if complete:
        check("a request alone never counts as a Qt or DiPO event",
              b[3:7] == ((1, 20, 1, 0) if a.qt else (0,) * 4) and
              b[7:11] == ((1, 1, 0, 1) if STORY == "probe_ab_nonzero" else
                          (1, 1, 1, 0) if a.panel else (0,) * 4), b)
    check("only independent panel input reaches the mocked CarPlay session",
          Car.fingers == ([4] if a.panel else []) and Car.touches ==
          ([(1, 254 + 12 * i, 428) for i in range(21)] + [(0, 494, 428)] if a.panel else []),
          (Car.fingers, Car.touches))
    export_qr()
