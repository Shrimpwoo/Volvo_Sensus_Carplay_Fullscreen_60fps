"""CP31. Exercise a single CE request with independent ARM-only diagnostic doubles."""

AB_CASES = (
    "probe_ab_success", "probe_ab_no_feedback", "probe_ab_qt_only", "probe_ab_nonzero",
    "probe_ab_hit", "probe_ab_plain", "probe_ab_missing", "probe_ab_bad_window",
    "probe_ab_stop_early", "probe_ab_stop", "probe_ab_stop_after", "probe_ab_focus",
    "probe_ab_client", "probe_ab_owner", "probe_ab_blocked", "probe_ab_mapped",
    "probe_ab_session", "probe_ab_held", "probe_ab_late", "probe_ab_cancel", "probe_ab_layout",
    "probe_ab_extra", "probe_ab_extra_touch", "probe_ab_extra_qt", "probe_ab_preempt",
    "probe_ab_window", "probe_ab_touch", "probe_ab_cursor_missing", "probe_ab_cursor_fail",
    "probe_ab_cursor_gap", "probe_ab_key_after", "probe_ab_read_fail", "probe_ab_busy",
    "probe_ab_empty", "probe_ab_bad_count", "probe_ab_no_key", "probe_ab_skip",
    "recordrecover26", "recordrecover27", "recordrecover28", "recordrecover29", "probe_ab_recover29",
    "recordrecover30", "recordrecover31",
)

AB_DIAGNOSTICS = (
    "winDown", "winMove", "winUp", "winCancel", "qmlMoves",
    "readAttempts", "readOk", "readFail", "readBusy", "readSkip", "diagFlags", "abQtMask",
    "cursorSamples", "cursorChanges", "keySamples", "keyDowns",
)


class ABInput:
    missing = {"probe_ab_missing": ("mouse_event",), "probe_ab_cursor_missing": ("GetCursorPos",),
               "probe_ab_no_key": ("GetAsyncKeyState",)}
    calls = []
    queries = 0
    track = {k: [] for k in ("abTouchDown", "abCeSent", "abCeUp")}
    button = follows = False
    cursor = (123, 456)
    cursor_reads = []
    key_reads = []
    altered_reads = 0

    @classmethod
    def key(cls):
        # Simulate the SHORT high bit, with nonzero upper bits and low bit
        # deliberately set even on a negative observation.
        down = ProbeInput.held or (cls.button and cls.follows) or (
            STORY == "probe_ab_key_after" and cls.calls and cls.calls[-1][1] == 0x8005)
        cls.key_reads.append((now, bool(down)))
        return 0xffff8001 if down else 0xffff0001

    @classmethod
    def get_cursor(cls):
        assert STORY in AB_CASES and current is gui and arg(0) and STORY != "probe_ab_cursor_missing"
        ok = STORY != "probe_ab_cursor_fail" and not (STORY == "probe_ab_cursor_gap" and len(cls.cursor_reads) == 5)
        cls.cursor_reads.append((now, cls.cursor if ok else None))
        if ok: w32(arg(0), *cls.cursor)
        return int(ok)

    @classmethod
    def header(cls, dest, count):
        """Supply an idle, unavailable or busy header only during the mock drag."""
        cls.altered_reads += 1
        if STORY == "probe_ab_read_fail":
            w32(count, 0)
            return 0
        end = Car.LIST + (65 * 20 if STORY == "probe_ab_bad_count" else 0)
        w32(dest, int(STORY == "probe_ab_busy"), 0, Car.LIST, end)
        w32(count, 16)
        return 1

    @staticmethod
    def receive(kind):
        if STORY == "probe_ab_window":
            # Raw events can be observed even when MouseArea sees nothing.
            PictureSignal.event({2: 4, 5: 5, 3: 3}[kind])
            return
        if STORY == "probe_ab_touch":
            # Some backends emit both a touch and a synthesized mouse event.
            PictureSignal.event({2: 194, 5: 195, 3: 196}[kind])
        PictureSignal.event(kind)
        if kind == 5:
            if STORY != "probe_ab_touch" or len(ABInput.calls) % 2 == 0:
                press(14, 1)
        else:
            press(3, int(kind == 2))

    @classmethod
    def mouse_event(cls):
        # A coredll stub, never connected to a host input function. The
        # fifth DWORD comes from the ARM stack. The return value is void.
        flags, nx, ny, data, extra = (arg(i) for i in range(5))
        assert STORY in AB_CASES and props["testState"] == 2
        cls.calls.append((now, flags, nx, ny, data, extra))
        if flags == 4:
            cls.button = False
            assert not (nx or ny or data or extra)
            return 0
        assert current is gui and flags in (0x100000, 0x8003, 0x8005)
        if len(cls.calls) == 1:
            if STORY == "probe_ab_preempt": ProbeInput.window += 1
            return 0
        # The doubles explicitly supply feedback only in selected tests.
        # Neither a request nor a return from mouse_event implies receipt.
        kind = {0x8003: 2, 0x100000: 5, 0x8005: 3}[flags]
        cls.button = kind != 3
        if cls.follows: cls.cursor = round(nx * 767 / 65535), round(ny * 1023 / 65535)
        if cls.panel:
            Car.touch(4, (round(nx * 767 / 65535), round(ny * 1023 / 65535)), final=kind == 3)
        if cls.qt or STORY == "probe_ab_window":
            soon_done.append((now + 1, lambda: cls.receive(kind)))
        return 0


