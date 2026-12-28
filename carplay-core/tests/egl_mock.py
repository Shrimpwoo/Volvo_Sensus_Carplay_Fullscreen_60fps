"""EGL/GraphicsLib stand-ins for the same ARM binary. Executed by test_unit.py.
Adapted from tests/test_unit.py of nis057489/Sensus-CarPlay-Core@460f10a (GPL-2.0).
The real shader still has to pass the app's on-device pixel test."""
SYNC_FUNCTIONS = ("eglCreateSyncKHR", "eglClientWaitSyncKHR", "eglDestroySyncKHR")
NO_SYNC_EXT = ("egl_shared_nosync", "route_nosync", "route_finish60", "egl_direct_finish_error")
FINISH_ROUTES = NO_SYNC_EXT + ("route_partial_sync",)


class Share:
    AT, STEP, SIZE = 0x94000000, 0x200000, 0x800000
    pieces, images, textures, pending, high, uniform = {}, {}, {}, {}, {}, {}
    fresh, failed, seen, dirty, busy = [], [], [], set(), {}
    serial = 1000
    reads = uploads = copies = timeouts = finishes = retries = 0
    frame = last = 0
    pack, context = 8, 2
    extension = 0
    order = ""
    attempted = 0
    exports = set()
    # The import survives a refill. Permission to sample its storage does not.
    decoded_rows, displayed, image_context = {}, {}, {}
    imports = destroys = targets = reuses = rechecks = blank_reuses = 0
    CREATE_MS, DESTROY_MS, FINISH_MS = 3, 1, 2
    finish_errors = 0
    visible = 0
    last_row = None

    @classmethod
    def make(cls):
        w, h, desc = arg(0), arg(1), arg(2)
        assert (w, h) == (192, 1344)
        i = next(i for i in range(4) if i + 10 not in cls.pieces)
        cls.attempted += 1
        if i == 2 and STORY == "egl_shared_partial": return 0
        address = cls.pieces[i + 10] = cls.AT + i * cls.STEP
        w32(desc, w - int(STORY == "egl_shared_pitch"), h, 0, address + int(STORY == "egl_shared_align"), address, 0)
        return i + 10

    @classmethod
    def import_image(cls):
        global now
        assert (arg(1), arg(2)) == (0, 0x30B0)
        attributes = arg(4)
        if attributes:
            assert struct.unpack("<3I", uc.mem_read(attributes, 12)) == (0x30D2, 1, 0x3038)
        w, h, fmt, at = struct.unpack("<4I", uc.mem_read(arg(3), 16))
        assert (w, fmt, at & 15) == (192, 2, 0)
        if at in cls.pieces.values():
            assert h == 1344
            if STORY == "egl_shared_retry":
                if attributes: return 0
                cls.retries += 1
            else: assert attributes
        else:
            assert attributes, "a live OMX image must never be imported without PRESERVED"
            if STORY in ("egl_direct_preserve", "route_bad_import"): return 0
            cls.check_loan(at, h)
            assert sum(a < cls.AT for a in cls.images.values()) < len(Decoder.buffers[1])
            cls.imports += 1
            if STORY == "route_automatic": now += cls.CREATE_MS
        assert at not in cls.images.values(), "duplicate EGLImage for one live allocation"
        cls.image_context[at] = cls.context
        cls.serial += 1
        cls.images[cls.serial], cls.high[at] = at, h
        return cls.serial

    @classmethod
    def check_loan(cls, address, height):
        owner = next((b for b, a in Decoder.client.items() if a == address), None)
        assert owner in Decoder.buffers[1], "drawing a cached texture while OMX owns the buffer"
        # Check each new loan, even on cache hits. OMX may omit four rows of
        # alignment padding from nFilledLen, but not from the allocation.
        assert height == 1296 and height * 768 <= u32(owner + 12) - u32(owner + 0x14)
        assert 768 * (864 + 428) <= u32(owner + 0x10)

    @classmethod
    def safe(cls, a):
        if a in cls.busy:
            cls.failed.append((now, a))
            raise AssertionError("app overwrote or released an image during GPU access")

    @classmethod
    def decoded(cls, address, row):
        cls.safe(address)
        if STORY in ("egl_direct_static_stale", "egl_direct_jitter_stale"):
            # Adjacent outputs differ. Each address repeats its own detailed
            # pattern for three full reuse cycles before the content changes.
            slot = next(i for i, b in enumerate(Decoder.buffers[1]) if u32(b + 8) == address)
            shift = 37 * slot + (93 if cls.reuses >= 3 * POOL_TARGET else 0)
            row = bytes((7 * x + shift) % 251 for x in range(len(row)))
            if STORY == "egl_direct_jitter_stale" and address in cls.displayed and cls.reuses < 3 * POOL_TARGET:
                row = bytes(v + 1 for v in row)
        if STORY == "egl_direct_reuse_blank" and address in cls.displayed and Decoder.made < 24:
            row = bytes([row[0]]) * len(row)
        cls.decoded_rows[address] = row[:748]
        cls.dirty.add(address)
        return row

    @classmethod
    def recycle(cls, address):
        if address is None: return
        cls.safe(address)
        cls.decoded_rows.pop(address, None)
        cls.dirty.discard(address)

    @classmethod
    def before_free(cls):
        # This includes idle allocations already returned via FillThisBuffer.
        assert not any(a < cls.AT for a in cls.images.values()), "decoder freed with cached EGLImages"
        assert not any(a < cls.AT for a in cls.textures.values()), "decoder freed with cached textures"
        assert not any(a < cls.AT for a in cls.busy), "decoder freed during GPU access"

    @classmethod
    def copy(cls, dst, src, n):
        base = dst - (dst - cls.AT) % cls.STEP
        assert base in cls.pieces.values() and dst + n <= base + 768 * 1344
        cls.safe(base)
        if n == 856 * 768:
            assert dst == base and src in Decoder.client.values()
            assert base not in cls.seen[-2:], "CPU wrote the current or previous pixmap"
            cls.copies += 1
            cls.dirty.add(base)
        elif n == 428 * 768:
            assert dst == base + 768 * 896 and src - 768 * 864 in Decoder.client.values()
        else:
            assert n <= 768
        uc.mem_write(dst, bytes(uc.mem_read(src, n)))

    @classmethod
    def read(cls):
        # Model nearest packed texels, then four-neighbour linear UV and BT.601.
        a = cls.last
        h = cls.high[a]
        top, end = h * 2 // 3, round(cls.uniform[2][1])
        start = end - round(end * cls.uniform[1][1])
        assert cls.uniform[3] == (top, h) and 0 <= start < end <= 856 and end - start == 16
        assert cls.order in ("rgba", "bgra")
        cls.reads += 1
        reused = a in cls.displayed
        if reused:
            cls.rechecks += 1
            assert cls.decoded_rows[a] != cls.displayed[a], "reuse probe must see a new frame"
            assert cls.decoded_rows[a][0] != cls.decoded_rows[a][1], "blank loan cannot prove reuse"
        ok = (cls.order == "rgba") == (STORY == "egl_shared_order")
        broken = (STORY == "egl_shared_bad" or STORY == "egl_shared_update" and cls.reads > 4
                  or STORY == "egl_direct_bad" and a < cls.AT)
        def line(y):
            data = uc.mem_read(a + y * 768, 748)
            if STORY in STALE_CASES and reused and y in (3, top + 3):
                data = bytearray(cls.displayed[a])  # GPU still sees the previous loan
            if broken: return bytes([9]) * 748
            if not ok: data[0::4], data[2::4] = data[2::4], data[0::4]
            return data
        y_rows = [line(y) for y in range(start, end)]
        uv = {y: line(top + y) for y in range(max(0, start // 2 - 1), end // 2)}
        def chroma(x, y, k):
            px, py = x // 2, y // 2
            qx = max(0, min(373, px + (1 if x & 1 else -1)))
            qy = max(0, min(end // 2 - 1, py + (1 if y & 1 else -1)))
            i, j = px * 2 + k, qx * 2 + k
            return (9 * uv[py][i] + 3 * uv[py][j] + 3 * uv[qy][i] + uv[qy][j]) / 16 - 128
        def clip(v): return max(0, min(255, round(v)))
        out = bytearray()
        for y in reversed(range(start, end)):
            for x, brightness in enumerate(y_rows[y - start]):
                l, u, v = (brightness - 16) * 1.1644, chroma(x, y, 0), chroma(x, y, 1)
                out += bytes((clip(l + 1.596 * v), clip(l - .3918 * u - .813 * v), clip(l + 2.0172 * u), 255))
        return bytes(out)

    @classmethod
    def draw(cls):
        global out_at, now
        cls.last = a = cls.textures[Textures.bound[0]]
        assert a in cls.images.values()
        assert cls.image_context[a] == cls.context
        direct = a < cls.AT
        if direct: cls.check_loan(a, cls.high[a])
        source = Textures.programs[Textures.program]
        assert all(part in source for part in ("floor(v*size)", "size*0.5-1.0", "mix(mix(pair(", "1.596", "2.0172"))
        if cls.frame:
            assert (arg(2), drawn["last"]) == (4, (0, 0, 748, 16))
            return
        width, height = drawn["last"][2:]
        assert width == 748 and (height == 856 or BUILD_DIRECT and height == 576)
        assert cls.uniform[1][0] == 1. and abs(cls.uniform[1][1] - height / 856) < 1e-6
        assert cls.uniform[2] == (748., 856.) and cls.uniform[3] == (cls.high[a] * 2 // 3, cls.high[a])
        assert arg(0) == 5 and arg(1) == 0 and arg(2) in (4, 6, 12)
        drawn["vertices"] = struct.unpack("<%df" % (2 * arg(2)), uc.mem_read(drawn["vertex_ptr"], 8 * arg(2)))
        assert direct == BUILD_DIRECT, "a visible frame used the wrong EGL route"
        cls.visible += 1
        # No swap or HUD repaint authorizes recycle. Each draw needs a new
        # fence or a successful glFinish, including when fence creation fails.
        cls.busy[a] = None
        if a in cls.dirty:
            cls.dirty.remove(a)
            cls.seen.append(a)
            cls.fresh.append((now, direct))
            # Check visible pixels, including both planes, last bytes and padded origin.
            y = bytes(uc.mem_read(a + 3 * 768, 748))
            uv = bytes(uc.mem_read(a + (cls.high[a] * 2 // 3 + 3) * 768, 748))
            assert y == uv
            cls.last_row = y
            if direct:
                assert y == cls.decoded_rows[a], "cached texture did not sample this decoder loan"
                if a in cls.displayed:
                    cls.reuses += 1
                    if y[0] == y[1]: cls.blank_reuses += 1
                    if STORY in STALE_CASES:
                        if STORY == "egl_direct_jitter_stale":
                            assert max(abs(u-v) for u,v in zip(cls.displayed[a], y)) <= 1, "stale image after jitter"
                        else:
                            assert cls.displayed[a] == y, "a changed loan with stale GPU pixels reached the screen"
                cls.displayed[a] = y
            else: assert y == bytes((7 * i + y[0]) % 251 for i in range(748))
        if STORY == "egl_shared_slow": now += 25
        drawn["at"], drawn["n"], drawn["when"] = drawn["last"], drawn.get("n", 0) + 1, now
        if out_at is not None: late.append(now - out_at)
        out_at = None

    @classmethod
    def call(cls, n):
        global now
        if n == "memcpy" and cls.AT <= arg(0) < cls.AT + cls.SIZE:
            cls.copy(arg(0), arg(1), arg(2))
        elif n == "VirtualQuery":
            at = arg(0)
            assert at in cls.pieces.values() and arg(2) == 28, "only the allocated app surface may be queried"
            if STORY == "egl_shared_unmapped": return 0
            room = 768 * 1344 - int(STORY == "egl_shared_tiny")
            protect = 2 if STORY == "egl_shared_readonly" else 0x204
            w32(arg(1), at, at, protect, room, 0x1000, protect, 0x20000)
            return 28
        elif n == "NGFX_CreatePixmapSurface": return cls.make()
        elif n == "NGFX_DeletePixmapSurface":
            a = cls.pieces.pop(arg(0))
            cls.safe(a)
            assert a not in cls.images.values()
            cls.seen = [0 if b == a else b for b in cls.seen]
        elif n == "eglGetCurrentDisplay": return 1
        elif n == "eglGetCurrentContext": return cls.context
        elif n == "eglQueryString":
            if not cls.extension:
                value = b"" if STORY == "route_missing" else b"EGL_KHR_image_base EGL_KHR_image_pixmap"
                if STORY not in NO_SYNC_EXT: value += b" EGL_KHR_fence_sync"
                cls.extension = alloc(len(value) + 1)
                uc.mem_write(cls.extension, value + b"\0")
            return cls.extension
        elif n == "eglGetProcAddress":
            name = cstr(arg(0))
            if name == "eglCreateImageKHR" and STORY == "egl_shared_missing": return 0
            if name in SYNC_FUNCTIONS and STORY in ("route_nosync", "route_finish60", "route_export_sync", "route_partial_sync"): return 0
            return stub(name)
        elif n == "eglCreateImageKHR": return cls.import_image()
        elif n == "eglDestroyImageKHR":
            a = cls.images.pop(arg(1))
            cls.safe(a)
            context = cls.image_context.pop(a)
            assert context == cls.context
            assert a not in cls.textures.values(), "texture was not detached first"
            if a < cls.AT:
                cls.destroys += 1
                cls.displayed.pop(a, None)
                if STORY == "route_automatic": now += cls.DESTROY_MS
            return 1
        elif n == "eglCreateSyncKHR":
            assert STORY not in FINISH_ROUTES
            assert arg(1) == 0x30F9 and not arg(2) and cls.last
            if STORY == "egl_direct_fence_error" and len(cls.fresh) >= 12: return 0
            cls.serial += 1
            delay = 150 if STORY == "egl_direct_busy" else 40 if STORY in ("egl_direct_fence", "egl_shared_fence") else 0
            due = now + delay
            cls.pending[cls.serial] = (cls.last, due)
            cls.busy[cls.last] = cls.serial
            return cls.serial
        elif n == "eglClientWaitSyncKHR":
            a, due = cls.pending[arg(1)]
            if now < due:
                cls.timeouts += 1
                return 0x30F5
            # A due time alone does not prove the renderer waited. A repaint
            # can supersede the fence, so only its latest wait releases it.
            if cls.busy.get(a) == arg(1): del cls.busy[a]
            return 0x30F6
        elif n == "eglDestroySyncKHR":
            cls.pending.pop(arg(1))
            return 1
        elif n == "glFinish":
            cls.finishes += 1
            if STORY == "route_finish60": now += cls.FINISH_MS
            if STORY == "egl_direct_finish_error" and cls.finishes == 12:
                cls.finish_errors += 1
                Textures.error = 0x0502
                return 0  # still in use until completion is actually verified
            cls.busy.clear()
        elif n == "glGetVertexAttribiv":
            w32(arg(2), {0x8623: 2, 0x8625: 0x1406}.get(arg(1), 0))
        elif n == "glGetVertexAttribPointerv": w32(arg(2), 0)
        elif n == "glGetIntegerv" and arg(0) in (0x8CA6, 0x0D05):
            w32(arg(1), cls.frame if arg(0) == 0x8CA6 else cls.pack)
        elif n == "glGetUniformLocation":
            return {"part": 1, "size": 2, "rows": 3, "hole": 4, "y": 5, "c": 6}.get(cstr(arg(1)), -1)
        elif n == "glShaderSource":
            source = cstr(u32(arg(2)))
            if source.startswith("#define BYTES "): cls.order = source[14:18]
            return None
        elif n == "glGetShaderiv" and STORY == "egl_shared_shader" and Textures.shaders[arg(0)].startswith("#defineBYTES"):
            w32(arg(2), 0)  # affect only the optional shader, not the legacy fallback
        elif n == "glUniform2fv":
            cls.uniform[arg(0)] = struct.unpack("<2f", uc.mem_read(arg(2), 8))
            if arg(0) == 1: drawn["part"] = cls.uniform[1]
        elif n == "glEGLImageTargetTexture2DOES":
            assert Textures.active == 0
            a = cls.images[arg(1)]
            assert Textures.bound[0] not in cls.textures and a not in cls.textures.values()
            cls.textures[Textures.bound[0]] = a
            if a < cls.AT: cls.targets += 1
            if STORY == "egl_shared_target": Textures.error = 0x0502
        elif n == "glGenFramebuffers": w32(arg(1), 9)
        elif n == "glBindFramebuffer": cls.frame = arg(1)
        elif n == "glCheckFramebufferStatus": return 0 if STORY == "egl_shared_fbo" else 0x8CD5
        elif n == "glPixelStorei" and arg(0) == 0x0D05: cls.pack = arg(1)
        elif n == "glGenTextures":
            w32(arg(1), *range(Textures.next_id, Textures.next_id + arg(0)))
            Textures.next_id += arg(0)
        elif n == "glDeleteTextures":
            for j in range(arg(0)):
                a = cls.textures.pop(u32(arg(1) + j * 4), None)
                cls.safe(a)
                if a is not None: assert cls.image_context[a] == cls.context
        elif n == "glDrawArrays" and (cls.frame or Textures.bound[0] in cls.textures): cls.draw()
        elif n == "glReadPixels":
            assert cls.frame == 9 and (arg(2), arg(3), arg(4), arg(5)) == (748, 16, 0x1908, 0x1401)
            uc.mem_write(arg(6), cls.read())
        elif n in ("glTexImage2D", "glTexSubImage2D"):
            if arg(6) == 0x1908:
                assert n == "glTexImage2D" and not arg(8) and (arg(3), arg(4)) == (748, 16)
            else:
                assert not BUILD_DIRECT or Decoder.ports[1][15] != 864, "full video fell back to a GL plane upload"
                cls.uploads += 1
                now += 4
                return None
        else: return None
        return 0


Textures.extensions = b"GL_OES_EGL_image"
uc.mem_map(Share.AT, Share.SIZE)
