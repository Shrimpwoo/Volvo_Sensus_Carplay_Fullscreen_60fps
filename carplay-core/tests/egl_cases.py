"""Actual ARM entry points against the Qt/EGL doubles in egl_mock.py."""
SHARED_CASES = tuple("egl_shared_" + s for s in (
    "ok order missing bad update slow partial align pitch target shader fbo nosync fence short crash twice cache "
    "blocked noctx context noquery unmapped tiny readonly retry"
).split())
DIRECT_CASES = tuple("egl_direct_" + s for s in "ok bad fence flat short reject clamp crash context preserve old".split())
EGL_CASES = SHARED_CASES + DIRECT_CASES
STORIES.extend(EGL_CASES if BUILD_DIRECT else SHARED_CASES if BUILD_SHARED else ("egl_shared_ok",))
WIDE += EGL_CASES
NATIVE += EGL_CASES


def egl_mark(name):
    return HOME + "data\\s90-egl-" + name


def egl_marked(name):
    return os.path.isfile(real(egl_mark(name)))


def egl_disconnect():
    Car.unplug()
    advance(1300)
    check("all GPU and decoder leases returned",
          not (Share.failed or Share.pending or Share.images or Share.pieces or Share.textures
               or Decoder.client or any(Decoder.buffers.values())))
    if STORY in ("egl_shared_nosync", "route_nosync"):
        check("each synchronous draw waits for completion", Share.finishes >= len(Share.fresh) > 0)
    else:
        check("no glFinish on normal playback or GPU delay", Share.finishes == 0)


def egl_context_lost():
    Car.paused = True
    advance(100)
    expected = Share.images.copy()
    assert "sceneGraphInvalidated()" in links
    Share.context = 0
    emit("sceneGraphInvalidated()")
    Share.context = 7
    emit("sceneGraphInvalidated()")
    check("context loss or a different context never authorizes release",
          expected and Share.images == expected and all(a in Decoder.client.values() or a in Share.pieces.values()
                                                        for a in expected.values()))
    Share.context = 2
    emit("sceneGraphInvalidated()")
    check("the original context drains and drops all references", not (Share.pending or Share.images or Share.pieces))


