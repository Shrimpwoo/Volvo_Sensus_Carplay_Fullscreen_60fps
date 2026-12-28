"""Exercise the release ARM probe with independent CE, Qt and DiPO doubles.

SendInput success says only that CE accepted an event. The success and
Qt-only cases intentionally produce different feedback for the same drag.
"""
SCREEN_CASES = (
    "probe_screen_1x1", "probe_screen_change", "probe_screen_absent", "probe_screen_invalid",
    "probe_screen_offset", "probe_screen_stop", "probe_screen_no_dc",
)
PROBE_CASES = (
    "probe_success", "probe_qt_only", "probe_no_feedback", "probe_manual", "probe_cancel",
    "probe_unavailable", "probe_missingcheck", "probe_geometry", "probe_foreign", "probe_covered",
    "probe_focus_lost", "probe_held", "probe_held_zero", "probe_nofilter", "probe_countdown_stop", "probe_stop",
    "probe_stall", "probe_menu", "probe_camera", "probe_extra", "probe_qt_cancel",
    "probe_reject_down", "probe_reject_move", "probe_retry_up", "probe_reject_up", "probe_restore", "probe_layout",
    "probe_preflight", "probe_missing_id", "probe_zero_id", "probe_hwnd", "probe_foreign_hwnd",
    "probe_no_id", "probe_no_owner", "probe_no_metrics", "probe_no_key", "probe_no_foreground",
    "probe_dialog", "probe_conflict", "probe_no_qt", "probe_zero_owner", "recordrecover21", "recordrecover22",
    "probe_reject_all", "probe_1x1", "probe_geometry_change", *SCREEN_CASES,
)
if BUILD_DIRECT:
    EGL_CASES += PROBE_CASES
    WIDE += PROBE_CASES
    NATIVE += PROBE_CASES
    STORIES.extend(PROBE_CASES)


