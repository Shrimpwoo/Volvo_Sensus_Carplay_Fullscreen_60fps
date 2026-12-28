"""Recording, interruptions and counters with real ARM EGL paths selected."""
SHARED_ROUTES = ("route_shared", "route_automatic", "route_camera", "route_bad_clock", "route_nosync", "route_missing",
                 "route_gl_pause", "route_shared_call", "route_shared_popup", "route_input28")
ROUTE_CASES = SHARED_ROUTES + ("route_direct", "route_home", "route_exit",
                               "route_direct_call", "route_direct_popup")
EGL_CASES += ROUTE_CASES
WIDE += ROUTE_CASES
NATIVE += ROUTE_CASES
if BUILD_SHARED:
    STORIES.extend(ROUTE_CASES if BUILD_DIRECT else SHARED_ROUTES)


def route_start(direct, seconds):
    if not direct and BUILD_DIRECT and STORY != "route_nosync":
        put(egl_mark("direct-bad16"))
    arm(seconds)
    advance(1600)
    check("requested transfer active before manual measurement",
          Share.fresh and all(d == direct for _, d in Share.fresh[-12:]), Share.fresh[-4:])
    if abs(seconds) == 60:
        check_overlay("Start and FPS over imported texture", 144, 288, 64)
        start_manual(seconds < 0)


def route_record():
    direct = STORY == "route_direct"
    seconds = -60 if direct else 30 if STORY == "route_automatic" else 60
    route_start(direct, seconds)
    if STORY == "route_gl_pause": Textures.rate = 28
    advance(2200)
    if abs(seconds) == 60:
        check_overlay("TIME over imported texture", 88, 0 if direct else 288)
    check("EGL badge tracks imported images regardless of display cadence",
          props.get("otherFrames", 0) > 0 and "cost-cadence-or-delay" not in the_log(), props)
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
          len(Share.fresh) == first and props["videoFps"] == 0, props)
    Car.paused = False
    advance(1300)
    egl_disconnect()
    rows = record_rows(seconds)
    if STORY == "route_input28":
        check("low input cannot turn into duplicate display frames",
              all(r[1] < 34 and r[6] < 34 for r in rows if r[0] >= 900), [r[:7] for r in rows])
    pure = [r for r in rows if r[31] > 0 and r[17] + r[18] == 0]
    check("EGL swaps do not pollute GL upload, plane, texture or CPU samples",
          pure and all((r[9], r[13], r[14], r[15], r[16], r[25]) == (-1,-1,-1,-1,-1,0)
                       for r in pure), pure[:1])
    check("CP16 attributes each fresh swap exactly once, including idle windows",
          any(r[31] == 0 for r in rows) and all(r[17]+r[18]+r[72]+r[73] == r[31] for r in rows))
    check("CP16 records the presented EGL path separately from legacy GL",
          any(r[73 if direct else 72] > 0 for r in pure) and (direct or all(r[73] == 0 for r in rows)),
          [r[72:] for r in rows])
    if abs(seconds) == 60:
        check("pre-Start EGL counts are snapshots and never added to current swaps",
              rows[0][78] > 0 and (rows[0][79] > 0) == direct
              and all(r[78:80] == rows[0][78:80] for r in rows), [r[72:] for r in rows])
    if STORY == "route_nosync":
        check("CP16 reports synchronous shared presentation when fences are missing",
              any(r[74] == 2 and r[75] == 5 and r[77] & 128 for r in pure), [r[72:] for r in rows])
    if STORY == "route_gl_pause":
        check("a lower draw rate alone does not retire EGL", all(r[17]+r[18] == 0 for r in rows))
    if seconds == 30:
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
            check("CP16 and log route totals agree", i == j == k and match == 1 and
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


def route_missing():
    arm(60)
    advance(1200)
    start_manual(False)
    advance(2200)
    egl_disconnect()
    rows = record_rows(60)
    check("CP16 retains pre-Start image support failure and no false EGL usage",
          not Share.fresh and any(r[31] > 0 and r[74] == 4 and r[75] == 5 for r in rows)
          and all(r[72:74] == r[78:80] == (0, 0) and r[31] == r[17] + r[18] for r in rows),
          [r[72:] for r in rows])
    export_qr()


def route_camera():
    direct = STORY == "route_home"
    route_start(direct, 60)
    advance(1250)
    Car.menu(0)
    advance(1000)
    place(3)
    advance(500)
    check("camera takes priority", not Car.stream and not full_requests)
    Car.menu(6)
    check("one restore request after camera clears", until(lambda: full_requests, 5000)
          and len(full_requests) == 1, full_requests)
    place(4)
    advance(2600)
    check("home return is full resolution", now_is("pictureWidth", "pictureHeight") == (748,856))
    check("the interrupted measurement is preserved", props["resultPartial"] == 1, props)
    egl_disconnect()


def route_exit():
    route_start(True, 60)
    # Qt teardown with the correct render context followed by GUI exit.
    emit("sceneGraphInvalidated()")
    timers.clear()
    threads.append(gui)
    gui.wake, gui.then = now, lambda: 0
    advance(2800)
    check("render shutdown and process exit drain resources", not (Share.failed or Share.pieces or
          Share.images or Share.pending or Decoder.client or any(Decoder.buffers.values())) and gui not in threads)


def route_interrupt():
    route_start("direct" in STORY, 60)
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
route_home = route_camera
