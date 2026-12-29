/* Private to carplay.c. Parked, explicitly armed, fixed map tests.
 * No programmable target, payload, repeat or fallback input path. Only
 * the GUI can issue DOWN or MOVE. The existing touch thread can issue
 * a safety UP even when GUI delivery stalls. Never call Qt under this lock.
 */
static lock probe_lock;
enum { P_COUNT = 1, P_DRAG, P_OBSERVE, P_DONE, P_UNSUPPORTED, P_ABORT, P_FAILED };
enum { P_NO_INPUT = 1, P_NO_CHECK, P_GEOMETRY, P_FOCUS, P_OWNER, P_STOP,
       P_EXTRA, P_LATE, P_REJECT, P_UP_FAILED, P_CANCEL, P_LAYOUT, P_HELD,
       P_NO_FILTER, P_INTERNAL };
enum { P_SCREEN_W = 768, P_SCREEN_H = 1024, P_STEPS = 20, P_LIMIT_MS = 150 };
enum { A_SEND = 1, A_METRIC = 2, A_FORE = 4, A_POINT = 8, A_OWNER = 16, A_KEY = 32 };
enum { C_CE = 1, C_QT = 2, C_HWND = 4, /* 8 = sync thread, added by the GUI */
       C_GEOMETRY = 16, C_FORE = 32, C_OWNER = 64, C_PATH = 128, C_CONFLICT = 256, C_TESTED = 512 };
/* Windows CE ARM32 INPUT with the MOUSEINPUT member active. No timestamps,
 * extra information or caller-supplied coordinates. */
typedef struct { DWORD type; LONG x, y; DWORD data, flags, time, extra; } probe_input;
_Static_assert(sizeof(probe_input) == 28, "ARM32 INPUT");

static struct {
  HANDLE ce;
  UINT (*send)(UINT, probe_input *, int);
  int (*metric)(int);
  HWND (*foreground)(void);
  HWND (*at)(POINT);
  DWORD (*owner)(HWND, DWORD *);
  DWORD (*key)(int); /* Use only bit 15, regardless of ARM result extension. */
  HDC (*dc)(HWND);
  int (*caps)(HDC, int);
  int (*release_dc)(HWND, HDC);
  BOOL (*rect)(HWND, RECT *);
} input_api;
/* CP26/CP27. One row per driver. Only observed events populate the Qt and
 * routing counters. No coordinates or handles enter the recording. */
enum { AB_WAIT, AB_DRAG = 2, AB_SENT, AB_MISSING, AB_TARGET,
       AB_REJECT = 7, AB_STOP, AB_UP_FAILED, AB_NO_PRESS };
typedef struct {
  int status, sent, up, down_n, move_n, release_n, cancel_n, contacts, forwarded;
  int zero, nonzero, hover_sent, hover_seen, start, end, accepted; /* hover fields reserved, zero since CP27 */
} ab_result;
_Static_assert(sizeof(ab_result) == 16 * sizeof(int), "A/B method");
static struct {
  int mode, state, reason, caps, sent, up;
  probe_info info;
  int attempts, up_attempts, rejected;
  int down_n, move_n, release_n, cancel_n, contacts, forwarded, held;
  u32 origin, first, last, gui, previous, worker_at, contact_tick;
  HWND window, own_window;
  int needs_up;
  ab_result ab[2];
  int qt_up, dispatching;
  int visit_counts[6], visit_dirs[6], press_stage, route_zero, route_nonzero;
} probe;

static void probe_load(void)
{
  static int looked;
  if (looked) return;
  looked = 1;
  HANDLE ce = LoadLibraryW(L"coredll.dll");
  if (!ce) return;
  input_api.ce = ce;
  input_api.send = GetProcAddressW(ce, L"SendInput");
  input_api.metric = GetProcAddressW(ce, L"GetSystemMetrics");
  input_api.foreground = GetProcAddressW(ce, L"GetForegroundWindow");
  input_api.at = GetProcAddressW(ce, L"WindowFromPoint");
  input_api.owner = GetProcAddressW(ce, L"GetWindowThreadProcessId");
  input_api.key = GetProcAddressW(ce, L"GetAsyncKeyState");
  input_api.dc = GetProcAddressW(ce, L"GetDC");
  input_api.caps = GetProcAddressW(ce, L"GetDeviceCaps");
  input_api.release_dc = GetProcAddressW(ce, L"ReleaseDC");
  input_api.rect = GetProcAddressW(ce, L"GetWindowRect");
}

