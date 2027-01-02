#!/usr/bin/env python3
"""Runs CarPlayExample.exe, the very file for the unit, in an ARM emulator. Or that of your app, if it has the example's shell.cpp and
the same names for what goes between that and the page: APP_PKG=path/to/MyApp/build/pkg

  python build.py && python tests/test_unit.py [story] [-v]        needs: pip install "unicorn>=2"

Windows CE, Qt, OpenGL ES and the decoder are stand-ins, from SensusAuto's tests/emulate.py (GPL 2.0). The unit's CarPlay program, its menu,
its player and the iPhone are stand-ins too, made after what the programs of an IHU 3.2 do. So this shows that the program does what it
should with them, not that the unit behaves like them. Time is made up."""
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor

STORIES = ["show", "small", "menu", "jam", "silent", "nothing", "gone", "stale", "other", "closed", "refused", "back", "busy", "leave", "own", "faster", "clock", "swipes", "broken", "early", "again", "tile", "smalltile", "rival", "texturefallback"]
STORIES.extend(("renderthrottle", "fpsidle", "noswapsignal", "input28", "render28", "missingswaps", "queuepressure"))
STORIES.extend(("latecallback", "touchfilter", "noeventtype", "nofilter", "render8"))
STORIES.extend(("recording", "recordpartial", "recordrecover", "recordrecover13", "recordrecover14",
                "recordrecover16", "recordrecover17", "recordrecover18", "recordrecover19", "recordrecover20",
                "recordflags16", "recordflags17", "recordflags18", "recordflags19", "recordflags20",
                "recordinvalid18", "recordinvalid19", "recordinvalid20", "recordprofile20", "recorderror"))
STORIES.extend(("recordmanual", "recordhidden", "recordnostart"))
STORIES.extend(("camera", "cameramedia", "cameralayout", "cameralong", "camerarapid", "camerareject",
                "cameraoverlay", "cameraauto", "cameranoframe", "camerahome", "cameraunplug", "camerastop",
                "cameraclosed", "cameracall", "camerapopup", "cameraoff", "cameranative", "cameraread",
                "camerasilentlayout", "camerachanging", "camerasecond"))
STORIES.extend(("camerahomedismiss", "camerahomelate", "camerahomebounce", "camerahomereopen",
                "camerahomeafter", "camerahometap"))
DIRECT = ("direct", "directerror", "directslow", "tightpool", "retryerror", "unreported", "shorttrial")
FEATURES = set(os.environ.get("S90_FEATURES", "shared,direct,reorder,trace,connect").split(","))
BUILD_REORDER, BUILD_SHARED, BUILD_DIRECT, BUILD_CONNECT, BUILD_TRACE = (
    name in FEATURES for name in ("reorder", "shared", "direct", "connect", "trace"))
# Initial output count, expected readback in use and negotiation result.
POOL_TARGET = 6 if BUILD_DIRECT else 5
POOLS = {"bufraise": (3, POOL_TARGET, 1), "buffour": (4, POOL_TARGET, 1), "bufclamp": (3, 4, 2),
         "bufreject": (3, 3, 3), "bufignore": (3, 3, 3), "bufinvalid": (3, 3, 4),
         "bufalloc": (3, 3, 4), "bufstall": (3, 3, 5), "bufretest": (3, 3, 3), "bufquiet": (3, 3, 3),
         "bufabort": (3, 3, 3)}
WIDE = ("wide", "extprefix", "widebulk", "widerow", "wideslow", "widelate", "wideerror",
        "widebounds", "widefilled", "widepitch", "widecadence", "bulkcadence", *POOLS)
NATIVE = WIDE + ("recording",)
CLOCKS = ("cputime", "silentclock", "badclock", "failedclock")
STORIES.extend((*DIRECT, *WIDE, *CLOCKS, "pacechange", "restorecancel", "restoreread"))


def load_cases(name):
    filename = os.path.join(os.path.dirname(__file__), name + "_cases.py")
    with open(filename, encoding="utf-8") as src:
        exec(compile(src.read(), filename, "exec"), globals())


load_cases("egl")
load_cases("decoder")
load_cases("route")
load_cases("visit")
load_cases("ab")
load_cases("probe")
NEW_CONNECT_STORIES = ("connect_three_four", "connect_initial_four", "connect_timeout", "connect_cancel",
                       "connect_replug", "connect_overlay", "connect_idle", "recordmixed14")
STORIES.extend(NEW_CONNECT_STORIES)
if BUILD_DIRECT:
    # The GL transfer trials are still exercised by the non-direct build.
    # Reuse the same decoder, camera, touch and recording stories on release,
    # giving them an EGL-capable decoder instead of relying on GL fallback.
    gl_only = {*DIRECT, *CLOCKS, *POOLS, "show", "texturefallback", "renderthrottle", "render8", "pacechange",
               "extprefix", "bulkcadence"}
    STORIES = [s for s in STORIES if s not in gl_only and not s.startswith("wide")]
    native_stories = tuple(s for s in STORIES if s not in EGL_CASES and s not in
                           ("smalltile", "jam", "reorder_small"))
    EGL_CASES += native_stories
    WIDE += native_stories
    NATIVE += native_stories
if len(sys.argv) >= 2 and not sys.argv[1].startswith("-") and sys.argv[1] not in STORIES:
    sys.exit("Unknown story for S90_FEATURES=%s: %s" % (",".join(sorted(FEATURES)), sys.argv[1]))
if len(sys.argv) < 2 or sys.argv[1] not in STORIES:
    with ThreadPoolExecutor(min(len(STORIES), os.cpu_count() or 1)) as pool:       # each story is a program of its own
        done = list(pool.map(lambda s: subprocess.run([sys.executable, __file__, s] + sys.argv[1:], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT), STORIES))
    print("".join(d.stdout for d in done), end="")
    sys.exit("FAILED" if any(d.returncode for d in done) else 0)

from unicorn import Uc, UcError, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB  # noqa: E402
from unicorn.arm_const import *  # noqa: E402, F403

STORY, VERBOSE = sys.argv[1], "-v" in sys.argv
EGL_MOCK = STORY in globals().get("EGL_CASES", ())
PITCH = 836 if STORY == "widepitch" else 768
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.abspath(os.environ.get("APP_PKG") or os.path.join(ROOT, "build", "pkg"))      # another app on this core: its build/pkg
UNIT = os.path.join(os.path.dirname(PKG), "test", STORY)
MANIFEST = open(os.path.join(PKG, "ManifestFile.ini"), "rb").read().decode("utf-16")
EXE, APP_ID = re.search(r'ViewProcessName\s*= "([^"]+)"', MANIFEST).group(1), re.search(r"PackageID\s*= (0x\w+)", MANIFEST).group(1)
FPS_KEYS = ("inputFps", "decodeFps", "bufferFps", "requestFps", "drawFps", "videoFps")
TIMING_KEYS = ("queueMs", "waitMs", "uploadMs", "submitMs", "swapMs")
TRANSFER_KEYS = ("ageMs", "copyMs", "yMs", "uvMs", "pairCount", "directFrames")
with open(os.path.join(PKG, "qml", "main.qml"), encoding="utf-8") as page:
    qml = page.read()
    INT_PROPS = set(re.findall(r"^\s*property\s+int\s+(\w+)\b", qml, re.M))
    FPS_PROPS = {name for name in INT_PROPS if name.endswith("Fps")}
    QML_DEFAULTS = {name: int(default) for name, default in
                       re.findall(r"^\s*property\s+int\s+(\w+):\s*(-?\d+)\b", qml, re.M)
                       if name in TIMING_KEYS or name in AB_DIAGNOSTICS
                       or name.startswith(("abQt", "abCe", "abPanel", "abWithheld", "abLocal", "abTouch"))}
HAS_FPS = "videoFps" in FPS_PROPS
HOME = "\\HDD3\\Qt\\%s\\" % APP_ID
STUBS, HEAP, HEAP_SIZE, STACKS, STACK, BACK, SHARED = 0x70000000, 0x20000000, 0x08000000, 0x60000000, 0x100000, 0x700FFF00, 0x58000000
R = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]
NEVER = float("inf")


def real(path): return os.path.join(UNIT, *[p for p in path.split("\\") if p])


def put(path, data=b""):
    os.makedirs(os.path.dirname(real(path)), exist_ok=True)
    open(real(path), "wb").write(data)


shutil.rmtree(UNIT, ignore_errors=True)
shutil.copytree(PKG, real(HOME + "app"))

# ---- the processor and its memory ----
uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A15)
uc.reg_write(UC_ARM_REG_C1_C0_2, uc.reg_read(UC_ARM_REG_C1_C0_2) | (0xF << 20))
uc.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
u32 = lambda a: struct.unpack("<I", uc.mem_read(a, 4))[0]
i32 = lambda a: struct.unpack("<i", uc.mem_read(a, 4))[0]
s32 = lambda v: v - (1 << 32) if v >> 31 else v
w32 = lambda a, *v: uc.mem_write(a, struct.pack("<%dI" % len(v), *[x & 0xFFFFFFFF for x in v]))
wput = lambda a, t: uc.mem_write(a, t.encode("utf-16le") + b"\0\0")
for at, n in ((HEAP, HEAP_SIZE), (STUBS, 0x100000), (STACKS, 32 * STACK), (SHARED, 0x100000)): uc.mem_map(at, n)
heap_at, sizes, spare = HEAP, {}, {}


def cstr(a):
    b = b""
    while b"\0" not in b: b += bytes(uc.mem_read(a + len(b), 16))
    return b[:b.index(b"\0")].decode("latin-1")


def wstr(a, n=None):
    out = ""
    while n is None or len(out) < n:
        c = struct.unpack("<H", uc.mem_read(a + 2 * len(out), 2))[0]
        if n is None and not c: break
        out += chr(c)
    return out


def alloc(n):
    global heap_at
    n = max(8, (n + 7) & ~7)
    if EGL_MOCK: heap_at = (heap_at + 15) & ~15  # decoder allocations support native pixmaps
    if spare.get(n): a = spare[n].pop(); uc.mem_write(a, b"\0" * n)
    else:
        a, heap_at = heap_at, heap_at + n + 16
        assert heap_at < HEAP + HEAP_SIZE, "out of memory"
        uc.mem_write(a + n, b"\xA5" * 16)                # a fence behind each block
    sizes[a] = n
    return a


# ---- the program ----
exe = open(os.path.join(PKG, EXE), "rb").read()
pe = struct.unpack_from("<I", exe, 0x3C)[0]
opt = pe + 24
entry, base = struct.unpack_from("<I", exe, opt + 16)[0], struct.unpack_from("<I", exe, opt + 28)[0]
uc.mem_map(base, (struct.unpack_from("<I", exe, opt + 56)[0] + 0xFFF) & ~0xFFF)
for i in range(struct.unpack_from("<H", exe, pe + 6)[0]):
    vs, va, rs, ro = struct.unpack_from("<4I", exe, opt + struct.unpack_from("<H", exe, pe + 20)[0] + 40 * i + 8)
    uc.mem_write(base + va, exe[ro:ro + min(rs, vs)])
names, by_name = [], {}


def stub(name):
    if name not in by_name:
        by_name[name] = STUBS + 4 * len(names)
        uc.mem_write(by_name[name], b"\x70\x47\x00\xbf")      # bx lr
        names.append(name)
    return by_name[name] | 1


o = base + struct.unpack_from("<I", exe, opt + 104)[0]
while u32(o + 12):
    ilt, iat, k = base + (u32(o) or u32(o + 16)), base + u32(o + 16), 0
    while u32(ilt + 4 * k):
        n = cstr(base + u32(ilt + 4 * k) + 2)
        w32(iat + 4 * k, alloc(32) if n.startswith("?staticMetaObject") else stub(n))
        k += 1
    o += 20

# ---- threads: one runs until it waits ----
now, stop, in_call, ended = 1000.0, None, 0, None
threads, current, stacks, born, pending = [], None, list(range(32)), [], []


class Thread:
    def __init__(self, fn, args, name):
        self.name, self.wake, self.on, self.then, self.waits_for = name, now, None, None, None
        self.place = stacks.pop(0)
        for r in R: uc.reg_write(r, 0)
        for r, a in zip(R, args): uc.reg_write(r, a & 0xFFFFFFFF)
        sp = STACKS + STACK * (self.place + 1) - 64
        for i, a in enumerate(args[4:]): w32(sp + 4 * i, a)
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, BACK | 1)
        uc.reg_write(UC_ARM_REG_PC, fn)
        self.ctx, self.pc = uc.context_save(), fn


def run(t, result=None):
    global current, stop
    current, stop = t, None
    uc.context_restore(t.ctx)
    if result is not None: uc.reg_write(R[0], result & 0xFFFFFFFF)
    try: uc.emu_start(t.pc, BACK)
    except UcError as e:
        print("CRASH in", t.name, e, "pc %x lr %x sp %x" % tuple(uc.reg_read(r) for r in (UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP)))
        raise
    if stop is None:
        t.wake = NEVER
        if t in threads: threads.remove(t); stacks.append(t.place)
        return "ended"
    t.pc, t.ctx = uc.reg_read(UC_ARM_REG_LR), uc.context_save()
    if stop != "Wait": t.waits_for = None
    return stop


def pause(why, until_, on=None, then=None):
    global stop
    assert not in_call, "the first thread waits in " + why
    assert not held, "asleep with the unit's lock %s" % held
    stop = why
    current.wake, current.on, current.then = until_, on, then
    uc.emu_stop()


def call(fn, *args):
    """a function of the program on the first thread, which waits in exec()"""
    global in_call, current
    # A synchronous Qt sendEvent can call the filter and QML command slot
    # before returning. Keep those calls below the caller's live ARM frame.
    outer = uc.context_save() if in_call else None
    before, current = current, gui
    if outer is None: uc.context_restore(gui.ctx)
    for r, v in zip(R, args): uc.reg_write(r, v & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, BACK | 1)
    in_call += 1
    try:
        uc.emu_start(fn, BACK)
        return uc.reg_read(R[0])
    finally:
        in_call -= 1
        current = before
        if outer is not None: uc.context_restore(outer)


# ---- the stand-ins ----
files, events, next_handle, locks, last_error, held, soon_done = {}, {}, 100, {}, 0, [], []
props, links, timers, drawn, updates, tiles = {}, {}, {}, {}, 0, []
fps_writes = []
priorities = []
out_at, late, rows = None, [], []
layout = (0, 0, 0, 0, 0, 0, 0)
full_requests = []       # SysUI may ignore a request. Only place(4) grants it.
running, free_mb = ["nk.exe", "QtArbiter.exe", "DiPO.exe", EXE], 2000
owned = []                                                                   # names that other programs have
MAY_WRITE = re.compile(re.escape(HOME) + r"data|^\\UH\d\\CarPlay-logs\\view-\d+\.log$", re.I)


class Decoder:
    comp, cb, state, ports, buffers, inputs, free_out, given, made, freed, delay, deaf, ready = 0, 0, 1, {}, {0: [], 1: []}, [], [], [], 0, 0, 0, False, 0
    use, open_ = "", 0
    pool_requests, allocated_pools = [], []
    allocation_failed = False
    # Returning a buffer ends permission to draw, even if it stays imported.
    client = {}

    @classmethod
    def recycle(cls, b):
        assert b != Textures.reading, "OMX recycled a picture between the two client-memory uploads"
        if EGL_MOCK: Share.recycle(cls.client.get(b))
        cls.client.pop(b, None)


def nv12_fixture():
    """Distinct visible planes, right-edge padding and an eight-row gap before UV."""
    visible, padded = [], bytearray()
    for plane, height in enumerate((856, 428)):
        rows = []
        for j in range(height):
            row = bytes([(j + 53 * plane) % 251]) * 748
            if not j: row = (b"\xc0" if plane else b"\x51") * 8 + row[8:]
            rows.append(row)
            padded.extend(row + b"\xfa" * (PITCH - 748))
        visible.append(b"".join(rows))
        padded.extend(b"\xfb" * (PITCH * (4 if plane else 8)))
    return visible, bytes(padded)


if STORY in DIRECT + WIDE:
    visible_planes, padded_picture = nv12_fixture()


class PictureSignal:
    """The GUI timer can still run while an earlier queued picture signal is delayed."""
    delay = 77 if STORY == "latecallback" else 0
    update_ms, render_ms = (2, 5) if STORY == "route_qttiming" else (0, 0)
    # Pairs of Qt synchronization and post-sync durations for the next draws.
    split_costs = []
    view = None
    filters = {}
    due = None
    queued = delivered = requests = 0

    @classmethod
    def post(cls):
        assert links["came()"][2] == 2, "not queued: it would run on the decoder's thread"
        assert cls.due is None, "more than one queued picture signal in flight"
        cls.queued += 1
        cls.due = now + cls.delay

    @classmethod
    def deliver(cls):
        if cls.due is not None and now >= cls.due:
            cls.due = None
            cls.delivered += 1
            emit("came()")

    @classmethod
    def event(cls, kind, event=None):
        # QObject::eventFilter immediately precedes timerEvent in the Qt 5.1 vtable.
        receiver = cls.filters[cls.view]
        if event is None:
            event = SCRATCH + 160
            w32(event, kind)
        else:
            assert u32(event) == kind
        assert not call(u32(u32(receiver) + 20), receiver, cls.view, event), "event swallowed before it reached QML"