class ProbeInput:
    functions = ("SendInput", "GetSystemMetrics", "GetForegroundWindow", "WindowFromPoint",
                 "GetWindowThreadProcessId", "GetAsyncKeyState")
    ce_id = "GetCurrentThreadId"
    qt_id, win_id = "?currentThreadId@QThread@@SAPAXXZ", "?winId@QWindow@@QBAIXZ"
    display = ("GetDC", "GetDeviceCaps", "ReleaseDC", "GetWindowRect")
    geometry = tuple(f"?{name}@QWindow@@QBAHXZ" for name in ("x", "y", "width", "height"))
    qt = {qt_id: "qt5core.dll", win_id: "qt5gui.dll", **dict.fromkeys(geometry, "qt5gui.dll")}
    missing = {
        "probe_unavailable": ("SendInput",), "probe_missingcheck": ("WindowFromPoint",),
        "probe_no_metrics": ("GetSystemMetrics",), "probe_no_owner": ("GetWindowThreadProcessId",),
        "probe_no_key": ("GetAsyncKeyState",), "probe_no_foreground": ("GetForegroundWindow",),
        "probe_no_qt": (qt_id, win_id), "probe_missing_id": (ce_id,), "probe_hwnd": (ce_id, qt_id),
        "probe_foreign_hwnd": (ce_id, qt_id), "probe_no_id": (ce_id, qt_id, win_id),
        "probe_1x1": (ce_id,), "probe_screen_1x1": (ce_id,),
        "probe_screen_absent": ("GetSystemMetrics", "ReleaseDC", "GetWindowRect", geometry[1],
                                "SendInput", "GetForegroundWindow", "WindowFromPoint", "GetWindowThreadProcessId"),
    }
    down, move, up = 0x8003, 0x8001, 4
    attempts, accepted = [], []
    window = 0x123
    metric_reads = 0
    dc, requests, releases = 0, 0, 0
    words = [None] * 72
    transition = float("inf")

    @classmethod
    def call(cls, api):
        assert STORY in PROBE_CASES and api not in cls.missing.get(STORY, ())
        if api == cls.qt_id:
            if current is not gui: return 0x567
            return 0x789 if STORY == "probe_conflict" else 0x456
        if api == cls.win_id:
            assert current is gui and arg(0)
            return 0x123
        if api in cls.geometry:
            assert current is gui and arg(0)
            values = {"probe_screen_offset": (-6, 3, 750, 1018), "probe_screen_invalid": (0, 0, -1, 65536)}
            return values.get(STORY, (0, 0, 768, 1024))[cls.geometry.index(api)]
        if api in cls.display:
            assert current is gui
            if api == "GetDC":
                assert arg(0) == 0 and not cls.dc and STORY != "probe_screen_absent"
                cls.requests += 1
                cls.dc = 0 if STORY == "probe_screen_no_dc" else 0xBEE
                return cls.dc
            if api == "GetDeviceCaps":
                assert arg(0) == cls.dc != 0
                if STORY == "probe_screen_invalid": return 0
                if STORY == "probe_screen_change" and now < cls.transition: return 1
                return {8: 768, 10: 1024}[arg(1)]
            if api == "ReleaseDC":
                assert arg(0) == 0 and arg(1) == cls.dc != 0
                cls.releases += 1
                cls.dc = 0
                return 1
            assert api == "GetWindowRect" and arg(0) == 0x123 and arg(1)
            rect = {"probe_screen_offset": (-8, 5, 752, 1015), "probe_screen_invalid": (5, 5, 4, 50)}
            w32(arg(1), *rect.get(STORY, (0, 0, 768, 1024)))
            return 1
        if api == "GetSystemMetrics":
            cls.metric_reads += 1
            if STORY in ("probe_1x1", "probe_screen_1x1") or (
                    STORY in ("probe_screen_change", "probe_geometry_change") and not Car.phone()):
                return 1
            if STORY == "probe_screen_invalid": return (0, 65536)[arg(0)]
            return (768, 960 if STORY == "probe_geometry" else 1024)[arg(0)]
        if api == "GetForegroundWindow":
            assert Car.phone(), "disconnected preflight must not inspect a map target"
            return 0x235 if STORY in ("probe_foreign_hwnd", "probe_dialog") else cls.window
        if api == "WindowFromPoint":
            assert Car.phone()
            assert arg(0) in range(264, 505, 12) and arg(1) == 484
            return 0x235 if STORY in ("probe_foreign_hwnd", "probe_dialog") or (
                STORY in ("probe_covered", "probe_screen_offset") and arg(0) == 324) else cls.window
        if api == "GetWindowThreadProcessId":
            assert arg(0) in (0x123, 0x235, cls.window) and not arg(1)
            if STORY == "probe_zero_owner": return 0
            return 0x567 if STORY == "probe_foreign" else 0x456
        if api == "GetAsyncKeyState":
            assert arg(0) == 1
            # Check the high bit of SHORT, regardless of upper register bits.
            return {"probe_held": 0xFFFF8000, "probe_held_zero": 0x8000}.get(STORY, 0)

        assert api == "SendInput" and arg(0) == 1 and arg(2) == 28
        assert STORY not in ("probe_preflight", "probe_1x1", "probe_geometry_change", *SCREEN_CASES)
        assert props["testState"] == 2
        kind, x, y, data, flags, tick, extra = struct.unpack("<7I", uc.mem_read(arg(1), 28))
        assert kind == data == tick == extra == 0
        if flags == cls.up:
            assert x == y == 0 and cls.accepted and cls.accepted[-1] != cls.up
            ok = STORY not in ("probe_reject_up", "probe_reject_all") and not (
                STORY == "probe_retry_up" and cls.attempts[-1][1] != cls.up)
        else:
            i = len(cls.attempts)
            assert current is gui and i <= 20 and flags == (cls.move if i else cls.down)
            assert (x, y) == (round((504 - i * 12) * 65535 / 767), round(484 * 65535 / 1023))
            ok = not (STORY == "probe_reject_down" and i == 0 or
                      STORY in ("probe_reject_move", "probe_reject_all") and i == 5)
        cls.attempts.append((now, flags, current is gui))
        if ok:
            cls.accepted.append(flags)
            if STORY in ("probe_success", "probe_qt_only"):
                # Deliver Qt events on the next GUI turn, outside the current ARM call.
                feedback = {cls.down: lambda: press(3, 1), cls.move: lambda: PictureSignal.event(5),
                            cls.up: lambda: press(3, 0)}
                soon_done.append((now + 1, feedback[flags]))
                if STORY == "probe_success":
                    Car.touch(5, (264 if flags == cls.up else round(x * 767 / 65535), 484), final=flags == cls.up)
        return int(ok)