def ab_summary(qt, ce):
    if qt[11] == 4096:
        check("CP31 diagnostics never appear as retired synthetic Qt results",
              now_is("abQtStatus", "abQtSent", "abQtUp", "abQtDown", "abQtMove", "abQtRelease",
                     "abQtForwarded", "abQtContacts", "abQtCtors") == (0,) * 9, qt)
        check("Details retains every CP31 diagnostic counter, including cancellation",
              now_is(*AB_DIAGNOSTICS, "abCeCancel") == (*qt, ce[6]), (qt, now_is(*AB_DIAGNOSTICS)))
    else:
        check("legacy records do not show live CP31 diagnostic fields",
              all(props.get(k) == 0 for k in AB_DIAGNOSTICS if k != "abQtMask"), now_is(*AB_DIAGNOSTICS))
    if qt[11] in (2048, 4096):
        check("Details distinguishes CE requests, Qt feedback, contacts and forwarding",
              now_is("abQtMask", "abCeStatus", "abCeSent", "abCeUp", "abCeDown", "abCeMove",
                     "abCeRelease", "abCeForwarded", "abPanelContacts", "abPanelZero", "abPanelNonzero",
                     "abTouchReady", "abTouchDown") ==
              (qt[11], *ce[:6], ce[8], ce[7], ce[9], ce[10], ce[12], ce[15]), (ce, props))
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
    panel, local, touch = magic == b"CP28", magic == b"CP29", magic in (b"CP30", b"CP31")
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
    if magic == b"CP31": row[253:260] = [200, 200, 0, 0, 0, 15, 4096]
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
        if magic == b"CP31":
            row[248:264] = [1, 20, 1, 0, 17, 637, 540, 0, 97, 0, 7871, 4096, 23, 21, 23, 21]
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
            elif magic == b"CP31": saved[253] += 1  # Read outcomes cannot sum to fewer than attempts.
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


recordrecover27 = recordrecover28 = recordrecover29 = recordrecover30 = recordrecover31 = probe_ab_recover29 = recordrecover26


def ab_exercise(started):
    """Interrupt during countdown, press, drag or observation."""
    p, a = ProbeInput, ABInput
    # A move command is meaningful only while the QML receiver is pressed.
    press(14, 1)
    advance(started + 2980 - now)
    check("the first three seconds do not request input", not a.calls, a.calls)
    if STORY == "probe_ab_held": p.held = True
    elif STORY == "probe_ab_stop_early": press(9, 0)
    elif STORY == "probe_ab_extra": Car.touch(8, (450, 490), (450, 490))
    advance(started + 3220 - now)
    if STORY == "probe_ab_stop": press(9, 0)
    elif STORY == "probe_ab_layout": place(3)
    elif STORY == "probe_ab_cancel":
        PictureSignal.event(209)
        press(3, 2)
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


def ab_observations(rows, complete):
    """Independent observations must remain separate from attempted calls."""
    a = ABInput
    samples = [r[248:264] for r in rows]
    d = samples[-1]
    flags = d[10]
    check("diagnostics keep read attempts partitioned and sample counts bounded",
          all(s[11] == 4096 and s[5] == sum(s[6:9]) and 0 <= s[10] < 8192 and
              0 <= s[13] <= max(0, s[12] - 1) and 0 <= s[15] <= s[14] for s in samples), samples)
    check("no counters reset or diagnostic bits disappear",
          all(all(x <= y for x, y in zip(before, after)) and before[10] & after[10] == before[10]
              for before, after in zip(samples, samples[1:])), samples)
    positions = [pos for _, pos in a.cursor_reads if pos is not None]
    changes = sum(x != y for x, y in zip(positions, positions[1:]))
    check("failed cursor reads leave the previous valid position intact",
          d[12:14] == (len(positions), changes), (d, a.cursor_reads))
    if STORY == "probe_ab_cancel":
        check("filter observed a TouchCancel and the pressed QML receiver cancelled",
              d[3] == 1 and rows[-1][270] == 1, (d, rows[-1][264:]))
    if STORY == "probe_ab_held":
        check("a held pre-check is recorded even though the button is never requested",
              flags & 64 and flags & 1024 and d[14:] == (1, 1), d)
    if not complete: return
    expected = ((2, 40, 2, 0, 10) if STORY == "probe_ab_touch" else
                (1, 20, 1, 0, 0) if STORY == "probe_ab_window" else
                (1, 20, 1, 0, 20) if a.qt else (0,) * 5)
    check("window events count independently of QML delivery, including mouse plus touch",
          d[:5] == expected, (d, expected))
    fail = STORY in ("probe_ab_read_fail", "probe_ab_bad_count")
    busy = STORY == "probe_ab_busy"
    skip = STORY == "probe_ab_skip"
    if skip:
        check("without the panel interface the reader reports skips but no attempts",
              d[5:9] == (0, 0, 0, 0) and d[9] > 0, d)
    else:
        check("idle reads succeed and busy or failed reads have separate totals",
              d[6] > 0 and d[7] == (a.altered_reads if fail else 0) and
              (d[8] == a.altered_reads if busy else bool(d[8]) == a.panel) and not d[9] and
              (not (fail or busy or STORY == "probe_ab_empty") or a.altered_reads > 0), (d, a.altered_reads))
    cursor_api = STORY != "probe_ab_cursor_missing"
    valid = cursor_api and STORY != "probe_ab_cursor_fail"
    post = STORY == "probe_ab_key_after"
    mask = 1 | 8 | 1024 | 2048
    if not skip: mask |= 2
    if cursor_api: mask |= 4
    if valid: mask |= 16 | 32
    if a.follows: mask |= 128 | 512
    if post: mask |= 256
    if not (fail or busy or skip): mask |= 4096
    check("filter, reader, cursor and button evidence stays independent",
          flags == mask and d[14:] == (23, 21 if a.follows else int(post)), (d, mask))
    # Expect before TOUCH, just before 20 moves and UP, then a settled reading.
    # The extra key check just before DOWN is a safety guard, not a second sample.
    times = [call[0] for call in a.calls]
    keys = [t for t, _ in a.key_reads]
    cursors = [t for t, _ in a.cursor_reads]
    check("pre, live and settled samples surround the one request",
          keys[:-1] == times and keys[-1] >= times[-1] + 150 and
          cursors == (keys[:1] + keys[2:] if cursor_api else []), (keys, cursors, times))


