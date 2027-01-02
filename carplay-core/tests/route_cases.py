"""Recording, interruptions and counters with real ARM EGL paths selected."""
COMMON_ROUTES = ("route_automatic", "route_camera", "route_bad_clock", "route_nosync", "route_missing",
                 "route_gl_pause", "route_input28", "route_nosyncsignal")
BLOCKED_ROUTES = {"route_missing": 5, "route_bad_import": 11, "route_no_pool": 12}
SHARED_ROUTES = ("route_shared", "route_shared_call", "route_shared_popup")
DIRECT_ROUTES = ("route_direct", "route_home", "route_exit", "route_direct_call", "route_direct_popup",
                 "route_export_sync", "route_partial_sync", "route_mixed", "route_bad_import", "route_no_pool",
                 "route_finish60", "route_qttiming", "route_ab0", "route_ab1", "route_ab2", "route_ab3",
                 "route_burst", "route_deadline")
ROUTE_CASES = COMMON_ROUTES + (DIRECT_ROUTES if BUILD_DIRECT else SHARED_ROUTES)
EGL_CASES += ROUTE_CASES
WIDE += ROUTE_CASES
NATIVE += ROUTE_CASES
if BUILD_SHARED:
    STORIES.extend(ROUTE_CASES)


def route_start(seconds, setup=0):
    arm(seconds, setup=setup)
    advance(1600)
    check("requested transfer active before manual measurement",
          Share.fresh and all(d == BUILD_DIRECT for _, d in Share.fresh), Share.fresh[-4:])
    if abs(seconds) == 60:
        check_overlay("Start and FPS over imported texture", 144, 288, 64)
        start_manual(seconds < 0)


def direct_rows(rows):
    valid = [r for r in rows if r[0] <= 2500]
    check("CP20 confirms direct-only policy and zero worker copies in every interval",
          valid and all(r[77] & 4096 and r[31] == r[73] and r[17] == r[18] == r[72] == r[78] == 0
                        and r[37] == r[38] == r[52] == r[54] == 0 for r in valid),
          [(r[31], r[37:39], r[52:55], r[72:]) for r in valid[:3]])
    check("the cache never exceeds the output pool and touch delays count a subset of GUI samples",
          all(0 <= r[95] <= POOL_TARGET and r[89] <= r[29] and r[92] <= r[30]
              and r[91] <= r[90] and r[94] <= r[93] for r in valid),
          [(r[29:31], r[88:]) for r in valid[:3]])