def recordrecover22():
    # A duration-only gap must neither reset the counters nor erase the
    # summary. Ignore newer CRC-correct slots with impossible counters.
    legacy = STORY == "recordrecover21"
    magic = b"CP21" if legacy else b"CP22"
    width = RECORD_WIDTH[magic]
    layout = struct.Struct(f"<{width}i")
    block = bytearray(32 + 121 * layout.size)
    row = [0] * 168
    row[0], row[68], row[69] = 2050, -1, -1
    row[152:] = [2, 2, 0, 255, 3, 0, 1, 2, 0, 0, 1, 1, 2000, 0, 1, 22]
    if not legacy: row += [1023, 767, 1, 768, 1024, 3, 0, 0]
    layout.pack_into(block, 32, *row)
    gap = [3000] + [-1] * (width - 1)
    layout.pack_into(block, 32 + layout.size, *gap)
    row[0] = 1000
    row[152:] = [2, 6, 6, 255, 4, 1, 1, 2, 1, 0, 1, 1, 2000, 2060, 0, 22]
    if not legacy: row += [1023, 767, 1, 768, 1024, 5, 2, 1]
    layout.pack_into(block, 32 + 3 * layout.size, *gap)
    for seq in (4, 5):
        struct.pack_into("<4s5I2i", block, 0, magic, seq, 10, 0, 4, 0, -1, -1)
        if seq == 5:
            row[154] = 8
            if legacy: row[156] = 2  # decreasing accepted count across a gap
            else: row[173] = 6       # more calls than the accepted + rejected sum
        layout.pack_into(block, 32 + 2 * layout.size, *row)
        put(HOME + f"data\\fps-{seq & 1}.bin", block + struct.pack("<I", zlib.crc32(block)))
    start(); place(4); advance(1000)
    check(f"restore the last valid {magic.decode()} snapshot across gaps without rearming",
          now_is("testState", "resultSamples", "resultMs", "resultProbeMode", "resultProbeState",
                 "resultProbeReason") == (0, 4, 9050, 2, 6, 6) and not ProbeInput.attempts, props)
    check("old records do not fabricate new diagnostics",
          now_is("resultProbeSent", "resultProbeUp") == (4, 1) and
          now_is("resultProbeApis", "resultProbeChecks", "resultProbeRoute", "resultProbeWidth",
                 "resultProbeHeight", "resultProbeAttempts", "resultProbeUpAttempts", "resultProbeRejected") ==
          ((-1,) * 8 if legacy else (1023, 767, 1, 768, 1024, 5, 2, 1)), props)
    check("prior formats have no display pair", not any(ProbeInput.words[24:]), ProbeInput.words)
    export_qr()


recordrecover21 = recordrecover22


def probe_restore():
    # Keep one CP23 snapshot on each side of a gap and end in a gap.
    # Reject a CRC-valid newer slot that claims all 21 points with 20 hits.
    width = RECORD_WIDTH[b"CP23"]
    layout = struct.Struct(f"<{width}i")
    block = bytearray(32 + 121 * layout.size)
    row = [0] * width
    row[0], row[68], row[69] = 1000, -1, -1
    row[152:156] = [3, 3, 0, 235]
    row[168:173] = [959, 30, 2, 1, 1]
    window = [32768, 32768, 768, 1024]
    common = [1, 1, 768, 1024, *window, *window, 32778, 32824, 748, 856]
    row[176:200] = [31 * 65, *common, *([0] * 7)]
    row[200:] = [63 * 65, *common, *window, 63, 21, 1000]
    layout.pack_into(block, 32, *row)
    gap = [3000] + [-1] * (width - 1)
    for i in (1, 3): layout.pack_into(block, 32 + i * layout.size, *gap)
    row[153], row[154], row[223] = 6, 6, 5000
    for seq in (4, 5):
        struct.pack_into("<4s5I2i", block, 0, b"CP23", seq, 10, 0, 4, 0, -1, -1)
        sample = row.copy()
        if seq == 5:
            sample[153], sample[154], sample[222] = 4, 0, 20
        layout.pack_into(block, 32 + 2 * layout.size, *sample)
        put(HOME + f"data\\fps-{seq & 1}.bin", block + struct.pack("<I", zlib.crc32(block)))
    start(); place(4); advance(1000)
    check("CP23 recovers the last valid read-only sample without rearming",
          now_is("testState", "resultSamples", "resultMs", "resultProbeMode", "resultProbeState",
                 "resultProbeAttempts") == (0, 4, 8000, 3, 6, 0) and not ProbeInput.attempts, props)
    check("CP23 restores both display snapshots across gaps", ProbeInput.words[24:] == row[176:], ProbeInput.words)
    export_qr()