static int probe_owned(u32 now)
{
  u32 valid = __atomic_load_n(&probe_owner_at, __ATOMIC_ACQUIRE);
  return valid && (int)(now - valid) >= -10 && (int)(now - valid) <= 150 &&
         !__atomic_load_n(&probe_owner_lost, __ATOMIC_ACQUIRE) &&
         !__atomic_load_n(&touches_paused, __ATOMIC_ACQUIRE) && !ending &&
         carplay_link == LINK_PHONE && carplay_live == LIVE_YES && full == PLACE_FULL &&
         carplay_w == FULL_W && carplay_h == FULL_H && carplay_x == FULL_X &&
         carplay_y == FULL_Y && carplay_allow_full_request() && !screen_direct_status();
}

static void probe_geometry(probe_info *d)
{
  if (!input_api.metric) return;
  int w = input_api.metric(0), h = input_api.metric(1);
  d->width = w > 0 && w <= 65535 ? w : 0;
  d->height = h > 0 && h <= 65535 ? h : 0;
  d->checks |= C_GEOMETRY;
}

/* Disconnected diagnosis is read-only. It never checks a map, sends an
 * event, reserves a trial or authorizes a later live check. */
static u32 probe_inspect(const probe_identity *id, probe_info *d)
{
  probe_load();
  memset(d, 0, sizeof *d);
  d->apis = id->apis | (input_api.send ? A_SEND : 0) | (input_api.metric ? A_METRIC : 0) |
            (input_api.foreground ? A_FORE : 0) | (input_api.at ? A_POINT : 0) |
            (input_api.owner ? A_OWNER : 0) | (input_api.key ? A_KEY : 0);
  d->checks = (id->ce_id ? C_CE : 0) | (id->qt_id ? C_QT : 0) | (id->own_window ? C_HWND : 0);
  probe_geometry(d);
  u32 gui = id->ce_id ? id->ce_id : id->qt_id;
  if (id->ce_id && id->qt_id && id->ce_id != id->qt_id) {
    gui = 0;
    d->checks |= C_CONFLICT;
  } else if (gui) {
    d->route = id->ce_id ? 1 : 2;
  } else if (id->own_window && input_api.owner) {
    /* An HWND from this QQuickView is a separate anchor. Never infer
     * our own identity from whichever window happens to be in front. */
    gui = input_api.owner(id->own_window, 0);
    if (gui) d->route = 3;
  }
  if (!input_api.send) d->reason = P_NO_INPUT;
  else if (d->checks & C_CONFLICT) d->reason = P_INTERNAL;
  else if (!gui || !input_api.metric || !input_api.key || !input_api.foreground ||
           !input_api.owner || !input_api.at) d->reason = P_NO_CHECK;
  else if (d->width != P_SCREEN_W || d->height != P_SCREEN_H) d->reason = P_GEOMETRY;
  else if (!(d->apis & PROBE_FILTER)) d->reason = P_NO_FILTER;
  return gui;
}

void carplay_probe_preflight(const probe_identity *id, probe_info *info)
{
  probe_inspect(id, info);
}

/* CP23 uses unsigned fields. Keep negative window origins distinct from
 * missing observations by biasing only the origins of valid boxes. */
static void display_size(int *v, int source, int w, int h)
{
  if (w < 1 || w > 65535 || h < 1 || h > 65535) return;
  v[0] |= 64 << source;
  v[1 + 2 * source] = w;
  v[2 + 2 * source] = h;
}

static void display_box(int *v, int source, const int box[4])
{
  int *p = v + 5 + 4 * (source - 2);
  if (box[0] < -32768 || box[0] > 32767 || box[1] < -32768 || box[1] > 32767 ||
      box[2] < 1 || box[2] > 65535 || box[3] < 1 || box[3] > 65535) return;
  v[0] |= 64 << source;
  p[0] = box[0] + 32768;
  p[1] = box[1] + 32768;
  p[2] = box[2];
  p[3] = box[3];
}

static POINT probe_point(int step)
{
  POINT pt = { 504 - step * 12, 484 };
  return pt;
}

/* CP24. Resolve these only on a live Screen check or Manual reference.
 * The automatic gesture keeps its original raw-pixel checks. */