def ab_run(started):
    p, a = ProbeInput, ABInput
    a.panel = STORY in ("probe_ab_success", "probe_ab_nonzero")
    a.qt = a.panel or STORY in ("probe_ab_qt_only", "probe_ab_extra_qt", "probe_ab_cancel", "probe_ab_touch")
    a.follows = a.panel or STORY == "probe_ab_cursor_gap"
    ab_exercise(started)
    n = len(a.calls)
    press(9, 1); press(8, 5); press(6, 1)
    advance(started + 11100 - now)
    check("one arm permits one CE attempt, including after a cancellation",
          now_is("testState", "probeMode", "testError") == (0, 0, 0) and
          n == len(a.calls) and a.queries == 1 and not p.attempts, (a.queries, a.calls))
    egl_disconnect()
    rows = record_rows(10, b"CP31")
    valid = [row for row in rows if row[0] <= 2500]
    last = valid[-1]
    qt, b = last[248:264], last[264:]
    ab_summary(qt, b)
    reasons = {"probe_ab_stop_early": 6, "probe_ab_stop": 6, "probe_ab_stop_after": 6,
               "probe_ab_missing": 1, "probe_ab_no_key": 2, "probe_ab_session": 5, "probe_ab_held": 13,
               "probe_ab_late": 8, "probe_ab_layout": 12, "probe_ab_cancel": 11,
               "probe_ab_extra": 7, "probe_ab_extra_qt": 7, "probe_ab_extra_touch": 7,
               "probe_ab_focus": 4, "probe_ab_owner": 4, "probe_ab_bad_window": 4,
               "probe_ab_preempt": 4, "probe_ab_client": 4, "probe_ab_blocked": 4, "probe_ab_mapped": 4}
    reason = reasons.get(STORY, 0)
    check("completion or interruption is consistent on screen and in CP31",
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
          all(not r[112] and r[259] == 4096 and
              0 <= r[265] <= 21 and r[266] <= r[279] == int(r[265] > 0) and
              r[275] == 12 * max(0, r[265] - 1) and r[276] == int(reason != 1) and
              r[272] == r[273] + r[274] and r[267:273] == r[158:164] for r in valid),
          [(r[158:164], r[248:]) for r in valid])
    complete = not reason or STORY == "probe_ab_stop_after"
    ab_observations(valid, complete)
    early = STORY in ("probe_ab_missing", "probe_ab_no_key", "probe_ab_stop_early", "probe_ab_extra",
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
              # The ARM GetTickCount mock returns the integer part of each
              # timestamp. Compare those exact ticks.
              and int(times[0]) - int(started) == b[13] and int(times[-1]) - int(started) == b[14], (times, started, b))
    if complete:
        check("a request alone never counts as a Qt or DiPO event",
              b[3:7] == ((1, 40 if STORY == "probe_ab_touch" else 20, 1, 0) if a.qt else (0,) * 4) and
              b[7:11] == ((1, 1, 0, 1) if STORY == "probe_ab_nonzero" else
                          (1, 1, 1, 0) if a.panel else (0,) * 4), b)
    check("only independent panel input reaches the mocked CarPlay session",
          Car.fingers == ([4] if a.panel else []) and Car.touches ==
          ([(1, 254 + 12 * i, 428) for i in range(21)] + [(0, 494, 428)] if a.panel else []),
          (Car.fingers, Car.touches))
    export_qr()