def route_record():
    seconds = -60 if STORY == "route_direct" else 30 if STORY == "route_automatic" else 60
    route_start(seconds, setup=8)  # select the transfer HUD whose label is checked below
    if STORY == "route_gl_pause": Textures.rate = 28
    advance(2200)
    if abs(seconds) == 60:
        check_overlay("TIME over imported texture", 88, 0 if seconds < 0 else 288)
    check("EGL badge tracks imported images when visible",
          (seconds < 0 or props.get("otherFrames", 0) > 0) and "cost-cadence-or-delay" not in the_log(), props)
    if STORY == "route_automatic" and BUILD_DIRECT:
        # Force both destroy and create inside the capture, even if the first
        # import or final cleanup happened outside its measurement window.
        emit("sceneGraphInvalidated()")
        advance(1300)
        check("context replacement rebuilds six direct imports in one decoder",
              Share.destroys == POOL_TARGET and Share.imports == 2 * POOL_TARGET and not Decoder.freed)
    Car.paused = True
    advance(220)
    first = len(Share.fresh)
    for _ in range(4):
        # No swap after the first draw, plus duplicate/out-of-order notifications.
        emit("frameSwapped()")
        emit("afterRendering()")
        emit("afterRendering()")
        emit("frameSwapped()")
        emit("frameSwapped()")
    advance(2300)
    check("unpaired Qt notifications and HUD do not increase fresh swaps",
          len(Share.fresh) == first and (seconds < 0 or props["videoFps"] == 0), props)
    Car.paused = False
    advance(1300)
    egl_disconnect()
    rows = record_rows(seconds)
    if seconds < 0:
        check("no hidden HUD writes, actual imports still counted",
              all(r[127] == 0 for r in rows) and any(r[126] and r[73] for r in rows))
    if STORY == "route_input28":
        check("low input cannot turn into duplicate display frames",
              all(r[1] < 34 and r[6] < 34 for r in rows if r[0] >= 900), [r[:7] for r in rows])
    pure = [r for r in rows if r[31] > 0 and r[17] + r[18] == 0]
    # A partial interval can finish after unplug cleared the live EGL state.
    active = [r for r in rows[:-1] if r[31] > 0 and r[17] + r[18] == 0]
    check("EGL swaps do not pollute GL upload, plane, texture or CPU samples",
          pure and all((r[9], r[13], r[14], r[15], r[16], r[25]) == (-1,-1,-1,-1,-1,0)
                       for r in pure), pure[:1])
    check("CP20 attributes each fresh swap exactly once, including idle windows",
          any(r[31] == 0 for r in rows) and all(r[17]+r[18]+r[72]+r[73] == r[31] for r in rows))
    check("CP20 records the presented EGL path separately from legacy GL",
          any(r[73 if BUILD_DIRECT else 72] > 0 for r in pure) and (BUILD_DIRECT or all(r[73] == 0 for r in rows)),
          [r[72:] for r in rows])
    if STORY == "route_nosyncsignal":
        check("missing beforeSynchronizing leaves fresh swaps and WAIT available without a synthetic split",
              "beforeSynchronizing()" not in links and any(r[30] and r[31] and r[101] for r in rows)
              and all(not any(r[104:112]) for r in rows), [(r[30:32], r[101:112]) for r in rows])
    else:
        check("direct Qt synchronization measures fresh swaps only",
              links["beforeSynchronizing()"][1:] == ("onSync()", 1) and any(r[104] for r in rows)
              and all(r[104] == r[30] for r in rows), [(r[30:32], r[104:]) for r in rows])
    check("no touch samples for Start or HUD repaints",
          all(not any(r[88:95] + r[99:101] + r[109:112]) for r in rows))
    if abs(seconds) == 60:
        check("pre-Start EGL counts are snapshots and never added to current swaps",
              (rows[0][78] > 0) != BUILD_DIRECT and (rows[0][79] > 0) == BUILD_DIRECT
              and all(r[78:80] == rows[0][78:80] for r in rows), [r[72:] for r in rows])
    if BUILD_DIRECT:
        direct_rows(rows)
        capability = {"route_nosync": 0, "route_partial_sync": 0xB00}.get(STORY, 0xF00)
        check("a verified direct import and the actual fence capabilities reach CP20",
              active and all(r[74] == 3 and r[77] & 0xF3F == capability | 0x3F for r in active), [r[72:] for r in rows])
        if STORY == "route_automatic":
            check("CP20 records direct creation and destruction costs, excluding probe surfaces",
                  sum(r[80] for r in rows) >= POOL_TARGET and sum(r[82] for r in rows) >= POOL_TARGET
                  and all(r[80] + r[84] == r[73] and r[81] == r[80] * Share.CREATE_MS
                          and r[83] == r[82] * Share.DESTROY_MS for r in rows),
                  [r[80:85] for r in rows])
        else:
            check("warm imports are reused once per fresh swap and never for repaints",
                  all(not r[80] and r[84] == r[73] for r in rows) and all(r[95] > 0 for r in active),
                  [(r[73], r[80:85], r[95]) for r in rows])
        if STORY in ("route_partial_sync", "route_export_sync"):
            check("advertised fence functions tried as DLL exports", Share.exports == set(SYNC_FUNCTIONS))
        if STORY == "route_mixed":
            check("short inputs are skipped while the next valid input still gets through",
                  any(0 < r[73] < r[2] and r[20] > 0 for r in rows), [r[:32] for r in rows])
    if STORY in FINISH_ROUTES:
        check("CP20 reports synchronous completion when fences are unavailable",
              active and all(r[74] == (3 if BUILD_DIRECT else 2) and r[75] == 5 and r[77] & 128 for r in active),
              [r[72:] for r in rows])
    elif BUILD_DIRECT:
        check("fence path uses no synchronous completion",
              all(not r[77] & 128 and not any(r[85:88]) for r in pure))
    if STORY == "route_gl_pause":
        check("a lower draw rate alone does not retire EGL", all(r[17]+r[18] == 0 for r in rows))
    if seconds == 30 and not BUILD_DIRECT:
        check("one real recording interval mixes GL and EGL",
              any(r[31] > r[17]+r[18] > 0 and r[9] > 0 for r in rows), rows[:1])
    if BUILD_TRACE:
        log = the_log()
        batches = re.findall(r"\[s90\] session=1 window=(\d+) .*?row=(\d+) pad=(\d+) dir=(\d+) shared=(\d+) import=(\d+) swaps=(\d+) match=(\d+) invalid=(\d+)", log)
        delays = re.findall(r"\[s90-lag\] session=1 window=(\d+) decode=(\d+)/(-?\d+)/(-?\d+) gl=(\d+)/(-?\d+)/(-?\d+) qt=(\d+)/(-?\d+)/(-?\d+)", log)
        check("each captured interval logged once with valid same-frame delays",
              len(batches) == len(delays) == len(rows), (len(batches),len(delays),len(rows)))
        for i, (row, counts, lag) in enumerate(zip(rows, batches, delays), 1):
            j, a,b,c,d,e,n,match,invalid = map(int, counts)
            k, nd,md,xd,ng,mg,xg,nq,mq,xq = map(int, lag)
            check("CP20 and log route totals agree", i == j == k and match == 1 and
                  (a+b,c,d,e,n) == (row[18],row[17],row[72],row[73],row[31]))
            check("same valid samples at decoder output, submission, Qt swap",
                  nd == ng == nq == n-invalid and md <= mg <= mq and xd <= xg <= xq)
        if STORY == "route_bad_clock":
            check("unmatched timestamps excluded from latency only", any(int(x[-1]) for x in batches))
        else:
            check("valid same-frame lag samples", any(int(x[1]) for x in delays))
    else:
        check("optional lag logging disabled", "[s90-lag]" not in the_log())
    export_qr()