def egl_session():
    for name in {
        "egl_shared_crash": ("share-try",), "egl_shared_twice": ("share-try", "share-twice"),
        "egl_shared_cache": ("share-good",), "egl_shared_blocked": ("share-bad16",),
        "egl_direct_crash": ("direct-try",),
        "egl_direct_old": ("share-bad", "direct-bad"),
    }.get(STORY, ()):
        put(egl_mark(name))
    if STORY in SHARED_CASES and STORY != "egl_shared_nosync" and BUILD_DIRECT:
        put(egl_mark("direct-bad16"))  # Exercise the shared fallback even in the release build.
    if STORY == "egl_shared_noctx": Share.context = 0
    connected()
    live()
    advance(2400)
    actual = {"egl_direct_reject": 3, "egl_direct_clamp": 5}.get(STORY, POOL_TARGET)
    check("first decoder requests spare buffers before any rendering",
          Decoder.pool_requests == [(0, POOL_TARGET)] and Decoder.allocated_pools == [actual],
          (Decoder.pool_requests, Decoder.allocated_pools))
    if not BUILD_SHARED:
        check("all EGL switches off despite a capable GL mock", not Share.attempted and not Share.reads
              and not Share.fresh and Share.uploads > 100)
    elif STORY in DIRECT_CASES:
        check("shared image presented before first direct loan",
              Share.attempted == 4 and Share.fresh and not Share.fresh[0][1] and egl_marked("share-good"))
        direct = sum(d for _, d in Share.fresh)
        if STORY in ("egl_direct_ok", "egl_direct_context", "egl_direct_old"):
            check("first decoder verifies a live image then uses direct without an A/B trial",
                  Share.reads == 6 and direct > 60 and any(d for _, d in Share.fresh[:5])
                  and egl_marked("direct-good"), (Share.reads, direct, Share.fresh[:5]))
            before, copies, uploads = len(Share.fresh), Share.copies, Share.uploads
            advance(400)
            check("steady EGL_DIRECT has no CPU frame copies, Y/UV uploads or readback",
                  len(Share.fresh) > before + 12 and all(d for _, d in Share.fresh[before:])
                  and (Share.copies, Share.uploads, Share.reads) == (copies, uploads, 6))
            if STORY == "egl_direct_context": egl_context_lost()
        elif STORY == "egl_direct_fence":
            check("delayed GPU fences protect borrowed decoder buffers",
                  direct > 0 and Share.timeouts and not Share.failed, (direct, Share.timeouts))
        else:
            check("invalid or ineligible direct uses verified shared fallback",
                  not direct and len(Share.fresh) > 60)
            if STORY == "egl_direct_flat": check("blank content cannot prove import", Share.reads == 5)
            if STORY in ("egl_direct_bad", "egl_direct_preserve"):
                check("failed live image import retires direct only",
                      Share.reads == (6 if STORY == "egl_direct_bad" else 5)
                      and egl_marked("direct-bad16") and egl_marked("share-good"))
            if STORY == "egl_direct_crash": check("previous direct crash isolated", egl_marked("direct-twice"))
    elif STORY in ("egl_shared_ok", "egl_shared_order", "egl_shared_cache", "egl_shared_slow",
                   "egl_shared_fence", "egl_shared_context", "egl_shared_nosync", "egl_shared_retry"):
        check("all four app surfaces and changed first image verified before visible drawing",
              Share.attempted == 4 and Share.reads == (6 if STORY == "egl_shared_order" else 5)
              and Share.order == ("rgba" if STORY == "egl_shared_order" else "bgra"))
        check("verified shared selected without performance veto",
              len(Share.fresh) > 40 and egl_marked("share-good") and not any(d for _, d in Share.fresh))
        if STORY == "egl_shared_retry": check("only empty app surfaces retry without PRESERVED", Share.retries == 4)
        before, copies, uploads = len(Share.fresh), Share.copies, Share.uploads
        advance(400)
        check("steady EGL_SHARED has one CPU copy and zero plane uploads per fresh frame",
              Share.copies - copies == len(Share.fresh) - before > 6 and Share.uploads == uploads)
        if STORY == "egl_shared_context": egl_context_lost()
    else:
        check("rejected surfaces never reach the screen; legacy continues",
              not Share.fresh and Share.uploads > 100)
        if STORY in ("egl_shared_missing", "egl_shared_noctx", "egl_shared_noquery", "egl_shared_blocked",
                     "egl_shared_crash", "egl_shared_twice"):
            check("unsupported or blocked before allocating a surface", not Share.attempted)
        if STORY in ("egl_shared_bad", "egl_shared_update", "egl_shared_target", "egl_shared_shader",
                     "egl_shared_partial", "egl_shared_pitch", "egl_shared_align", "egl_shared_fbo",
                     "egl_shared_unmapped", "egl_shared_tiny", "egl_shared_readonly"):
            check("failed initialization rolls back partial GL state and disables retry",
                  egl_marked("share-bad16") and not (Share.pieces or Share.images or Share.textures))
        if STORY == "egl_shared_update": check("fresh-pattern probe failed", Share.reads == 5)
        if STORY == "egl_shared_crash": check("interrupted once", egl_marked("share-twice"))
        if STORY == "egl_shared_twice": check("interrupted twice", egl_marked("share-bad16"))
    egl_disconnect()
    if STORY not in ("egl_direct_ok", "egl_direct_bad", "egl_direct_reject", "egl_direct_clamp"): return
    first = len(Share.fresh)
    Car.connect()
    advance(1500)
    if props.get("live") != 2: press(2, 1)
    advance(3200)
    expected = [(0, 6)] if STORY == "egl_direct_reject" else [(0, 6), (1, 6)]
    check("reopening respects previous refusal or negotiates six buffers again",
          Decoder.pool_requests == expected and Decoder.allocated_pools == [actual, actual],
          (Decoder.pool_requests, Decoder.allocated_pools))
    direct = sum(d for _, d in Share.fresh[first:])
    if STORY == "egl_direct_ok":
        check("fresh image check on each decoder", Share.reads == 12 and direct > 60, (Share.reads, direct))
    else:
        check("invalid or ineligible direct uses verified shared fallback",
              not direct and len(Share.fresh) - first > 60)
        if STORY == "egl_direct_bad": check("direct stays blocked on reconnect", Share.reads == 11)
    egl_disconnect()


for scenario in EGL_CASES:
    globals()[scenario] = egl_session
