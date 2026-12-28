"""Additional OMX parameter tests. Executed in test_unit.py's namespace."""

# Expected vendor status from video_options(), number of decoder reopens.
REORDER_CASES = {
    "reorder_enabled": (2, 0), "reorder_native": (1, 0), "reorder_reject": (4, 0),
    "reorder_ignore": (4, 0), "reorder_missing": (3, 0), "reorder_readback": (5, 1),
    "reorder_start": (6, 1), "reorder_inverted": (7, 1), "reorder_stall": (8, 1),
    "reorder_small": (0, 0), "reorder_wrap": (2, 0),
} if BUILD_REORDER else {"reorder_disabled": (0, 0)}
if BUILD_DIRECT and BUILD_REORDER:
    REORDER_CASES.update(reorder_start_expanded=(6, 1), reorder_stall_expanded=(8, 1))
STORIES.extend(REORDER_CASES)
STORIES.append("decoder_callbacks")
if BUILD_DIRECT:
    LOAN_CASES = ("egl_direct_late_close", "egl_direct_idle_close", "decoder_skip_counts")
    STORIES.extend(LOAN_CASES)
    EGL_CASES += LOAN_CASES
    WIDE += LOAN_CASES
    NATIVE += LOAN_CASES
order_calls = []


def decoder_reorder(n, a):
    if STORY not in REORDER_CASES:
        return 0x8000101A  # Existing stories model units without this extension.
    assert Decoder.state == 1 and not any(Decoder.buffers.values())
    assert u32(a) == 16 and u32(a + 8) == 1, "must target the output port"
    assert not Decoder.freed, "do not repeat a failed option on the fallback decoder"
    order_calls.append(n)
    if STORY == "reorder_missing":
        return 0x8000101A
    if n == "omx.set":
        assert u32(a + 12) == 0
        if STORY == "reorder_reject":
            return 0x80001005
    else:
        first = len(order_calls) == 1
        if not first and STORY == "reorder_readback":
            return 0x80001001
        enabled = first and STORY != "reorder_native" or STORY in ("reorder_reject", "reorder_ignore")
        w32(a + 12, int(enabled))
    return 0


def reorder_case():
    global decode, now
    code, opens = REORDER_CASES[STORY]
    if STORY == "reorder_wrap":
        now = float((1 << 32) - 4300)
    original_decode = decode

    def decode_with_fault(d):
        if STORY in ("reorder_stall", "reorder_stall_expanded"):
            d.deaf = not d.freed
        if STORY == "reorder_inverted" and d.made == 8 and not d.freed:
            if len(d.inputs) < 2:
                return
            d.inputs[0], d.inputs[1] = d.inputs[1], d.inputs[0]
        original_decode(d)

    decode = decode_with_fault
    small = STORY == "reorder_small"
    expanded_failure = STORY.endswith("_expanded")
    connected(first_size=not small)
    live((10, 244, 748, 480) if small else (10, 56, 748, 856), expect_picture=not expanded_failure)
    advance(1800)
    Car.paused = True
    advance(1700)
    expected = [] if not code else ["omx.get"] if code in (1, 3) else ["omx.get", "omx.set", "omx.get"]
    check("P_REORDER query, setting and readback scoped to central NV12", order_calls == expected, order_calls)
    check("bounded recovery, no reopen on still picture", Decoder.freed == opens, Decoder.freed)
    check("decoder reports independent reorder status", not code or
          any("[video] reorder original=" in line and "result=%d" % code in line for line in the_log().splitlines()))
    check("initial SPS, PPS and first key picture delivered intact", Decoder.given and
          Decoder.given[0] == Car.sent[0] and all(bytes((0, 0, 0, 1, nal)) in Decoder.given[0]
                                               for nal in (0x27, 0x28, 0x25)))
    if expanded_failure:
        check("recovery on the original minimum pool blocks import and leaves video blank",
              Decoder.allocated_pools == [6, 3] and props.get("directStatus") == 12
              and not (Share.imports or Share.visible or Share.copies or Share.uploads),
              (Decoder.allocated_pools, props))
    elif STORY != "reorder_stall":
        check_last_picture()
    else:
        check("final picture after recovery survives a pause", 0 < Decoder.made < len(Car.sent)
              and last_visible_row() == bytes((7 * i + Decoder.made - 1) % 251 for i in range(748)))
    Car.unplug()
    advance(1600)
    check("all OMX buffers returned on unplug", Decoder.freed == opens + 1
          and not Decoder.client and not any(Decoder.buffers.values()))


for _case in REORDER_CASES:
    globals()[_case] = reorder_case


def decoder_callbacks():
    """A stale app token and duplicate Empty/Fill callbacks do not transfer ownership."""
    global decode
    original_decode = decode
    injected = 0

    def duplicates(d):
        nonlocal injected
        first = len(pending)
        original_decode(d)
        for callback, args in pending[first:]:
            h, token, buffer = args
            pending.append((callback, (h, 0xFFFFFFFF, buffer)))
            pending.append((callback, (h, token, buffer)))
            injected += 1

    decode = duplicates
    connected()
    live()
    advance(1700)
    Car.paused = True
    advance(200)
    check("each submitted header consumed exactly once despite duplicate callbacks",
          injected > 100 and Decoder.given == Car.sent and len(fresh_frames()) <= Decoder.made)
    check_last_picture()
    Car.unplug()
    advance(1500)
    check("no leaked or double-returned buffers after duplicate callbacks",
          Decoder.freed == 1 and not any(Decoder.buffers.values()) and not Decoder.client)


