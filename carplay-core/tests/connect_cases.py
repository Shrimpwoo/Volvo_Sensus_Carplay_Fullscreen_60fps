"""Extra ARM scenarios loaded into test_unit.py's simulated unit."""


def _phone_at(session):
    # Same cached offer as Car.connect(), without its fixed transition to 4.
    Car.size = (748, 856)
    Car.put(Car.TOLD + 0xC, 8, 60, 0, *Car.OURS[:4])
    Car.put(Car.CLIENT + 0x2C, Car.TOLD)
    Car.put(0xD0390, session)


def _request_at(session):
    start()
    place(4)
    _phone_at(session)
    press(2, 1)
    return now


def _first_ask(started, lo, hi, previous=0):
    until(lambda: len(Car.asked_phone) > previous, hi)
    check("exactly one screen request within %d..%d ms" % (lo, hi),
          len(Car.asked_phone) == previous + 1 and lo <= Car.asked_phone[previous] - started <= hi,
          (started, Car.asked_phone))


def connect_three_four():
    before = _request_at(3)
    if not BUILD_CONNECT:
        _first_ask(before, 0, 350)
        return
    advance(1700)
    check("session 3 remains cancellable without touching the screen",
          props["live"] == 1 and not Car.says and Car.get(Car.SCREEN + 0x1C) == 0, props)
    Car.put(0xD0390, 4)
    _first_ask(now, 1000, 1100)
    check("the screen is shown without a second switch", until(lambda: props["live"] == 2, 1200)
          and not Car.asked_menu and Car.says == [3], (Car.asked_menu, Car.says))


def connect_initial_four():
    before = now

    def connected_at_start():
        _phone_at(4)
        soon_done.append((now + 100, lambda: press(2, 1)))

    start(connected_at_start)
    _first_ask(before, 0, 550)
    check("pre-existing session 4 has no new connection delay", props["live"] == 2, props)


def connect_timeout():
    # The timer crosses GetTickCount's 32-bit wrap while session 3 persists.
    global now
    now = float(2**32 - 5500)
    before = _request_at(3)
    if BUILD_CONNECT:
        _first_ask(before, 5000, 5350)
    else:
        _first_ask(before, 0, 350)
    Car.put(0xD0390, 4)
    advance(1600)
    check("late transition to session 4 cannot cause a second request", Car.says == [3], Car.says)


def connect_cancel():
    # With the option off, wait under a call so the request can be cancelled.
    if not BUILD_CONNECT:
        start()
        place(4)
        Car.menu(1)
        _phone_at(4)
        press(2, 1)
    else:
        _request_at(4)
    advance(600)
    press(2, 0)
    Car.menu(6)
    advance(5500)
    check("cancel discards the request even after all deadlines pass",
          props["live"] == 0 and not Car.says and not Car.asked_phone, (props, Car.says))
    press(2, 1)
    _first_ask(now, 0, 110)


def connect_replug():
    before = _request_at(4)
    if not BUILD_CONNECT:
        _first_ask(before, 0, 350)
        return
    advance(700)
    Car.unplug()
    advance(1300)
    check("disconnect while settling does not leave a pending take",
          now_is("live", "car") == (0, 1) and not Car.says, (props, Car.says))
    _phone_at(4)
    _first_ask(now, 1000, 1350)


def connect_overlay():
    start()
    place(4)
    Car.menu(0)
    _phone_at(4)
    press(2, 1)
    advance(1700)
    check("camera retains the screen through the deadline", not Car.says and not full_requests)
    Car.menu(6)
    # The existing 500 ms post-camera guard is the only delay here.
    _first_ask(now, 450, 610)
    advance(1250)
    place(3)
    place(4)
    advance(500)
    check("tile/full transition keeps the original playback", Car.says == [3] and props["live"] == 2)


def connect_idle():
    start()
    place(4)
    _phone_at(4)
    advance(2000)
    check("a connection alone makes no request", not Car.says)
    press(2, 1)
    _first_ask(now, 0, 110)
    advance(1300)
    press(2, 0)
    advance(800)
    Car.unplug()
    advance(700)
    _phone_at(3)
    advance(6100)
    check("the 5-second deadline alone does not send a pending request", len(Car.asked_phone) == 1)
    before = now
    Car.put(0xD0390, 4)
    advance(400)
    press(2, 1)
    # 4 is new even though the deadline on 3 had elapsed before Show.
    if BUILD_CONNECT:
        _first_ask(before, 1000, 1350, previous=1)
    else:
        _first_ask(before, 400, 510, previous=1)


def recordmixed14():
    # A valid 121-row slot at the row-count boundary. Alternate mixed, no
    # legacy upload, no new swap, and DIR-only intervals. No companion logs.
    block = bytearray(32 + 121 * 72 * 4)
    struct.pack_into("<4s5I2i", block, 0, b"CP14", 1, 120, 0, 121, 2789, 55, 66)
    for i in range(121):
        direct, packed, swaps, up = [(3, 5, 30, 18), (0, 0, 46, -1),
                                     (0, 0, 0, -1), (16, 0, 16, 4)][i % 4]
        row = [-1] * 72
        row[0] = 990 if i < 120 else 1200
        row[1] = 60
        row[6] = round(swaps * 1000 / row[0])
        row[9], row[13] = up, 8 if packed else -1
        row[16:20] = [2 if direct + packed else -1, direct, packed, 9 if packed else 0]
        row[31] = swaps
        row[32:39] = [768, 864, 6, 3, 3, direct, 0]
        row[40], row[47] = row[13], up
        row[48:51] = [3, 6, 1]
        struct.pack_into("<72i", block, 32 + i * 288, *row)
    put(HOME + "data\\fps-1.bin", block + struct.pack("<I", zlib.crc32(block)))
    start()
    place(4)
    advance(800)
    check("mixed 121-row CP14 restored with zero FPS counted",
          now_is("resultSamples", "resultMs", "resultAvg10", "resultPartial") == (121, 120000, 233, 0), props)
    export_qr()