def route_ab0():
    """Hold the same start trigger, publication, callback and render schedule."""
    profile = int(STORY[-1])
    arm(60, setup=profile | 4)
    start_manual(False)
    Car.paused = True
    advance(250)
    PictureSignal.delay = 77
    for timer in timers.values():
        if timer[0] == 20: timer[1] = now + 500
    press(3, 1)
    before = PictureSignal.requests
    Car.paused = False
    for _ in range(50):
        advance(1)
        if PictureSignal.due is not None: break
    Car.paused = True
    PictureSignal.event(5)
    PictureSignal.event(195)
    advance(1)
    check("only Move on can issue the pending frame ahead of its signal",
          PictureSignal.requests == before + (not (profile & 1)))
    advance(120)
    check("both profiles consume the same publication exactly once", PictureSignal.requests == before + 1)
    PictureSignal.delay = 0
    # Put the synthetic input pause and the GUI stall in different samples.
    Car.paused = False
    advance(1250)
    Car.paused = True
    advance(30)
    Textures.next_render = now + 500
    Car.paused = False
    before = PictureSignal.requests
    for _ in range(50):
        advance(1)
        if PictureSignal.requests > before: break
    advance(36)
    check("only the 16 ms setting can issue an early retry",
          PictureSignal.requests == before + 1 + (not (profile & 2)))
    advance(100)
    Textures.next_render = 0
    advance(50)
    press(3, 0)
    advance(1600)
    egl_disconnect()
    rows = record_rows(60)
    check("installed filter observes moves even when movement requests are disabled",
          all(r[112] == profile and r[113] & 1 for r in rows) and sum(r[114] for r in rows) == 2)
    check("first and completed movement requests agree",
          sum(r[116] for r in rows) == sum(r[130] for r in rows) == int(not (profile & 1)))
    check("retry, sync and heartbeat evidence survives the slow draw",
          sum(r[121] for r in rows) == int(not (profile & 2)) and
          any(r[135] and r[136] >= 130 and r[137] & 30 == 30 and r[139] and r[141] > 2 and
              r[145] >= r[150] >= r[147] and r[145] > 100 for r in rows), [r[134:] for r in rows])
    check("hidden HUD groups save writes while recording all rate fields",
          sum(r[126] for r in rows) > 0 and sum(r[127] for r in rows) > 0 and any(r[1] and r[6] for r in rows))
    export_qr()