static struct {
  BOOL (*client)(HWND, RECT *);
  BOOL (*map)(HWND, POINT *);
  BOOL (*back)(HWND, POINT *);
  BOOL (*child)(HWND, HWND);
} path_api;

static void path_load(void)
{
  static int looked;
  HANDLE ce = input_api.ce;
  if (looked || !ce) return;
  looked = 1;
  path_api.client = GetProcAddressW(ce, L"GetClientRect");
  path_api.map = GetProcAddressW(ce, L"ClientToScreen");
  path_api.back = GetProcAddressW(ce, L"ScreenToClient");
  path_api.child = GetProcAddressW(ce, L"IsChild");
}

enum { WIN_NONE = 1, WIN_OWN, WIN_CHILD, WIN_GUI, WIN_OTHER, WIN_UNKNOWN };

static int path_kind(const probe_identity *id, POINT point)
{
  HWND own = id->own_window;
  if (!own || !input_api.at) return 0;
  HWND hit = input_api.at(point);
  if (!hit) return WIN_NONE;
  if (hit == own) return WIN_OWN;
  if (path_api.child && path_api.child(own, hit)) return WIN_CHILD;
  if (!input_api.owner || (id->ce_id && id->qt_id && id->ce_id != id->qt_id)) return WIN_UNKNOWN;
  u32 gui = id->ce_id ? id->ce_id : id->qt_id;
  if (!gui) gui = input_api.owner(own, 0);
  u32 thread = input_api.owner(hit, 0);
  if (!gui || !thread) return WIN_UNKNOWN;
  if (thread != gui) return WIN_OTHER;
  return path_api.child ? WIN_GUI : WIN_UNKNOWN;
}

/* Run once for each fixed point, and separately for the two local press
 * observations. A failed conversion may have modified its in/out argument.
 * Never query that value or substitute the unconverted point for it. */
void carplay_probe_compare(const probe_identity *id, int x, int y, int *out)
{
  POINT point = { x, y };
  out[0] = 1;
  out[1] = path_kind(id, point);
  out[2] = 0;
  if (!id->own_window || !path_api.map || !path_api.map(id->own_window, &point)) return;
  out[0] |= 2;
  out[2] = path_kind(id, point);
  if (path_api.back && path_api.back(id->own_window, &point)) {
    out[0] |= 4;
    if (point.x == x && point.y == y) out[0] |= 8;
  }
}

static void display_path(const probe_identity *id, int *p)
{
  path_load();
  /* Preserve the one-shot Start and Manual observations at 18..23. */
  memset(p, 0, 18 * sizeof *p);
  p[0] = (path_api.client ? 1 : 0) | (path_api.map ? 2 : 0) |
         (path_api.back ? 4 : 0) | (path_api.child ? 8 : 0);
  HWND own = id->own_window;
  if (!own) return;
  RECT r = {0};
  if (path_api.client && path_api.client(own, &r) && !r.left && !r.top &&
      r.right > 0 && r.right <= 65535 && r.bottom > 0 && r.bottom <= 65535) {
    p[0] |= 16;
    p[1] = r.right;
    p[2] = r.bottom;
  }
  POINT origin = {0};
  if (path_api.map && path_api.map(own, &origin) &&
      origin.x >= -32768 && origin.x <= 32767 && origin.y >= -32768 && origin.y <= 32767) {
    p[0] |= 32;
    p[3] = origin.x + 32768;
    p[4] = origin.y + 32768;
  }
  if (!input_api.at) return;
  p[0] |= 64;
  int mapped = 0;
  for (int i = 0; i <= P_STEPS; ++i) {
    POINT pt = probe_point(i);
    int sample[3];
    carplay_probe_compare(id, pt.x, pt.y, sample);
    ++p[4 + sample[1]];
    if (sample[2]) {
      ++mapped;
      ++p[10 + sample[2]];
      if (sample[0] & 8) ++p[17];
    }
  }
  if (mapped == P_STEPS + 1) p[0] |= 128;
  if (mapped && path_api.back) p[0] |= 256;
}

/* GUI thread only, outside the input lock. Read the six sources separately.
 * No part of this snapshot approves a target, picks a scale or sends input. */