def probe_preflight():
    start(); place(4); advance(900)
    press(10, 1); advance(2500)
    check("disconnected preflight only reads capabilities and geometry",
          now_is("testState", "probeMode", "resultSamples", "preflightReason", "preflightRoute",
                 "preflightApis", "preflightWidth", "preflightHeight") ==
          (0, 0, 0, 0, 1, 1023, 768, 1024) and props["preflightChecks"] & ~8 == 23 and not ProbeInput.attempts
          and not any(f.startswith("fps-") for f in os.listdir(real(HOME + "data"))), props)
    check("disconnected display checks include GDI, the app window and the actual SysUI layout",
          ProbeInput.words[1:5] == [768, 1024, 768, 1024]
          and ProbeInput.words[5:13] == [32768, 32768, 768, 1024] * 2
          and ProbeInput.words[13:17] == [32778, 32824, 748, 856]
          and ProbeInput.words[21:24] == [0] * 3 and ProbeInput.requests == ProbeInput.releases == 1,
          ProbeInput.words)
    Car.connect(); advance(1200); live(); advance(1200)
    reads = ProbeInput.metric_reads
    press(10, 1); advance(2500)
    check("a connected preflight command cannot trigger a run or inject",
          now_is("testState", "resultSamples") == (0, 0) and not ProbeInput.attempts and ProbeInput.metric_reads == reads, props)
    egl_disconnect()


def screen_result(rows):
    before, live = rows[-1][176:200], rows[-1][200:]
    check("screen check has no drag phase, synthetic contacts, calls or retries",
          all(r[153] in (3, 4, 6) and not any(r[156:168] + r[173:176]) for r in rows)
          and not (Car.touches or Car.fingers), rows[-1][152:176])
    check("live SysUI and GL readings have their own origins and sizes",
          live[0] & (48 * 65) == 48 * 65 and
          live[13:21] == (32778, 32824, 748, 856, 32768, 32768, 768, 1024), live)
    check("the first row preserves Start and later refreshes stop on abort",
          rows[0][223] == 0 and (live[23] <= 1200 if STORY == "probe_screen_stop" else live[23] >= 9000),
          [r[223] for r in rows])
    if STORY == "probe_screen_1x1":
        check("1 x 1 stays visible alongside full-sized GDI, native and Qt readings",
              before[1:13] == live[1:13] == (1, 1, 768, 1024) + (32768, 32768, 768, 1024) * 2
              and live[0] == 4095 and rows[-1][170] == 2, (before, live))
        check("read-only window and path checks still run when auto is blocked",
              live[21:23] == (63, 21), live)
    elif STORY == "probe_screen_change":
        check("the connected sample and later changes do not reuse the disconnected metrics",
              before[1:5] == (1, 1, 1, 1) and rows[0][201:205] == (768, 1024, 1, 1)
              and live[1:5] == (768, 1024, 768, 1024) and live[23] >= 2500, (before, rows[0][200:], live))
    elif STORY == "probe_screen_absent":
        check("incomplete API sets do not fabricate measurements or leak a DC",
              not ProbeInput.requests and live[0] == 48 * 65 and not any(live[1:13] + live[21:23]), live)
    elif STORY == "probe_screen_invalid":
        check("invalid sizes clear both coordinates and dimensions without hiding support",
              live[0] == 63 + 48 * 64 and not any(live[1:13]) and ProbeInput.releases, live)
    elif STORY == "probe_screen_no_dc":
        check("failed GetDC leaves GDI available with no measurement and no ReleaseDC",
              ProbeInput.requests and live[0] == 4095 - 128 and live[3:5] == (0, 0), live)
    elif STORY == "probe_screen_offset":
        check("negative origins survive, native bounds become sizes, partial path stays partial",
              live[5:13] == (32760, 32773, 760, 1010, 32762, 32771, 750, 1018)
              and live[21:23] == (31, 20), live)