route_ab1 = route_ab2 = route_ab3 = route_ab0


def route_packet(index):
    # Mix multi-unit length-prefixed packets with an Annex B fallback.
    units = [b"\x09\xf0", b"\x21" + bytes([index + 1]) * (100 + index * 7)]
    annex = b"".join(b"\0\0\0\1" + u for u in units)
    packet = annex if index % 3 == 1 else b"".join(struct.pack(">I", len(u)) + u for u in units)
    assert not Car.write(struct.pack("<Q", 0), packet)
    Car.sent.append(annex)


def route_burst():
    connected()
    live()
    advance(5900)
    Car.paused = True
    advance(180)
    check("startup burst reaches the decoder byte-for-byte in order without a lost packet",
          len(Car.sent) > 73 and not Car.lost and Decoder.given == Car.sent, (len(Car.sent), len(Decoder.given)))
    peaks = [int(n) for n in re.findall(r"input_peak=(\d+)", the_log())]
    check("startup actually uses the extended compressed queue and reports render lock timing",
          peaks and 72 <= max(peaks) <= 128 and "lock_max_ms=" in the_log(), peaks)
    egl_disconnect()


def route_deadline():
    route_start(60)
    Car.paused = True
    advance(240)
    press(3, 1)
    Textures.next_render = now + 500
    before = PictureSignal.requests
    route_packet(0)
    advance(2)
    check("arrival wakes the reader before a 4 ms polling cycle", Decoder.given[-1] == Car.sent[-1])
    advance(5)
    route_packet(1)
    advance(6)
    check("a second publication is held before 16 ms", PictureSignal.requests == before + 1)
    advance(8)
    check("touch deadline requests the held picture without a third input", PictureSignal.requests == before + 2)
    advance(70)
    check("no repeated reminders for an unchanged picture", PictureSignal.requests == before + 2)
    Textures.next_render = 0
    advance(70)
    press(3, 0)
    egl_disconnect()