void carplay_probe_display(const probe_identity *id, const display_boxes *boxes,
                           const probe_info *preflight, u32 elapsed, int *v, int *path)
{
  enum { HORZ = 8, VERT = 10 }; /* GetDeviceCaps HORZRES / VERTRES */
  memset(v, 0, DISPLAY_FIELDS * sizeof *v);
  probe_load();
  if (input_api.metric) {
    probe_info sample = {0};
    if (!preflight) probe_geometry(&sample);
    const probe_info *m = preflight ? preflight : &sample;
    v[0] |= 1;
    display_size(v, 0, m->width, m->height);
  }
  if (input_api.dc && input_api.caps && input_api.release_dc) {
    v[0] |= 2;
    HDC dc = input_api.dc(0);
    if (dc) {
      int w = input_api.caps(dc, HORZ), h = input_api.caps(dc, VERT);
      input_api.release_dc(0, dc);
      display_size(v, 1, w, h);
    }
  }
  HWND own = id->own_window;
  if (input_api.rect) {
    RECT r = {0};
    v[0] |= 4;
    if (own && input_api.rect(own, &r) && r.right > r.left && r.bottom > r.top) {
      int box[] = { r.left, r.top, (int)((u32)r.right - (u32)r.left),
                                 (int)((u32)r.bottom - (u32)r.top) };
      display_box(v, 2, box);
    }
  }
  if (boxes->qt_available) {
    v[0] |= 8;
    display_box(v, 3, boxes->qt);
  }
  if (boxes->layout_available) {
    v[0] |= 16;
    display_box(v, 4, boxes->layout);
  }
  int viewport[4];
  if (screen_viewport(viewport, !preflight)) {
    v[0] |= 32;
    display_box(v, 5, viewport);
  }
  if (preflight) return;
  v[23] = elapsed > 1000000 ? 1000000 : (int)elapsed;
  /* Compare only against this view. All 21 fixed points can be queried
   * without moving the pointer, even on a unit reporting 1 x 1. */
  HWND fore = input_api.foreground ? input_api.foreground() : 0;
  if (fore) v[21] |= 1;
  if (path) display_path(id, path);
  if (!own) return;
  if (fore == own) v[21] |= 2;
  u32 gui = id->ce_id ? id->ce_id : id->qt_id;
  if (gui && (!id->qt_id || gui == id->qt_id) && input_api.owner) {
    u32 owner = input_api.owner(own, 0);
    if (owner) v[21] |= 4;
    if (owner == gui) v[21] |= 8;
  }
  if (input_api.at) {
    v[21] |= 16;
    /* CP23 and CP24 must describe the very same raw queries. */
    if (path) v[22] = path[4 + WIN_OWN];
    else for (int i = 0; i <= P_STEPS; ++i)
      if (input_api.at(probe_point(i)) == own) ++v[22];
    if (v[22] == P_STEPS + 1) v[21] |= 32;
  }
}

/* No alternative identity is tried after a mismatch. A dialog can have
 * the same thread as the map, so require our Qt HWND too when available. */
static int probe_target(int step)
{
  probe_info *d = &probe.info;
  d->checks &= ~(C_FORE | C_OWNER | C_PATH | C_TESTED);
  probe.caps &= ~16;
  if (!(probe.caps & 2) || !(probe.caps & 8) || !input_api.key) return P_NO_CHECK;
  probe_geometry(d);
  if (d->width != P_SCREEN_W || d->height != P_SCREEN_H) {
    probe.caps &= ~4;
    return P_GEOMETRY;
  }
  d->checks |= C_TESTED;
  HWND window = input_api.foreground();
  if (!window) return P_FOCUS;
  d->checks |= C_FORE;
  if ((probe.own_window && window != probe.own_window) || (probe.window && window != probe.window) ||
      input_api.owner(window, 0) != probe.gui) return P_FOCUS;
  d->checks |= C_OWNER;
  for (int i = step < 0 ? 0 : step; i <= (step < 0 ? P_STEPS : step); ++i) {
    if (input_api.at(probe_point(i)) != window) return P_FOCUS;
  }
  probe.window = window;
  d->checks |= C_PATH;
  probe.caps |= 16;
  return 0;
}

static void ab_finish(ab_result *a, int status, u32 now)
{
  a->status = status;
  a->end = (int)(now - probe.origin);
}

/* UP never changes pointer position. A rejected UP receives one release-only
 * retry. A failed DOWN never schedules moves. */