def decoder_skip_counts():
    """Supersession, ineligible layout and GPU pressure in one ARM recording."""
    global decode
    original_decode, original_call = decode, Share.call
    bad = 0

    def outputs(d):
        nonlocal bad
        if phase == "pairs" and len(d.inputs) < 2:
            return
        first = len(pending)
        original_decode(d)
        if phase == "short" and d.made % 3 == 0:
            for fn, (_, _, out) in pending[first:]:
                if fn == u32(d.cb + 8):
                    # Complete visible NV12, missing one byte of EGL row padding.
                    w32(out + 0x10, PITCH * (864 + 428) - 1)
                    bad += 1

    def fences(name):
        result = original_call(name)
        if phase == "busy" and name == "eglCreateSyncKHR":
            address, _ = Share.pending[result]
            Share.pending[result] = (address, now + 150)
        return result

    arm(30)
    decode, Share.call = outputs, staticmethod(fences)
    for phase in ("pairs", "short", "busy", "normal"):
        advance(2200)
    egl_disconnect()
    rows = [r for r in record_rows(30) if r[0] <= 2500]
    counts = [r[122:126] for r in rows]
    check("CP20 separates newer outputs, occupied leases and rejected layouts",
          any(a and not b and not c for a, b, c, _ in counts)
          and any(b and not a and not c for a, b, c, _ in counts)
          and sum(c for _, _, c, _ in counts) == bad > 10
          and not any(d for _, _, _, d in counts), (counts, bad))
    check("CP20 interval SKIP counts reproduce the rounded rate and reset after pressure",
          all(r[20] == (sum(r[122:126]) * 1000 + r[0] // 2) // r[0] for r in rows)
          and not any(counts[-1]), [(r[0], r[20], r[122:126]) for r in rows])


def egl_direct_late_close():
    """Hold the last direct reads beyond the 200 ms cleanup grace period."""
    connected()
    live()
    advance(2400)
    check("direct loans are available from the first open",
          Decoder.pool_requests == [(0, 6)] and any(d for _, d in Share.fresh))
    egl_disconnect()
    first = len(Share.fresh)
    Car.connect()
    advance(1500)
    if props.get("live") != 2:
        press(2, 1)
    advance(3200)
    Car.paused = True
    advance(150)
    borrowed = {a for a, _ in Share.pending.values() if a < Share.AT}
    check("a live direct loan and idle cache entries when rendering stops",
          borrowed and borrowed < Share.displayed.keys() and borrowed.issubset(Decoder.client.values())
          and any(d for _, d in Share.fresh[first:]))
    release_at = now + 1600

    def delay(sync):
        address, _ = Share.pending[sync]
        if address in borrowed:
            Share.pending[sync] = (address, release_at)

    for sync in Share.pending:
        delay(sync)
    original = Share.call

    def delayed_repaints(name):
        result = original(name)
        if name == "eglCreateSyncKHR":
            delay(result)
        return result

    Share.call = staticmethod(delayed_repaints)
    Car.unplug()
    advance(1100)
    check("cleanup timeout never frees or recycles the held OMX buffers",
          Decoder.freed == 1 and Share.timeouts and not Share.failed and
          borrowed.issubset(Decoder.client.values()) and "decoder retained until GPU release" in the_log())
    advance(2000)
    check("signalled late fences retire the component without a reconnect",
          Decoder.freed == 2 and not any(Decoder.buffers.values()) and
          not (Decoder.client or Share.images or Share.pieces or Share.pending or Share.failed or Share.finishes))


def egl_direct_idle_close():
    """An idle cached allocation alone must also delay OMX_FreeBuffer."""
    connected()
    live()
    advance(1600)
    Car.paused = True
    advance(150)
    idle = next(a for a in Share.displayed if a not in Decoder.client.values())
    release_at = now + 1600
    original = Share.call

    def delayed_destroy(name):
        if name == "eglDestroyImageKHR" and Share.images[arg(1)] == idle and now < release_at:
            return 0
        return original(name)

    Share.call = staticmethod(delayed_destroy)
    Car.unplug()
    advance(1100)
    check("one idle EGLImage retains its pool after every active fence and texture has gone",
          list(Share.images.values()) == [idle] and not (Share.busy or Share.pending or Share.textures)
          and not Decoder.freed and len(Decoder.buffers[1]) == POOL_TARGET
          and "decoder retained until GPU release" in the_log())
    advance(2000)
    check("successful destruction releases all idle imports before the decoder",
          Share.destroys == Share.imports == POOL_TARGET and Decoder.freed == 1
          and not (Share.images or Share.failed or Decoder.client or any(Decoder.buffers.values())))