class Textures:
    """Qt leaves both texture units in use and the second one active."""
    active, bound, alignment = 1, [7, 8], 8
    next_id, error, failed = 11, 0, None
    images, allocations, uploaded, fresh = {}, [], [], []
    last_pair = None
    next_render = 0
    rate = {"render28": 28, "render8": 8, "bufabort": 12}.get(STORY, 0)
    fresh_at = []
    # A valid extension changes Qt's pre-existing pixel-store state. An almost
    # matching name must never authorize touching any of the three parameters.
    qt_unpack = {0x0CF2: 991, 0x0CF3: 2, 0x0CF4: 3} if STORY in DIRECT else {}
    unpack = qt_unpack.copy()
    extensions = (b"GL_EXT_unpack_subimage GL_OES_EGL_image" if STORY in DIRECT else
                  b"GL_EXT_unpack_subimageX XGL_EXT_unpack_subimage GL_OES_EGL_image" if STORY == "extprefix" else b"")
    extension_ptr = extension_queries = 0
    reading, planes = None, set()
    direct_draws, upload_sources = [], {}
    wide_draws, bulk_draws, bulk_copies = [], [], []
    shaders, programs, program, next_shader = {}, {}, None, 100
    cpu_ticks, cpu_reads = 0, 0
    decoded_at, ages = {}, []
    retry_failed = False

    @classmethod
    def check_plane(cls, data, width_bytes, height):
        # Require an exact live decoder address or a known staging allocation.
        # In particular, accepting a returned buffer just because its bytes still
        # look intact would mask a lifetime bug.
        uv = cls.active == 1
        origin = data - (PITCH * 864 if uv else 0)
        if width_bytes != 748:
            assert STORY in NATIVE and width_bytes == PITCH <= 832 and not cls.failed
            assert STORY not in ("widebounds", "widefilled"), "read beyond the last available UV byte"
        owner = next((b for b, base in Decoder.client.items() if base == origin), None)
        if STORY in ("widecadence", "bulkcadence"):
            # A slow compositor with fast uploads. Only the candidate path
            # loses render slots, while the incoming frame rate stays at 60.
            candidate = owner is not None if STORY == "widecadence" else width_bytes > 748
            cls.rate = 24 if candidate else 60
        if owner is not None:
            assert STORY in DIRECT + NATIVE and cls.failed is None, "unexpected direct upload"
            assert width_bytes == (748 if STORY in DIRECT else PITCH)
            assert owner not in Decoder.free_out and owner in Decoder.buffers[1]
            assert cls.reading in (None, owner) and cls.active not in cls.planes
            cls.reading = owner
            cls.planes.add(cls.active)
            if len(cls.planes) == 2:
                cls.reading = None
                cls.planes.clear()
        elif STORY in DIRECT + NATIVE and height << cls.active == 856:
            staging = data - (width_bytes * 856 if uv else 0)
            assert sizes.get(staging) in (748 * 856 * 3 // 2, 832 * 856 * 3 // 2), "unknown staging plane"
            assert sizes[staging] >= width_bytes * 856 * 3 // 2
        pixels = (384 if uv else 768) if owner is not None and STORY in DIRECT else 0
        if cls.qt_unpack:
            assert cls.unpack == {0x0CF2: pixels, 0x0CF3: 0, 0x0CF4: 0}, (cls.unpack, pixels)
        pitch = PITCH if owner is not None else width_bytes
        row = bytes(uc.mem_read(data + pitch * 3, 748))
        if STORY in DIRECT + WIDE and height << cls.active == 856:
            raw = bytes(uc.mem_read(data, pitch * height))
            image = raw if pitch == 748 else b"".join(raw[i:i+748] for i in range(0, len(raw), pitch))
            base = visible_planes[cls.active]
            assert image == base[:3*748] + row + base[4*748:], "damaged visible plane or padding leak"
            if STORY == "egl_direct_flat": assert row == bytes([row[0]]) * 748
            else: assert row == bytes((7 * i + row[0]) % 251 for i in range(748))
        return row, owner

    @classmethod
    def upload(cls, allocate):
        global now
        tex = cls.bound[cls.active]
        fmt, data = arg(6), arg(8)
        assert 11 <= tex < cls.next_id and fmt == (0x1909, 0x190A)[cls.active], (tex, fmt, cls.active)
        assert cls.alignment in (1, 2, 4), "748-byte rows need unpack alignment <= 4"
        if allocate:
            size = (arg(3), arg(4))
            cls.allocations.append((tex, size))
        else:
            size = (arg(4), arg(5))
            assert (arg(2), arg(3)) == (0, 0) and cls.images[tex][:2] == size, (tex, size)
        # A whole nonuniform row includes the 44 bytes after the last 64-byte block.
        row, owner = cls.check_plane(data, size[0] << cls.active, size[1])
        if allocate and STORY == "texturefallback" and tex >= 13 and cls.failed is None:
            cls.error, cls.failed = 0x0505, (len(cls.fresh), row)   # GL_OUT_OF_MEMORY, once
            return
        if not allocate and STORY in CLOCKS:
            now += (8, 4)[cls.active]
            if STORY == "cputime": cls.cpu_ticks += (40000, 20000)[cls.active]
            if STORY == "badclock": cls.cpu_ticks += 200000
        if STORY == "directslow" and owner is not None:
            now += 5
        if STORY == "wideslow" and owner is not None:
            now += 10
        if STORY == "widelate" and owner is not None and len(cls.direct_draws) >= 40:
            now += 18
        if STORY == "widerow" and (size[0] << cls.active) == PITCH:
            now += 3  # block transfer remains expensive even with faster assembly copies
        if STORY in ("bufretest", "bufquiet"):
            moving = props.get("testState") == 2
            wide = (size[0] << cls.active) == PITCH
            now += (4 if wide else 9) if moving else (3 if wide else 0)
        if not allocate and STORY in ("directerror", "retryerror", "wideerror") and owner is not None and cls.reading is None:
            # The first plane succeeded. Both planes must now be retried from
            # staging memory before allowing a draw, with this exact row.
            cls.error, cls.failed = 0x0502, (len(cls.fresh), row)
            cls.uploaded.clear()
            return
        if STORY == "retryerror" and cls.failed and not cls.retry_failed and cls.active == 0:
            assert owner is None and row == cls.failed[1]
            cls.error, cls.retry_failed = 0x0505, True
            cls.uploaded.clear()
            return
        head = bytes(uc.mem_read(data, 8))
        assert head == (b"\x51" if cls.active == 0 else b"\xC0") * 8, (tex, head)
        cls.images[tex] = (*size, row)
        cls.upload_sources[tex] = owner
        cls.uploaded.append(tex)
        if allocate: drawn[fmt] = (*size, head)
        else: rows.append(row)

    @classmethod
    def draw(cls):
        pair = tuple(cls.bound)
        y, uv = (cls.images[t] for t in pair)
        assert uv[:2] == (y[0] // 2, y[1] // 2) and y[2] == uv[2], "Y and UV are from different frames"
        assert abs(drawn["part"][0] - 748 / y[0]) < 1e-6, "incorrect horizontal crop"
        # GLES is a stand-in. Inspect the program actually bound at draw time,
        # including repaints, to catch UV interpolation into the padding.
        source = cls.programs[cls.program]
        if y[0] > 748:
            assert "(p.x*0.5+0.5)*part.x" in source
            assert "min(v.x,part.x*(747.5/748.0))" in source and "texture2D(y,a)" in source
            assert "min(v.x,part.x*(747.0/748.0))" in source and "texture2D(c,b)" in source
        else:
            assert "texture2D(y,v)" in source and "texture2D(c,v)" in source
        if cls.uploaded:
            assert all(t in cls.uploaded for t in pair), "draw uses a stale texture"
            assert cls.reading is None and len({cls.upload_sources[t] for t in pair}) == 1
            if cls.upload_sources[pair[0]] is not None:
                cls.direct_draws.append(len(cls.fresh))
                if y[0] > 748: cls.wide_draws.append(len(cls.fresh))
            elif y[0] > 748:
                cls.bulk_draws.append(len(cls.fresh))
            cls.fresh.append((pair, y[2]))
            cls.fresh_at.append(now)
            if STORY in ("render8", "pacechange"): cls.ages.append(now - cls.decoded_at[y[2][0]])
            cls.uploaded.clear()
        else:
            assert cls.last_pair == pair, "redraw switched textures without uploading"
        cls.last_pair = pair


def arg(i): return uc.reg_read(R[i]) if i < 4 else u32(uc.reg_read(UC_ARM_REG_SP) + 4 * (i - 4))


def handle(v):
    global next_handle
    next_handle += 4
    files[next_handle] = v
    return next_handle


def changes(path):
    assert MAY_WRITE.match(path), "it writes to " + path
    return real(path)


def find_data(a, d, name):
    p = os.path.join(d, name)
    uc.mem_write(a, b"\0" * 560)
    w32(a, 0x10 if os.path.isdir(p) else 0x80); w32(a + 28, 0, os.stat(p).st_size)
    wput(a + 40, name)


def omx_state(d, new): d.state = new; pending.append((u32(d.cb), (d.comp, 0, 0, 0, new, 0)))


if EGL_MOCK:
    mock = os.path.join(os.path.dirname(__file__), "egl_mock.py")
    with open(mock, encoding="utf-8") as src:
        exec(compile(src.read(), mock, "exec"), globals())


def on_call(_uc, at, _size, _):
    global updates, last_error, out_at, now
    n = names[(at - STUBS) // 4]
    if BUILD_DIRECT and EGL_MOCK and n == "memcpy" and Decoder.client and Decoder.ports[1][15] == 864:
        src, length = arg(1), arg(2)
        assert not any(a <= src < a + 768 * 1296 for a in Decoder.client.values()), (
            "CPU copy from a full decoder image", hex(src), length)
    if EGL_MOCK and (n.startswith(("egl", "gl", "NGFX_")) or n in ("memcpy", "VirtualQuery")):
        result = Share.call(n)
        if result is not None:
            uc.reg_write(R[0], result & 0xFFFFFFFF)
            return
    r = 0
    if n.startswith("omx."): dec = Decoder; assert dec.use and dec.comp == arg(0)
    elif n == "OMX_Deinit": assert not Decoder.use
    if n == "EnterCriticalSection":
        o = locks.get(arg(0))
        assert o is None or o[0] is current, "%s waits for a lock that %s holds while it sleeps" % (current.name, o[0].name)
        locks[arg(0)] = (current, (o[1] if o else 0) + 1); return
    if n == "LeaveCriticalSection":
        o = locks[arg(0)]; assert o[0] is current
        locks[arg(0)] = (current, o[1] - 1) if o[1] > 1 else None; return
    if n == "GetTickCount": r = int(now)
    elif n == "LocalAlloc": r = alloc(arg(1))
    elif n == "LocalFree": spare.setdefault(sizes.pop(arg(0)), []).append(arg(0))
    elif n == "memcpy":
        dst, src, count = arg(0), arg(1), arg(2)
        if STORY in WIDE and count in (PITCH * 856, PITCH * 428):
            assert STORY not in ("widebounds", "widefilled", "widepitch"), "unsafe full-pitch copy"
            assert current is not gui and src - (PITCH * 864 if count == PITCH * 428 else 0) in Decoder.client.values()
            if count == PITCH * 428:
                assert Textures.bulk_copies[-1] == (dst - PITCH * 856, src - PITCH * 864, PITCH * 856)
            Textures.bulk_copies.append((dst, src, count))
            if STORY in ("widebulk", "widerow"): now += 1 if STORY == "widebulk" else 3
        elif STORY in ("widebulk", "widerow") and count == 748 and src in Decoder.client.values():
            # Warm-up alternates memcpy and inline VFP. Charge just the first
            # Y row of each memcpy picture, averaging 2 ms across both paths.
            now += 4
        uc.mem_write(dst, bytes(uc.mem_read(src, count)))
        if STORY == "bufabort" and count == 748 and src - 63 * PITCH in Decoder.client.values():
            # Let the next decoder callback run partway through the luma plane.
            assert current is not gui
            return pause("slow Y copy", now + 22)
        return
    elif n == "Sleep": return pause("Sleep", now + max(1, arg(0)))
    elif n == "CreateEventW": r = handle("event " + (wstr(arg(3)) if arg(3) else "")); events[r] = bool(arg(2))
    elif n == "CreateMutexW": r = handle("mutex " + (wstr(arg(2)) if arg(2) else "")); last_error = 183 if arg(2) and wstr(arg(2)) in owned else 0
    elif n == "ReleaseMutex": held.remove(files[arg(0)]); r = 1
    elif n == "EventModify":
        events[arg(0)] = arg(1) == 3; r = 1
        if files[arg(0)] == "event DIPOQUEUEEVENT": events[arg(0)] = False; Car.signal()
        if files[arg(0)] == "event UI_FUNCDB_SERVER_FUNCWAIT_07": Car.signalled = True
        if files[arg(0)] == "event EVHANDLER_EVNAME_7": Car.woken = True
    elif n == "WaitForSingleObject":
        e, ms = arg(0), arg(1)
        if files[e] == "mutex UI_FUNCDB_QUEUE_SYNC_FUNCTION_07" and Car.locked:
            def ours(): held.append(files[e]); return 0
            return pause("Wait", now + ms, lambda: not Car.locked, lambda: 258 if Car.locked else ours())
        if files[e][:5] == "mutex": held.append(files[e]); uc.reg_write(R[0], 0); return      # pause() sees to it that none is held in sleep

        def end():
            if events.get(e): events[e] = False; return 0
            return 258
        current.waits_for = files[e]
        return pause("Wait", NEVER if ms == 0xFFFFFFFF else now + ms, lambda: events.get(e), end)
    elif n in ("GetLocalTime", "GetSystemTime"): uc.mem_write(arg(0), struct.pack("<8H", 2026, 12, 6, 26, 12, 30, 15, 0))
    elif n == "GetLastError": r = last_error
    elif n == "SetLastError": last_error = arg(0)
    elif n == "GetDiskFreeSpaceExW": uc.mem_write(arg(1), struct.pack("<Q", free_mb << 20)); r = 1
    elif n == "GetModuleFileNameW": wput(arg(1), HOME + "app\\" + EXE); r = len(HOME) + 4 + len(EXE)
    elif n == "CreateFileMappingW": r = handle(wstr(arg(5))); last_error = 183 if files[r] in Car.shared else 0
    elif n == "MapViewOfFile": r = Car.shared[files[arg(0)]]
    elif n == "UnmapViewOfFile": assert arg(0) in Car.shared.values(); r = 1
    # files
    elif n == "CreateFileW":
        name, w, how = wstr(arg(0)), arg(1) & 0x40000000, arg(4)
        if w and "\\data\\fps-" in name:
            assert current is not gui and not held
            if STORY == "recorderror":
                uc.reg_write(R[0], 0xFFFFFFFF)
                return
        p = changes(name) if w else real(name)
        try:
            r = handle(open(p, "rb" if not w else "r+b" if how == 3 or how == 4 and os.path.exists(p) else "w+b"))
        except OSError: r, last_error = 0xFFFFFFFF, 2
    elif n == "ReadFile": d = files[arg(0)].read(arg(2)); uc.mem_write(arg(1), d); w32(arg(3), len(d)); r = 1
    elif n == "WriteFile": files[arg(0)].write(bytes(uc.mem_read(arg(1), arg(2)))); w32(arg(3), arg(2)); r = 1
    elif n == "SetFilePointer": files[arg(0)].seek(s32(arg(1)), arg(3)); r = files[arg(0)].tell()
    elif n == "GetFileSize":
        f = files[arg(0)]
        if f.writable(): f.flush()
        r = os.fstat(f.fileno()).st_size
    elif n == "FlushFileBuffers": files[arg(0)].flush(); r = 1
    elif n in ("CloseHandle", "CloseToolhelp32Snapshot", "FindClose"):
        f = files.pop(arg(0), None); r = 1
        if hasattr(f, "close"): f.close()
    elif n in ("DeleteFileW", "MoveFileW", "CreateDirectoryW"):
        p = changes(wstr(arg(0)))
        try: os.remove(p) if n[0] == "D" else os.mkdir(p) if n[0] == "C" else os.rename(p, changes(wstr(arg(1)))); r = 1
        except OSError: pass
    elif n == "GetFileAttributesW": p = real(wstr(arg(0))); r = 0xFFFFFFFF if not os.path.exists(p) else 0x10 if os.path.isdir(p) else 0x80
    elif n == "FindFirstFileW":
        d, _, pat = wstr(arg(0)).rpartition("\\")
        d = real(d); pat = pat.rstrip("*").lower()
        got = sorted(f for f in os.listdir(d) if f.lower().startswith(pat)) if os.path.isdir(d) else []
        if got: find_data(arg(1), d, got[0]); r = handle([d, got[1:]])
        else: r = 0xFFFFFFFF
    elif n == "FindNextFileW":
        d, rest = files[arg(0)]
        if rest: find_data(arg(1), d, rest.pop(0)); r = 1
    elif n == "wsprintfW":
        f, k, out, i = wstr(arg(1)), 2, "", 0
        while i < len(f):
            if f[i] != "%": out += f[i]; i += 1; continue
            j = i + 1
            while f[j] in "0123456789": j += 1
            out += wstr(arg(k)) if f[j] == "s" else ("%" + f[i + 1:j + 1]) % arg(k); k += 1; i = j + 1
        wput(arg(0), out); r = len(out)
    # programs and libraries
    elif n == "CreateThread": r = handle("thread"); born.append((arg(2), arg(3))); arg(5) and w32(arg(5), 0x500)
    elif n == "CeSetThreadPriority":
        assert files[arg(0)] == "thread"
        priorities.append(arg(1)); r = 1
    elif n == "AddVectoredExceptionHandler": r = 1
    elif n == "LoadLibraryW": r = handle(wstr(arg(0)))
    elif n == "GetProcAddressW":
        symbol = wstr(arg(1))
        assert symbol != "SendInput", "retired API must not even be queried"
        assert not symbol.startswith(("??0QMouseEvent@", "??1QMouseEvent@", "?sendEvent@QCoreApplication@",
                                      "?notifyInternal@QCoreApplication@", "?x@QQuickItem@")), symbol
        if symbol == "GetCursorPos":
            assert files[arg(0)].lower() == "coredll.dll"
        if symbol == "mouse_event":
            assert files[arg(0)].lower() == "coredll.dll"
            assert STORY in AB_CASES and current is gui and Car.phone(), "CE drag requires a live armed probe"
            ABInput.queries += 1
        r = 0 if STORY not in CLOCKS and symbol in ("GetCurrentThread", "GetThreadTimes") else stub(symbol)
        if symbol.startswith(("?currentThreadId@QThread@@", "?winId@QWindow@@")) or symbol in ProbeInput.qt:
            if STORY not in PROBE_CASES or symbol not in ProbeInput.qt: r = 0
            else: assert files[arg(0)].lower() == ProbeInput.qt[symbol]
        elif symbol in ProbeInput.path:
            assert files[arg(0)].lower() == "coredll.dll" and current is gui and Car.phone()
            assert STORY in PATH_CASES, "unrelated test resolved path APIs"
        elif symbol in ProbeInput.functions or symbol in ProbeInput.display or symbol == "GetCurrentThreadId":
            assert files[arg(0)].lower() == "coredll.dll"
        if symbol in ProbeInput.missing.get(STORY, ()): r = 0
        if symbol.startswith(("?installEventFilter@", "?type@QEvent@")):
            assert files[arg(0)].lower() == "qt5core.dll"
            if (STORY == "noeventtype" and symbol.startswith("?type@")) or (
                    STORY in ("nofilter", "probe_nofilter") and symbol.startswith("?installEventFilter@")):
                r = 0
        if STORY == "egl_shared_noquery" and symbol == "VirtualQuery": r = 0
        if EGL_MOCK and symbol in SYNC_FUNCTIONS:
            assert files[arg(0)].lower() == "libegl.dll"
            Share.exports.add(symbol)
            if STORY == "route_partial_sync" and symbol == "eglClientWaitSyncKHR": r = 0
        if STORY == "egl_shared_missing" and symbol == "eglCreateImageKHR": r = 0
    elif n == "GetCurrentThreadId":
        r = 0 if STORY == "probe_zero_id" else 0x456 if current is gui else 0x567
    elif n == "GetCursorPos": r = ABInput.get_cursor()
    elif n == "mouse_event": r = ABInput.mouse_event()
    elif n in ProbeInput.functions or n in ProbeInput.qt or n in ProbeInput.display or n in ProbeInput.path:
        r = ProbeInput.call(n)
    elif n == "GetCurrentThread":
        assert current is gui
        r = 1234
    elif n == "GetThreadTimes":
        assert current is gui and arg(0) == 1234
        Textures.cpu_reads += 1
        w32(arg(3), 0, 0)
        w32(arg(4), Textures.cpu_ticks, 0)
        r = int(STORY != "failedclock")
    elif n == "??_FIPI_ExternalInterface@@QAAXXZ": uc.mem_write(arg(0), b"\1" * 0x600); Car.interface = arg(0)
    elif n == "?GetInstance@IPI_ExternalInterface@@KAPAV1@XZ":
        r = 0 if STORY == "probe_ab_skip" else Car.interface
    elif n == "CreateToolhelp32Snapshot": r = handle([list(enumerate(running)), 0])
    elif n in ("Process32First", "Process32Next"):
        have, i = s = files[arg(0)]
        s[1] += 1
        if i < len(have): a = arg(1); assert u32(a) == 564, u32(a); r = 1; w32(a + 8, 0x100 + have[i][0]); wput(a + 36, have[i][1])
    # the unit's CarPlay program
    elif n == "OpenProcess": assert arg(2) == Car.ID; r = 0 if STORY == "closed" else handle("DiPO.exe"); last_error = 5
    elif n == "ReadProcessMemory":
        a, size = arg(1), arg(3)
        assert files[arg(0)] == "DiPO.exe"
        if (ABInput.button and a == Car.THREAD + 0x100 and size == 16 and
                STORY in ("probe_ab_empty", "probe_ab_read_fail", "probe_ab_bad_count", "probe_ab_busy")):
            r = ABInput.header(arg(2), arg(4))
        elif Car.status_unavailable and a == 0xC2ADC:
            Car.status_failures += 1
            w32(arg(4), 0)
        elif Car.lives and Car.LOW <= a and a + size <= Car.HIGH: uc.mem_write(arg(2), bytes(Car.mem[a:a + size])); w32(arg(4), size); r = 1
    elif n == "WriteProcessMemory":
        a, size = arg(1), arg(3); assert files[arg(0)] == "DiPO.exe"
        assert a >= 0xC0000, "it writes into the code: %x" % a
        if Car.lives and STORY != "refused": Car.mem[a:a + size] = uc.mem_read(arg(2), size); Car.written.append((a, size)); w32(arg(4), size); r = 1
    elif n == "?NotifyTouchEvent@IPI_DiPO@@SA?AW4IPI_RESULT@@EPAKK@Z":
        assert Car.interface, "IPILib without its object: the program would end here"
        Car.name_finger(arg(0), u32(arg(1)), arg(2))
        if (STORY == "probe_visit_nonzero" and len(Car.fingers) == 2) or STORY == "probe_ab_nonzero": r = 7
    # the decoder
    elif n == "OMX_FreeHandle": dec = Decoder; assert dec.comp == arg(0); assert not any(dec.buffers.values()); dec.freed += 1; dec.use = ""
    elif n == "OMX_GetHandle":
        assert cstr(arg(1)) == "OMX.RENESAS.VIDEO.DECODER.H264"
        dec = Decoder; assert not dec.use; dec.use = "used"
        c = dec.comp = alloc(0x80); dec.cb = arg(3); dec.state = 1; dec.inputs = []; dec.free_out = []; dec.buffers = {0: [], 1: []}
        dec.ports = {0: [0x60, 0, 0, 0, 4, 2, 0x80000] + [0] * 17, 1: [0x60, 0, 1, 1, 6, 4, 1 << 20] + [0] * 17}
        if STORY in POOLS: dec.ports[1][4:6] = [POOLS[STORY][0], 3]
        if STORY in EGL_CASES: dec.ports[1][4:6] = [3, 3]
        if STORY == "egl_direct_pool8": dec.ports[1][4:6] = [8, 3]
        if BUILD_DIRECT and STORY in ("reorder_start", "reorder_stall"):
            dec.ports[1][4:6] = [6, 3]  # isolate reorder recovery from optional pool expansion
        if STORY == "tightpool": dec.ports[1][5] = 5
        if STORY in ("widebulk", "widerow", "bulkcadence"): dec.ports[1][5] = 6
        for off, f in ((0x14, "omx.command"), (0x18, "omx.get"), (0x1C, "omx.set"), (0x38, "omx.allocate"), (0x3C, "omx.free"), (0x40, "omx.empty"), (0x44, "omx.fill")): w32(c + off, stub(f))
        w32(arg(0), c)
    elif n in ("omx.get", "omx.set") and arg(1) == 0x7F004000: r = decoder_reorder(n, arg(2))
    elif n == "omx.command" and STORY in ("reorder_start", "reorder_start_expanded") and arg(2) == 3 and not dec.freed: r = 0x80001005
    elif n == "omx.command": omx_state(dec, arg(2)) if arg(2) != 2 or dec.state == 3 else setattr(dec, "want_idle", True)
    elif n in ("omx.get", "omx.set"):
        what, a = arg(1), arg(2)
        if what == 0x01000004: w32(a + 8, 2, 0)
        elif what == 0x02000001:
            p = dec.ports[u32(a + 8)]
            if n == "omx.get": w32(a, *p)
            elif p[2] and STORY in EGL_CASES and u32(a + 16) in (5, 6) and u32(a + 16) != p[4]:
                want = u32(a + 16)
                assert dec.state == 1 and not dec.buffers[1]
                assert want == (5 if STORY == "noswapsignal" else POOL_TARGET), "unexpected pool expansion"
                dec.pool_requests.append((dec.freed, want))
                if want == 6 and STORY in ("egl_direct_reject", "route_no_pool"): r = 0x80001005
                elif want == 6 and STORY == "egl_direct_clamp": p[4] = 5
                else: p[4] = want
            elif p[2] and STORY in POOLS and u32(a + 16) == POOL_TARGET:
                # Negotiation may only change the count, while still loaded.
                proposed = list(struct.unpack("<24I", uc.mem_read(a, 96)))
                assert dec.state == 1 and not any(dec.buffers.values())
                assert proposed[:4] + proposed[5:] == p[:4] + p[5:] and p[12:16] == [752, 864, 768, 864]
                dec.pool_requests.append((dec.freed, proposed[4]))
                if STORY == "bufreject": r = 0x80001005
                elif STORY not in ("bufignore", "bufretest", "bufquiet", "bufabort"):
                    p[4] = 4 if STORY == "bufclamp" else POOL_TARGET
                    if STORY == "bufinvalid": p[14] = 704  # unusable changed layout
            else:
                p[:] = struct.unpack("<24I", uc.mem_read(a, 96))
                if p[2] and STORY in POOLS: assert p[4:6] == [POOLS[STORY][0], 3]
                if p[2] and STORY == "widepitch": p[14] = PITCH
                if p[2]: p[6] = p[14] * p[15] * 3 // 2
    elif n == "omx.allocate":
        port = arg(2)
        assert len(dec.buffers[port]) < dec.ports[port][4] and arg(4) == dec.ports[port][6]
        if STORY == "bufalloc" and port == 1 and len(dec.buffers[1]) == 4:
            dec.allocation_failed = True
            w32(arg(1), 0)
            r = 0x80001000
        else:
            b = alloc(0x4C); w32(b, 0x4C, 0, alloc(arg(4)), arg(4)); w32(arg(1), b); dec.buffers[port].append(b)
            if all(len(dec.buffers[i]) == dec.ports[i][4] for i in (0, 1)):
                dec.allocated_pools.append(len(dec.buffers[1]))
                omx_state(dec, 2)
    elif n == "omx.free":
        assert dec.state == 1
        if EGL_MOCK: Share.before_free()
        b = arg(2)
        if arg(1): dec.recycle(b)
        dec.buffers[arg(1)].remove(b)
        for x in (u32(b + 8), b): spare.setdefault(sizes.pop(x), []).append(x)
    elif n == "omx.fill":
        b = arg(1)
        assert b in dec.buffers[1] and b not in dec.free_out, "duplicate or closed output buffer"
        assert current is not gui, "decoder refill on the render thread"
        dec.recycle(b)
        dec.free_out.append(b)
    elif n == "omx.empty": b = arg(1); assert dec.state == 3; dec.inputs.append((bytes(uc.mem_read(u32(b + 8), u32(b + 0x10))), b)); assert u32(b + 0x40) == 0x10
    # Qt
    elif n == "?fromWCharArray@QString@@SA?AV1@PBGH@Z": t = wstr(arg(1), arg(2)); a = alloc(2 * len(t) + 2); wput(a, t); w32(arg(0), a); r = arg(0)
    elif n.startswith("?utf16@"): r = u32(arg(0))
    elif n.startswith("?fromLocalFile"): w32(arg(0), u32(arg(1))); r = arg(0)
    elif n.startswith("??0QGuiApplication@") and STORY in AB_CASES:
        PictureSignal.application = r = arg(0)
    elif n.startswith("?setSource"):
        PictureSignal.view = arg(0)
        props["source"] = wstr(u32(arg(1)))
        for key in FPS_PROPS: props[key] = -2 if key == "videoFps" else -1
        # The shell skips unchanged values, including zero A/B counters.
        props.update(QML_DEFAULTS)
    elif n == "??0QVariant@@QAA@H@Z": w32(arg(0), arg(1)); r = arg(0)
    elif n == "??0QVariant@@QAA@ABVQString@@@Z": w32(arg(0), u32(arg(1))); r = arg(0)
    # the unit's network framework
    elif n.startswith("?GetInstance@QVICIF"): r = 0x7000F100
    elif n.startswith("?setProperty"):
        key, value = cstr(arg(1)), i32(arg(2))
        if key == "displayWord":
            index, reading = divmod(value, 1 << 20)
            assert 1 <= index <= len(ProbeInput.words)
            ProbeInput.words[index - 1] = reading
        props[key] = value
        if STORY in AB_CASES and key in ABInput.track and props.get("testState") == 2:
            ABInput.track[key].append((now, value))
        if key in FPS_KEYS: fps_writes.append((now, key, value))
        r = key not in FPS_KEYS or key in FPS_PROPS   # setProperty returns false for dynamic properties
        if STORY == "recordnostart" and key == "testElapsed": r = 0
    elif n.startswith("?rootObject"): r = 0x7000F000
    elif n.startswith("?connect@"):
        signal = cstr(arg(2))[1:]
        connected = not ((STORY == "noswapsignal" and signal == "frameSwapped()") or
                         (STORY == "route_nosyncsignal" and signal == "beforeSynchronizing()") or
                         (STORY == "probe_visit_no_after" and signal == "afterSynchronizing()"))
        if connected: links[signal] = (arg(3), cstr(arg(4))[1:], arg(5))
        w32(arg(0), int(connected)); r = arg(0)
    elif n.startswith("?startTimer"): timers[len(timers) + 1] = [arg(1), now + arg(1), arg(0)]; r = len(timers)
    elif n.startswith("?killTimer"): timers[arg(1)][1] = NEVER
    elif n.startswith("?timerId"): r = u32(arg(0))
    elif n.startswith("?installEventFilter@"): PictureSignal.filters[arg(0)] = arg(1)
    elif n.startswith("?type@QEvent@"): r = u32(arg(0))
    elif n.startswith("?update@"):
        updates += 1
        PictureSignal.requests += 1
        now += PictureSignal.update_ms
    elif n.startswith("?activate@"): PictureSignal.post()
    elif n.startswith("?exec@"): return pause("exec", NEVER)
    elif n == "?getWidgetAttribute@QIVIBuiltInSystemUI@@QBA?AUSystemUI_LayoutInfo@@XZ": w32(arg(1), *layout); r = arg(1)
    elif n == "?requestFullScreenView@QIVIBuiltInSystemUI@@QBAXXZ":
        assert current is gui, "SysUI must be called on the GUI thread"
        full_requests.append(dict(time=now, status=Car.get(0xC2ADC), layout=layout[-1],
                                  phone=Car.phone(), stream=Car.stream, decoded=Decoder.made))
    elif n.startswith("?requestGetStartUp"): w32(arg(1), 0, 0, 0, 0); r = arg(1)
    elif n.startswith("?registerApp"): tiles.append(wstr(u32(arg(1))))
    elif n.startswith("??0"): r = arg(0)
    # OpenGL ES
    elif n == "glGetString":
        assert arg(0) == 0x1F03 and current is gui and in_call
        Textures.extension_queries += 1
        if Textures.extensions:
            if not Textures.extension_ptr:
                Textures.extension_ptr = alloc(len(Textures.extensions) + 1)
                uc.mem_write(Textures.extension_ptr, Textures.extensions + b"\0")
            r = Textures.extension_ptr
    elif n == "eglGetCurrentDisplay": r = 0  # Some systems have no EGL display available to the probe.
    elif n in ("glGetShaderiv", "glGetProgramiv"): w32(arg(2), 1)
    elif n == "glGetIntegerv":
        values = {0x0BA2: (0, 0, 768, 1024), 0x0CF5: (Textures.alignment,), 0x84E0: (0x84C0 + Textures.active,),
                  0x8069: (Textures.bound[Textures.active],)}
        if arg(0) in (0x0CF2, 0x0CF3, 0x0CF4):
            assert arg(0) in Textures.unpack, "queried an unsupported unpack parameter"
            values[arg(0)] = (Textures.unpack[arg(0)],)
        w32(arg(1), *values.get(arg(0), (7,)))
    elif n == "glGetVertexAttribiv": w32(arg(2), 0)
    elif n in ("glCreateShader", "glCreateProgram"):
        r = Textures.next_shader
        Textures.next_shader += 1
        if n == "glCreateProgram": Textures.programs[r] = ""
    elif n == "glShaderSource":
        assert arg(1) == 1 and not arg(3)
        Textures.shaders[arg(0)] = "".join(cstr(u32(arg(2))).split())
    elif n == "glAttachShader": Textures.programs[arg(0)] += Textures.shaders[arg(1)]
    elif n == "glUseProgram": Textures.program = arg(0)
    elif n == "glGenTextures":
        assert Textures.next_id < 15, "unexpected third texture pair"
        w32(arg(1), *range(Textures.next_id, Textures.next_id + arg(0)))
        Textures.next_id += arg(0)
    elif n == "glActiveTexture": Textures.active = arg(0) - 0x84C0
    elif n == "glBindTexture": Textures.bound[Textures.active] = arg(1)
    elif n == "glPixelStorei":
        if arg(0) == 0x0CF5: Textures.alignment = arg(1)
        else:
            assert arg(0) in Textures.unpack, "set an unsupported unpack parameter"
            Textures.unpack[arg(0)] = arg(1)
    elif n == "glTexImage2D": Textures.upload(True)
    elif n == "glTexSubImage2D": Textures.upload(False)
    elif n == "glGetError": r, Textures.error = Textures.error, 0
    elif n.startswith("?setSamples@"): props["samples"] = arg(1)
    elif n == "glUniform3fv": drawn["hole"] = struct.unpack("<3f", uc.mem_read(arg(2), 12))
    elif n == "glUniform2fv": drawn["part"] = struct.unpack("<2f", uc.mem_read(arg(2), 8))
    elif n == "glViewport": drawn["last"] = tuple(arg(i) for i in range(4))
    elif n == "glVertexAttribPointer":
        assert (arg(0), arg(1), arg(2), arg(4)) == (0, 2, 0x1406, 0)   # tightly packed GL_FLOAT xy
        drawn["vertex_ptr"] = arg(5)
    elif n == "glDrawArrays":
        assert arg(0) == 5 and arg(1) == 0 and arg(2) in (4, 6, 12)   # GL_TRIANGLE_STRIP
        drawn["vertices"] = struct.unpack("<%df" % (2 * arg(2)), uc.mem_read(drawn["vertex_ptr"], 8 * arg(2)))
        Textures.draw()
        drawn["at"] = drawn["last"]; drawn["n"] = drawn.get("n", 0) + 1; drawn["when"] = now; out_at is not None and late.append(now - out_at); out_at = None
    uc.reg_write(R[0], int(r) & 0xFFFFFFFF)


# ---- the unit's CarPlay program DiPO.exe, the menu, the player, and an iPhone ----
def bits(*parts): return "".join(format(v, "0%db" % n) for v, n in parts)
def ue(v): return "0" * (len(bin(v + 1)) - 3) + bin(v + 1)[2:]


def settings(w, h):
    """H.264's settings (SPS, PPS) for this size, as an iPhone made them"""
    mw, mh = (w + 15) // 16, (h + 15) // 16
    b = bits((100, 8), (0, 8), (31, 8)) + ue(0) + ue(1) + ue(0) + ue(0) + "00" + ue(0) + ue(2) + ue(4) + "0" + ue(mw - 1) + ue(mh - 1) + "11" + "1" + ue(0) + ue((mw * 16 - w) // 2) + ue(0) + ue((mh * 16 - h) // 2) + "0" + "1"
    b += "0" * (-len(b) % 8)
    raw = bytes(int(b[i:i + 8], 2) for i in range(0, len(b), 8))
    return [b"\x27" + re.sub(b"\0\0(?=[\0-\3])", b"\0\0\3", raw), b"\x28\xee\x3c\x80"]


class Car:
    paused = False
    status_unavailable, status_failures = False, 0
    LOW, HIGH, ID, RING = 0x10000, 0x300000, 0x102, 0x70800
    CLIENT, SCREEN, INPUT, THREAD, LIST, TOLD = 0x200000, 0x201000, 0x202000, 0x203000, 0x204000, 0x205000
    UNIT, OURS = (748, 480, 134, 86, 8, 60), (748, 856, 134, 153, 8, 60)
    mem, lives, written, says, asked_menu, asked_phone, fingers, sent, lost = bytearray(HIGH), True, [], [], [], [], [], [], 0
    signalled, woken, locked, waits, todo, busy, slow = False, False, False, False, [], 0, 0
    answers, plays, phone_sends, stream, size, touches = True, True, True, False, None, []
    interface, event_set, player, played = 0, False, "none", 0      # player: "waits" for the ring's event, "reads", "failed", "none"
    shared = {"UI_FUNCDB_SHAREDINFO_MEMORY": SHARED, "UI_FUNCDB_QUEUE_FUNCTION_07": SHARED + 0x8000, "DIPOQUEUEMEM": SHARED + 0x20000}
    LISTED, QUEUE, DATA = SHARED + 4, SHARED + 0x8000, SHARED + 0x20000

    def get(a): return struct.unpack_from("<I", Car.mem, a)[0]
    def put(a, *v): struct.pack_into("<%dI" % len(v), Car.mem, a, *v)

    def begin():
        c, total = Car, 0x811C9DC5
        for i in range(0x1A000 // 4 - 1): total = total * 0x01000193 & 0xFFFFFFFF                      # its code is zeros here, and a last word that makes the sum right
        c.put(0x38000 - 4, total ^ (0x4971FD1F * pow(0x01000193, -1, 1 << 32) & 0xFFFFFFFF) if STORY != "other" else 1)
        c.put(0xC2ADC, 6); c.put(0xD038C, c.CLIENT); c.put(0xD0390, 1); c.put(0xD03A8, c.SCREEN, c.INPUT); c.mem[0xD03BC] = 1
        c.put(c.CLIENT + 0x2C, 0); c.put(c.CLIENT + 0x3C, c.CLIENT + 0x100); c.put(c.CLIENT + 0x160, *c.UNIT); c.put(c.INPUT + 0xC, 10, 424, 748, 480)
        c.locked, c.waits, c.todo = False, False, []; c.hum()
        w32(c.LISTED + 0x80, 9)
        for i in range(9): wput(c.LISTED + 0x88 + 128 * i, "DIPO" if i == 7 else "PROGRAM%d" % i); wput(c.LISTED + 0x1488 + 128 * i, "EVHANDLER_EVNAME_%d" % i); w32(c.LISTED + 0x2888 + 4 * i, c.ID if i == 7 else 0x200 + i)
        w32(c.QUEUE, 0x10410, 0x10400, 12, 12, 0)                   # as the last call left it
        w32(c.DATA, 0x11435612, 0x70700, 0x70700, 0, 2)             # so that the first pictures go over its end

    def connect():
        """the first iPhone is told what the settings say; that is noted down (_SetupAirPlay), and all that follow are told what is noted"""
        c = Car
        if not c.get(c.CLIENT + 0x2C): w, h, wm, hm, _, rate = struct.unpack_from("<6I", c.mem, c.CLIENT + 0x160); c.put(c.TOLD + 0xC, 8, rate, 0, w, h, wm, hm); c.put(c.CLIENT + 0x2C, c.TOLD)
        c.size = struct.unpack_from("<2I", c.mem, c.TOLD + 0x18); c.put(0xD0390, 2)
        soon_done.append((now + 300, lambda: c.put(0xD0390, 4)))
    def unplug(): Car.put(0xD0390, 1); Car.put(Car.SCREEN + 0x1C, 0); Car.stop()
    def phone(): return Car.get(0xD0390) in (3, 4)

    def round():
        """DiPO.exe's one thread for calls and events (UI_FunctionDBServer::DoAction, NEventHandler::EventWaitLoop). After a call it waits for the
        caller's second signal, without a limit, and does nothing else"""
        c, q = Car, Car.QUEUE
        if now < c.busy or c.locked or not c.answers: return
        if c.waits:
            if not c.signalled: return
            c.signalled = c.waits = False; c.woken = True
        if not c.woken: return
        if u32(q + 16):
            assert u32(q + 16) == 1 and (u32(q + 8), u32(q + 12), u32(q + 20)) == (8, 0, 0), "another function: %s" % [u32(q + 4 * i) for i in range(7)]
            v = u32(q + 24); c.says.append(v); slow, c.slow = c.slow, 0
            c.todo += [lambda: setattr(c, "busy", now + slow), lambda: c.said(v)]; w32(q + 8, 0, 0); w32(q + 16, 4)
            c.locked = True; soon_done.append((now + 2, c.answered)); return
        c.woken = False
        while c.todo and now >= c.busy: c.todo.pop(0)()
        c.woken = bool(c.todo)

    def hum(): Car.woken = True; soon_done.append((now + 700, Car.hum))      # there is always something else for it
    def answered(): Car.signalled = Car.locked = False; Car.waits = True
    def event(what): Car.todo.append(what); Car.woken = True
    def menu(v): Car.waits = False; Car.event(lambda: Car.said(v))      # the menu's own call, with both signals

    def said(v):
        """notifyApplicationScreenStatus"""
        c, before = Car, Car.get(0xC2ADC)
        if v != before:
            owner, popup = c.get(c.SCREEN + 0x1C), c.get(c.SCREEN + 0x58) == 3 and v == 5
            if popup: pass
            elif v in (2, 4, 6): c.car_takes(0)
            elif v in (0, 1): c.car_takes(2)
            elif v == 3 and owner != 3: c.mem[0xD03B9] = 1
            if not popup: c.put(c.SCREEN + 0x58, v)
            c.put(0xC2ADC, v)
        if not c.phone(): return
        c.put(c.INPUT + 0x38, int(v == 3))
        if v == 3 and not c.get(c.INPUT + 8): c.put(c.INPUT + 8, c.THREAD); c.mem[c.THREAD + 0xF0:c.THREAD + 0x100] = c.mem[c.INPUT + 0xC:c.INPUT + 0x1C]; c.put(c.THREAD + 0x108, c.LIST, c.LIST, c.LIST + 2000)
        if c.mem[0xD03B9]:
            c.mem[0xD03B9] = 0
            if not c.mem[0xD03BC] and c.get(0xD0398) == 0: c.asked_phone.append(now); soon_done.append((now + 300, lambda: c.event(c.phone_takes)))
        if v != 3 or not c.mem[0xD03ED]: c.mem[0xD03BC] = 0

    def car_takes(owner): Car.put(Car.SCREEN + 0x1C, owner); Car.stop()

    def phone_takes():
        """notifyModesChanged: the phone has the screen"""
        c = Car
        if not c.phone(): return
        if c.get(c.SCREEN + 0x1C) in (0, 1): c.asked_menu.append(True); c.put(c.SCREEN + 0x1C, 3)      # the menu would switch to the unit's own CarPlay view
        if not c.phone_sends or c.stream: return
        c.stream, c.mem[0xD03ED], c.player = True, 1, "waits"
        assert not u32(c.DATA + 20), "the player would end at once: the last one's stop is still set"
        sent = [0]
        first_at = now + 200

        def picture():
            if not c.stream: return
            if c.paused: soon_done.append((now + 20, picture)); return   # static display, still connected
            n = sent[0]; sent[0] += 1
            units = (settings(*c.size) if not n else []) + [(b"\x21" if n else b"\x25") + bytes([1 + (len(c.sent) * 7 + i) % 255 for i in range(200)]) * (n % 7 * 9 + 1 if n else 150) + b"\7" * (n % 4)]
            records = []
            if STORY == "input28" and n and n % 4 == 0:
                # Seven extra SPS/PPS-only records per second must not inflate the input counter.
                records.extend((struct.pack("<Q", 0), b"".join(struct.pack(">I", len(u)) + u for u in settings(*c.size))))
            wait = c.write(*records, struct.pack("<Q", 0), b"".join(struct.pack(">I", len(u)) + u for u in units))      # each with its length in front
            if not wait: c.sent.append(b"".join(b"\0\0\0\1" + u for u in units))
            if STORY == "route_burst" and not n and not wait:
                Decoder.ready = now + 95
                for i in range(72):
                    route_packet(i)
            rate = 28 if STORY in ("input28", "route_input28") else (c.get(c.TOLD + 0x10) or 60)
            due = now + (wait or 1000 / rate)
            # The phone runs independently of the simulated upload stalls.
            # In the control case a slower source must not trigger a retest.
            if not wait and STORY in ("bufretest", "bufquiet"):
                due = first_at + sent[0] * 1000 / (60 if STORY == "bufretest" else 30)
            soon_done.append((due, picture))
        soon_done.append((first_at, picture))

    def stop():
        c = Car
        if c.stream and c.player == "waits": w32(c.DATA + 20, 1); c.signal(); soon_done.append((now + 40, c.stopped))
        c.stream = False; c.mem[0xD03ED] = 0
    def stopped(): assert Car.player == "none" and not u32(Car.DATA + 20), "the player waits for its end for ever"

    def signal():
        """the ring's event: one of those who wait is woken, the most urgent one, and that is not the player"""
        mine = [t for t in threads if t.waits_for == "event DIPOQUEUEEVENT" and t.on]
        if mine: next(events.__setitem__(e, True) for e, f in files.items() if f == "event DIPOQUEUEEVENT")
        elif Car.player == "waits": Car.player = "reads"; soon_done.append((now + 1, Car.play))
        else: Car.event_set = True

    def play():
        """as DipoSourceFilter.dll reads the ring, and the unit's decoder what it gets"""
        c, h = Car, Car.DATA
        assert not [x for x in held if "DIPOQUEUE" in x]
        if not u32(h + 12):
            if u32(h + 20): w32(h + 20, 0); c.player = "none"; return
            c.player = "waits"
            if c.event_set: c.event_set = False; c.signal()
            return
        if not c.plays: return
        got, two = u32(h + 8), []
        for _ in range(2):
            got %= c.RING; n = u32(h + 24 + got); got += 4
            two.append(bytes(uc.mem_read(h + 24 + (got + i) % c.RING, 1)[0] for i in range(min(n, 40)))); got += n + 3 & ~3
            if got > c.RING: got -= c.RING
            w32(h + 12, u32(h + 12) - 4 - (n + 3 & ~3))
        assert len(two[0]) == 8 and len(two[1]) > 8, "half a pair for the player: %s" % two
        w32(h + 8, got); c.played += 1
        if two[1][4] == 0x27 and two[1][4:4 + len(settings(748, 480)[0])] != settings(748, 480)[0]: c.player = "failed"; return
        c.play()

    def write(*records):
        """as DipoClient.dll writes the ring"""
        c, h = Car, Car.DATA
        need = sum(4 + (len(r) + 3 & ~3) for r in records)
        assert not [x for x in held if "DIPOQUEUE" in x]
        if c.RING - u32(h + 12) < need: c.lost += 1; return 500
        for r in records:
            at = u32(h + 4)
            if at == c.RING: at = 0
            w32(h + 24 + at, len(r)); at += 4; w32(h + 4, at)
            pad, part = -len(r) % 4, c.RING - at
            w32(h + 12, u32(h + 12) + 4 + len(r) + pad)
            uc.mem_write(h + 24 + at, r[:part]); uc.mem_write(h + 24, r[part:])
            w32(h + 4, at + len(r) + pad if len(r) <= part else len(r) + pad - part)
        c.signal()
        return 0

    def touch(finger, *points, final=True):
        """Queue contact points 10 ms apart. A probe can also feed one event at a time."""
        c, t = Car, Car.THREAD

        def one(x, y, down):
            ax, ay, w, h = struct.unpack_from("<4I", c.mem, t + 0xF0)
            if not (ax <= x <= ax + w and ay <= y <= ay + h): x, y, down = ax, ay, 0
            if c.get(t + 0x100) == finger:
                c.touches.append((down, x - ax, y - ay))
                if not down: c.put(t + 0x100, 0)
            else: end = c.get(t + 0x10C); c.put(end, finger, int(now) & 0xFFFF, down, x, y); c.put(t + 0x10C, end + 20)
            first, end = c.get(t + 0x108), c.get(t + 0x10C)
            if end - first > 1200: c.mem[first:end - 20] = c.mem[first + 20:end]; c.put(t + 0x10C, end - 20)      # it keeps the last 60
        for i, (x, y) in enumerate(points):
            down = int(not final or i < len(points) - 1)
            soon_done.append((now + 10 * i, lambda x=x, y=y, d=down: one(x, y, d)))

    def name_finger(n, finger, since):
        c, t = Car, Car.THREAD
        assert n == 1 and c.get(c.INPUT + 0x38), "touches are not wanted"
        c.fingers.append(finger); ax, ay = struct.unpack_from("<2I", c.mem, c.INPUT + 0xC)
        if not c.get(t + 0x100): c.put(t + 0x100, finger)
        for at in range(c.get(t + 0x108), c.get(t + 0x10C), 20):
            f, when, down, x, y = struct.unpack_from("<5I", c.mem, at)
            if f == finger and when >= since:
                c.touches.append((down, x - ax, y - ay))
                if not down: c.put(t + 0x100, 0)
        c.put(t + 0x10C, c.get(t + 0x108))


uc.hook_add(UC_HOOK_CODE, on_call, begin=STUBS, end=STUBS + 0xEFFF)


def decode(d_):
    global out_at
    while d_.state == 3 and d_.inputs and d_.free_out and now >= d_.ready:
        d_.ready = now + d_.delay
        d, b = d_.inputs.pop(0)
        d_.given.append(d)
        pending.append((u32(d_.cb + 4), (d_.comp, 0, b)))
        if d_.deaf or (STORY == "bufstall" and not d_.freed): continue
        out, p = d_.free_out.pop(0), d_.ports[1]
        assert out not in d_.client
        d_.client[out] = u32(out + 8)
        row = bytes([d_.made % 251]) * p[14] if STORY == "egl_direct_flat" else bytes((7 * i + d_.made) % 251 for i in range(p[14]))
        if EGL_MOCK and BUILD_DIRECT and p[15] == 864:
            row = Share.decoded(d_.client[out], row)
        if STORY in DIRECT + WIDE and p[15] == 864:
            assert p[14:16] == [PITCH, 864] and p[6] == len(padded_picture)
            uc.mem_write(u32(out + 8), padded_picture)
        else:
            for i in range(0, p[14] * p[13], p[14] * 100): uc.mem_write(u32(out + 8) + i, b"\x51" * 8)
            uc.mem_write(u32(out + 8) + p[14] * p[15], b"\xC0" * 8)
        for at in (0, p[14] * p[15]): uc.mem_write(u32(out + 8) + at + p[14] * 3, row)
        Textures.decoded_at[d_.made % 251] = now
        # nAllocLen is absent on some headers. Use the known allocation size
        # only for packed copies. Never expose these buffers to direct upload.
        filled = p[14] * p[15] * 3 // 2
        if STORY not in DIRECT + NATIVE or STORY == "unreported" or (STORY == "shorttrial" and d_.made >= 24):
            w32(out + 12, 0)
        if STORY in ("widebounds", "widefilled"):
            filled = PITCH * (864 + 428) - 1    # visible chroma fits, final byte of padding does not
            if STORY == "widebounds": w32(out + 12, filled)
        # Start with short rows. A direct-only build must wait for a valid
        # picture; a non-direct build can present via GL before switching.
        if STORY == "egl_shared_short" or (STORY == "route_automatic" and d_.made < 8):
            filled = PITCH * (864 + 428) - 1
        if STORY == "egl_direct_short": filled = PITCH * (864 + 428) - 1
        if STORY == "egl_direct_alloc_short":
            filled = PITCH * (864 + 428)
            w32(out + 12, PITCH * 1296 - 1)
        if STORY == "egl_direct_visible": filled = PITCH * (864 + 428)
        if STORY == "route_mixed" and d_.made % 4 == 2: filled = PITCH * (864 + 428) - 1
        w32(out + 0x10, filled); w32(out + 0x38, u32(b + 0x38), u32(b + 0x3C)); w32(out + 0x40, 0x10); d_.made += 1
        if STORY == "route_bad_clock" and props.get("testState") == 2 and d_.made % 5 == 0:
            w32(out + 0x38, 0x12345678, 0x87654321)
        pending.append((u32(d_.cb + 8), (d_.comp, 0, out))); out_at = now


# ---- Qt's side of the signals: the slot is found by name in the program's hand-written meta-object, as Qt does it ----
SCRATCH = alloc(256)


def emit(signal, *values):
    receiver, slot, _how = links[signal]
    meta = call(u32(u32(receiver)), receiver)
    strings, data = u32(meta + 4), u32(meta + 8)
    text = lambda i: bytes(uc.mem_read(strings + 16 * i + i32(strings + 16 * i + 12), i32(strings + 16 * i + 4))).decode()
    ids = {text(u32(data + 4 * (u32(data + 20) + 5 * i))) + "()": i for i in range(u32(data + 16))}
    w32(SCRATCH, 0, *[SCRATCH + 64 + 4 * i for i in range(len(values))])
    if values: w32(SCRATCH + 64, *values)
    call(u32(meta + 12), receiver, 0, ids[slot], SCRATCH)
    if signal == "afterRendering()":
        assert (Textures.active, Textures.bound, Textures.alignment) == (1, [7, 8], 8), "Qt's texture state changed"
        assert Textures.unpack == Textures.qt_unpack, ("Qt's unpack state changed", Textures.unpack)
        assert Textures.reading is None, "partial direct upload"
        if EGL_MOCK: assert (Share.frame, Share.pack) == (0, 8), "Qt FBO/readback state changed"


def advance(ms):
    """lets the unit run for this long"""
    global now, updates
    end = now + ms
    while True:
        decode(Decoder)
        Car.round()
        for x in sorted((x for x in soon_done if x[0] <= now), key=lambda x: x[0]): soon_done.remove(x); x[1]()
        while pending: fn, a = pending.pop(0); threads.append(Thread(fn, a, "callback"))
        while born: fn, a = born.pop(0); threads.append(Thread(fn, (a,), "thread at %x" % fn))
        ran = False
        for t in list(threads):
            if t in threads and (t.wake <= now or (t.on and t.on())):
                then, t.on, t.then = t.then, None, None
                run(t, then() if then else None); ran = True
        for i, t in list(timers.items()):
            if t[1] <= now: t[1] = now + t[0]; w32(SCRATCH + 128, i); call(u32(u32(t[2]) + 24), t[2], SCRATCH + 128)
        PictureSignal.deliver()
        if updates and now >= Textures.next_render:
            render_start = now
            updates = 0
            if "beforeSynchronizing()" in links:
                emit("beforeSynchronizing()")
            sync, draw = PictureSignal.split_costs.pop(0) if PictureSignal.split_costs else (0, PictureSignal.render_ms)
            now += sync
            if "afterSynchronizing()" in links:
                emit("afterSynchronizing()")
            now += draw
            emit("afterRendering()")
            if "frameSwapped()" in links and (STORY != "missingswaps" or len(fresh_frames()) % 2 == 0):
                emit("frameSwapped()")
            if STORY == "renderthrottle": Textures.next_render = now + 33
            if Textures.rate: Textures.next_render = now + 1000 / Textures.rate
            # A slow render can itself span the next input and worker tick.
            # Yield to the test at its deadline even if another frame is ready.
            if now > render_start and now >= end: return
        if ran and any(t.wake <= now or (t.on and t.on()) for t in threads) or born or pending: continue
        if now >= end: return
        soon = [end] + [t.wake for t in threads if t.wake > now] + [t[1] for t in timers.values() if t[1] > now] + [x[0] for x in soon_done]
        soon += [Decoder.ready] * (Decoder.ready > now)
        if PictureSignal.due is not None and PictureSignal.due > now: soon.append(PictureSignal.due)
        if Textures.rate and updates and Textures.next_render > now: soon.append(Textures.next_render)
        now = max(now + .01, min(soon))


def until(what, ms=20000):
    end = now + ms
    while now < end and not what(): advance(50)
    return bool(what())


def place(state):
    global layout
    layout = {2: (0, 0, 0, 0, 0, 0, 2), 3: (8, 320, 748, 576, 8, 499, 3), 4: (10, 56, 748, 856, 10, 56, 4)}[state]
    emit("notifyWillSetWidgetState()"); advance(100); emit("notifyDidSetWidgetState()")


def the_log():
    d = real(HOME + "data\\out")
    return "".join(open(os.path.join(d, f), encoding="latin-1", newline="").read() for f in sorted(os.listdir(d)) if re.match(r"view-\d+\.log", f))


fails = []


def check(what, ok, detail=""):
    print(("ok    " if ok else "FAILED") + " " + what + ("" if ok else "   " + str(detail)))
    if not ok: fails.append(what)


def start(before=lambda: None):
    global gui, layout
    os.makedirs(real("\\HDD7\\Qt"));
    for old in ("SD2#APL#DiPO.exe", "programs.txt", "copy-0001.log"): put(HOME + "data\\out\\" + old, b"old")
    layout = (8, 320, 748, 576, 8, 499, 3)
    cmd = alloc(256); wput(cmd, '0x00000004 %s "" "" 0:3:1:0:0x0a:2' % APP_ID)
    Car.begin(); before()
    gui = Thread(base + entry, (1, 0, cmd), "first thread")
    check(EXE + " starts", run(gui) == "exec")
    advance(3500)


press = lambda what, value: emit("command(int,int)", what, value)
now_is = lambda *names: tuple(props.get(n) for n in names)
place_of = lambda x, y, w, h: (x, 1024 - y - h, w, h)              # OpenGL counts from the bottom
picture_size = lambda: struct.unpack_from("<6I", Car.mem, Car.CLIENT + 0x160)
told = lambda: struct.unpack_from("<4I", Car.mem, Car.TOLD + 0x18)      # what each further iPhone gets


def connected(first_size=True):
    """full view, and an iPhone connected; first_size False: before the app was started"""
    start(before=(lambda: None) if first_size else Car.connect); place(4); advance(900)
    if first_size: check("the size is set", now_is("car", "size") == (1, 2) and picture_size() == Car.OURS, (props, picture_size())); Car.connect(); advance(1200)


def live(where=(10, 56, 748, 856), expect_picture=True):
    drawn.pop("at", None); press(2, 1); advance(250)
    check("the page says that it asks", props["live"] == 1, props)
    if not expect_picture:
        check("input can be diagnosed even when no picture is eligible",
              until(lambda: Decoder.made >= 12, 5000) and "at" not in drawn, (drawn, props))
        return
    check("the picture comes, in its place", until(lambda: "at" in drawn, 5000) and drawn["at"] == place_of(*where) and now_is("live", "pictureWidth", "pictureHeight") == (2, where[2], where[3]), (drawn, props))


def check_textures(height, width=748):
    expected = {11: (width, height), 12: (width // 2, height // 2), 13: (width, height), 14: (width // 2, height // 2)}
    sizes = {tex: data[:2] for tex, data in Textures.images.items()}
    check("both texture pairs match the %d-row image" % height, sizes == expected, sizes)


def check_strip(where, cutout):
    vertices = drawn.get("vertices", ())
    if cutout:
        x, y = 1 - 2 * 288 / 748, 1 - 2 * 48 / 856
        expected = (-1, 1, x, 1, -1, -1, x, y, 1, -1, 1, y)
    else:
        expected = (-1, -1, 1, -1, -1, 1, 1, 1)
    check(where + (" leaves exactly 288x48 pixels at top right" if cutout else " keeps the complete video quad"),
          len(vertices) == len(expected) and all(abs(a - b) < 1e-6 for a, b in zip(vertices, expected)), vertices)


def check_overlay(where, left, right, left_height=48):
    """Rasterize each row of the strip. No video under Qt and no seams in the rest."""
    v = drawn["vertices"]
    points = [((x + 1) * 374, (1 - y) * 428) for x, y in zip(v[::2], v[1::2])]
    triangles = list(zip(points, points[1:], points[2:]))
    for row in range(856):
        y = row + .5
        spans = []
        for a, b, c in triangles:
            cuts = [x0 + (x1 - x0) * (y - y0) / (y1 - y0)
                    for (x0, y0), (x1, y1) in ((a, b), (b, c), (c, a))
                    if min(y0, y1) <= y < max(y0, y1)]
            if cuts and abs(cuts[0] - cuts[1]) > .0001: spans.append(sorted(cuts))
        spans.sort()
        start, end = (left if row < left_height else 0), (748 - right if row < 48 else 748)
        if (not spans or abs(spans[0][0] - start) > .001 or abs(spans[-1][1] - end) > .001
                or any(abs(p[1] - q[0]) > .001 for p, q in zip(spans, spans[1:]))):
            check(where, False, (row, start, end, spans, v))
            return
    check(where, True)


def check_fps(what, expected, tolerance=0):
    if isinstance(expected, int): expected = (expected,) * len(FPS_KEYS)
    actual = tuple(props.get(key, -1) for key in FPS_KEYS)
    assert len(expected) == len(FPS_KEYS)
    check(what, all(abs(a - b) <= tolerance for a, b in zip(actual, expected)), (FPS_KEYS, actual, expected, fps_writes[-6:]))


def check_slow_render(rate):
    if not HAS_FPS: return
    source, decoded, copied, requested, submitted, swapped = values = now_is(*FPS_KEYS)
    check("input and decoder sustain 60 fps without backpressure",
          abs(source - 60) <= 1 and abs(decoded - 60) <= 1 and props.get("queueBlocked") == 0, values)
    check("copying and requests keep up with the available render slots",
          abs(submitted - rate) <= 1 and abs(swapped - rate) <= 1 and
          submitted - 1 <= requested <= copied + 1 and submitted - 1 <= copied <= decoded + 1, values)


def fresh_frames():
    return Share.fresh if BUILD_DIRECT and EGL_MOCK else Textures.fresh


def last_visible_row():
    return Share.last_row if BUILD_DIRECT and EGL_MOCK else Textures.fresh[-1][1]


def check_last_picture():
    # The nonuniform row is unique within 251 frames. Check the whole row including its 44-byte tail.
    last = bytes((7 * i + Decoder.made - 1) % 251 for i in range(748))
    complete = Decoder.made == len(Car.sent) if STORY != "bufstall" else 0 < Decoder.made < len(Car.sent) - 20
    check("after input pauses the last decoded picture reaches the screen",
          complete and last_visible_row() == last, (Decoder.made, len(Car.sent)))


def show():
    connected()
    check("shown on the page: size and iPhone", now_is("car", "size", "live") == (2, 2, 0), props)
    check("only this run's log is there", sorted(os.listdir(real(HOME + "data\\out"))) == ["view-0001.log"])
    check("nothing is said to the unit unasked", not Car.says and not any(a < 0x200000 for a, n in Car.written), (Car.says, Car.written))
    live(); advance(20000)
    check("the unit is told once that CarPlay is on the screen, and its menu is not asked to switch", Car.says == [3] and not Car.asked_menu, (Car.says, Car.asked_menu))
    check("and still knows what the menu itself said", Car.get(0xC2ADC) == 6)
    check("the unit's player gets none of the large pictures, and goes on waiting", Car.played == 0 and Car.player == "waits" and Car.lost == 0, (Car.played, Car.player, Car.lost))
    n = len(Decoder.given)
    check("every picture reaches the decoder, whole and in order, also over the end of the ring", n > 1100 and Decoder.given == Car.sent[:n] and len(Car.sent) - n < 4, (n, len(Car.sent)))
    check("60 a second on the screen, in whole blocks for the decoder", drawn["n"] > 1100 and Decoder.ports[1][12:14] == [752, 864] and drawn[0x1909][:2] == (748, 856), (drawn["n"], Decoder.ports[1]))
    check("each picture is drawn as soon as it is decoded, not at the next look", len(late) > 1100 and max(late[5:]) < 1, (len(late), max(late), sum(late) / len(late)))
    check_textures(856)
    check_strip("full view", HAS_FPS)
    if HAS_FPS:
        check_fps("full view reports the 60 fresh swaps per second", 60, 1)
        check("the page declares the complete transfer and timing counters",
              set(TIMING_KEYS + TRANSFER_KEYS) <= INT_PROPS, INT_PROPS)
        check("instant mock pipeline reports zero elapsed times and two packed texture pairs",
              now_is(*TIMING_KEYS) == (0,) * 5 and now_is(*TRANSFER_KEYS) == (0, 0, 0, 0, 2, 0), props)
    check("null GL extension string retains packed uploads", Textures.extension_queries == 1 and not Textures.direct_draws)
    pairs = [pair for pair, _ in Textures.fresh]
    check("fresh frames alternate between two texture pairs without reallocating",
          len(pairs) > 1100 and len(Textures.allocations) == 4 and all(pair == ((11, 12), (13, 14))[i % 2] for i, pair in enumerate(pairs)),
          (pairs[:8], len(pairs), Textures.allocations[:8]))
    count = drawn["n"]
    emit("afterRendering()"); emit("frameSwapped()")
    check("an extra Qt repaint reuses the last frame without uploading it again",
          drawn["n"] == count + 1 and len(Textures.fresh) == len(pairs) and Textures.last_pair == pairs[-1])
    area = (10, 56, 748, 856)
    check("touches are taken where the picture is", struct.unpack_from("<4I", Car.mem, Car.INPUT + 0xC) == area == struct.unpack_from("<4I", Car.mem, Car.THREAD + 0xF0))
    Car.touch(5, (110, 156), (110, 156)); advance(3); press(3, 1); advance(300)
    check("a short tap", Car.touches == [(1, 100, 100), (0, 100, 100)] and Car.fingers == [5], (Car.touches, Car.fingers))
    Car.touches.clear(); way = [(200 + 5 * i, 700 - 10 * i) for i in range(40)]
    Car.touch(5, *way); advance(25); press(3, 1); advance(600)
    check("a swipe of the same finger, from its very start, and nothing of the tap", Car.touches == [(int(i < 39), x - 10, y - 56) for i, (x, y) in enumerate(way)], Car.touches)
    Car.touches.clear(); press(3, 1); advance(1000); check("a press that the unit does not have does nothing", not Car.touches and len(Car.fingers) == 2)
    place(2); advance(1500)
    check_fps("closing the tile clears the sample", -1)
    check("closed, the car takes the screen back, and the phone stops", Car.says == [3, 6] and Car.get(Car.SCREEN + 0x1C) == 0 and not Car.stream and Car.get(0xC2ADC) == 6, Car.says)
    check("the touches' place is as before", struct.unpack_from("<4I", Car.mem, Car.INPUT + 0xC) == (10, 424, 748, 480) and Decoder.freed == 1 and props["live"] == 0)
    place(4); check("back in full view it goes on by itself", until(lambda: props["live"] == 2, 5000) and Car.says == [3, 6, 3])
    os.makedirs(real("\\UH1")); place(3); advance(7000); advance(4000); check("nothing is written to a stick", not os.listdir(real("\\UH1")))
    os.makedirs(real("\\UH2\\CarPlay-logs")); put("\\UH2\\CarPlay-logs\\view-0001.log", b"old" * 99999); advance(25000); check("but to one with the folder for it: this log, once, with the speed", (t := open(real("\\UH2\\CarPlay-logs\\view-0001.log"), encoding="latin-1", newline="").read()) and len(t) > 2000 and the_log().startswith(t) and "large pieces" in t and re.search(r"\[delay\] a picture is decoded \d ms after it came \(at most \d+\), and drawn after \d ms", t) and re.search(r"\[speed\] a second: (59|60) came, (59|60) decoded, (59|60) drawn", t), t[-600:])
    check("direct rendering and swap timing", links["afterRendering()"][2] == links["frameSwapped()"][2] == 1)
    check("frame pacing and copy measurements reach the USB log",
          re.search(r"\[pace\] span=50\d\d fresh=30[01] gaps=30[01] late=0 idle=0 .* pairs=2", t)
          and re.search(r"\[copy\] n=200 .* skipped=0 replaced=0", t), t[-600:])
    check("0.1.9 priorities, normal picture thread",
          re.search(r"\[thread\] decoder: .*priority 246", t) and re.search(r"\[thread\] pictures: .*priority 251", t)
          and 246 in priorities and 250 not in priorities, priorities)
    if HAS_FPS:
        check("pipeline rates, timings and transfer samples reach the USB log",
              "[pipeline]" in t and "[timing]" in t and t.count("[transfer]") > 1)
    check("DiPO.exe is called with both signals, and let go at once", not Car.waits and max(int(x) for x in re.findall(r"(?:done|taken in) after (\d+) ms", the_log())) < 20, re.findall(r".* after \d+ ms", the_log()))
    Car.unplug(); advance(600)
    check("the player was let go", Car.player == "none")
    good = {bytes((7 * i + k) % 251 for i in range(748)) for k in range(251)}
    check("all pictures are whole, copied in either way", len(rows) > 2000 and all(row in good for row in rows), (len(rows), [i for i, row in enumerate(rows) if row not in good][:20]))
    check("anti-aliasing explicitly off after a successful start", props.get("samples") == 0 and not os.path.exists(real(HOME + "data\\plain-try")), props)


def renderthrottle():
    """60 Hz input and a simulated slow compositor: identify losses after copying."""
    connected(); live(); advance(11500)
    log = the_log()
    pace = re.findall(r"\[pace\] span=(\d+) fresh=(\d+) gaps=(\d+) late=(\d+) idle=(\d+)", log)
    check("a slow GUI is visible in the swap intervals", len(pace) >= 2 and
          all(26 <= int(n)*1000/int(span) <= 31 and n == gaps == late and idle == "0"
              for span, n, gaps, late, idle in pace), pace)
    if pace:
        span, fresh = map(int, pace[-1][:2])
        check_slow_render(round(fresh * 1000 / span))
    check("the decoder keeps up even when the GUI is throttled",
          re.search(r"\[speed\] a second: (59|60) came, (59|60) decoded, (2[6-9]|30) drawn", log), log[-600:])
    counts = re.findall(r"\[copy\] n=(\d+) .* skipped=(\d+) replaced=(\d+)", log)
    check("each decoder output is either skipped or copied and each copy is drawn or replaced",
          counts and all(360 <= int(n) + int(skip) <= 475 and abs(int(n) - int(lost) - 200) < 3
                         for n, skip, lost in counts), counts)


def input28():
    connected(); live(); advance(3500)
    check("the phone sends fewer pictures than requested and includes separate settings",
          Car.get(Car.TOLD + 0x10) == 60 and 90 <= len(fresh_frames()) <= 105 and the_log().count("the stream's settings") >= 20)
    if HAS_FPS: check_fps("28 fps input propagates through all six stages, excluding setup records", 28, 1)


def render28():
    connected(); live(); advance(3500)
    check("rendering at 28 fps coalesces updates from a 60 fps source",
          len(Decoder.given) >= 200 and 90 <= len(fresh_frames()) <= 105, (len(Decoder.given), len(fresh_frames())))
    check_slow_render(28)
    if HAS_FPS:
        check("one outstanding Qt request covers replacements until the next render slot",
              props["requestFps"] <= props["drawFps"] + 1 < props["bufferFps"], props)


def latecallback():
    """Signal delivery is delayed 77 ms, while the 20 ms GUI timer can still run."""
    connected(); live(); advance(800)
    first, delivered, requested = len(fresh_frames()), PictureSignal.delivered, PictureSignal.requests
    advance(3000)
    times = [t for t, _ in Share.fresh[first:]] if BUILD_DIRECT else Textures.fresh_at[first:]
    signals = PictureSignal.delivered - delivered
    requests = PictureSignal.requests - requested
    check("the GUI timer continues to show fresh frames while the queued callback waits",
          20 <= signals <= 40 and len(times) >= 2 * signals and max(b - a for a, b in zip(times, times[1:])) <= 50,
          (signals, requests, len(times)))
    check("timer and late callback do not request the same generation twice", requests == len(times), (requests, len(times)))
    if HAS_FPS:
        check("queue timing reports the delayed signal even after a timer redraw",
              76 <= props.get("queueMs", -1) <= 78, props)
    Car.paused = True; advance(200)
    check_last_picture()
    check("the pending callback drains exactly once", PictureSignal.queued == PictureSignal.delivered and PictureSignal.due is None)
    before = PictureSignal.requests
    advance(500)
    check("no requests for unchanged video", PictureSignal.requests == before)
    PictureSignal.delay = 0; Car.paused = False; advance(2600)
    if HAS_FPS: check_fps("immediate signal delivery recovers 60 fps", 60, 1)


def noeventtype():
    connected(); live(); advance(800)
    check("missing optional Qt symbol leaves the filter disabled", not PictureSignal.filters)
    first = len(fresh_frames())
    press(3, 1)
    advance(1200)
    press(3, 0)
    check("normal queued updates survive a missing movement filter",
          PictureSignal.delivered > 0 and len(fresh_frames()) - first >= 50)


nofilter = noeventtype


def touchfilter():
    """The GUI processes movement while the queued delivery and timer are both late."""
    connected(); live(); advance(800)
    Car.paused = True
    advance(200)
    check("the view sends events to the same shell as the picture signal",
          PictureSignal.filters.get(PictureSignal.view) == links["came()"][0])
    PictureSignal.delay = 77
    for timer in timers.values():
        if timer[0] == 20: timer[1] = now + 500
    for move in (5, 195):  # MouseMove and TouchUpdate
        before, fresh = PictureSignal.requests, len(fresh_frames())
        Car.paused = False
        for _ in range(50):
            advance(1)
            if PictureSignal.due is not None: break
        Car.paused = True
        due = PictureSignal.due
        check("a new frame is ready for the GUI", due is not None and due > now)
        PictureSignal.event(move)
        press(3, 1)
        for kind in (2, 3, 6, 31, 194, 196): PictureSignal.event(kind)
        check("unpressed movement and non-move events cannot request a draw", PictureSignal.requests == before)
        PictureSignal.event(move)
        advance(1)
        check("movement presents the latest frame before the queued signal",
              PictureSignal.requests == before + 1 and len(fresh_frames()) == fresh + 1
              and PictureSignal.due == due and now < due, (move, before, PictureSignal.requests, due, now))
        for _ in range(10): PictureSignal.event(move)
        press(3, 0)
        advance(100)
        check("repeated moves and late delivery do not request the same generation twice",
              PictureSignal.requests == before + 1 and PictureSignal.queued == PictureSignal.delivered
              and PictureSignal.due is None)
    check_last_picture()
    if BUILD_DIRECT: egl_disconnect()


def render8():
    """The GUI receives signals immediately but rendering is held to eight slots per second."""
    connected(); live(); advance(500)
    first, delivered = len(Textures.fresh), PictureSignal.delivered
    advance(3000)
    copies = PictureSignal.delivered - delivered  # immediate dispatch, one signal for each published copy
    frames = len(Textures.fresh) - first
    p95 = sorted(Textures.ages[first:])[int(.95 * (frames - 1))]
    print("render8 steady: frames=%d copies=%d p95_age_ms=%.1f" % (frames, copies, p95))
    check("8 fps compositor preserves fresh frames with at most 25 copies/s",
          23 <= frames <= 25 and frames <= copies <= 3 * 25 and p95 < 35, (frames, copies, p95))
    check_slow_render(8)
    if HAS_FPS:
        check("wait covers the oldest pending request, simulated GL and swap take zero time",
              60 <= props.get("waitMs", -1) <= 130 and
              all(props.get(key) == 0 for key in ("uploadMs", "submitMs", "swapMs")), props)
    if HAS_FPS:
        check("skip and replacement counters account for unpublished and untaken frames",
              7 <= props["bufferFps"] <= 26 and abs(props["skippedRate"] + props["bufferFps"] - 60) <= 2
              and abs(props["replacedRate"] + 8 - props["bufferFps"]) <= 2, props)
        check("unsupported CPU accounting shows no estimate", now_is("cpuMs", "wallMs") == (-1, -1), props)
    # Stop partway through a render interval with a newer decoded frame waiting.
    advance(Textures.next_render - now + 47)
    Car.paused = True; advance(200)
    check_last_picture()
    count = len(Textures.fresh)
    advance(400)
    check("the idle picture stays put without fresh uploads", len(Textures.fresh) == count)
    # Disconnect with pending work and recover at normal speed.
    Car.paused = False; advance(350); Car.unplug(); advance(1500)
    check("a slow renderer releases the decoder on disconnect", Decoder.freed == 1 and props["live"] == 0, props)
    Textures.rate = Textures.next_render = 0
    first = len(Textures.fresh)
    Car.connect()
    check("new pictures after reconnect", until(lambda: len(Textures.fresh) > first, 6000))
    advance(2400)
    if HAS_FPS: check_fps("full speed after reconnect", 60, 1)


def missingswaps():
    connected(); live(); advance(3500)
    check("all fresh pictures reach GL despite intermittent swap callbacks", len(fresh_frames()) >= 200)
    if HAS_FPS: check_fps("a missing swap callback reduces only the last counter", (60, 60, 60, 60, 60, 30), 1)


def queuepressure():
    connected(); live(); advance(1400)
    Decoder.delay = 42
    advance(2200)
    if HAS_FPS:
        check("a full decoder queue flags reduced input as backpressure", props.get("queueBlocked") == 1, props)
    Decoder.delay = 0
    advance(3000)
    if HAS_FPS:
        check("backpressure clears after the queue drains", props.get("queueBlocked") == 0, props)
        check_fps("all stages recover after queue pressure", 60, 1)


def fpsidle():
    connected(); live(); advance(400)
    check("CarPlay Full declares all six FPS properties", EXE != "CarPlayFull.exe" or set(FPS_KEYS) <= FPS_PROPS, FPS_PROPS)
    check_fps("the first partial second has no FPS estimate", -1)
    advance(1700)
    check_strip("live video", HAS_FPS)
    if not HAS_FPS:
        check_fps("a page without the counter keeps it disabled", -1)
        return
    check_fps("the first complete samples reflect the incoming video", 60, 1)
    Car.paused = True
    advance(150)    # drain pictures already in the queue
    fresh, count = len(fresh_frames()), drawn["n"]
    for _ in range(120):
        emit("afterRendering()"); emit("frameSwapped()"); advance(20)
    check("QML-only swaps keep the current image", len(fresh_frames()) == fresh and drawn["n"] >= count + 120)
    check_fps("a connected but idle stream reads zero despite QML repaints", 0)
    check("no timing sample on an idle stream",
          all(props.get(key) == -1 for key in ("queueMs", "waitMs", "uploadMs", "submitMs", "swapMs")), props)
    Car.paused = False
    advance(2400)
    check_fps("new video restores the live counter", 60, 1)


def noswapsignal():
    connected(); live(expect_picture=not BUILD_DIRECT); advance(2400)
    if BUILD_DIRECT:
        check("missing lifecycle signal prevents direct loans and reports the reason",
              "frameSwapped()" not in links and Decoder.pool_requests == [(0, 5)]
              and not Share.visible and not Share.imports and props.get("directStatus") == 2,
              (Decoder.pool_requests, props))
    else:
        check("rendering continues without frameSwapped", "frameSwapped()" not in links and len(Textures.fresh) > 120)
        check_strip("without frameSwapped", False)
    if HAS_FPS: check_fps("without frameSwapped all counters remain hidden", (-1, -1, -1, -1, -1, -2))
    check("no synthetic rate was published", not fps_writes, fps_writes[:6])
    if BUILD_DIRECT: egl_disconnect()


def extprefix():
    connected(); live(); advance(2600)
    check("partial extension names select padded textures without touching row length",
          Textures.extension_queries == 1 and len(Textures.wide_draws) > 100
          and "[transfer] unpack_rows=0" in the_log())
    check_textures(856, PITCH)


def wide():
    direct()
    check("all borrowed frames used both padded planes without block copies",
          Textures.wide_draws == Textures.direct_draws and not Textures.bulk_copies)


def widebounds():
    connected(); live(); advance(2700)
    check("insufficient padding or excessive pitch only permits row copies",
          len(Textures.fresh) > 140 and not Textures.direct_draws and not Textures.bulk_copies)
    check_textures(856)
    if HAS_FPS: check("the HUD reports the padding limit", props.get("transferReason") == 11, props)
    Car.paused = True; advance(200)
    check_last_picture()


widefilled = widepitch = widebounds


def wideerror():
    connected(); live(); advance(3200)
    failure = Textures.failed
    check("a rejected wide update replays the exact frame from packed memory",
          failure and len(Textures.fresh) > failure[0] + 100
          and Textures.fresh[failure[0]][1] == failure[1] and not Textures.error)
    check("no more padded uploads after the failed frame",
          failure and Textures.wide_draws and Textures.wide_draws[-1] < failure[0]
          and not Textures.bulk_draws and Textures.next_id == 15)
    check_textures(856)
    if HAS_FPS: check("wide failure reports ERR", now_is("transferReason", "directFrames") == (6, 0), props)
    Car.paused = True; advance(200)
    check_last_picture()
    check("the original loan was released", not Decoder.client, Decoder.client)


def bufraise():
    default, active, result = POOLS[STORY]
    arm(30)
    advance(2300)
    check("try expanded output buffers once, preserving the reported minimum",
          Decoder.pool_requests == [(0, POOL_TARGET)] and Decoder.ports[1][4:6] == [active, 3],
          (Decoder.pool_requests, Decoder.ports[1]))
    expected = [POOL_TARGET, 3] if STORY == "bufstall" else [active]
    check("only a failed setup or stalled expanded pool needs a fresh decoder",
          Decoder.freed == int(result in (4, 5)) and Decoder.allocated_pools == expected
          and Decoder.allocation_failed == (STORY == "bufalloc"),
          (Decoder.freed, Decoder.allocated_pools, Decoder.allocation_failed))
    check("at least two real spare outputs permit direct upload",
          len(Textures.fresh) >= 100 and bool(Textures.wide_draws) == (active >= 5)
          and bool(Textures.bulk_draws) == (active < 5), (len(Textures.fresh), len(Textures.wide_draws)))
    Car.paused = True; advance(200)
    check_last_picture()
    Car.unplug(); advance(1500)
    check("release every buffer including partial allocations and any direct loan",
          not Decoder.client and not any(Decoder.buffers.values()) and Decoder.freed == 1 + int(result in (4, 5)))
    rows = record_rows(30)
    check("record the initial, requested and actual output counts and negotiation outcome",
          any(row[32:37] == (768, 864, active, 3, active - 3)
              and row[48:51] == (default, POOL_TARGET, result) for row in rows), rows[:1])
    check("capture the actual path after negotiation",
          any(row[59] == 16 and row[62 if active >= 5 else 64] == 16 and row[37 if active >= 5 else 38] > 0
              for row in rows), rows[:1])


buffour = bufclamp = bufreject = bufignore = bufinvalid = bufalloc = bufstall = bufraise


def bufabort():
    arm(30)
    advance(2300)
    Car.paused = True; advance(350)
    check_last_picture()
    Car.unplug(); advance(1500)
    rows = record_rows(30)
    check("release stale row copies on supersession without publishing partial planes",
          any(row[51] > 0 and row[52] > 0 and row[53] >= 22 for row in rows)
          and not Decoder.client and not any(Decoder.buffers.values()), rows[:2])


def bufretest():
    arm(60)
    advance(2400)
    check("an expensive initial block trial retires before the manual test",
          props["testState"] == 1 and props["transferReason"] == 10 and len(Textures.bulk_draws) == 18, props)
    start_manual(False)
    advance(4800)
    Car.unplug(); advance(1500)
    rows = record_rows(60)
    first = rows[0]
    check("first window reports the pre-Start bulk cost decision",
          first[59:62] == (16, 0, 0) and first[64:68] == (16, 0, 96, 1)
          and first[68] > 0 and first[69:72] == (-1, 1, 1), first)
    if STORY == "bufquiet":
        check("costly uploads without high-rate input do not reopen the trial",
              all(row[1] < 40 and row[9] >= 17 and row[70:72] == (1, 1) for row in rows), rows[-1:])
        return
    check("one moving trial can restore faster block transfers",
          first[1] >= 40 and max(row[70] for row in rows) == 2
          and any(row[70] == 2 and row[67] == row[71] == 0 and row[38] > 0
                  and row[59] == row[64] == 16 and row[61] > row[66] for row in rows), rows[-2:])


bufquiet = bufretest


def widecadence():
    arm(30)
    advance(3300)
    direct = STORY == "widecadence"
    candidates = Textures.wide_draws if direct else Textures.bulk_draws
    check("slow compositor cadence retires a path despite zero mocked upload cost",
          len(candidates) >= 16 and candidates[-1] < len(Textures.fresh) - 60,
          (len(candidates), len(Textures.fresh)))
    check("full input and output rates recover", props["inputFps"] >= 57 and props["videoFps"] >= 55, props)
    Car.unplug(); advance(1500)
    rows = record_rows(30)
    check("CP20 distinguishes a cadence loss from a slow transfer",
          any(row[67] == (9 if direct else 8) and row[61] == row[63] == row[66] == 0
              and row[68] > 0 and row[69:72] == (-1, 1, 0) for row in rows), rows[-1:])


bulkcadence = widecadence


def widebulk():
    arm(30)
    advance(5200 if STORY == "widelate" else 3600)
    loans, blocks = Textures.wide_draws, Textures.bulk_draws
    if STORY in ("widebulk", "widerow"):
        check("no spare buffers means no decoder loans", not Textures.direct_draws)
    else:
        check("a slow trial or later slowdown ends direct uploads",
              (len(loans) == 18 if STORY == "wideslow" else 70 <= len(loans) <= 110)
              and blocks and max(loans) < min(blocks), (len(loans), len(blocks)))
    check("the memcpy trial copies Y and UV separately off the render thread",
          len(blocks) >= 16 and len(Textures.bulk_copies) >= 16
          and not len(Textures.bulk_copies) % 2, (len(blocks), len(Textures.bulk_copies)))
    if STORY == "widerow":
        check("slower block copies retire after the trial", len(blocks) == 18 and blocks[-1] < len(Textures.fresh) - 80)
        check_textures(856)
    else:
        check("steady state uses the padded staging buffer", blocks and blocks[-1] == len(Textures.fresh) - 1)
        check_textures(856, PITCH)
    reason = {"widebulk": 9, "widerow": 10}.get(STORY, 5)
    if HAS_FPS: check("final path reason and loan count", now_is("transferReason", "directFrames") == (reason, 0), props)
    Car.paused = True; advance(200)
    check_last_picture()
    Car.unplug(); advance(1500)
    check("no output buffers remain after unplug", not Decoder.client and not any(Decoder.buffers.values()))
    samples = record_rows(30)
    if STORY in ("widebulk", "widerow"):
        cost = 2 if STORY == "widebulk" else 6
        check("capture distinguishes row and block copy times with no spare outputs",
              any(row[36] == 0 and row[38] >= 18 and row[39] == (cost * 8 + row[38] // 2) // row[38]
                  and row[40] >= 0 for row in samples), samples[:1])
        check("aligned block copies compare eight samples per method, then use the faster inline path",
              len(Textures.bulk_copies) == 16 and any(row[55:59] == (8, cost * 8, 8, 0) for row in samples),
              (len(Textures.bulk_copies), samples[-1:]))
        check("record the packed and bulk costs excluding two allocation frames per path",
              any(row[59:68] == (16, 32, 0, 0, 0, 16, cost * 7, 0 if STORY == "widebulk" else 96,
                                  int(STORY == "widerow")) for row in samples), samples[-1:])
    else:
        check("capture distinguishes slow borrowed uploads and subsequent block copies",
              any(row[37] > 0 and row[47] >= 17 for row in samples) and any(row[38] > 0 for row in samples), samples[:2])
        check("distinguish a slow direct trial from a sustained slowdown",
              any(row[62] == 16 and row[67] == (4 if STORY == "wideslow" else 5)
                  and row[68] > 0 and row[69] == (-1 if STORY == "wideslow" else 36)
                  and row[70:72] == (1, 0) for row in samples), samples[-1:])


widerow = wideslow = widelate = widebulk


def direct():
    connected(); live(); advance(2600)
    check("warm-up uses packed pictures before the first padded direct upload",
          Textures.extension_queries == 1 and len(Textures.direct_draws) > 50
          and 18 <= Textures.direct_draws[0] <= 35, Textures.direct_draws[:5])
    check_textures(856, PITCH if STORY == "wide" else 748)
    if HAS_FPS:
        check("successful direct uploads reach the HUD", props.get("directFrames", 0) > 0 and props.get("pairCount") == 2, props)
    if STORY == "wide":
        count = len(Textures.fresh)
        Textures.next_render = now + 200
        advance(100); Car.paused = True
        check("one latest loan survives delayed rendering", len(Decoder.client) == 1 and len(Textures.fresh) == count)
    Car.paused = True; advance(200)
    check_last_picture()
    count, pair = len(Textures.fresh), Textures.last_pair
    for _ in range(20):
        emit("afterRendering()"); emit("frameSwapped()"); advance(10)
    check("idle redraws use the previous textures after returning the borrowed buffer",
          not Decoder.client and len(Textures.fresh) == count and Textures.last_pair == pair, Decoder.client)
    # Hold off the next render so a live offer must be cancelled on disconnect.
    Textures.next_render = now + 500
    Car.paused = False; advance(90)
    if STORY == "wide":
        # Drain any frame still in transit to OMX before unplug. Keep the
        # renderer stalled so the last decoder loan itself must be cancelled.
        Car.paused = True; advance(45)
    check("a new decoder picture is pending without a render", bool(Decoder.client) and len(Textures.fresh) == count)
    Car.unplug(); advance(1500)
    check("disconnect releases all decoder buffers including the pending offer",
          Decoder.freed == 1 and not Decoder.client and not any(Decoder.buffers.values()), Decoder.client)
    first = len(Textures.direct_draws)
    Car.paused = False
    Car.connect()
    check("reconnect resumes direct uploads from the new session",
          until(lambda: len(Textures.direct_draws) >= first + 20, 6000))
    Car.paused = True; advance(200)
    check_last_picture()


def directerror():
    connected(); live(); advance(3200)
    failure = Textures.failed
    check("a direct subimage error retries the same Y and UV frame from packed storage",
          failure is not None and len(Textures.fresh) > failure[0] and Textures.fresh[failure[0]][1] == failure[1]
          and not Textures.error)
    # One plane may have been modified. Reinitialize both on the failed
    # target, without generating another pair or changing the rotation.
    allocs = Textures.allocations
    check("both planes of the damaged pair alone are reinitialized once",
          failure is not None and len(allocs) == 6 and Textures.next_id == 15 and
          allocs[4:] == [a for a in allocs[:4] if a[0] in Textures.fresh[failure[0]][0]], allocs)
    check("the rest of the session stays packed with both original texture pairs",
          failure is not None and len(Textures.fresh) > failure[0] + 100 and not Textures.direct_draws
          and all(pair == ((11, 12), (13, 14))[i % 2] for i, (pair, _) in enumerate(Textures.fresh)),
          (len(Textures.fresh), Textures.allocations))
    if HAS_FPS:
        check("failed direct uploads are excluded from the counter", now_is("pairCount", "directFrames") == (2, 0), props)
        check("failed transfers report ERR", props.get("transferReason") == 6, props)
    Car.paused = True; advance(200)
    check_last_picture()
    check("failed upload leaves no outstanding decoder buffer", not Decoder.client, Decoder.client)


def directslow():
    connected(); live(); advance(3200)
    check("a slower direct trial is retired and packed uploads resume",
          len(Textures.direct_draws) == 16 and len(Textures.fresh) > 160
          and "enabled=0" in the_log(), Textures.direct_draws)
    if HAS_FPS: check("slow path retires from the HUD", now_is("copyMs", "directFrames") == (0, 0), props)
    if HAS_FPS: check("slow trial reports PERF", props.get("transferReason") == 5, props)
    Car.paused = True; advance(200)
    check_last_picture()


def tightpool():
    connected(); live(); advance(2700)
    check("one spare OMX output is not enough to borrow a buffer",
          Textures.extension_queries == 1 and not Textures.direct_draws and len(Textures.fresh) > 140)
    if HAS_FPS: check("limited headroom reports BUF", props.get("transferReason") == 2, props)
    Car.paused = True; advance(200)
    check_last_picture()


def retryerror():
    connected(); live(); advance(3000)
    failed = Textures.failed
    check("a second upload error cannot mix two frames",
          failed and Textures.retry_failed and not Textures.error and
          len(Textures.fresh) > failed[0] and Textures.fresh[failed[0]][1] == failed[1])
    Car.paused = True; advance(200)
    check_last_picture()


def unreported():
    connected(); live(); advance(2800)
    check("fallback when the allocation header is incomplete", not Textures.direct_draws)
    if HAS_FPS: check("incomplete layout reports FMT", props.get("transferReason") == 3, props)
    Car.paused = True; advance(200)
    check_last_picture()


def shorttrial():
    connected(); live(); advance(3400)
    check("a partial trial has a bounded lifetime", 0 < len(Textures.direct_draws) < 16)
    if HAS_FPS: check("the trial timeout reports TIME", props.get("transferReason") == 8, props)
    Car.paused = True; advance(200)
    check_last_picture()


def cputime():
    connected(); live(); advance(5700)
    check_textures(856)
    check("the upload thread is sampled sparsely", 1 <= Textures.cpu_reads <= len(Textures.fresh) * .6)
    check("two pairs even under sustained GL pressure", len(Textures.allocations) == 4)
    if HAS_FPS:
        check("wall timing independent of optional clock", now_is("yMs", "uvMs", "uploadMs") == (8, 4, 12), props)
        check("only valid matched samples reach the HUD",
              now_is("cpuMs", "wallMs") == ((6, 12) if STORY == "cputime" else (-1, -1)), props)
    if STORY == "silentclock": check("retire a permanently silent clock", Textures.cpu_reads == 128, Textures.cpu_reads)
    if STORY == "failedclock": check("stop on a failed query", Textures.cpu_reads == 1)


silentclock = badclock = failedclock = cputime


def pacechange():
    connected(); live(); advance(1500)
    for rate in (8, 17, 28, 5, 60):
        Textures.rate = rate
        advance(800)
        first, delivered = len(Textures.fresh), PictureSignal.delivered
        advance(2500)
        frames = len(Textures.fresh) - first
        copies = PictureSignal.delivered - delivered
        ages = sorted(Textures.ages[first:])
        p95 = ages[int(.95 * (len(ages) - 1))]
        print("slots=%d frames=%d copies=%d p95_age_ms=%.1f" % (rate, frames, copies, p95))
        check("frame age and pacing at %d slots/s" % rate,
              abs(frames - rate * 2.5) <= 2 and p95 < 35, (frames, p95))
        if rate <= 17: check("superseded pictures avoid a CPU copy", copies < 125, copies)
    Textures.next_render = Textures.rate = 0
    advance(2400)
    if HAS_FPS: check_fps("no lasting throttle after overload", 60, 1)
    Car.paused = True; advance(200)
    check_last_picture()


def restorecancel():
    put(HOME + "data\\full-try")
    start(); place(4); advance(1000)
    press(1, 1); Car.connect(); advance(1200)
    check("a connection between the tap and the worker cancels the request",
          picture_size() == Car.UNIT and told() == Car.UNIT[:4] and not Car.written
          and props.get("restoreStatus") == 0, (props, Car.written))
    press(1, 1); advance(500)
    check("connected requests are ignored", not Car.written and props.get("restoreStatus") == 0, props)
    Car.unplug(); advance(1000)
    check("no pending request survives unplug", not Car.written and picture_size() == Car.UNIT)
    press(1, 1); advance(1000)
    check("a new tap prepares the next connection", picture_size() == Car.OURS and
          told() == Car.OURS[:4] and props.get("restoreStatus") == 3, props)
    Car.connect(); advance(1200); live()
    check("full picture after reconnect", now_is("pictureWidth", "pictureHeight") == (748, 856), props)


def restoreread():
    put(HOME + "data\\full-try")
    start(); place(4); advance(1000)
    press(1, 1)
    check("request proceeds to verification", until(lambda: props.get("restoreStatus") == 2, 800), props)
    Car.put(Car.CLIENT + 0x160, *Car.UNIT)
    advance(1000)
    check("do not report ready on stale readback", props.get("restoreStatus") == -1 and picture_size() == Car.UNIT, props)
    press(1, 1); advance(1000)
    check("retry is explicit", props.get("restoreStatus") == 3 and picture_size() == Car.OURS, props)


def export_qr():
    out = os.path.join(UNIT, "pages")
    os.makedirs(out, exist_ok=True)
    total = props["resultPages"]
    limit = {"recordrecover21": 173, "recordrecover22": 181, "probe_restore": 230}.get(
        STORY, 287 if STORY in (*VISIT_CASES, *AB_CASES) else 254 if STORY in PROBE_CASES else 156)
    check("a bounded nonempty result is available", 1 <= total <= limit, props)
    for page in range(1, total + 1):
        press(5, page)
        check("no stale QR on request", now_is("qrReady", "testState") == (0, 4), props)
        check("worker returned requested page", until(lambda: props["qrReady"] == page, 2500), props)
        png = open(real(HOME + "data\\fps-qr.png"), "rb").read()
        check("PNG page %d has exact dimensions" % page,
              png[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack_from(">II", png, 16) == (558, 558))
        with open(os.path.join(out, "%02d.png" % page), "wb") as f: f.write(png)
    press(5, 1)
    check("first QR can be requested again", until(lambda: props["qrReady"] == 1, 2500)
          and open(real(HOME + "data\\fps-qr.png"), "rb").read() == open(os.path.join(out, "01.png"), "rb").read())


def arm(seconds, expect_picture=True, setup=0):
    start(); place(4); advance(900)
    press(4, 17); check("ignore unsupported duration", props["testState"] == 0)
    press(4, -60); press(4, 0)
    check("cancel before connection", now_is("testState", "testHidden") == (0, 0))
    press(7, setup)
    press(4, seconds)
    press(7, setup ^ 3)  # already armed, cannot change the profile
    check("armed but idle", now_is("testState", "testDuration") == (1, abs(seconds)), props)
    if abs(seconds) == 60:
        press(6, 1)
        check("Start before connection cannot begin a test", props["testState"] == 1)
    advance(1300); Car.connect(); advance(1200); live(expect_picture=expect_picture); advance(300)
    if abs(seconds) == 60:
        check("a live picture still waits for Start",
              now_is("testState", "testRemaining", "testElapsed") == (1, 60, 0), props)
        if expect_picture: check_overlay("Start at top left and the FPS strip at top right", 144, 288, 64)
        return
    check("only full live video starts recording",
          now_is("testState", "testHidden") == (2, int(seconds < 0)), props)
    check_strip("recording", seconds > 0)
    press(4, 0); press(5, 1)
    check("connected commands do not affect capture", props["testState"] == 2)


def record_rows(seconds, expected=b"CP20"):
    data = open(real(HOME + "data\\fps-1.bin"), "rb").read()
    layout = struct.Struct(f"<{RECORD_WIDTH[expected]}i")
    assert len(data) == 32 + 121 * layout.size + 4 and zlib.crc32(data[:-4]) == struct.unpack_from("<I", data, len(data) - 4)[0]
    magic, seq, duration, hidden, n, intervals, p95, p99 = struct.unpack_from("<4s5I2i", data)
    check("record header, CRC and column layout match the displayed summary",
          (magic, seq, duration, hidden) == (expected, 1, abs(seconds), int(seconds < 0))
          and 1 <= n <= 121 and (intervals > 0 or (BUILD_DIRECT and STORY in BLOCKED_ROUTES)
                                 or (STORY in ("probe_ab_missing", "probe_ab_no_key") and n == 1 and not intervals))
          and (n, p95, p99) == now_is("resultSamples", "resultP95", "resultP99"))
    rows = list(layout.iter_unpack(data[32:32 + n * layout.size]))
    valid = [row for row in rows if row[0] <= 2500]
    check("each swap has one route, flags fit 13 bits and pre-Start counts stay fixed",
          all(min(row[72:]) >= 0 and row[77] <= 8191 and row[17] + row[18] + row[72] + row[73] == row[31]
              for row in valid) and len({row[78:80] for row in valid}) <= 1, valid[:2])
    check("counts, totals, peaks and cached objects are consistent",
          all(max(r[80:]) <= 1000000 and r[95] <= 32 and (r[80] or not r[81]) and (r[82] or not r[83])
              and all(r[j+2] <= r[j+1] <= r[j] * r[j+2] for j in (85, 89, 92, 101, 104))
              and r[108] <= r[107] <= r[104] * r[108]
              for r in valid), [r[80:] for r in valid[:2]])
    check("touch, retry and synchronization samples are subsets of their respective totals",
          all(r[99] <= r[97] and r[100] <= r[98] <= r[101] and r[109] <= r[104] <= r[30] <= r[31]
              and r[109] <= r[92] and r[110] <= min(r[105], r[109] * r[106])
              and r[111] <= min(r[107], r[109] * r[108]) and r[110] + r[111] <= r[93]
              for r in valid), [(r[30:32], r[92:]) for r in valid[:2]])
    check("gaps only carry a duration", all(r[1:] == (-1,) * (RECORD_WIDTH[magic] - 1) for r in rows if r[0] > 2500))
    if magic in (b"CP20", b"CP21", b"CP22", b"CP23", b"CP24", b"CP25", b"CP26", b"CP27", b"CP28", b"CP29", b"CP30", b"CP31"):
        check("raw skip reasons reproduce the rounded skip rate",
              all((sum(r[122:126])*1000 + r[0]//2) // r[0] == r[20] for r in valid),
              [(r[0], r[20], r[122:126]) for r in valid[:2]])
        check("one profile, all updates attributed and all wait sources bounded",
              len({r[112] for r in valid}) <= 1 and
              all(r[112] <= 3 and r[113] <= 7 and sum(r[115:121]) == r[101] and
                  r[121] <= sum(r[118:121]) == r[98] and r[128]+r[130]+r[132] <= r[30] and
                  all(r[j+1] <= 999*r[j] for j in (128, 130, 132)) and r[135] <= r[134] <= r[104]
                  for r in valid), [r[96:136] for r in valid[:2]])
        for r in valid:
            if not r[44]:
                check("no stale swap snapshot", not any(r[136:152]), r)
                continue
            flags, draw = r[137], r[147]
            check("the longest fresh-swap gap retains ordered timings",
                  r[44] <= r[31] and r[136] == r[42] > 100 and flags <= 31 and r[138] <= 3 and draw >= r[148]
                  and (r[142] >= r[143] >= r[144] >= draw if flags & 1 else not any(r[142:145]))
                  and (r[145] >= draw if flags & 2 else not (r[145] or r[138] or r[139] or flags & 12))
                  and (r[145] >= r[146] >= draw if flags & 4 else not r[146])
                  and (r[145] >= r[150] >= draw if r[139] else not r[150])
                  and (flags & 16 or not r[149]), r)
    return rows


def start_manual(hidden, expect_picture=True):
    # A click reaches QML on release. The vehicle touch queue also saw the
    # contact independently, but the CarPlay view did not receive a press.
    Car.touches.clear()
    fingers = len(Car.fingers)
    Car.touch(7, (82, 88), (82, 88)); advance(15)
    press(6, 1); started = now; advance(250)
    check("Start is consumed without an iPhone tap",
          len(Car.fingers) == fingers and not Car.touches, (Car.fingers, Car.touches))
    check("capture starts at zero on click",
          now_is("testState", "testElapsed", "testHidden") == (2, 0, int(hidden)), props)
    if expect_picture: check_overlay("elapsed time at top left, optional FPS at top right", 88, 0 if hidden else 288)
    return started


def recordmanual():
    global now
    def released_tap(x, y):
        sent = tap(x, y)
        press(3, 0)
        return sent

    arm(60)
    # The elapsed clock may be far past the selected duration on the first click.
    now += 61000; advance(1500)
    press(6, 0)
    check("a long wait and invalid commands produce no recording",
          now_is("testState", "testElapsed", "testRemaining", "resultSamples") == (1, 0, 60, 0)
          and not any(n.startswith("fps-") for n in os.listdir(real(HOME + "data"))), props)
    check_overlay("Start and FPS stay visible while waiting", 144, 288, 64)
    check("the live FPS count updates before Start", props["videoFps"] > 0, props)
    # Keep dragging even after the first point rolls out of the 60-event queue.
    Car.touch(1, *[(82 + 4 * i, 87 + 5 * i) for i in range(100)]); advance(1200)
    check("dragging off Start does not swipe the phone or start a test",
          not Car.touches and not Car.fingers and props["testState"] == 1, (Car.fingers, Car.touches))
    check("touches just outside Start and on the FPS badge still reach the phone",
          released_tap(154, 88) and released_tap(82, 120) and released_tap(688, 88), Car.touches)
    advance(200)  # Let the touch sampling tail expire before Start.
    started = start_manual(False)
    advance(900)
    check("the timer advances from the button press", props["testElapsed"] == 1, props)
    press(6, 1); advance(1000)
    check("repeated Start cannot reset elapsed time", props["testElapsed"] == 2, props)
    check("both noninteractive badges pass taps through", released_tap(688, 88) and released_tap(40, 88), Car.touches)
    Car.paused = True
    advance(started + 57200 - now)
    check("elapsed seconds keep advancing without fresh video",
          now_is("testState", "testElapsed") == (2, 57), props)
    Car.paused = False; advance(2300)
    check("still recording at 59 seconds", now_is("testState", "testElapsed") == (2, 59), props)
    check("one complete test begins at Start and saves automatically",
          until(lambda: props["testState"] == 0, 2200)
          and 60000 <= props["resultMs"] <= 61500
          and now_is("resultPartial", "resultGaps", "testError") == (0, 0, 0), props)
    advance(300)
    check_strip("the elapsed timer and Start disappear after completion", True)
    rows = record_rows(60)
    check("first sample excludes wait time and includes only post-click input",
          1000 <= rows[0][0] <= 1100 and 0 < rows[0][41] < 100, rows[0])
    check("a paused source leaves one long input interval in the closing swap snapshot",
          any(r[136] > 50000 and r[140] > 50000 and r[141] == 1 and 57000 <= r[151] < 59000
              for r in rows), [r[136:] for r in rows if r[136]])
    check("only two post-Start taps are counted and touch sampling ends on release",
          sum(r[88] for r in rows) == 2 and any(r[89] and r[92] for r in rows)
          and rows[0][88:95] == rows[-1][88:95] == (0,) * 7, [r[88:95] for r in rows if any(r[88:95])])


def recordhidden():
    arm(-60)
    place(3); advance(700); press(6, 1)
    check("a tile cannot accept Start", props["testState"] == 1, props)
    check_strip("a tile never reserves space for Start", False)
    place(4); advance(700)
    Car.unplug(); advance(1500); press(6, 1)
    check("disconnecting while waiting does not create a partial result",
          now_is("testState", "resultSamples", "testError") == (1, 0, 0), props)
    Car.connect()
    check("automatic video resume leaves the manual test armed",
          until(lambda: props["live"] == 2 and props["pictureHeight"] == 856, 6000)
          and props["testState"] == 1, props)
    advance(350)
    check_overlay("both Start and preview FPS return with hidden recording FPS", 144, 288, 64)
    start_manual(True); advance(2200)
    check("the elapsed timer is independent of hidden FPS", props["testElapsed"] == 2, props)
    Car.unplug(); advance(1500)
    check("disconnecting after Start saves only the active interval",
          now_is("testState", "resultPartial", "testError") == (0, 1, 0)
          and 2000 <= props["resultMs"] <= 3200, props)
    rows = record_rows(-60)
    check("hidden HUD skips writes while retaining fresh counts",
          all(not r[127] for r in rows) and any(r[126] and r[31] for r in rows), [r[126:128] for r in rows])


def recordnostart():
    start(); place(4); advance(1000); press(4, 60)
    check("a stale page without a timer cannot arm an unreachable manual test",
          now_is("testState", "testError") == (0, 4), props)


def recording():
    arm(-30)
    for rate in (8, 28, 12, 60, 17, 8, 25, 18, 60, 15, 30, 10):
        Textures.rate = rate
        advance(1950)
    check("no fps file during capture", not any(n.startswith("fps-") for n in os.listdir(real(HOME + "data"))))
    check("completed automatically", until(lambda: props["testState"] == 0, 9500), props)
    check("complete duration and summary",
          30000 <= props["resultMs"] <= 31500 and 24 <= props["resultSamples"] <= 31 and
          0 < props["resultP95"] <= props["resultP99"] and props["resultMin"] < props["resultMax"] and
          props["resultHighMs"] > 0 and props["resultLowMs"] > 0 and
          now_is("resultPartial", "resultGaps", "testError", "testHidden") == (0, 0, 0, 0), props)
    advance(400)
    check_strip("regular HUD returns", True)
    press(5, 1); check("no QR generation while connected", props["testState"] == 0)
    Car.unplug(); advance(1600)
    check("saved under data", os.path.isfile(real(HOME + "data\\fps-1.bin")))
    samples = record_rows(-30)
    if BUILD_DIRECT:
        direct_rows(samples)
        check("direct imports retain three spare buffers at every render rate",
              all(r[32:37] == (768, 864, 6, 3, 3) and r[48:51] == (3, 6, 1)
                  and r[73] > 0 and r[74] == 3 for r in samples), samples[:1])
    else:
        check("captured pitch, slice height, buffers, minimum and spares",
              any(row[32:37] == (768, 864, 6, 4, 2) for row in samples), samples[:1])
        check("an already sufficient output pool stays unchanged",
              all(row[48:51] == (6, 0, 0) for row in samples), samples[:1])
        check("the full-resolution row and direct trials are preserved in later samples",
              any(row[59] == row[62] == 16 and row[64] == row[67] == 0 and row[68:72] == (-1, -1, 1, 0)
                  for row in samples), samples[-1:])
        check("wide direct frames, zero-cost mocked upload, no copies or unsupported CPU estimate",
              any(row[37] == row[31] > 0 and row[38:41] == (0, -1, -1)
                  and row[45:48] == (0, 0, 0) for row in samples), samples[1:3])
    check("a slow renderer produces long fresh-swap gaps without long input gaps",
          any(0 < row[41] < 100 < row[42] and row[43] == 0 < row[44] for row in samples), samples[:2])
    check("the longest gap retains incoming pictures, original request and a later reminder",
          any(r[44] > 1 and r[136] > 100 and 0 < r[140] < 100 and r[141] >= 2 and
              r[137] & 2 and r[139] and r[145] >= r[150] + 40 for r in samples), samples[0][136:])
    check("hidden measurements suppress HUD writes", all(not r[127] for r in samples)
          and any(r[126] for r in samples), [r[126:128] for r in samples[:2]])
    check("multiple QR pages", props["resultPages"] >= 2, props)
    export_qr()


def recordpartial():
    arm(120)
    advance(2200)
    for timer in timers.values():
        if timer[0] == 20: timer[1] = now + 3300
    advance(6000)
    Car.unplug(); advance(1500)
    check("early unplug saves partial result with a gap",
          now_is("testState", "resultPartial", "resultGaps", "testError") == (0, 1, 1, 0), props)
    check("the long diagnostic window is stored as a gap", any(row[0] > 2500 for row in record_rows(120)))
    export_qr()


def recordrecover():
    block = bytearray(32 + 121 * 32 * 4)
    struct.pack_into("<8I", block, 0, 0x32315043, 1, 60, 0, 1, 29, 35, 36)
    struct.pack_into("<I", block, 32, 1000)
    for col in (6, 18, 31): struct.pack_into("<I", block, 32 + col * 4, 30)
    put(HOME + "data\\fps-1.bin", block + struct.pack("<I", zlib.crc32(block)))
    if STORY in ("recordrecover13", "recordrecover14"):
        block.extend(bytes(121 * 16 * 4))
        struct.pack_into("<8I", block, 0, 0x33315043, 2, 60, 0, 1, 29, 42, 43)
        struct.pack_into("<16i", block, 32 + 32 * 4, 768, 864, 6, 4, 2, 0, 0, -1, 8, 17, 34, 0, 0, 0, 0, -1)
        put(HOME + "data\\fps-0.bin", block + struct.pack("<I", zlib.crc32(block)))
        if STORY == "recordrecover14":
            block.extend(bytes(121 * 24 * 4))
            struct.pack_into("<8I", block, 0, 0x34315043, 3, 60, 0, 1, 29, 42, 45)
            struct.pack_into("<I", block, 32 + 13 * 4, 8)
            struct.pack_into("<II", block, 32 + 18 * 4, 30, 10)
            struct.pack_into("<16i", block, 32 + 32 * 4, 768, 864, 3, 3, 0, 0, 0, -1, 8, 17, 34, 0, 0, 0, 0, -1)
            struct.pack_into("<24i", block, 32 + 48 * 4, 3, 5, 3, 0, 35, 280, 4, 8, 71, 8, 67, 16, 128, 176,
                             0, 0, 16, 161, 208, 1, 1120, -1, 1, 1)
            put(HOME + "data\\fps-1.bin", block + struct.pack("<I", zlib.crc32(block)))
    else:
        put(HOME + "data\\fps-0.bin", block + bytes(4))
    start(); place(4); advance(1000)
    check("restore the latest valid CP12, CP13 or CP14 recording",
          now_is("resultSamples", "resultAvg10", "resultP99", "resultPartial") ==
          (1, 300, {"recordrecover": 36, "recordrecover13": 43, "recordrecover14": 45}[STORY], 1), props)
    export_qr()
    # Exact QR from each older release for the same synthetic slot.
    digest = hashlib.sha256(open(os.path.join(UNIT, "pages", "01.png"), "rb").read()).hexdigest()
    expected = {"recordrecover": "01fa485207badfd739a27fc40fc148a29aaa1c2fb624f66d6d47d11b9545a40d",
                "recordrecover13": "8f45ae61cf60627c6d4c4eddd97c0402a46112fbfb5250a9f474e42988bab4f7",
                "recordrecover14": "445c953ce83cf2c302be7703171e5c09b0f3bede3612083cb85c0669376f89ec"}
    check("legacy result still exports the original QR", digest == expected[STORY], digest)


recordrecover13 = recordrecover14 = recordrecover


RECORD_WIDTH = {b"CP16": 80, b"CP17": 80, b"CP18": 96, b"CP19": 112, b"CP20": 152, b"CP21": 168,
                b"CP22": 176, b"CP23": 224, b"CP24": 248, b"CP25": 280, b"CP26": 280, b"CP27": 280,
                b"CP28": 280, b"CP29": 280, b"CP30": 280, b"CP31": 280}


def recordrecover16():
    # A full-size valid record and a newer, CRC-correct but impossible record.
    # CP16 mixes four routes at first. Later versions use direct imports exclusively.
    magic = ("CP" + STORY[-2:]).encode()
    layout = struct.Struct(f"<{RECORD_WIDTH[magic]}i")
    block = bytearray(32 + 121 * layout.size)
    struct.pack_into("<4s5I2i", block, 0, magic, 4, 120, 0, 121, 2789, 55, 66)
    for i in range(121):
        row = [-1] * 80
        row[0] = 990 if i < 120 else 1200
        row[1] = 60
        mixed = magic == b"CP16" and not i
        row[17:20] = [3, 5, 9] if mixed else [0, 0, 0]
        row[32:39] = [768, 864, 6, 3, 3, row[17], 0]
        row[48:51] = [3, 6, 1]
        if magic == b"CP16":
            row[72:] = [10 if mixed else 0, 12 if mixed else 46 * (i % 2), 3, 0, 1, 63, 64, 13]
        else:
            row[51:55] = [0, 0, 0, 0]
            row[72:] = [0, 30 if not i else 46 * (i % 2), 3, 0, 1, 4096 | 3840 | 63, 0, 13]
        if magic in (b"CP18", b"CP19", b"CP20"):
            # The first mask sets all sixteen bits. Alternate busy and idle
            # windows while six imports remain cached in both.
            if not i:
                row.extend([6, 21, 6, 15, 24, 30, 92, 5, 7, 7, 54, 17, 7, 25, 7, 6])
            else:
                frames = row[73]
                row.extend([0, 0, 0, 0, frames, frames, 2 * frames, 2 if frames else 0] + [0] * 7 + [6])
        if magic in (b"CP19", b"CP20"):
            # All 16 bits in the new mask, then alternating idle and busy windows.
            n = row[73]
            row[29:31] = [46 if not i else n, n]
            row[8] = 3 if n else -1
            if not i:
                row.extend([11, 13, 3, 4, 1, 33, 45, 5, 30, 62, 8, 38, 3, 7, 15, 10])
            else:
                peak = int(n > 0)
                row.extend([0, 0, 0, 0, 0, n, n, peak, n, 2*n, 2*peak, n, peak, 0, 0, 0])
        if magic == b"CP20":
            row[41:45] = [17, 33 if n else -1, 0, 0]
            if not i:
                row[8], row[42], row[44] = 4, 166, 1
                row[93:95] = [53, 25]
                row[105:107], row[110] = [87, 22], 43
                row.extend([0, 3, 14, 24, 5, 1, 1, 1, 1, 1, 3, 2, 1, 1, 27, 6,
                            24, 72, 5, 50, 1, 3, 1, 0])
                # A new picture arrived after the request, before this swap.
                row.extend([166, 31, 2, 1, 17, 10, 20, 14, 9, 29, 7, 4, 1, 12, 10, 870])
            else:
                row.extend([0, 3, 0, n] + [0] * 12 + [n, 3*n] + [0] * 22)
        row[31] = row[17] + row[18] + row[72] + row[73]
        row[6] = round(row[31] * 1000 / row[0])
        if mixed:
            row[9], row[13], row[16], row[40], row[47] = 18, 8, 2, 8, 18
        layout.pack_into(block, 32 + i * layout.size, *row)
    put(HOME + "data\\fps-0.bin", block + struct.pack("<I", zlib.crc32(block)))
    struct.pack_into("<I", block, 4, 5)
    struct.pack_into("<I", block, 28, 99)
    field, bad = {b"CP18": (95, 33), b"CP19": (111, 1), b"CP20": (151, 1)}.get(magic, (79, 14))
    struct.pack_into("<I", block, 32 + 120 * layout.size + field * 4, bad)
    put(HOME + "data\\fps-1.bin", block + struct.pack("<I", zlib.crc32(block)))
    start(); place(4); advance(1000)
    check(f"restore all 121 {magic.decode()} rows and reject an invalid final row",
          now_is("resultSamples", "resultMs", "resultAvg10", "resultPartial", "resultP99") ==
          (121, 120000, 233, 0, 66), props)
    export_qr()
    expected = {b"CP16": "eb95c9e2c25b93bb52f9c8099cf9af8627869cc6f3bc869d8cb697ac83a7e443",
                b"CP17": "b04e553abc4d0b7c47116b995167cd11e73069eccd662c7a8ec6c51e8089c325",
                b"CP18": "223150d805799baf1adfb9505a9dfa56dde9874e602d0c674267af5cc1ad25b9",
                b"CP19": "ccd9513b54c7273a0a4707248db08c2fc425058a61e2adb20be4d9e183beaa4c"}
    if magic in expected:
        digest = hashlib.sha256()
        for page in range(1, props["resultPages"] + 1):
            with open(os.path.join(UNIT, "pages", "%02d.png" % page), "rb") as f:
                digest.update(f.read())
        check(f"all {magic.decode()} pages match the original release",
              digest.hexdigest() == expected[magic], digest.hexdigest())


recordrecover17 = recordrecover18 = recordrecover19 = recordrecover20 = recordrecover16


def recordflags16():
    magic = ("CP" + STORY[-2:]).encode()
    limit = 255 if magic == b"CP16" else 8191
    block = bytearray(32 + 121 * RECORD_WIDTH[magic] * 4)
    if magic in (b"CP18", b"CP19", b"CP20"):
        # A valid triple whose count times peak overflows a 32-bit int.
        struct.pack_into("<3i", block, 32 + 85 * 4, 1000000, 1000000, 1000000)
        struct.pack_into("<I", block, 32 + 95 * 4, 32)
    if magic in (b"CP19", b"CP20"):
        struct.pack_into("<3i", block, 32 + 101 * 4, 1000000, 1000000, 1000000)
    if magic == b"CP20":
        struct.pack_into("<4I", block, 32 + 112 * 4, 3, 7, 1000000, 1000000)
    for seq in (1, 2):
        struct.pack_into("<4s5I2i", block, 0, magic, seq, 60, 0, 1, 0, -1, -1)
        struct.pack_into("<I", block, 32, 999 + seq)
        struct.pack_into("<2i", block, 32 + 68 * 4, -1, -1)
        struct.pack_into("<I", block, 32 + 77 * 4, limit + seq - 1)
        put(HOME + f"data\\fps-{seq & 1}.bin", block + struct.pack("<I", zlib.crc32(block)))
    start(); place(4); advance(1000)
    check(f"{magic.decode()} accepts flag mask {limit} and rejects {limit + 1}",
          now_is("resultSamples", "resultMs") == (1, 1000), props)


recordflags17 = recordflags18 = recordflags19 = recordflags20 = recordflags16


def recordinvalid18():
    # Both CRCs are valid. The first total exceeds count * peak. The second
    # row is a gap carrying a metric instead of a missing value.
    magic = ("CP" + STORY[-2:]).encode()
    width = RECORD_WIDTH[magic]
    for seq in (1, 2):
        block = bytearray(32 + 121 * width * 4)
        struct.pack_into("<4s5I2i", block, 0, magic, seq, 60, 0, 1, 0, -1, -1)
        if seq == 1:
            struct.pack_into("<I", block, 32, 1000)
            struct.pack_into("<2i", block, 32 + 68 * 4, -1, -1)
            triple = 92 if magic == b"CP18" else 101
            struct.pack_into("<3i", block, 32 + triple * 4, 2, 3, 1)
        else:
            struct.pack_into(f"<{width}i", block, 32, 2501, *([-1] * (width - 2)), 0)
        put(HOME + f"data\\fps-{seq & 1}.bin", block + struct.pack("<I", zlib.crc32(block)))
    start(); place(4); advance(1000)
    check("invalid timings and populated gap metrics cannot be restored",
          now_is("resultSamples", "resultPages") == (0, 0), props)


recordinvalid19 = recordinvalid20 = recordinvalid18


def recordprofile20():
    # The IDs, sizes and checksums are valid. A profile change between
    # windows and an out-of-order swap snapshot both invalidate a slot.
    layout = struct.Struct("<152i")
    for seq in (1, 2):
        block = bytearray(32 + 121 * layout.size)
        struct.pack_into("<4s5I2i", block, 0, b"CP20", seq, 60, 0, 2, 1, 105, 105)
        row = [0] * RECORD_WIDTH[b"CP20"]
        row[0], row[6], row[31], row[73] = 1000, 1, 1, 1
        row[68:70] = [-1, -1]
        layout.pack_into(block, 32, *row)
        row[42], row[44] = 105, 1
        row[136:] = [105, 1, 0, 0, 30, 3, 12, 10, 8, 0, 0, 7, 2, 0, 0, 1850]
        if seq == 1: row[112] = 1
        else: row[143] = 13
        layout.pack_into(block, 32 + layout.size, *row)
        put(HOME + f"data\\fps-{seq & 1}.bin", block + struct.pack("<I", zlib.crc32(block)))
    start(); place(4); advance(1000)
    check("inconsistent profiles and inverted gap times cannot be restored",
          now_is("resultSamples", "resultPages") == (0, 0), props)


def recorderror():
    arm(30); advance(2300); Car.unplug(); advance(1500)
    check("report a failed save and keep RAM result", props["testError"] == 1 and props["resultSamples"] > 0, props)
    press(5, 1); advance(1200)
    check("do not present a stale QR on I/O failure", now_is("qrReady", "testError", "testState") == (0, 2, 0), props)


def texturefallback():
    connected(); live(); advance(1200)
    failure = Textures.failed
    check("out of memory on the second pair retries the same frame on the first pair",
          failure is not None and len(Textures.fresh) > failure[0] and Textures.fresh[failure[0]] == ((11, 12), failure[1]))
    check("the first pair keeps working with no further attempts to allocate the second",
          len(Textures.fresh) > 60 and all(pair == (11, 12) for pair, _ in Textures.fresh)
          and 3 <= len(Textures.allocations) <= 4 and Textures.next_id == 15, Textures.allocations[:8])
    check("fallback is logged once", the_log().count("[screen] single texture pair fallback") == 1)


def small():
    connected(first_size=False)
    check("an iPhone that was there before keeps its size, touches with it, and that is said", now_is("car", "size") == (2, 1) and picture_size() == Car.UNIT and told() == Car.OURS[:4], (props, told()))
    live((10, 56 + 188, 748, 480))
    Car.touch(9, (10, 244), (757, 723)); advance(3); press(3, 1); advance(200)
    check("touches count from the small picture's corner", Car.touches == [(1, 0, 0), (0, 747, 479)], Car.touches)
    check("the unit's player gets every picture of its own size", len(Car.sent) - Car.played < 2 and Car.player in ("waits", "reads"), (Car.played, len(Car.sent)))
    check_textures(480)
    advance(1200)
    check_strip("748x480", False)
    check_fps("the stock 480-row picture has no FPS counter", -1)
    Car.unplug(); advance(1500)
    check("the iPhone is pulled out: now the size is set", now_is("car", "size", "live") == (1, 2, 0) and picture_size() == Car.OURS and Decoder.freed == 1 and Car.says == [3], (props, Car.says))
    Car.connect(); check("and comes back with the full size, shown at once", until(lambda: props["pictureHeight"] == 856, 6000) and drawn["at"] == place_of(10, 56, 748, 856), props)
    advance(200)
    if BUILD_DIRECT:
        check("reconnect switches the stock image to imported decoder buffers",
              Share.fresh and all(d for _, d in Share.fresh))
    else: check_textures(856)
    check_strip("reconnection at 748x856", HAS_FPS)
    check_fps("reconnection starts with a fresh sample window", -1)


def menu():
    connected()
    w32(Car.QUEUE + 8, 4, 0, 0); soon_done.append((now + 40, lambda: w32(Car.QUEUE + 8, 8, 0, 2))); soon_done.append((now + 90, lambda: w32(Car.QUEUE + 8, 0, 0, 0)))
    live(); advance(1000)
    for name, first, wait in (("the reversing camera", 0, 5000), ("a call", 1, 3000), ("a message over the picture", 5, 2000)):
        n = len(Car.says); Car.menu(first); advance(wait)
        check(name + ": left alone", len(Car.says) == n and Car.get(0xC2ADC) == first, Car.says)
        Car.menu(6); given = len(Decoder.given); advance(4000)
        check("and after it the picture comes back", Car.says[n:] == [3] and len(Decoder.given) > given + 60 and Decoder.given[-1] in Car.sent[-3:], (Car.says[n:], len(Decoder.given) - given))
    Car.car_takes(0); advance(1500)
    check("the phone gives the screen back: the page is there again", props["live"] == 0 and Car.says[-1] == 3 and Decoder.freed == 1, (props, Car.says))
    advance(5000); check("and it stays", props["live"] == 0 and not Car.stream)
    live(); Car.menu(3); place(2); advance(1500)
    check("the unit's own CarPlay view comes: nothing is said against it", Car.says[-1] == 3 and Car.get(0xC2ADC) == 3 and Car.stream, Car.says)
    check("the menu was never asked to switch", not Car.asked_menu)


def camera_live():
    connected(); live(); advance(600)       # let the worker observe the live full view
    check("live full view before the interruption", now_is("layoutState", "car", "live") == (4, 2, 2)
          and Car.stream and not full_requests, (props, full_requests))


def camera_tile():
    camera_live()
    if STORY in ("cameralayout", "camerahome"):
        place(3); advance(1500 if STORY == "camerahome" else 100)
        Car.menu(0)
    else:
        Car.menu(0); advance(200); place(3)
    advance(7500 if STORY == "cameralong" else 800)
    if STORY == "camerarapid":
        Car.menu(6); advance(200); Car.menu(0); advance(900)
    check("camera keeps the screen, no premature restart or expansion",
          Car.get(0xC2ADC) == 0 and layout[-1] == 3 and not Car.stream and Car.says == [3]
          and not full_requests, (Car.says, full_requests))


def camera():
    camera_tile()
    status = 2 if STORY == "cameramedia" else 6
    released, decoded = now, Decoder.made
    Car.menu(status)
    check("one full view request only after the new stream produces a picture",
          until(lambda: full_requests, 5000) and len(full_requests) == 1
          and full_requests[0]["time"] > released and full_requests[0]["status"] == status
          and full_requests[0]["layout"] == 3 and full_requests[0]["phone"] and full_requests[0]["stream"]
          and full_requests[0]["decoded"] > decoded, full_requests)
    advance(8000 if STORY == "camerareject" else 500)
    check("no retry or self-grant while SysUI leaves the app in its tile", len(full_requests) == 1
          and now_is("layoutState", "live") == (3, 2) and drawn.get("at") == place_of(8, 320, 748, 576)
          and Car.says == [3, 3] and not Car.asked_menu, (full_requests, Car.says, props))
    if STORY == "camerareject": return
    drawn.pop("at", None); place(4); advance(500)
    check("SysUI grant restores the whole 748x856 picture", drawn.get("at") == place_of(10, 56, 748, 856)
          and drawn.get("part") == (1, 1) and now_is("live", "pictureWidth", "pictureHeight") == (2, 748, 856), props)
    way = [(600 - 10 * i, 500) for i in range(20)]
    Car.touch(1, *way); advance(500)
    check("a swipe reaches the resumed picture once, in full-view coordinates",
          Car.touches == [(int(i < len(way) - 1), x - 10, y - 56) for i, (x, y) in enumerate(way)], Car.touches)
    check("a tap works after recovery", tap(), Car.touches)
    place(3); advance(1500)
    check("manual Home after recovery stays Home", len(full_requests) == 1, full_requests)


cameramedia = cameralayout = cameralong = camerarapid = camerareject = camera


def cameraoverlay():
    camera_live()
    Car.menu(0); advance(200)
    Car.touch(9, *[(600 - 10 * i, 500) for i in range(20)]); advance(300)
    check("camera overlay still in layout 4 takes the swipe", layout[-1] == 4 and Car.get(0xC2ADC) == 0
          and not Car.fingers and not Car.touches, Car.fingers)
    decoded = Decoder.made
    Car.menu(6); advance(3000)
    check("no expansion or delayed camera swipe when already full",
          Car.stream and Decoder.made > decoded and not full_requests and not Car.fingers and not Car.touches,
          (full_requests, Car.fingers, Car.touches))
    check("new touches work once the overlay closes", tap(), Car.touches)


def cameraauto():
    camera_tile()
    Car.menu(6); place(4); advance(3000)
    check("SysUI already returned to full view", Car.stream and not full_requests, full_requests)
    place(3); advance(1500)
    check("the earlier camera does not undo a later Home action", not full_requests, full_requests)


def camerasilentlayout():
    global layout
    camera_live()
    Car.menu(0); advance(8500)     # the normal layout polling timer has expired
    layout = (8, 320, 748, 576, 8, 499, 3)    # SysUI sends no widget signals
    advance(500)
    check("no layout action while the camera owns the screen", not full_requests and props["layoutState"] == 4)
    Car.menu(6); advance(3000)
    check("a fresh layout read discovers the tile and requests full view once",
          len(full_requests) == 1 and props["layoutState"] == 3 and full_requests[0]["layout"] == 3,
          (full_requests, props))
    layout = (10, 56, 748, 856, 10, 56, 4)
    advance(1000)
    check("an unsignalled SysUI grant is drawn at full size without another request",
          len(full_requests) == 1 and props["layoutState"] == 4 and drawn.get("at") == place_of(10, 56, 748, 856),
          (full_requests, drawn.get("at")))


def camerachanging():
    camera_tile()
    emit("notifyWillSetWidgetState()"); Car.menu(6); advance(2200)
    check("no full request in the middle of an HMI transaction", Car.stream and not full_requests, full_requests)
    emit("notifyDidSetWidgetState()"); advance(600)
    check("the settled tile gets a single request", len(full_requests) == 1, full_requests)


def camerasecond():
    camera_tile()
    Car.menu(6); advance(2500)
    check("first interruption gets one request", len(full_requests) == 1, full_requests)
    place(4); advance(1000)
    Car.menu(0); place(3); advance(2000)
    check("no request during the second camera session", len(full_requests) == 1, full_requests)
    Car.menu(6); advance(3000)
    check("the second interruption gets its own request", len(full_requests) == 2, full_requests)


def cameranoframe():
    camera_tile()
    decoded = Decoder.made
    Car.paused = True
    Car.menu(6); advance(6500)
    check("stream flag alone cannot expand a stale picture",
          Car.stream and Decoder.made == decoded and not full_requests, (Car.stream, full_requests))
    Car.paused = False
    advance(2000)
    check("a late picture after the return window leaves the tile alone",
          Decoder.made > decoded and not full_requests, full_requests)


def camerahome():
    camera_tile()
    Car.menu(6); advance(4000)
    check("Home before the camera keeps the resumed picture in its tile",
          Car.stream and Car.says == [3, 3] and not full_requests, (Car.says, full_requests))


def camerahomedismiss():
    # Home is handled by SysUI. The app sees only the camera/menu and widget
    # notifications, whose order relative to the first picture is not fixed.
    camera_live()
    Car.menu(0); advance(1100)
    decoded = Decoder.made
    if STORY == "camerahomelate":
        emit("notifyWillSetWidgetState()")
        Car.menu(6); advance(100)
        emit("notifyDidSetWidgetState()")   # old full layout still reported
        advance(1240)
        check("fresh picture precedes the Home tile", Decoder.made > decoded and
              props["layoutState"] == 4 and not full_requests, full_requests)
        place(3)
    else:
        if STORY == "camerahomebounce":
            place(3); place(4)              # temporary full layout under the camera
        elif STORY == "camerahomereopen":
            place(2); press(2, 0)          # QML onShownChanged
            advance(150)
        place(3)
        if STORY in ("camerahomereopen", "camerahometap"):
            advance(400); emit("fullScreenAsked()")    # QML opening timer or tile tap
            advance(100)
            if STORY == "camerahomereopen": press(2, 1)
        advance(550)
        check("Home does not cover the camera or restart its suspended stream",
              not full_requests and Car.get(0xC2ADC) == 0 and not Car.stream, full_requests)
        Car.menu(6)
    advance(2000)
    check("Home dismissing the camera restores once after a fresh picture",
          len(full_requests) == 1 and full_requests[0]["layout"] == 3 and full_requests[0]["status"] == 6
          and full_requests[0]["phone"] and full_requests[0]["stream"] and full_requests[0]["decoded"] > decoded,
          full_requests)
    place(4); advance(900)
    check("the grant restores the full view and touch input",
          drawn.get("at") == place_of(10, 56, 748, 856) and tap() and len(full_requests) == 1,
          (drawn.get("at"), full_requests))


camerahomelate = camerahomebounce = camerahomereopen = camerahometap = camerahomedismiss


def camerahomeafter():
    camera_live()
    Car.menu(0); advance(1100); Car.menu(6); advance(2200)
    check("camera has closed and full playback has settled", Car.stream and not full_requests)
    place(3); advance(2000)
    check("a subsequent normal Home stays in the tile", props["layoutState"] == 3 and not full_requests,
          full_requests)
    emit("fullScreenAsked()")
    check("a later deliberate tile tap can still open full view",
          len(full_requests) == 1 and full_requests[0]["layout"] == 3, full_requests)


def cameraunplug():
    camera_tile()
    Car.unplug(); advance(1200); Car.menu(6); advance(1200)
    check("unplug cancels recovery", props["car"] == 1 and not full_requests, (props, full_requests))
    Car.connect(); advance(4000)
    check("no pending expansion follows the next connection", Car.phone() and not full_requests, full_requests)


def camerastop():
    camera_tile()
    if STORY == "cameraclosed": place(2)
    else: press(2, 0)
    advance(1000); Car.menu(6); advance(3000)
    check("stopped or closed view stays inactive after camera release",
          props["live"] == 0 and not Car.stream and not full_requests, (props, full_requests))


cameraclosed = camerastop


def cameracall():
    camera_tile()
    status = {"cameracall": 1, "camerapopup": 5, "cameraoff": 4, "cameranative": 3}[STORY]
    Car.menu(status); advance(1500)
    check("intervening menu is left alone", Car.get(0xC2ADC) == status and Car.says == [3]
          and not full_requests, (Car.says, full_requests))
    Car.menu(6); advance(4000)
    check("a later normal screen cannot revive the old camera request", not full_requests, full_requests)


camerapopup = cameraoff = cameranative = cameracall


def cameraread():
    camera_live()
    Car.status_unavailable = True
    advance(200); place(3); advance(600)
    Car.status_unavailable = False
    advance(3500)
    check("an unreadable status is not evidence of camera status zero",
          Car.status_failures > 0 and Car.get(0xC2ADC) == 6 and not full_requests,
          (Car.status_failures, full_requests))


def jam():
    Car.plays = False
    connected(first_size=False); live((10, 56 + 188, 748, 480)); advance(30000)
    check("a player that does not read does not hold up the picture", len(Decoder.given) > 850 and Decoder.given == Car.sent[:len(Decoder.given)] and Car.lost < 3, (len(Decoder.given), len(Car.sent), Car.lost))
    check("said once", the_log().count("the ring is emptied") == 1)


def silent():
    Car.answers = False
    connected(); press(2, 1)
    check("DiPO.exe does not answer", until(lambda: props["live"] == -2, 8000), props)
    check("the screen's owner is as before, and the queue is free", Car.get(Car.SCREEN + 0x1C) == 0 and u32(Car.QUEUE + 16) == 0)
    advance(5000); check("it is not tried again by itself", the_log().count("asking the phone") == 1)


def nothing():
    Car.phone_sends = False
    connected(); press(2, 1)
    check("the phone sends nothing: three tries, then it is said", until(lambda: props["live"] == -3, 60000) and Car.says == [3, 6] * 3, (props, Car.says))
    check("no decoder was asked for", Decoder.comp == 0)


def gone():
    connected(); live(); Car.lives = False; running.remove("DiPO.exe"); advance(3000)
    check("DiPO.exe ends", now_is("car", "live") == (0, 0) and Decoder.freed == 1, props)
    Car.lives = True; running.insert(2, "DiPO.exe"); Car.stop(); Car.begin(); Car.connect()
    check("and is found again", until(lambda: props["car"] == 2 and props["size"] == 0, 5000), props)


def stale():
    connected(); Car.mem[0xD03BC] = 0; Car.menu(3); advance(2000)
    check("the unit's own CarPlay view has the picture", Car.stream and Car.asked_menu)
    n = len(Car.says); press(2, 1)
    check("the menu never said that it is gone: the picture is asked for anew, as it has no beginning", until(lambda: props["live"] == 2, 40000) and Car.says[n:] == [3, 6, 3], (props, Car.says))


def back():
    start(); Car.put(Car.CLIENT + 0x160, *Car.OURS); Car.connect(); advance(700); place(4); advance(500)
    check("the app ended meanwhile, and the iPhone has the full size", now_is("car", "size") == (2, 2), props)
    live()
    check("the menu does not switch to the unit's own CarPlay", len(Car.asked_phone) == 1 and not Car.asked_menu)


def busy():
    connected(); Car.slow = 9000; press(2, 1)
    check("DiPO.exe has something else to do for nine seconds", until(lambda: props["live"] == -2, 8000), props)
    advance(9000); Car.menu(2); advance(3000)
    check("late as it is, it does not ask the phone any more, and the unit's own CarPlay does not come up", not Car.asked_phone and not Car.asked_menu and Car.get(Car.SCREEN + 0x1C) == 0, (Car.asked_phone, Car.says))
    Car.busy = now + 9000; press(2, 1)
    check("nor when it does not even take the call", until(lambda: props["live"] == -2, 8000), props)
    advance(9000); Car.menu(6); advance(3000); check("again nothing comes up", not Car.asked_phone and not Car.asked_menu)
    live()


def leave():
    connected(); live()
    timers.clear(); threads.append(gui); gui.wake, gui.then = now, lambda: 0; advance(3000)
    check("the page is ended: the next iPhone gets the car's own size", picture_size() == Car.UNIT and told() == Car.UNIT[:4], (picture_size(), told()))
    check("and the program does end", "exit 0" in the_log() and gui not in threads)
    check("no mark is left", not os.path.exists(real(HOME + "data\\full-try")))


def own():
    connected(); Car.mem[0xD03BC] = 0; Car.menu(3); advance(3000)
    check("the unit's own CarPlay view asks for the large picture: its player gets none of it", Car.stream and len(Car.sent) > 50 and Car.played == 0 and Car.player == "waits", (len(Car.sent), Car.played, Car.player))


def faster():
    connected(); signal = Car.signal

    def first():
        Car.signal = signal
        if Car.player == "waits": Car.player = "reads"; soon_done.append((now + .5, Car.play))
        else: signal()
    Car.signal = first; live(); advance(5000)
    check("the unit's player is faster once and fails: the picture stays all the same", Car.player == "failed" and drawn["n"] > 100 and Car.lost == 0, (Car.player, drawn, Car.lost))


def tap(x=300, y=400, told=True):
    Car.touches.clear(); Car.touch(1, (x, y), (x, y)); advance(3)
    if told: press(3, 1)
    advance(700); return Car.touches == [(1, x - 10, y - 56), (0, x - 10, y - 56)]


def clock():
    global now
    connected(); live(); got = []
    for wait in (1, 30000, 34000, 40000, 66000, 100, 20000, 131000): now += wait; advance(300); got.append(tap())      # skipped, not run through
    check("taps arrive at any time, though the unit's touch times begin anew every 65.5 seconds", all(got), got)
    place(3); advance(1500); place(4); until(lambda: props["live"] == 2, 5000); advance(100); check("and after the home screen", tap())
    Car.unplug(); advance(1500); Car.connect(); advance(1500); press(2, 1); until(lambda: props["live"] == 2, 5000); check("and after the iPhone was unplugged", tap())


def swipes():
    connected(); live(); advance(500); named = lambda: len(Car.fingers)
    way = [(600 - 10 * i, 500) for i in range(40)]; Car.touch(1, *way); advance(1000)
    check("a swipe that the page is not told of arrives whole, and once", Car.touches == [(int(i < 39), x - 10, y - 56) for i, (x, y) in enumerate(way)] and named() == 1, Car.touches)
    check("a tap that the page is not told of does not: it may be the unit's own", not tap(told=False) and named() == 1, Car.touches)
    Car.touch(1, *[(700, 20 + 10 * i) for i in range(40)]); advance(1000)
    check("nor a swipe that comes in from outside the picture", named() == 1, Car.touches)
    advance(5000); press(3, 1); advance(1000)
    check("and those are not passed on later", named() == 1, Car.touches)
    check("then a tap as ever", tap())


def broken():
    connected(); live(); advance(2000); Car.stop(); n = len(Car.sent); advance(300)
    check("the stream ends by itself: the page says that it asks again", props["live"] == 1 and props["pictureHeight"] == 0, props)
    check("and the picture is back soon, with touches", until(lambda: props["live"] == 2, 4000) and len(Car.sent) > n and tap(), props)
    Car.phone_sends = False; Car.stop(); advance(3000); Car.unplug(); advance(2000); Car.phone_sends = True; Car.connect()
    check("the iPhone's connection ends too: once it is back, so is the picture, without a tap", until(lambda: props["live"] == 2, 8000), props)


def early():
    begin = Car.begin
    Car.begin = lambda: (begin(), Car.put(0xD0390, 2))          # the first iPhone is just connecting, and has not been told a size
    start(); check("the full size is set at once, without a tap", picture_size() == Car.OURS, picture_size())
    Car.connect(); advance(1200); check("so the first iPhone after the unit's start has the full size", Car.size == (748, 856) and now_is("car", "size") == (2, 2), (Car.size, props))
    place(4); live()
    check("a mark says that it is being tried", os.path.exists(real(HOME + "data\\full-try")))
    advance(60000); check("and is gone after a minute", not os.path.exists(real(HOME + "data\\full-try")))


def again():
    put(HOME + "data\\full-try"); put(HOME + "data\\plain-try"); [put(HOME + "data\\out\\view-000%d.log" % i, b"run %d" % i) for i in (1, 4, 5)]; os.makedirs(real("\\UH3\\CarPlay-logs")); start(); advance(1000)
    check("the unit went down within a minute of the last start: the size is left alone", not Car.written and props["size"] == 0, Car.written)
    check("nothing was drawn without anti-aliasing at the last start: it is on, and stays so", props.get("samples") == 8 and os.path.exists(real(HOME + "data\\plain-try")), props)
    check("but only this once", not os.path.exists(real(HOME + "data\\full-try")))
    press(1, 1); advance(600); check("and a tap sets it", picture_size() == Car.OURS)
    advance(400)
    check("next poll confirmed the full size", props.get("restoreStatus") == 3, props)
    writes = len(Car.written)
    press(1, 1)
    check("fresh verification even when armed", props.get("restoreStatus") == 1, props)
    advance(1000)
    check("confirmation is idempotent", props.get("restoreStatus") == 3 and len(Car.written) == writes, props)
    advance(12000); to = real("\\UH3\\CarPlay-logs"); check("the logs that are kept go to the stick, the older ones too", sorted(os.listdir(to)) == ["view-000%d.log" % i for i in (4, 5, 6)] and open(to + "/view-0005.log").read() == "run 5", os.listdir(to))


def tile():
    connected(); live(); advance(1500)
    if HAS_FPS: check_fps("the counter is active before leaving full view", 60, 1)
    place(3); drawn.pop("at", None); n = len(Decoder.given); advance(3000)
    check_strip("home tile", False)
    check_fps("tile video clears the FPS sample", -1)
    check("on the home screen its lower part goes on, all over the tile and in the same scale", drawn.get("at") == place_of(8, 320, 748, 576) and abs(drawn["part"][1] - 576 / 856) < 1e-6 and now_is("live", "pictureHeight") == (2, 856), (drawn.get("at"), props))
    check("without a new beginning", Car.says == [3] and len(Decoder.given) > n + 150 and Decoder.freed == 0, (Car.says, len(Decoder.given) - n))
    fingers = len(Car.fingers); Car.touch(1, (300, 600), (300, 600)); advance(3); press(3, 1); advance(300)
    Car.touch(1, *[(300, 520 + 8 * i) for i in range(40)]); advance(500)
    check("no touch there is passed on: the unit turns its pages with them", len(Car.fingers) == fingers and not Car.touches, Car.touches)
    place(4); advance(250)
    check_strip("restored full view", HAS_FPS)
    check_fps("the tile's swaps do not affect the next sample", -1)
    advance(1500)
    if HAS_FPS: check_fps("the counter restarts after returning to full view", 60, 1)
    check("nor in full view later", len(Car.fingers) == fingers, Car.touches)
    check("full view has the full size, and touches", drawn["at"] == place_of(10, 56, 748, 856) and drawn["part"] == (1, 1) and tap() and Car.says == [3], (drawn["at"], Car.says))
    Car.menu(0); place(3); advance(2000); Car.menu(6); check("after the reversing camera it comes back in the tile too", until(lambda: Car.says == [3, 3], 5000), Car.says)
    place(2); advance(1500); check("closed, the car has its screen back", props["live"] == 0 and Car.says[-1] == 6 and Decoder.freed == 1, Car.says)
    place(3); advance(1500); Car.menu(3); advance(600); place(3); n = len(Car.says); advance(6000)
    check("in the tile nothing is said against the unit's own CarPlay view", len(Car.says) == n, Car.says[n:])


def smalltile():
    connected(first_size=False); live((10, 56 + 188, 748, 480)); place(3); drawn.pop("at", None); advance(1000)
    check("a picture of the car's own size is there as a whole", drawn.get("at") == place_of(8, 320, 748, 480) and drawn["part"] == (1, 1), drawn)


def rival():
    owned.append("CarPlayCoreOwner"); start(); place(4); press(1, 1); press(2, 1); advance(3000)
    check("next to another app on this core nothing is touched", now_is("car", "size", "live") == (-3, 0, 0) and not Car.written and not Car.says, (props, Car.written))
    owned.clear(); running.append("Lysview.exe"); advance(5000)
    check("nor next to Lysview, which does not know of the name", props["car"] == -3 and not Car.written, props)
    running.remove("Lysview.exe"); check("once it is gone, all is as ever", until(lambda: props["car"] == 1 and picture_size() == Car.OURS, 6000), props)


def other():
    start(); place(4); advance(300); Car.connect(); press(1, 1); press(2, 1); advance(3000)
    check("another DiPO.exe is not touched", now_is("car", "size", "live") == (-2, 0, 0) and not Car.written and not Car.says, (props, Car.written))


def closed():
    start(); place(4); press(1, 1); press(2, 1); advance(3000)
    check("no way in", props["car"] == -1 and not Car.written, props)


def refused():
    start(); place(4); press(1, 1); advance(600)
    check("nothing can be written: said, and nothing more is tried", now_is("car", "size") == (-1, 0), props)
    Car.connect(); advance(700); press(2, 1); advance(3000); check("not by Show CarPlay either", not Car.says and props["live"] == 0)


print("----", STORY)
load_cases("connect")
globals()[STORY]()
broken = [hex(a) for a, n in sizes.items() if bytes(uc.mem_read(a + n, 16)) != b"\xA5" * 16]
check("no write behind a block of memory", not broken, broken)
errors = [x for x in the_log().splitlines() if "ERROR" in x or " there is no " in x]
if STORY == "texturefallback": errors = [x for x in errors if "[screen] single texture pair fallback" not in x]
if STORY == "bufalloc": errors = [x for x in errors if "[video] buffer 4 of port 1: 80001000" not in x]
if VERBOSE: print(the_log())
check("no errors in the log but those expected", STORY in ("broken", "silent", "busy", "nothing", "gone", "stale", "other", "closed", "refused") or not errors, errors)
sys.exit(1 if fails else 0)