static int probe_release(u32 now)
{
  if (!probe.needs_up) return 1;
  probe.needs_up = 0;
  int ab = probe.mode == PROBE_AB;
  if (!ab) probe.last = now - probe.origin;
  probe_input up = { .flags = 4 };
  for (int tries = 0; tries < 2; ++tries) {
    if (!ab) { ++probe.attempts; ++probe.up_attempts; }
    if (input_api.send(1, &up, sizeof up) == 1) {
      if (ab) {
        probe.ab[1].up = 1;
        ++probe.ab[1].accepted;
      } else {
        probe.up = 1;
        ++probe.sent;
      }
      return 1;
    }
    if (!ab) ++probe.rejected;
  }
  return 0;
}

static void probe_stop(u32 now, int reason)
{
  if (probe.state >= P_DONE) return;
  if (!probe_release(now)) reason = P_UP_FAILED;
  probe.reason = reason;
  if (probe.mode == PROBE_AB) {
    for (int i = 0; i < 2; ++i) {
      ab_result *a = probe.ab + i;
      if (a->status < AB_SENT)
        ab_finish(a, reason == P_UP_FAILED && i && a->sent ? AB_UP_FAILED : reason == P_FOCUS ? AB_TARGET : AB_STOP, now);
    }
    probe.state = P_ABORT;
    return;
  }
  probe.state = reason == P_REJECT || reason == P_UP_FAILED ? P_FAILED :
                reason == P_NO_INPUT || reason == P_NO_CHECK || reason == P_GEOMETRY ||
                reason == P_NO_FILTER || reason == P_INTERNAL ? P_UNSUPPORTED : P_ABORT;
}

static void probe_watch(u32 now)
{
  lock_in(&probe_lock);
  probe.worker_at = now;
  if (probe.needs_up) {
    if (!probe_owned(now)) probe_stop(now, P_OWNER);
    else if ((int)(now - probe.previous) > P_LIMIT_MS) probe_stop(now, P_LATE);
  }
  lock_out(&probe_lock);
}

/* Six four-second windows. Derive the bucket from the observation tick,
 * even if a delayed GUI beat makes the visible cue change a little late.
 * Each nibble saturates at 15, while the original totals remain exact. */
static int visit_stage(u32 tick)
{
  u32 i = (tick - probe.origin) / 4000;
  return i < 6 ? (int)i : 5;
}

static void visit_count(u32 tick, int shift)
{
  if (probe.mode != PROBE_VISIT) return;
  int *word = probe.visit_counts + visit_stage(tick);
  if (((*word >> shift) & 15) < 15) *word += 1 << shift;
}

void carplay_probe_direction(int bit)
{
  if (bit != 1 && bit != 2 && bit != 4 && bit != 8 && bit != 16) return;
  lock_in(&probe_lock);
  if (probe.mode == PROBE_VISIT && probe.held && probe.state < P_DONE)
    probe.visit_dirs[probe.press_stage] |= bit;
  lock_out(&probe_lock);
}

/* Count only new eligible contact candidates after Start and outside
 * the reserved control. A routing call is not an iPhone acknowledgement. */
static void probe_contact(u32 down)
{
  lock_in(&probe_lock);
  if ((int)(down - probe.origin) > 0 && (!probe.contacts || down != probe.contact_tick)) {
    ++probe.contacts;
    if (probe.mode == PROBE_AB) {
      ab_result *a = &probe.ab[down - probe.origin >= 6000];
      if (++a->contacts > 1 || !a->sent || a->status != AB_DRAG) probe_stop(GetTickCount(), P_EXTRA);
    }
    visit_count(down, 8);
    probe.contact_tick = down;
    if (probe.state == P_COUNT || probe.mode == PROBE_SCREEN || (probe.mode == 2 && probe.contacts > 1))
      probe_stop(GetTickCount(), P_EXTRA);
  }
  lock_out(&probe_lock);
}

static void probe_forward(u32 down, int result)
{
  lock_in(&probe_lock);
  if ((int)(down - probe.origin) > 0) {
    ++probe.forwarded;
    if (probe.mode == PROBE_AB) {
      ab_result *a = &probe.ab[down - probe.origin >= 6000];
      ++a->forwarded;
      if (result) ++a->nonzero; else ++a->zero;
    }
    visit_count(down, 12);
    if (result) ++probe.route_nonzero;
    else ++probe.route_zero;
  }
  lock_out(&probe_lock);
}