def probe_run():
    p = ProbeInput
    mode = 3 if STORY in SCREEN_CASES else 1 if STORY == "probe_manual" else 2
    start(); place(4); advance(900)
    if STORY in ("probe_no_owner", "probe_conflict", "probe_hwnd", "probe_missing_id", "probe_dialog",
                 "probe_screen_1x1", "probe_1x1"):
        press(10, 1)
        reason = {"probe_no_owner": 2, "probe_conflict": 15, "probe_screen_1x1": 3, "probe_1x1": 3}.get(STORY, 0)
        check("disconnected checks give the same identity verdict without starting a test",
              now_is("testState", "preflightReason") == (0, reason)
              and not p.attempts, props)
    press(4, 10); press(4, -10)
    check("ordinary duration commands cannot arm a probe", props["testState"] == 0, props)
    press(7, 3)  # probe must select the baseline, independent of the previous FPS profile
    press(8, mode)
    press(8, 1 if mode == 2 else 2)  # cannot change a reservation in place
    press(9, 1)  # disconnected
    check("the probe is armed and waits for live video",
          now_is("testState", "testDuration", "probeMode") == (1, 10, mode), props)
    if STORY == "probe_cancel": press(4, 0)
    advance(1300); Car.connect(); advance(1200); live(); advance(1600)
    check("direct video is active", Share.fresh and all(d for _, d in Share.fresh))
    if STORY == "probe_cancel":
        press(8, 2); press(9, 1); advance(3000)
        check("cancel clears the arm and a connected command cannot re-arm",
              now_is("testState", "probeMode", "resultSamples") == (0, 0, 0) and not p.attempts, props)
        egl_disconnect()
        return
    press(6, 1)  # ordinary 60 s Start
    Car.touch(7, *[(82, 88)] * 125); advance(1250)
    check("a held Start stays local and ordinary Start cannot bypass the probe control",
          now_is("testState", "testElapsed") == (1, 0) and not (Car.touches or Car.fingers or p.attempts), props)
    p.transition = now + 2500
    press(9, 1); started = now
    advance(1200)
    check("no input in countdown and no Start tap sent to the phone",
          props["testState"] == 2 and not (p.attempts or Car.touches or Car.fingers), props)

    if STORY in ("probe_countdown_stop", "probe_screen_stop"):
        press(9, 0)
    elif STORY == "probe_menu":
        Car.menu(0); advance(600); Car.menu(6)
    elif STORY == "probe_extra":
        Car.touch(8, (450, 490), (450, 490)); advance(100)
    elif STORY == "probe_manual":
        advance(1200)
        Car.touch(5, *[(504 - 6 * i, 484) for i in range(41)], (264, 484))
        advance(3); press(3, 1)
        for _ in range(40):
            advance(10); PictureSignal.event(5)
        advance(10); press(3, 0)
    elif STORY in ("probe_stop", "probe_stall", "probe_camera", "probe_qt_cancel", "probe_focus_lost", "probe_layout"):
        check("a single drag is in progress", until(lambda: len(p.attempts) >= 3, 1100), p.attempts)
        count = len(p.attempts)
        if STORY == "probe_stop":
            press(9, 0)
        elif STORY == "probe_stall":
            for timer in timers.values():
                if timer[0] == 20: timer[1] = now + 500
            advance(250)
            check("the independent worker releases during the GUI stall",
                  p.attempts and p.attempts[-1][1:] == (p.up, False), p.attempts)
        elif STORY == "probe_camera":
            Car.menu(0); advance(600); Car.menu(6)
        elif STORY == "probe_qt_cancel":
            press(3, 1); press(3, 2)
        elif STORY == "probe_layout":
            place(3)
        else:
            p.window += 1
        advance(150)
        check("release follows interruption, with no more movement after loss of focus or STOP",
              p.attempts and p.attempts[-1][1] == p.up and
              (STORY == "probe_camera" or len(p.attempts) == count + 1), p.attempts)

    advance(started + 4000 - now)
    press(9, 1); press(6, 1)
    attempts = len(p.attempts)
    advance(7100)
    check("the one-shot run ends without repeating after another Start",
          props["testState"] == 0 and len(p.attempts) == attempts, props)
    egl_disconnect()
    rows = record_rows(10, b"CP23")
    valid = [r for r in rows if r[0] <= 2500]
    last = valid[-1]
    expected = {
        "probe_unavailable": (5, 1), "probe_missingcheck": (5, 2), "probe_geometry": (5, 3),
        "probe_foreign": (6, 4), "probe_covered": (6, 4), "probe_focus_lost": (6, 4),
        "probe_menu": (6, 5), "probe_camera": (6, 5), "probe_countdown_stop": (6, 6),
        "probe_stop": (6, 6), "probe_extra": (6, 7), "probe_stall": (6, 8),
        "probe_reject_down": (7, 9), "probe_reject_move": (7, 9), "probe_reject_up": (7, 10),
        "probe_reject_all": (7, 10),
        "probe_qt_cancel": (6, 11), "probe_layout": (6, 12), "probe_held": (6, 13),
        "probe_held_zero": (6, 13), "probe_nofilter": (5, 14),
        "probe_foreign_hwnd": (6, 4), "probe_dialog": (6, 4), "probe_conflict": (5, 15),
        "probe_no_metrics": (5, 2), "probe_no_owner": (5, 2), "probe_no_id": (5, 2),
        "probe_no_key": (5, 2), "probe_no_foreground": (5, 2), "probe_zero_owner": (6, 4),
        "probe_1x1": (5, 3), "probe_geometry_change": (5, 3), "probe_screen_stop": (6, 6),
    }.get(STORY, (4, 0))
    check("CP23 final outcome and the Last result page match the scenario",
          now_is("resultProbeMode", "resultProbeState", "resultProbeReason") ==
          last[152:155] == (mode, *expected), (props, last[152:]))
    check("Last result preserves acceptance, preconditions, route and rejected calls",
          now_is("resultProbeSent", "resultProbeUp") == last[156:158] and
          now_is("resultProbeApis", "resultProbeChecks", "resultProbeRoute", "resultProbeWidth",
                 "resultProbeHeight", "resultProbeAttempts", "resultProbeUpAttempts", "resultProbeRejected") ==
          last[168:176], (props, last[152:]))
    check("Last result displays the same pair as the last valid QR sample",
          tuple(p.words[24:]) == last[176:], (p.words, last[176:]))
    check("the arm snapshot is fixed, and live observations advance in order",
          all(r[176:200] == last[176:200] and not any(r[197:200]) for r in valid) and
          all(a[223] <= b[223] for a, b in zip(valid, valid[1:])), [r[176:] for r in valid])
    if mode != 3:
        check("manual and automatic drag tests only use the Start display snapshot",
              not last[223] and all(r[200:] == last[200:] for r in valid), [r[200:] for r in valid])
    check("every acquired screen DC is released on the GUI thread",
          not p.dc and p.releases == (0 if STORY == "probe_screen_no_dc" else p.requests), (p.requests, p.releases))
    absent = p.missing.get(STORY, ())
    apis = (*p.functions, p.ce_id, p.qt_id, p.win_id)
    mask = sum(1 << bit for bit, api in enumerate(apis) if api not in absent)
    if STORY != "probe_nofilter": mask |= 512
    metric = {"probe_geometry": (768, 960), "probe_no_metrics": (0, 0), "probe_1x1": (1, 1),
              "probe_screen_1x1": (1, 1), "probe_screen_absent": (0, 0), "probe_screen_invalid": (0, 0)}
    check("API availability and measured geometry are distinct from target checks",
          all(r[168] == mask and 0 <= r[169] <= 1023 and r[170] in range(4) for r in valid)
          and last[171:173] == metric.get(STORY, (768, 1024)),
          (mask, last[168:]))
    if expected == (4, 0) and mode != 3:
        route = {"probe_missing_id": 2, "probe_zero_id": 2, "probe_hwnd": 3}.get(STORY, 1)
        checks = {"probe_missing_id": 766, "probe_zero_id": 766, "probe_hwnd": 756, "probe_no_qt": 761}.get(STORY, 767)
        check("the verified identity source selects the expected route", last[169:171] == (checks, route), last[168:])
    if STORY == "probe_conflict":
        check("conflicting IDs block automation even with a matching Qt HWND", last[169] & 256, last[168:])
    if STORY == "probe_zero_owner":
        check("a zero owner is an unavailable comparison", not last[221] & 12, last[200:])
    if STORY == "probe_geometry_change":
        check("a blocked arm cannot become an automatic drag after geometry changes",
              last[177:179] == (1, 1) and last[201:203] == (768, 1024) and not p.attempts, last[152:])
    if STORY == "probe_covered":
        check("the entire drag path is checked before DOWN", last[169] & 64 and not last[169] & 128, last[168:])
    check("snapshots keep the mode and count accepted events cumulatively",
          all(r[112] == 0 and r[152] == mode and r[167] == (22 if mode == 2 else 0) for r in valid)
          and all(a[j] <= b[j] for a, b in zip(valid, valid[1:]) for j in (*range(156, 164), 173, 174, 175))
          and last[156:158] == (len(p.accepted), int(p.up in p.accepted)), [r[152:] for r in valid])
    check("every OS call is counted, including rejected events and UP retries",
          all(r[173] == r[156] + r[175] and r[157] <= r[174] <= 2 and r[174] - r[157] <= r[175] for r in valid)
          and last[173:176] == (len(p.attempts), sum(f == p.up for _, f, _ in p.attempts),
                             len(p.attempts) - len(p.accepted)), (last[152:], p.attempts))
    if STORY == "probe_unavailable":
        check("missing SendInput still records geometry and skips the live target check",
              last[155] == 238 and not last[169] & 512, last[152:])
    if mode == 2 and expected == (4, 0):
        check("one DOWN, twenty evenly spaced moves and an accepted UP",
              p.accepted == [p.down] + [p.move] * 20 + [p.up] and last[155] == 255
              and 2000 <= last[164] <= 2020 and last[165] - last[164] == 420
              and all(round(t - p.attempts[0][0]) == 20 * i for i, (t, _, _) in enumerate(p.attempts[:22])),
              (p.attempts, last[152:]))
    if STORY in ("probe_success", "probe_manual", "probe_qt_only"):
        forwarded = int(STORY != "probe_qt_only")
        check("Qt and DiPO feedback is measured independently of OS acceptance",
              last[158:164] == (1, 40 if mode == 1 else 20, 1, 0, forwarded, forwarded)
              and not last[166] and len(Car.fingers) == forwarded and bool(Car.touches) == bool(forwarded),
              (last[152:], Car.fingers, Car.touches))
    if STORY == "probe_no_feedback":
        check("CE acceptance alone creates no Qt or DiPO evidence", not any(last[158:164]), last[152:])
    if STORY in ("probe_retry_up", "probe_reject_up"):
        check("only one UP retry", [f for _, f, _ in p.attempts] == [p.down] + [p.move] * 20 + [p.up] * 2)
    elif STORY == "probe_reject_all":
        check("a rejected move and both rejected UP calls are all counted",
              last[173:176] == (8, 2, 3) and last[156:158] == (5, 0), last[152:])
    elif STORY == "probe_reject_down":
        check("a rejected DOWN never gets a move", len(p.attempts) == 1 and not p.accepted)
    elif STORY in ("probe_stop", "probe_stall", "probe_camera", "probe_qt_cancel", "probe_focus_lost",
                   "probe_reject_move", "probe_layout"):
        check("interruption releases once and does not finish the drag",
              3 < len(p.accepted) < 22 and p.accepted[-1] == p.up and p.accepted.count(p.up) == 1, p.attempts)
        if STORY == "probe_layout":
            check("the layout change saves a partial probe", props["resultPartial"] == 1, props)
        if STORY == "probe_qt_cancel":
            check("Qt cancellation is distinct from a normal release", last[160:162] == (0, 1), last[152:])
    elif mode != 2 or expected != (4, 0):
        check("read-only modes and failed preconditions cannot inject", not p.attempts, p.attempts)
    if mode == 3: screen_result(valid)
    if STORY in ("probe_success", "probe_manual", "probe_qt_only", "probe_no_feedback",
                 "probe_unavailable", "probe_stop", "probe_reject_up", "probe_hwnd", "probe_missing_id",
                 "probe_no_owner", "probe_conflict", "probe_reject_down", "probe_retry_up",
                 "probe_1x1", "probe_geometry_change", "probe_screen_1x1", "probe_screen_change", "probe_screen_absent",
                 "probe_screen_invalid", "probe_screen_offset", "probe_screen_stop"):
        export_qr()


for probe_case in PROBE_CASES:
    if probe_case not in ("probe_restore", "recordrecover21", "recordrecover22", "probe_preflight"):
        globals()[probe_case] = probe_run
