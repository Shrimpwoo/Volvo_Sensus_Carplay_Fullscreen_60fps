"""One parked connection, CP25 export and independent Qt / DiPO evidence."""

VISIT_CASES = (
    "probe_visit_1x1", "probe_visit_idle", "probe_visit_qt_only", "probe_visit_missed",
    "probe_visit_nonzero", "probe_visit_stop", "probe_visit_unplug", "probe_visit_layout",
    "probe_visit_stall_stop", "probe_visit_held",
    "probe_visit_cancel", "probe_visit_gaps", "probe_visit_no_after", "recordrecover25",
)


def recordrecover25():
    """Recover an interrupted visit and skip a newer CRC-valid slot with impossible return counts."""
    width = RECORD_WIDTH[b"CP25"]
    layout = struct.Struct(f"<{width}i")
    block = bytearray(32 + 121 * layout.size)
    row = [0] * width
    row[0], row[68], row[69] = 1000, -1, -1
    row[152:156] = [4, 3, 0, 235]
    row[168:173] = [959, 30, 2, 1, 1]
    layout.pack_into(block, 32, *row)
    gap = [3000] + [-1] * (width - 1)
    for i in (1, 3): layout.pack_into(block, 32 + i * layout.size, *gap)
    row[153:155] = [6, 6]
    row[158:166] = [1, 30, 1, 0, 1, 1, 4100, 4530]
    row[249], row[255], row[260] = 0x1111, 1, 1
    for seq in (4, 5):
        struct.pack_into("<4s5I2i", block, 0, b"CP25", seq, 24, 0, 4, 0, -1, -1)
        row[261] = int(seq == 5)
        layout.pack_into(block, 32 + 2 * layout.size, *row)
        put(HOME + f"data\\fps-{seq & 1}.bin", block + struct.pack("<I", zlib.crc32(block)))
    start(); place(4); advance(1000)
    check("CP25 recovery keeps a partial result across gaps and never arms or injects",
          now_is("testState", "resultPartial", "resultSamples", "resultMs", "resultProbeMode",
                 "resultProbeState", "resultProbeReason", "resultProbeDown", "resultProbeRelease",
                 "resultProbeContacts", "resultProbeForwarded", "resultProbeNonzero") ==
          (0, 1, 4, 8000, 4, 6, 6, 1, 1, 1, 1, 0) and not ProbeInput.attempts, props)
    export_qr()


def visit_drag(started, when, finger, x, y, dx, dy, direction, moves, panel, cancel):
    advance(started + when - now)
    check("the map is in an active cue", now_is("testState", "probeState") == (2, 2), props)
    # First drag reproduces the 1,109 ms / 112 Qt moves observed in CP24.
    # Coordinates and intermediate times here are synthetic.
    duration = 1109 if moves == 112 else 10 * (moves + 1)
    if panel:
        steps = round(duration / 10)
        points = [(x + round(dx * i / steps), y + round(dy * i / steps)) for i in range(steps + 1)]
        Car.touch(finger, *points)
    advance(3)
    press(3, 1); press(11, 1 + x + 1024 * y)
    for i in range(moves + 1):
        advance(round(duration * (i + 1) / (moves + 1)) - round(duration * i / (moves + 1)))
        if i < moves: PictureSignal.event(5)
    if cancel:
        press(3, 2)
    else:
        press(12, direction)
        press(3, 0)


def visit_gaps(rows):
    check("consecutive slow draws fit one recording window", max(r[44] for r in rows) >= 4,
          [(r[44], r[136], r[267:]) for r in rows])
    r = max(rows, key=lambda sample: sample[44])
    check("the top three fresh-swap gaps keep their own closing times",
          r[136] >= r[268] >= r[274] > 100 and len({r[151], r[269], r[275]}) == 3
          and all(not any(s[267:]) for s in rows if not s[44]), (r[136:152], r[262:]))
    if STORY == "probe_visit_no_after":
        check("an absent afterSynchronizing cannot manufacture splits",
              "afterSynchronizing()" not in links and r[104] and r[107] and
              all(not any(s[262:268] + (s[272], s[278])) for s in rows), r[262:])
    else:
        # The longest gap carries ordinary ages, other entries use age + 1
        # so a measured zero duration remains distinct from an absent marker.
        splits = {(r[146] + 1 - r[267], r[267] - 1 - r[147]),
                  (r[271] - r[272], r[272] - r[273]), (r[277] - r[278], r[278] - r[279])}
        check("afterSynchronizing splits the observed 173 ms and two other stalls",
              splits == {(70, 103), (140, 60), (90, 55)}, (splits, r[136:152], r[262:]))
        check("paired Qt timestamps preserve counts, totals and peaks",
              r[262] == r[104] > 0 and r[263:267] == (340, 140, 298, 103)
              and r[263] + r[265] == r[107], (r[104:109], r[262:267]))