void carplay_probe_begin(int mode, u32 now, const probe_identity *id, int arm_reason)
{
  probe_info info;
  u32 gui = probe_inspect(id, &info);
  lock_in(&probe_lock);
  memset(&probe, 0, sizeof probe);
  probe.mode = mode;
  probe.state = mode == PROBE_SCREEN || mode == PROBE_VISIT ? P_OBSERVE : P_COUNT;
  probe.origin = now;
  probe.gui = gui;
  probe.info = info;
  probe.own_window = id->own_window;
  probe.caps = (input_api.send ? 1 : 0) | (input_api.metric ? 2 : 0) |
               (info.width == P_SCREEN_W && info.height == P_SCREEN_H ? 4 : 0) |
               (gui && input_api.foreground && input_api.at && input_api.owner ? 8 : 0) |
               (info.apis & PROBE_FILTER ? 32 : 0) | (input_api.key ? 128 : 0);
  __atomic_store_n(&probe_owner_lost, 0u, __ATOMIC_RELEASE);
  __atomic_store_n(&probe_running, 1u, __ATOMIC_RELEASE);
  if (probe_owned(GetTickCount())) probe.caps |= 64;
  /* A failed recheck at arm time can veto Auto, never authorize it. */
  if (mode == PROBE_AB) {
    if (!(probe.caps & 64)) probe_stop(now, P_OWNER);
  } else if (mode == 2 && arm_reason) {
    probe_stop(now, arm_reason);
  } else if (mode != PROBE_SCREEN && mode != PROBE_VISIT) {
    int target = info.reason ? info.reason : probe_target(-1);
    if (mode == 2) {
      if (target) probe_stop(now, target);
      else if (!(probe.caps & 64)) probe_stop(now, P_OWNER);
    }
  }
  lock_out(&probe_lock);
}

void carplay_probe_note(int event)
{
  lock_in(&probe_lock);
  u32 now = GetTickCount();
  if (probe.mode == PROBE_AB) {
    int ce = now - probe.origin >= 6000;
    ab_result *a = &probe.ab[ce];
    if (event == PROBE_PRESS) {
      ++a->down_n;
      if (a->down_n > 1 || a->status != AB_DRAG || !a->sent || (!ce && !probe.dispatching))
        probe_stop(now, P_EXTRA);
    } else if (event == PROBE_MOVE) ++a->move_n;
    else if (event == PROBE_CANCEL) ++a->cancel_n;
    else ++a->release_n;
  }
  if (event == PROBE_PRESS) {
    ++probe.down_n;
    probe.held = 1;
    if (probe.mode == PROBE_VISIT) {
      probe.press_stage = visit_stage(now);
      visit_count(now, 0);
    }
    if ((probe.mode == 1 || probe.mode == PROBE_VISIT) && probe.down_n == 1)
      probe.first = now - probe.origin;
    if (probe.state == P_COUNT || probe.mode == PROBE_SCREEN ||
        (probe.mode == 2 && (probe.down_n > 1 || !probe.sent)))
      probe_stop(now, P_EXTRA);
  } else if (event == PROBE_MOVE) {
    ++probe.move_n;
  } else {
    probe.held = 0;
    if (probe.mode == 1 || probe.mode == PROBE_VISIT) probe.last = now - probe.origin;
    if (event == PROBE_CANCEL) {
      ++probe.cancel_n;
      probe_stop(now, P_CANCEL);
    } else {
      ++probe.release_n;
      visit_count(now, 4);
      if (probe.needs_up) probe_stop(now, P_EXTRA);
    }
  }
  lock_out(&probe_lock);
}

