"""Exercise the release ARM probe with independent CE, Qt and DiPO doubles.

CP31 mouse_event requests stay inside the ARM mock. The retired SendInput
and synthetic Qt paths must never be queried, including on restore.
"""
SCREEN_CASES = (
    "probe_screen_1x1", "probe_screen_change", "probe_screen_absent", "probe_screen_invalid",
    "probe_screen_offset", "probe_screen_stop", "probe_screen_no_dc",
    "probe_screen_kinds", "probe_screen_partial", "probe_screen_missing", "probe_screen_no_hwnd",
)
MANUAL_CASES = ("probe_manual", "probe_manual_1x1")
PANEL_CASES = VISIT_CASES + AB_CASES  # 1 x 1 metrics and GDI, full-size client, NULL hits
PATH_CASES = SCREEN_CASES + MANUAL_CASES + PANEL_CASES
PREFLIGHT_CASES = ("probe_preflight", "probe_no_owner", "probe_conflict", "probe_hwnd",
                   "probe_missing_id", "probe_no_metrics", "probe_no_key", "probe_no_foreground",
                   "probe_missingcheck", "probe_no_id", "probe_nofilter", "probe_geometry", "probe_1x1")
PROBE_CASES = (
    *MANUAL_CASES, *SCREEN_CASES, *PANEL_CASES, *PREFLIGHT_CASES, "probe_cancel", "probe_restore",
    "recordrecover21", "recordrecover22", "recordrecover24",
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
    path = ("GetClientRect", "ClientToScreen", "ScreenToClient", "IsChild")
    geometry = tuple(f"?{name}@QWindow@@QBAHXZ" for name in ("x", "y", "width", "height"))
    qt = {qt_id: "qt5core.dll", win_id: "qt5gui.dll", **dict.fromkeys(geometry, "qt5gui.dll")}
    missing = {
        "probe_missingcheck": ("WindowFromPoint",),
        "probe_no_metrics": ("GetSystemMetrics",), "probe_no_owner": ("GetWindowThreadProcessId",),
        "probe_no_key": ("GetAsyncKeyState",), "probe_no_foreground": ("GetForegroundWindow",),
        "probe_missing_id": (ce_id,), "probe_hwnd": (ce_id, qt_id),
        "probe_no_id": (ce_id, qt_id, win_id),
        "probe_1x1": (ce_id,), "probe_screen_1x1": (ce_id,), "probe_manual_1x1": (ce_id,),
        **dict.fromkeys(PANEL_CASES, (ce_id,)),
        "probe_screen_missing": path, "probe_screen_no_hwnd": (win_id,),
        "probe_screen_absent": ("GetSystemMetrics", "ReleaseDC", "GetWindowRect", geometry[1],
                                "GetForegroundWindow", "WindowFromPoint", "GetWindowThreadProcessId"),
    }
    for story, apis in ABInput.missing.items():
        missing[story] += apis
    attempts = []
    window = 0x123
    metric_reads = 0
    dc, requests, releases = 0, 0, 0
    words = [None] * 96
    path_reads, point_reads = 0, 0
    transition = float("inf")
    held = bad_client = wrong_owner = blocked = False

    @classmethod
    def offset(cls):
        if STORY == "probe_ab_plain": return 0, 0
        if STORY in PANEL_CASES: return 3, 24
        if STORY == "probe_screen_change" and now >= cls.transition: return 12, 24
        if STORY in MANUAL_CASES: return 8, 4
        return {"probe_screen_offset": (-6, 9), "probe_screen_kinds": (11, -17)}.get(STORY, (0, 0))

    @classmethod
    def path_call(cls, api):
        assert current is gui and Car.phone() and STORY in PATH_CASES
        assert arg(0) == 0x123 and arg(1)
        cls.path_reads += 1
        if api == "GetClientRect":
            width = 65536 if STORY == "probe_screen_invalid" else 767 if cls.bad_client else 768
            w32(arg(1), 0, 0, width, 1024)
            return 1
        if api == "IsChild":
            assert arg(1) in (0x235, 0x236, 0x237, 0x238)
            return int(arg(1) == 0x236)
        dx, dy = cls.offset()
        x, y = i32(arg(1)), i32(arg(1) + 4)
        if api == "ClientToScreen":
            if STORY == "probe_screen_partial" and x in (0, 82, 300):
                w32(arg(1), 4096, 4096)  # failed conversion must not lead to a query
                return 0
            if STORY == "probe_screen_invalid" and not x: dx, dy = -32769, 32768
            w32(arg(1), x + dx, y + dy)
            return 1
        assert api == "ScreenToClient"
        assert x != 4096 and (x, y) != (dx, dy)
        if STORY == "probe_screen_partial" and x == 288: return 0
        wrong = (STORY == "probe_screen_partial" and x == 276) or (STORY == "probe_screen_change" and x == 82)
        w32(arg(1), x - dx + int(wrong), y - dy)
        return 1

    @classmethod
    def window_at(cls, x, y):
        assert current is gui and Car.phone()
        cls.point_reads += 1
        if STORY in AB_CASES:
            if cls.blocked and y == (508 if STORY == "probe_ab_mapped" else 484): return 0x237
            if STORY == "probe_ab_hit": return cls.window
        if STORY in PANEL_CASES: return 0
        dx, dy = cls.offset()
        if (x, y) == (82, 88) or (x - dx, y - dy) == (82, 88):
            assert STORY in (*SCREEN_CASES, *MANUAL_CASES)
            if STORY == "probe_screen_kinds": return 0x236 if x == 82 else 0x235
            if STORY == "probe_screen_missing": return 0x235
            if STORY in (*MANUAL_CASES, "probe_screen_offset"): return 0 if x == 82 else cls.window
            return cls.window
        mapped = y != 484
        if mapped:
            x, y = x - dx, y - dy
        assert x in range(264, 505, 12) and y == 484, (x, y)
        if STORY == "probe_screen_kinds":
            return (0, cls.window, 0x236, 0x235, 0x237, 0x238)[((504 - x) // 12 + 3 * mapped) % 6]
        if STORY == "probe_screen_missing": return 0x237 if x == 264 else 0x235
        if STORY == "probe_screen_1x1": return 0
        if STORY == "probe_manual_1x1" and not mapped: return 0
        if STORY in MANUAL_CASES and mapped and x == 504: return 0x236
        if STORY == "probe_screen_offset" and not mapped and x == 324: return 0x235
        return cls.window

    @classmethod
    def call(cls, api):
        assert STORY in PROBE_CASES and api not in cls.missing.get(STORY, ())
        if api in cls.path: return cls.path_call(api)
        if api == cls.qt_id:
            if current is not gui: return 0x567
            return 0x789 if STORY == "probe_conflict" else 0x456
        if api == cls.win_id:
            assert current is gui and arg(0)
            return 0x123
        if api in cls.geometry:
            assert current is gui and arg(0)
            if STORY in PANEL_CASES: return (*cls.offset(), 768, 1024)[cls.geometry.index(api)]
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
                if STORY in PANEL_CASES: return 1
                if STORY == "probe_screen_change" and now < cls.transition: return 1
                return {8: 768, 10: 1024}[arg(1)]
            if api == "ReleaseDC":
                assert arg(0) == 0 and arg(1) == cls.dc != 0
                cls.releases += 1
                cls.dc = 0
                return 1
            assert api == "GetWindowRect" and arg(0) == 0x123 and arg(1)
            rect = {"probe_screen_offset": (-8, 5, 752, 1015), "probe_screen_invalid": (5, 5, 4, 50)}
            if STORY in PANEL_CASES and STORY != "probe_ab_plain": rect[STORY] = (0, 0, 774, 1051)
            if STORY == "probe_ab_bad_window": rect[STORY] = (0, 0, 774, 1050)
            w32(arg(1), *rect.get(STORY, (0, 0, 768, 1024)))
            return 1
        if api == "GetSystemMetrics":
            cls.metric_reads += 1
            if STORY in ("probe_1x1", "probe_screen_1x1", "probe_manual_1x1", *PANEL_CASES) or (
                    STORY in ("probe_screen_change",) and not Car.phone()):
                return 1
            if STORY == "probe_screen_invalid": return (0, 65536)[arg(0)]
            return (768, 960 if STORY == "probe_geometry" else 1024)[arg(0)]
        if api == "GetForegroundWindow":
            assert Car.phone(), "disconnected preflight must not inspect a map target"
            return cls.window
        if api == "WindowFromPoint":
            return cls.window_at(s32(arg(0)), s32(arg(1)))
        if api == "GetWindowThreadProcessId":
            assert arg(0) in (0x123, 0x235, 0x237, 0x238, cls.window) and not arg(1)
            if arg(0) == 0x238: return 0
            return 0x567 if cls.wrong_owner or arg(0) == 0x237 else 0x456
        if api == "GetAsyncKeyState":
            assert arg(0) == 1
            # Check the high bit of SHORT, regardless of upper register bits.
            if STORY in AB_CASES: return ABInput.key()
            return 0x8000 if cls.held else 0
        cls.attempts.append(api)
        raise AssertionError(f"unexpected input request: {api}")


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
    # Keep one snapshot on each side of a gap and end in a gap. Reject a
    # CRC-valid newer slot with an inconsistent raw or mapped point count.
    magic = b"CP23" if STORY == "probe_restore" else b"CP24"
    width = RECORD_WIDTH[magic]
    layout = struct.Struct(f"<{width}i")
    block = bytearray(32 + 121 * layout.size)
    row = [0] * width
    row[0], row[68], row[69] = 1000, -1, -1
    row[152:156] = [3, 3, 0, 235]
    row[168:173] = [959, 30, 2, 1, 1]
    window = [32768, 32768, 768, 1024]
    common = [1, 1, 768, 1024, *window, *window, 32778, 32824, 748, 856]
    row[176:200] = [31 * 65, *common, *([0] * 7)]
    row[200:224] = [63 * 65, *common, *window, 63, 21, 1000]
    if magic == b"CP24":
        row[224:] = [511, 768, 1024, 32768, 32768, *([0, 21, 0, 0, 0, 0] * 2), 21, 15, 2, 2, 0, 0, 0]
    layout.pack_into(block, 32, *row)
    gap = [3000] + [-1] * (width - 1)
    for i in (1, 3): layout.pack_into(block, 32 + i * layout.size, *gap)
    row[153], row[154], row[223] = 6, 6, 5000
    for seq in (4, 5):
        struct.pack_into("<4s5I2i", block, 0, magic, seq, 10, 0, 4, 0, -1, -1)
        sample = row.copy()
        if seq == 5:
            sample[153], sample[154], sample[222 if magic == b"CP23" else 236] = 4, 0, 20
        layout.pack_into(block, 32 + 2 * layout.size, *sample)
        put(HOME + f"data\\fps-{seq & 1}.bin", block + struct.pack("<I", zlib.crc32(block)))
    start(); place(4); advance(1000)
    check(f"{magic.decode()} recovers the last valid read-only sample without rearming",
          now_is("testState", "resultSamples", "resultMs", "resultProbeMode", "resultProbeState",
                 "resultProbeAttempts") == (0, 4, 8000, 3, 6, 0) and not ProbeInput.attempts, props)
    check("restore both display snapshots and only available path data across gaps",
          ProbeInput.words[24:] == row[176:] + [0] * (248 - width), ProbeInput.words)
    export_qr()


recordrecover24 = probe_restore


def probe_preflight():
    start(); place(4); advance(900)
    press(10, 1); advance(2500)
    reason = {"probe_conflict": 15, "probe_nofilter": 14, "probe_geometry": 3, "probe_1x1": 3,
              "probe_preflight": 0, "probe_missing_id": 0, "probe_hwnd": 0}.get(STORY, 2)
    check("disconnected checks give the expected verdict without the removed CE API",
          now_is("testState", "probeMode", "resultSamples", "preflightReason") == (0, 0, 0, reason)
          and not (props["preflightApis"] & 1 or ProbeInput.attempts)
          and not any(f.startswith("fps-") for f in os.listdir(real(HOME + "data"))), props)
    press(8, 2)
    check("legacy mode 2 cannot arm, even with a valid full-size display",
          now_is("testState", "probeMode") == (0, 0) and not ProbeInput.attempts, props)
    if STORY != "probe_preflight":
        if STORY in ("probe_missing_id", "probe_hwnd", "probe_conflict"):
            route = {"probe_missing_id": 2, "probe_hwnd": 3, "probe_conflict": 0}[STORY]
            check("preflight identifies the correct GUI source", props["preflightRoute"] == route, props)
        return
    check("preflight reads identity and geometry",
          now_is("preflightRoute", "preflightApis", "preflightWidth", "preflightHeight") ==
          (1, 1022, 768, 1024) and props["preflightChecks"] & ~8 == 23, props)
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
    before, live = rows[-1][176:200], rows[-1][200:224]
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
        check("real-like 1 x 1 metrics coexist with an owned foreground and 0 / 21 raw matches",
              live[21:23] == (31, 0), live)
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


def path_result(rows, mode):
    p = rows[-1][224:]
    check("raw counts and converted subsets agree with this live display sample",
          all(sum(r[229:235]) == (21 if r[221] & 16 else 0) and r[230] == r[222]
              and r[241] <= sum(r[235:241]) <= sum(r[229:235]) for r in rows), p)
    check("packed press coordinates are absent from the command log",
          not re.search(r"\[view\] command (?:9|11), \d{3,}", the_log()))
    own, none, empty = (0, 21, 0, 0, 0, 0), (21, 0, 0, 0, 0, 0), (0,) * 6
    flags, size, origin, raw, mapped, back = 511, (768, 1024), (32768, 32768), own, own, 21
    start_point = (15, 2, 2)
    if STORY in MANUAL_CASES:
        start_point, origin = (15, 1, 2), (32776, 32772)
        if STORY == "probe_manual_1x1": raw = none
        mapped = (0, 20, 1, 0, 0, 0)
        point = (15, 2 if raw == own else 1, 3)
        check("the first real manual press is latched independently of the path and Start",
              not any(rows[0][245:]) and p[21:] == point and
              all(r[245:] == (point if r[158] else (0, 0, 0)) for r in rows), p)
        check("manual queries one path, two points and only the existing guard when eligible",
              ProbeInput.point_reads == 46 + (21 if STORY == "probe_manual" else 0), ProbeInput.point_reads)
    elif STORY == "probe_screen_1x1":
        raw = mapped = none
    elif STORY == "probe_screen_change":
        start_point, origin = (7, 2, 2), (32780, 32792)
        check("only the path changes when the window moves", rows[0][227:229] == (32768, 32768), p)
    elif STORY == "probe_screen_kinds":
        origin, start_point = (32779, 32751), (15, 3, 4)
        raw, mapped = (4, 4, 4, 3, 3, 3), (3, 3, 3, 4, 4, 4)
    elif STORY == "probe_screen_offset":
        origin, start_point = (32762, 32777), (15, 1, 2)
        raw = (0, 20, 0, 1, 0, 0)
    elif STORY == "probe_screen_partial":
        flags, origin, start_point = 351, (0, 0), (1, 2, 0)
        mapped, back = (0, 20, 0, 0, 0, 0), 18
    elif STORY == "probe_screen_missing":
        flags, size, origin, start_point = 64, (0, 0), (0, 0), (1, 6, 0)
        raw, mapped, back = (0, 0, 0, 0, 1, 20), empty, 0
    elif STORY == "probe_screen_absent":
        flags, start_point, raw, mapped, back = 63, (15, 0, 0), empty, empty, 0
    elif STORY == "probe_screen_no_hwnd":
        flags, size, origin, start_point = 15, (0, 0), (0, 0), (1, 0, 0)
        raw, mapped, back = empty, empty, 0
    elif STORY == "probe_screen_invalid":
        flags, size, origin = 463, (0, 0), (0, 0)
    elif STORY == "probe_screen_no_dc":
        start_point = (0, 0, 0)
    check("CP24 records independent client dimensions, origin, six hit classes and exact round trips",
          p[:18] == (flags, *size, *origin, *raw, *mapped, back), p)
    check("the original Start result survives refresh, duplicate commands and STOP",
          all(r[242:245] == start_point and (mode == 1 or not any(r[245:])) for r in rows), p)


def probe_run():
    p = ProbeInput
    mode = (5 if STORY in AB_CASES else 4 if STORY in VISIT_CASES else
            3 if STORY in SCREEN_CASES else 1)
    start(); place(4); advance(900)
    if STORY == "probe_screen_1x1":
        press(10, 1)
        check("screen check remains available with a 1 x 1 preflight",
              now_is("testState", "preflightReason") == (0, 3) and not p.attempts, props)
    press(4, 10); press(4, -10); press(4, 24); press(4, -24)
    check("ordinary duration commands cannot arm a probe", props["testState"] == 0, props)
    press(7, 3)  # probe must select the baseline, independent of the previous FPS profile
    press(8, mode)
    press(8, 1 if mode != 1 else 3)  # cannot change a reservation in place
    press(9, 1)  # disconnected
    check("the probe is armed and waits for live video",
          now_is("testState", "testDuration", "probeMode") == (1, 24 if mode == 4 else 10, mode), props)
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
    # Reject coordinates outside the local control, or any nonstandard
    # Start in the NAVER drag test. A 9,1 command has no point observation.
    press(9, 2 + 504 + 1024 * 484)
    if mode == 5: press(9, 2 + 82 + 1024 * 88)
    check("an invalid Start cannot start a run or query a press", props["testState"] == 1 and not p.path_reads, props)
    press(9, 1 if mode == 5 or STORY == "probe_screen_no_dc" else 2 + 82 + 1024 * 88)
    started = now
    advance(1200)
    check("no input in countdown and no Start tap sent to the phone",
          props["testState"] == (0 if STORY in ("probe_ab_missing", "probe_ab_no_key") else 2)
          and not (p.attempts or Car.touches or Car.fingers), props)
    if mode == 4:
        return visit_run(started)
    if mode == 5:
        return ab_run(started)

    initial_reads = p.path_reads
    if STORY == "probe_screen_stop":
        press(9, 0)
    elif STORY in MANUAL_CASES:
        advance(1200)
        press(11, 1 + 504 + 1024 * 484)
        check("manual observation requires an ordinary press first", p.path_reads == initial_reads)
        Car.touch(5, *[(504 - 6 * i, 484) for i in range(41)], (264, 484))
        advance(3); press(3, 1)
        press(11, 1 + 82 + 1024 * 88)  # reserved Start is not a map point
        press(11, 1 + 504 + 1024 * 484)
        after_press = p.path_reads
        press(11, 1 + 264 + 1024 * 484)
        for _ in range(40):
            advance(10); PictureSignal.event(5)
        advance(10); press(3, 0)
        press(11, 1 + 264 + 1024 * 484)
        check("a later observation cannot replace the first map press",
              after_press > initial_reads and p.path_reads == after_press, (initial_reads, p.path_reads))
    advance(started + 4000 - now)
    press(9, 1); press(9, 2 + 82 + 1024 * 88); press(6, 1)
    attempts = len(p.attempts)
    advance(7100)
    check("the one-shot run ends without repeating after another Start",
          props["testState"] == 0 and len(p.attempts) == attempts, props)
    egl_disconnect()
    if STORY == "probe_screen_stop":
        check("STOP freezes all extra CE reads", p.path_reads == initial_reads and initial_reads)
    rows = record_rows(10, b"CP24")
    valid = [r for r in rows if r[0] <= 2500]
    last = valid[-1]
    expected = (6, 6) if STORY == "probe_screen_stop" else (4, 0)
    check("CP24 final outcome and the Last result page match the scenario",
          now_is("resultProbeMode", "resultProbeState", "resultProbeReason") ==
          last[152:155] == (mode, *expected), (props, last[152:]))
    check("Last result preserves acceptance, preconditions, route and rejected calls",
          now_is("resultProbeSent", "resultProbeUp") == last[156:158] and
          now_is("resultProbeApis", "resultProbeChecks", "resultProbeRoute", "resultProbeWidth",
                 "resultProbeHeight", "resultProbeAttempts", "resultProbeUpAttempts", "resultProbeRejected") ==
          last[168:176], (props, last[152:]))
    check("Last result displays the same pair and path as the last valid QR sample",
          tuple(p.words[24:]) == last[176:], (p.words, last[176:]))
    check("the arm snapshot is fixed, and live observations advance in order",
          all(r[176:200] == last[176:200] and not any(r[197:200]) for r in valid) and
          all(a[223] <= b[223] for a, b in zip(valid, valid[1:])), [r[176:] for r in valid])
    if mode != 3:
        check("manual drag tests only use the Start display snapshot",
              not last[223] and all(r[200:245] == last[200:245] for r in valid), [r[200:] for r in valid])
    check("every acquired screen DC is released on the GUI thread",
          not p.dc and p.releases == (0 if STORY == "probe_screen_no_dc" else p.requests), (p.requests, p.releases))
    absent = p.missing.get(STORY, ())
    apis = (*p.functions, p.ce_id, p.qt_id, p.win_id)
    mask = sum(1 << bit for bit, api in enumerate(apis) if api not in absent and api != "SendInput")
    mask |= 512
    metric = {"probe_manual_1x1": (1, 1),
              "probe_screen_1x1": (1, 1), "probe_manual_1x1": (1, 1),
              "probe_screen_absent": (0, 0), "probe_screen_invalid": (0, 0)}
    check("API availability and measured geometry are distinct from target checks",
          all(r[168] == mask and 0 <= r[169] <= 1023 and r[170] in range(4) for r in valid)
          and last[171:173] == metric.get(STORY, (768, 1024)),
          (mask, last[168:]))
    check("read-only snapshots retain the mode without legacy input calls",
          all(r[112] == 0 and r[152] == mode and not (r[155] & 1 or r[167] or r[168] & 1)
              and not any(r[156:158] + r[173:176]) for r in valid)
          and all(a[j] <= b[j] for a, b in zip(valid, valid[1:]) for j in range(158, 164))
          and not p.attempts, last[152:])
    if STORY in MANUAL_CASES:
        if STORY == "probe_manual":
            check("the verified identity source selects the expected route", last[169:171] == (767, 1), last[168:])
        check("Qt and DiPO feedback comes only from the manual drag",
              last[158:164] == (1, 40, 1, 0, 1, 1) and not last[166]
              and len(Car.fingers) == 1 and Car.touches, (last[152:], Car.fingers, Car.touches))
    if mode == 3: screen_result(valid)
    path_result(valid, mode)
    export_qr()


for probe_case in PROBE_CASES:
    if probe_case in PREFLIGHT_CASES:
        globals()[probe_case] = probe_preflight
    elif not probe_case.startswith("recordrecover") and probe_case not in ("probe_restore", "probe_ab_recover29"):
        globals()[probe_case] = probe_run