def visit_run(started):
    global now
    check("begin at rest despite 1 x 1 screen metrics", props["probeState"] == 3, props)
    if STORY == "probe_visit_stall_stop":
        # Do not service Qt or the worker during the stall. STOP occurs in a
        # duration-only row, so the last observable state must stay incomplete.
        now += 3500
        press(9, 0)
        advance(1000)
        check("STOP after a GUI stall freezes a partial visit before unplug",
              now_is("testState", "resultPartial", "resultGaps", "testError") == (0, 1, 1, 0), props)
        egl_disconnect()
        rows = record_rows(24, b"CP25")
        check("a trailing gap preserves the valid row and cannot manufacture a terminal state",
              len(rows) == 2 and rows[0][152:155] == (4, 3, 0) and rows[-1][0] > 2500
              and rows[-1][1:] == (-1,) * 279 and not ProbeInput.attempts
              and now_is("resultProbeMode", "resultProbeState", "resultProbeReason", "resultMs")
              == (4, 3, 0, sum(r[0] for r in rows)), ([(r[0], r[152:155]) for r in rows], props))
        export_qr()
        return
    if STORY != "probe_visit_no_after":
        check("the optional sync-end marker runs directly on the rendering thread",
              links.get("afterSynchronizing()", ())[1:] == ("onAfterSync()", 1), links)
    press(12, 8)  # no map press in progress
    if STORY in ("probe_visit_gaps", "probe_visit_no_after"):
        # Fourth draw is shorter than the top three but still exceeds 100 ms.
        PictureSignal.split_costs = [(70, 103), (140, 60), (90, 55), (40, 80)]
    advance(started + 3500 - now)
    press(9, 2 + 82 + 1024 * 88); press(8, 2)  # no replacement or re-arm
    interrupted = STORY in ("probe_visit_stop", "probe_visit_unplug", "probe_visit_layout", "probe_visit_cancel")
    counts, directions = [0] * 6, [0] * 6
    down = moved = released = forwarded = 0
    cancel = STORY == "probe_visit_cancel"
    held = STORY == "probe_visit_held"
    for idx, (when, x, y, dx, dy, direction, moves) in enumerate((
            (4091, 504, 484, -240, 0, 1, 112), (8600, 264, 484, 240, 0, 2, 40),
            (12600, 390, 610, 0, -240, 4, 40), (16500, 500, 484, -110, 0, 1, 18),
            (18100, 500, 484, -110, 0, 1, 18))):
        if held or STORY == "probe_visit_idle" or (interrupted and idx): break
        if STORY == "probe_visit_missed" and idx == 1: continue
        panel = STORY != "probe_visit_qt_only" and not (STORY == "probe_visit_missed" and idx == 2)
        visit_drag(started, when, 10 + idx, x, y, dx, dy, direction, moves, panel, cancel)
        stage = when // 4000
        counts[stage] += 1 + (0 if cancel else 16) + (0x1100 if panel else 0)
        if not cancel: directions[stage] |= direction
        down += 1
        moved += moves
        released += int(not cancel)
        forwarded += int(panel)

    if interrupted:
        if STORY == "probe_visit_stop": press(9, 0)
        if STORY == "probe_visit_layout": place(3)
        if STORY != "probe_visit_unplug":
            advance(1000)
            check("interruption saves before unplug", now_is("testState", "resultPartial") == (0, 1), props)
    else:
        advance(started + 21000 - now)
        check("the last four seconds are reserved for release and rest",
              now_is("testState", "probeState") == (2, 3), props)
        if held:
            advance(started + 23000 - now)
            press(3, 1); press(11, 1 + 400 + 1024 * 484)
            down = counts[5] = 1
        advance(started + 25100 - now)
        check("one full visit is frozen before unplug", now_is("testState", "resultPartial", "testError") == (0, 0, 0)
              and 24000 <= props["resultMs"] <= 24100, props)
    egl_disconnect()
    rows = record_rows(24, b"CP25")
    last = rows[-1]
    nonzero = int(STORY == "probe_visit_nonzero")
    check("visit never invokes SendInput, including interrupted captures",
          not ProbeInput.attempts and all(r[152] == 4 and not any(r[156:158] + r[173:176]) and not r[167]
                                         for r in rows), last[152:176])
    check("result and QR agree on completion and reason",
          now_is("resultProbeMode", "resultProbeState", "resultProbeReason") == last[152:155]
          and now_is("resultPartial", "testError") == (int(interrupted), 0)
          and last[153] == (6 if interrupted or held else 4)
          and last[154] in {"probe_visit_cancel": (11,), "probe_visit_stop": (6,),
                             "probe_visit_held": (13,),
                             "probe_visit_layout": (5, 12), "probe_visit_unplug": (5, 12)}.get(STORY, (0,)),
          (last[152:155], props))
    check("1 x 1 metrics, the full-size Qt window and NULL hits coexist with exact round trips",
          last[177:189] == last[201:213] == (1, 1, 1, 1, 32768, 32768, 774, 1051, 32771, 32792, 768, 1024)
          and last[221:223] == (31, 0) and rows[0][223] == 0 < last[223]
          and last[224:245] == (511, 768, 1024, 32771, 32792) + (21, 0, 0, 0, 0, 0) * 2 + (21, 15, 1, 1)
          and ProbeInput.requests == ProbeInput.releases, last[176:248])
    check("Start stays local and the first map observation survives later path checks",
          not any(rows[0][245:248]) and last[245:248] == ((15, 1, 1) if down else (0, 0, 0))
          and not re.search(r"\[view\] command (?:9|11), \d{3,}", the_log()), last[242:248])
    check("independent Qt, raw contact and routing totals",
          last[158:164] == (down, moved, released, int(cancel), forwarded, forwarded)
          and last[166] == int(held) and len(Car.fingers) == forwarded, (last[158:167], Car.fingers))
    check("phase counters and directions reflect the actual gestures, including missed cues",
          list(last[248:254]) == counts and list(last[254:260]) == directions, last[248:260])
    check("result counters show all calls, including nonzero returns",
          last[260:262] == (forwarded - nonzero, nonzero) and
          now_is("resultProbeDown", "resultProbeRelease", "resultProbeContacts", "resultProbeForwarded",
                 "resultProbeNonzero") == (down, released, forwarded, forwarded, nonzero), (last[260:262], props))
    if STORY in ("probe_visit_gaps", "probe_visit_no_after"):
        visit_gaps(rows)
    export_qr()