static void probe_step(u32 now)
{
  if (probe.state >= P_DONE) return;
  u32 elapsed = now - probe.origin;
  if (!probe_owned(now)) { probe_stop(now, P_OWNER); return; }
  if (probe.mode == PROBE_SCREEN) {
    if (elapsed >= 10000) probe.state = P_DONE;
    return;
  }
  /* One visit records real input even during rest or when a cue is missed.
   * It cannot fall through to the automatic path. */
  if (probe.mode == PROBE_VISIT) {
    if (elapsed >= FPS_VISIT_SECONDS * 1000u) {
      if (probe.held) probe_stop(now, P_HELD);
      else probe.state = P_DONE;
    } else probe.state = elapsed >= 4000 && elapsed < 20000 ? P_DRAG : P_OBSERVE;
    return;
  }
  if (elapsed < 2000) {
    if (probe.mode == 2) {
      int reason = probe_target(0);
      if (reason) probe_stop(now, reason);
    }
    return;
  }
  if (probe.mode == 1 || probe.state == P_OBSERVE) {
    if (elapsed >= 9000) {
      if (probe.held) probe_stop(now, P_HELD);
      else probe.state = P_DONE;
    } else if (probe.mode == 1) probe.state = elapsed < 8000 ? P_DRAG : P_OBSERVE;
    return;
  }
  if (probe.mode != 2) { probe_stop(now, P_INTERNAL); return; }
  /* Exactly one sample per GUI beat. Never compress overdue movements
   * into a burst. A stalled GUI has an independent release in probe_watch. */
  if (elapsed > 2800 || (!probe.sent && elapsed > 2150) ||
      (probe.sent && now - probe.previous > P_LIMIT_MS) ||
      !probe.worker_at || (int)(now - probe.worker_at) > P_LIMIT_MS) {
    probe_stop(now, P_LATE);
    return;
  }
  if (probe.sent && now - probe.previous < 15) return;
  if (probe.sent > P_STEPS) {
    if (!probe_release(now)) probe_stop(now, P_UP_FAILED);
    else probe.state = P_OBSERVE;
    return;
  }
  int step = probe.sent;
  int reason = probe_target(step ? step : -1);
  if (reason) { probe_stop(now, reason); return; }
  if (!step && (probe.held || (input_api.key(1) & 0x8000))) {
    probe_stop(now, P_HELD);
    return;
  }
  u32 tick = GetTickCount();
  if (tick - now > 50) { probe_stop(tick, P_LATE); return; }
  if (!probe_owned(tick)) { probe_stop(tick, P_OWNER); return; }
  POINT pixel = probe_point(step);
  probe_input point = {
    .x = (pixel.x * 65535 + 383) / (P_SCREEN_W - 1),
    .y = (pixel.y * 65535 + 511) / (P_SCREEN_H - 1),
    .flags = step ? 0x8001u : 0x8003u
  };
  ++probe.attempts;
  if (input_api.send(1, &point, sizeof point) != 1) {
    ++probe.rejected;
    probe_stop(tick, P_REJECT);
    return;
  }
  if (!step) probe.first = tick - probe.origin;
  probe.previous = tick;
  probe.needs_up = 1;
  probe.state = P_DRAG;
  ++probe.sent;
}

#include "touch_ab.h"

void carplay_probe_tick(u32 now, int stop_reason)
{
  lock_in(&probe_lock);
  if (stop_reason) probe_stop(now, stop_reason);
  else probe_step(now);
  lock_out(&probe_lock);
}

void carplay_probe_snapshot(int *v, int *visit)
{
  lock_in(&probe_lock);
  v[0] = probe.mode; v[1] = probe.state; v[2] = probe.reason; v[3] = probe.caps;
  v[4] = probe.sent; v[5] = probe.up; v[6] = probe.down_n; v[7] = probe.move_n;
  v[8] = probe.release_n; v[9] = probe.cancel_n; v[10] = probe.contacts; v[11] = probe.forwarded;
  v[12] = (int)probe.first; v[13] = (int)probe.last; v[14] = probe.held;
  v[15] = probe.mode == 2 ? P_STEPS + 2 : 0;
  v[16] = probe.info.apis; v[17] = probe.info.checks; v[18] = probe.info.route;
  v[19] = probe.info.width; v[20] = probe.info.height;
  v[21] = probe.attempts; v[22] = probe.up_attempts; v[23] = probe.rejected;
  if (visit && probe.mode == PROBE_AB) memcpy(visit, probe.ab, sizeof probe.ab);
  else if (visit) {
    for (int i = 0; i < 6; ++i) {
      visit[i] = probe.visit_counts[i];
      visit[i + 6] = probe.visit_dirs[i];
    }
    visit[12] = probe.route_zero;
    visit[13] = probe.route_nonzero;
  }
  lock_out(&probe_lock);
}

void carplay_probe_finish(void)
{
  lock_in(&probe_lock);
  __atomic_store_n(&probe_running, 0u, __ATOMIC_RELEASE);
  probe_stop(GetTickCount(), P_LAYOUT);
  lock_out(&probe_lock);
}
