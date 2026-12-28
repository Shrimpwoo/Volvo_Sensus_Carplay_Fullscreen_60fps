/* Private to carplay.c. Parked, explicitly armed, one-shot map test.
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
/* Windows CE ARM32 INPUT with the MOUSEINPUT member active. No timestamps,
 * extra information or caller-supplied coordinates. */
typedef struct { DWORD type; LONG x, y; DWORD data, flags, time, extra; } probe_input;
_Static_assert(sizeof(probe_input) == 28, "ARM32 INPUT");

static struct {
  UINT (*send)(UINT, probe_input *, int);
  int (*metric)(int);
  HWND (*foreground)(void);
  HWND (*at)(POINT);
  DWORD (*owner)(HWND, DWORD *);
  DWORD (*key)(int); /* Use only bit 15, regardless of ARM result extension. */
} input_api;
static struct {
  int mode, state, reason, caps, sent, up;
  int down_n, move_n, release_n, cancel_n, contacts, forwarded, held;
  u32 origin, first, last, gui, previous, worker_at, contact_tick;
  HWND window;
  int needs_up;
} probe;

static void probe_load(void)
{
  static int looked;
  if (looked) return;
  looked = 1;
  HANDLE ce = LoadLibraryW(L"coredll.dll");
  if (!ce) return;
  input_api.send = GetProcAddressW(ce, L"SendInput");
  input_api.metric = GetProcAddressW(ce, L"GetSystemMetrics");
  input_api.foreground = GetProcAddressW(ce, L"GetForegroundWindow");
  input_api.at = GetProcAddressW(ce, L"WindowFromPoint");
  input_api.owner = GetProcAddressW(ce, L"GetWindowThreadProcessId");
  input_api.key = GetProcAddressW(ce, L"GetAsyncKeyState");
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

/* Check both the foreground and actual target surface. Refuse to type
 * through a dialog or into another window, including after a layout change. */
static int probe_target(int step)
{
  if (!(probe.caps & 2) || !(probe.caps & 8) || !input_api.key) return P_NO_CHECK;
  if (input_api.metric(0) != P_SCREEN_W || input_api.metric(1) != P_SCREEN_H) return P_GEOMETRY;
  probe.caps |= 4;
  HWND window = input_api.foreground();
  if (!window || (probe.window && window != probe.window) ||
      input_api.owner(window, 0) != probe.gui) return P_FOCUS;
  for (int i = step < 0 ? 0 : step; i <= (step < 0 ? P_STEPS : step); ++i) {
    POINT pt = { 504 - i * 12, 484 };
    if (input_api.at(pt) != window) return P_FOCUS;
  }
  probe.window = window;
  probe.caps |= 16;
  return 0;
}

/* UP never changes pointer position. A rejected UP receives one release-only
 * retry. A failed DOWN never schedules moves. */
static int probe_release(u32 now)
{
  if (!probe.needs_up) return 1;
  probe.needs_up = 0;
  probe.last = now - probe.origin;
  probe_input up = { .flags = 4 };
  for (int tries = 0; tries < 2; ++tries) {
    if (input_api.send(1, &up, sizeof up) == 1) {
      probe.up = 1;
      ++probe.sent;
      return 1;
    }
  }
  return 0;
}

static void probe_stop(u32 now, int reason)
{
  if (probe.state >= P_DONE) return;
  if (!probe_release(now)) reason = P_UP_FAILED;
  probe.reason = reason;
  probe.state = reason == P_REJECT || reason == P_UP_FAILED ? P_FAILED :
                reason == P_NO_INPUT || reason == P_NO_CHECK || reason == P_GEOMETRY ||
                reason == P_NO_FILTER ? P_UNSUPPORTED : P_ABORT;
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

/* Count only new eligible contact candidates after Start and outside
 * the reserved control. A routing call is not an iPhone acknowledgement. */
static void probe_contact(u32 down)
{
  lock_in(&probe_lock);
  if ((int)(down - probe.origin) > 0 && (!probe.contacts || down != probe.contact_tick)) {
    ++probe.contacts;
    probe.contact_tick = down;
    if (probe.state == P_COUNT || (probe.mode == 2 && probe.contacts > 1))
      probe_stop(GetTickCount(), P_EXTRA);
  }
  lock_out(&probe_lock);
}

static void probe_forward(u32 down)
{
  lock_in(&probe_lock);
  if ((int)(down - probe.origin) > 0) ++probe.forwarded;
  lock_out(&probe_lock);
}

void carplay_probe_begin(int mode, u32 now, u32 gui, int filter)
{
  probe_load();
  lock_in(&probe_lock);
  memset(&probe, 0, sizeof probe);
  probe.mode = mode;
  probe.state = P_COUNT;
  probe.origin = now;
  probe.gui = gui;
  probe.caps = (input_api.send ? 1 : 0) | (input_api.metric ? 2 : 0) |
               (gui && input_api.foreground && input_api.at && input_api.owner ? 8 : 0) |
               (filter ? 32 : 0) | (input_api.key ? 128 : 0);
  __atomic_store_n(&probe_owner_lost, 0u, __ATOMIC_RELEASE);
  __atomic_store_n(&probe_running, 1u, __ATOMIC_RELEASE);
  if (probe_owned(now)) probe.caps |= 64;
  int target = probe_target(-1);
  if (mode == 2) {
    if (!input_api.send) probe_stop(now, P_NO_INPUT);
    else if (target) probe_stop(now, target);
    else if (!filter) probe_stop(now, P_NO_FILTER);
    else if (!(probe.caps & 64)) probe_stop(now, P_OWNER);
  }
  lock_out(&probe_lock);
}

void carplay_probe_note(int event)
{
  lock_in(&probe_lock);
  u32 now = GetTickCount();
  if (event == PROBE_PRESS) {
    ++probe.down_n;
    probe.held = 1;
    if (probe.mode == 1 && !probe.first) probe.first = now - probe.origin;
    if (probe.state == P_COUNT || (probe.mode == 2 && (probe.down_n > 1 || !probe.sent)))
      probe_stop(now, P_EXTRA);
  } else if (event == PROBE_MOVE) {
    ++probe.move_n;
  } else {
    probe.held = 0;
    if (probe.mode == 1) probe.last = now - probe.origin;
    if (event == PROBE_CANCEL) {
      ++probe.cancel_n;
      probe_stop(now, P_CANCEL);
    } else {
      ++probe.release_n;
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
  probe_input point = {
    .x = ((504 - step * 12) * 65535 + 383) / (P_SCREEN_W - 1),
    .y = (484 * 65535 + 511) / (P_SCREEN_H - 1),
    .flags = step ? 0x8001u : 0x8003u
  };
  if (input_api.send(1, &point, sizeof point) != 1) {
    probe_stop(tick, P_REJECT);
    return;
  }
  if (!step) probe.first = tick - probe.origin;
  probe.previous = tick;
  probe.needs_up = 1;
  probe.state = P_DRAG;
  ++probe.sent;
}

void carplay_probe_tick(u32 now, int stop_reason)
{
  lock_in(&probe_lock);
  if (stop_reason) probe_stop(now, stop_reason);
  else probe_step(now);
  lock_out(&probe_lock);
}

void carplay_probe_snapshot(int *v)
{
  lock_in(&probe_lock);
  v[0] = probe.mode; v[1] = probe.state; v[2] = probe.reason; v[3] = probe.caps;
  v[4] = probe.sent; v[5] = probe.up; v[6] = probe.down_n; v[7] = probe.move_n;
  v[8] = probe.release_n; v[9] = probe.cancel_n; v[10] = probe.contacts; v[11] = probe.forwarded;
  v[12] = (int)probe.first; v[13] = (int)probe.last; v[14] = probe.held;
  v[15] = probe.mode == 2 ? P_STEPS + 2 : 0;
  lock_out(&probe_lock);
}

void carplay_probe_finish(void)
{
  lock_in(&probe_lock);
  __atomic_store_n(&probe_running, 0u, __ATOMIC_RELEASE);
  probe_stop(GetTickCount(), P_LAYOUT);
  lock_out(&probe_lock);
}
