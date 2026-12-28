"""Exercise the release ARM probe with independent CE, Qt and DiPO doubles.

SendInput success says only that CE accepted an event. The success and
Qt-only cases intentionally produce different feedback for the same drag.
"""
PROBE_CASES = (
    "probe_success", "probe_qt_only", "probe_no_feedback", "probe_manual", "probe_cancel",
    "probe_unavailable", "probe_missingcheck", "probe_geometry", "probe_foreign", "probe_covered",
    "probe_focus_lost", "probe_held", "probe_held_zero", "probe_nofilter", "probe_countdown_stop", "probe_stop",
    "probe_stall", "probe_menu", "probe_camera", "probe_extra", "probe_qt_cancel",
    "probe_reject_down", "probe_reject_move", "probe_retry_up", "probe_reject_up", "probe_restore", "probe_layout",
)
if BUILD_DIRECT:
    EGL_CASES += PROBE_CASES
    WIDE += PROBE_CASES
    NATIVE += PROBE_CASES
    STORIES.extend(PROBE_CASES)


class ProbeInput:
    functions = ("SendInput", "GetSystemMetrics", "GetForegroundWindow", "WindowFromPoint",
                 "GetWindowThreadProcessId", "GetAsyncKeyState")
    missing = {"probe_unavailable": "SendInput", "probe_missingcheck": "WindowFromPoint"}
    down, move, up = 0x8003, 0x8001, 4
    attempts, accepted = [], []
    window = 0x123

    @classmethod
    def call(cls, api):
        assert STORY in PROBE_CASES and api != cls.missing.get(STORY)
        if api == "GetSystemMetrics":
            return (768, 960 if STORY == "probe_geometry" else 1024)[arg(0)]
        if api == "GetForegroundWindow":
            return cls.window
        if api == "WindowFromPoint":
            assert arg(0) in range(264, 505, 12) and arg(1) == 484
            return 0x235 if STORY == "probe_covered" and arg(0) == 324 else cls.window
        if api == "GetWindowThreadProcessId":
            assert arg(0) == cls.window and not arg(1)
            return 0x567 if STORY == "probe_foreign" else 0x456
        if api == "GetAsyncKeyState":
            assert arg(0) == 1
            # Check the high bit of SHORT, regardless of upper register bits.
            return {"probe_held": 0xFFFF8000, "probe_held_zero": 0x8000}.get(STORY, 0)

        assert api == "SendInput" and arg(0) == 1 and arg(2) == 28
        kind, x, y, data, flags, tick, extra = struct.unpack("<7I", uc.mem_read(arg(1), 28))
        assert kind == data == tick == extra == 0
        if flags == cls.up:
            assert x == y == 0 and cls.accepted and cls.accepted[-1] != cls.up
            ok = STORY != "probe_reject_up" and not (STORY == "probe_retry_up" and cls.attempts[-1][1] != cls.up)
        else:
            i = len(cls.attempts)
            assert current is gui and i <= 20 and flags == (cls.move if i else cls.down)
            assert (x, y) == (round((504 - i * 12) * 65535 / 767), round(484 * 65535 / 1023))
            ok = not (STORY == "probe_reject_down" and i == 0 or STORY == "probe_reject_move" and i == 5)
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


def probe_restore():
    # A duration-only gap must neither reset the counters nor erase the
    # summary. A newer slot with a valid CRC but a decreasing count is invalid.
    layout = struct.Struct("<168i")
    block = bytearray(32 + 121 * layout.size)
    row = [0] * 168
    row[0], row[68], row[69] = 2050, -1, -1
    row[152:] = [2, 2, 0, 255, 3, 0, 1, 2, 0, 0, 1, 1, 2000, 0, 1, 22]
    layout.pack_into(block, 32, *row)
    gap = [3000] + [-1] * 167
    layout.pack_into(block, 32 + layout.size, *gap)
    row[0] = 1000
    row[152:] = [2, 6, 6, 255, 4, 1, 1, 2, 1, 0, 1, 1, 2000, 2060, 0, 22]
    layout.pack_into(block, 32 + 3 * layout.size, *gap)
    for seq in (4, 5):
        struct.pack_into("<4s5I2i", block, 0, b"CP21", seq, 10, 0, 4, 0, -1, -1)
        if seq == 5: row[154], row[156] = 8, 2
        layout.pack_into(block, 32 + 2 * layout.size, *row)
        put(HOME + f"data\\fps-{seq & 1}.bin", block + struct.pack("<I", zlib.crc32(block)))
    start(); place(4); advance(1000)
    check("restore the last valid CP21 snapshot across gaps without rearming",
          now_is("testState", "resultSamples", "resultMs", "resultProbeMode", "resultProbeState",
                 "resultProbeReason") == (0, 4, 9050, 2, 6, 6) and not ProbeInput.attempts, props)


def probe_run():
    p = ProbeInput
    mode = 1 if STORY == "probe_manual" else 2
    start(); place(4); advance(900)
    press(4, 10); press(4, -10)
    check("ordinary duration commands cannot arm a probe", props["testState"] == 0, props)
    press(7, 3)  # probe must select the baseline, independent of the previous FPS profile
    press(8, mode)
    press(8, 3 - mode)  # cannot change a reservation in place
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
    press(9, 1); started = now
    advance(1200)
    check("no input in countdown and no Start tap sent to the phone",
          props["testState"] == 2 and not (p.attempts or Car.touches or Car.fingers), props)

    if STORY == "probe_countdown_stop":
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
    rows = record_rows(10, b"CP21")
    valid = [r for r in rows if r[0] <= 2500]
    last = valid[-1]
    expected = {
        "probe_unavailable": (5, 1), "probe_missingcheck": (5, 2), "probe_geometry": (5, 3),
        "probe_foreign": (6, 4), "probe_covered": (6, 4), "probe_focus_lost": (6, 4),
        "probe_menu": (6, 5), "probe_camera": (6, 5), "probe_countdown_stop": (6, 6),
        "probe_stop": (6, 6), "probe_extra": (6, 7), "probe_stall": (6, 8),
        "probe_reject_down": (7, 9), "probe_reject_move": (7, 9), "probe_reject_up": (7, 10),
        "probe_qt_cancel": (6, 11), "probe_layout": (6, 12), "probe_held": (6, 13),
        "probe_held_zero": (6, 13), "probe_nofilter": (5, 14),
    }.get(STORY, (4, 0))
    check("CP21 final outcome and the Last result page match the scenario",
          now_is("resultProbeMode", "resultProbeState", "resultProbeReason") ==
          last[152:155] == (mode, *expected), (props, last[152:]))
    check("snapshots keep the mode and count accepted events cumulatively",
          all(r[112] == 0 and r[152] == mode and r[167] == (22 if mode == 2 else 0) for r in valid)
          and all(a[j] <= b[j] for a, b in zip(valid, valid[1:]) for j in range(156, 164))
          and last[156:158] == (len(p.accepted), int(p.up in p.accepted)), [r[152:] for r in valid])
    if STORY == "probe_unavailable":
        check("missing SendInput is distinguished from missing checks", last[155] == 254, last[155])
    if STORY in ("probe_success", "probe_qt_only", "probe_no_feedback", "probe_retry_up"):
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
    elif mode == 1 or expected != (4, 0):
        check("manual mode and failed preconditions cannot inject", not p.attempts, p.attempts)
    if STORY in ("probe_success", "probe_manual", "probe_qt_only", "probe_no_feedback",
                 "probe_unavailable", "probe_stop", "probe_reject_up"):
        export_qr()


for probe_case in PROBE_CASES:
    if probe_case != "probe_restore": globals()[probe_case] = probe_run