def route_qttiming():
    """Deliberately stall Qt once without contact and once during a swipe."""
    route_start(60)
    advance(1000)
    Car.paused = True
    advance(200)
    for touching in (False, True):
        if touching:
            Car.touch(3, *[(400 - 5 * i, 500) for i in range(25)])
            advance(3)
            press(3, 1)
        before = PictureSignal.requests
        first = len(Share.fresh)
        Textures.next_render = now + 500
        Car.paused = False
        for _ in range(50):
            advance(1)
            if PictureSignal.requests > before: break
        check("the first fresh buffer requests a draw", PictureSignal.requests == before + 1)
        advance(36)
        check("only a swipe permits one retry before 40 ms",
              PictureSignal.requests == before + 1 + touching, (touching, PictureSignal.requests - before))
        advance(15)
        check("the stalled draw cannot trigger repeated early retries",
              PictureSignal.requests == before + 2, (touching, PictureSignal.requests - before))
        advance(23)
        check("further reminders observe the normal 40 ms cooldown",
              PictureSignal.requests == before + 2 + touching and len(Share.fresh) == first,
              (touching, PictureSignal.requests - before))
        Car.paused = True
        Textures.next_render = 0
        advance(40)
        check("the next render slot consumes just the newest picture", len(Share.fresh) == first + 1)
        check_last_picture()
        if touching: press(3, 0)
        advance(250)
    # One queued callback spans several decoder notifications. The GUI timer
    # can still rescue a picture without clearing the original timestamp.
    PictureSignal.delay = 77
    Car.paused = False
    advance(1400)
    Car.paused = True
    advance(200)
    egl_disconnect()
    rows = record_rows(60)
    direct_rows(rows)
    check("merged notifications, holds and retries reflect both stalls",
          sum(r[96] for r in rows) > 0 and sum(r[97] for r in rows) > sum(r[99] for r in rows) > 0
          and sum(r[98] for r in rows) == 3 and sum(r[100] for r in rows) == 2,
          [r[96:101] for r in rows])
    update, render = PictureSignal.update_ms, PictureSignal.render_ms
    check("update timing covers each issued request, including retries",
          any(r[101] for r in rows) and all(r[102] == update * r[101] and r[103] == (update if r[101] else 0)
                                           for r in rows), [r[101:104] for r in rows])
    check("sync and render split the original request's WAIT even after retries",
          all(r[104] == r[30] and r[107] == render * r[104] and r[108] == (render if r[104] else 0)
              and (not r[30] or (r[105] + r[107] + r[30] // 2) // r[30] == r[8]) for r in rows)
          and max(r[106] for r in rows) >= 74, [(r[8], r[30], r[104:109]) for r in rows])
    check("the swiped frame retains its first timestamp and its exact render cost",
          sum(r[109] for r in rows) == 1 and sum(r[110] for r in rows) >= 74
          and all(r[109] == r[92] and r[110] + r[111] == r[93] and r[111] == render * r[109] for r in rows),
          [(r[92:95], r[109:]) for r in rows])
    export_qr()


def route_finish60():
    """One connection, manual Start and continuous video without fence support."""
    route_start(60)
    # Simulate a swipe after the warm-up. Inject delivery delay and a slower
    # compositor through the swipe and release tail, then return to normal.
    end = now + 61000
    advance(2000)
    delay = 4
    PictureSignal.delay, Textures.rate = delay, 40
    Car.touch(3, *[(400 - 5 * i, 500) for i in range(25)])
    advance(3)
    press(3, 1)
    advance(240)
    press(3, 0)
    advance(800)
    PictureSignal.delay = Textures.rate = Textures.next_render = 0
    advance(end - now)
    check("full minute saved before unplug", now_is("testState", "resultPartial", "resultGaps", "testError")
          == (0, 0, 0, 0) and 60000 <= props["resultMs"] <= 61500, props)
    egl_disconnect()
    rows = record_rows(60)
    direct_rows(rows)
    check("continuous synchronous direct swaps from a single decoder",
          Decoder.allocated_pools == [6] and rows[0][79] > 0 and
          all(r[73] > 0 and r[74:78] == (3, 5, 1, 4096 + 128 + 63) for r in rows),
          [r[72:] for r in rows[:2]])
    check("no image or texture churn after Start, including the final partial window",
          Share.imports == Share.targets == Share.destroys == POOL_TARGET and Share.rechecks == 1
          and all(not any(r[80:84]) and r[84] == r[73] and r[95] == POOL_TARGET for r in rows),
          [(r[73], r[80:85], r[95]) for r in rows if any(r[80:84]) or r[84] != r[73] or r[95] != POOL_TARGET])
    check("glFinish costs include repaints and update the sum and maximum in the current window",
          any(r[85] > r[73] for r in rows)
          and all(r[85] >= r[73] and r[86] == Share.FINISH_MS * r[85] and r[87] == Share.FINISH_MS for r in rows),
          [(r[73], r[85:88]) for r in rows[:3]])
    touch = [r[88:95] for r in rows if any(r[88:95])]
    check("one press includes queue and render delays during the swipe and 150 ms after release only",
          Car.fingers == [3] and len(Car.touches) == 25 and 1 <= len(touch) <= 2
          and sum(t[0] for t in touch) == 1 and 17 <= sum(t[1] for t in touch) <= 26
          and 12 <= sum(t[4] for t in touch) <= 18 and max(t[3] for t in touch) >= delay
          and all(delay * t[1] <= t[2] <= t[1] * t[3] and t[5] <= t[4] * t[6] for t in touch)
          and max(t[6] for t in touch) > 0, (Car.fingers, len(Car.touches), touch))
    export_qr()


def route_missing():
    arm(60, expect_picture=not BUILD_DIRECT)
    advance(1200)
    if BUILD_DIRECT:
        check("QML reports the specific rejection before Start",
              props.get("directStatus") == BLOCKED_ROUTES[STORY], props)
        Car.touch(2, *[(500 - 8 * i, 430) for i in range(22)])
        advance(600)
        check("a swipe over the unavailable picture never reaches the phone",
              not Car.fingers and not Car.touches, (Car.fingers, Car.touches))
    start_manual(False, expect_picture=not BUILD_DIRECT)
    advance(2200)
    egl_disconnect()
    rows = record_rows(60)
    if BUILD_DIRECT:
        direct_rows(rows)
        check("failure leaves diagnostics available with no visible video",
              not Share.visible and len(rows) >= 2 and all(r[31] == 0 for r in rows)
              and all(r[74] == 4 and r[75] == BLOCKED_ROUTES[STORY] for r in rows[:-1]), [r[72:] for r in rows])
    else:
        check("legacy profile retains the reason with GL fallback",
              any(r[31] > 0 and r[74] == 4 and r[75] == 5 for r in rows))
    check("CP20 never reports EGL use after rejection", not Share.fresh
          and all(r[72:74] == r[78:80] == (0, 0) and r[31] == r[17] + r[18] for r in rows),
          [r[72:] for r in rows])
    if BUILD_DIRECT:
        check("rejected imports leave no cache, reuse or finish samples",
              all(not r[95] and not any(r[84:88]) for r in rows))
    export_qr()


def route_camera():
    route_start(60)
    advance(1250)
    Car.menu(0)
    advance(1000)
    place(3)
    advance(500)
    check("camera takes priority", not Car.stream and not full_requests)
    Car.menu(6)
    check("one restore request after camera clears", until(lambda: full_requests, 5000)
          and len(full_requests) == 1, full_requests)
    advance(500)
    if BUILD_DIRECT:
        check("tile uses a cropped direct image",
              drawn.get("at") == place_of(8, 320, 748, 576) and abs(drawn["part"][1] - 576 / 856) < 1e-6, drawn)
    before = len(Share.fresh)
    place(4)
    advance(2600)
    check("home return is full resolution", now_is("pictureWidth", "pictureHeight") == (748,856))
    if BUILD_DIRECT:
        check("fresh imports resume without a legacy frame after camera",
              len(Share.fresh) > before + 60 and drawn.get("at") == place_of(10, 56, 748, 856))
    check("the interrupted measurement is preserved", props["resultPartial"] == 1, props)
    egl_disconnect()


def route_exit():
    route_start(60)
    # Qt teardown with the correct render context followed by GUI exit.
    emit("sceneGraphInvalidated()")
    timers.clear()
    threads.append(gui)
    gui.wake, gui.then = now, lambda: 0
    advance(2800)
    check("render shutdown and process exit drain resources", not (Share.failed or Share.pieces or
          Share.images or Share.pending or Decoder.client or any(Decoder.buffers.values())) and gui not in threads)


def route_interrupt():
    route_start(60)
    advance(1300)
    Car.menu(0)
    advance(250)
    place(3)
    advance(850)
    status = 1 if STORY.endswith("call") else 5
    Car.menu(status)
    advance(1500)
    check("call or popup owns the display", not full_requests and not Car.stream and Car.get(0xC2ADC) == status)
    Car.menu(6)
    advance(3000)
    check("no stale camera restore after call or popup", not full_requests)
    egl_disconnect()


route_direct_call = route_direct_popup = route_shared_call = route_shared_popup = route_interrupt
route_shared = route_direct = route_automatic = route_gl_pause = route_bad_clock = route_input28 = route_nosync = route_record
route_nosyncsignal = route_export_sync = route_partial_sync = route_mixed = route_record
route_bad_import = route_no_pool = route_missing
route_home = route_camera
