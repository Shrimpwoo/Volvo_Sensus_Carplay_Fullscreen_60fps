/* Private to screen.c. One comparison per stream at native size. Only
 * completed, contiguous fresh swaps enter a window. The first observation
 * after any allocation, calibration or mode change starts a new interval. */
#if S90_SHARED
typedef struct { u32 n, cost, latency, last, input0, span, inputs; } sample_window;
static struct {
  u32 stream, started, presented, route, probe, attempts;
  int checked, accepted, denied, no_lend, direct_ok;
  sample_window legacy, candidate, copied;
} pick;

static void choose_route(u32 route, const char *why)
{
  LOG("[route] stream=%u at=%u old=%u next=%u reason=%s",pick.stream,
      GetTickCount(),pick.route,route,why);
  pick.route = route;
  pick.started = GetTickCount();
  pick.attempts = 0;
  memset(&pick.candidate,0,sizeof pick.candidate);
  video_egl((int)route);
}

static void descend(const char *why, int remember)
{
  if (remember && pick.route) egl_result((int)pick.route,0);
  if (pick.route == EGL_DIRECT) {
    pick.no_lend = 1;
    choose_route(EGL_SHARED,why);
  } else {
    pick.denied = 1;
    choose_route(0,why);
  }
}

static int compatible(const sample_window *a, const sample_window *b)
{
  if (!a->span || !b->span || a->inputs > 200 || b->inputs > 200 ||
      a->inputs*1000 < 24*a->span || b->inputs*1000 < 24*b->span) return 0;
  u32 x = a->inputs*b->span, y = b->inputs*a->span;
  return 5*x >= 4*y && 5*y >= 4*x;
}

static void sample_route(u32 tick)
{
  /* Compare equally sized (16 frame) windows. Cost covers the render thread
   * from before binding through submit and Qt state restoration. */
  if (pick.denied || pending.stream != pick.stream || !pending.native) return;
  if (pick.route && (!pick.accepted || (pick.route == EGL_DIRECT && !pick.direct_ok)) &&
      tick-pick.started > 3000) {
    descend("insufficient-swaps",0);
    return;
  }
  if (!pick.route && pick.probe) return;
  int external = pending.route >= EGL_SHARED;
  sample_window *w = pick.route ? &pick.candidate : &pick.legacy;
  /* Never interpret omitted clock samples as a long display interval. */
  if ((external ? pending.route : 0) != pick.route || !pending.testable ||
      !pending.valid || tick-pending.received > 2500) {
    memset(w,0,sizeof *w);
    return;
  }
  u32 inputs = carplay_inputs();
  if (w->n && tick-w->last > 100) memset(w,0,sizeof *w);
  if (!w->n) w->input0 = inputs;
  else w->span += tick-w->last;
  w->last = tick;
  w->inputs = inputs-w->input0;
  w->latency += tick-pending.received;
  w->cost += pending.submit+pending.upload;
  if (++w->n != 16) return;
  if (!external) {
    if (compatible(w,w)) pick.probe = 1;
    else memset(w,0,sizeof *w);
    return;
  }
  const sample_window *a = pick.route == EGL_DIRECT ? &pick.copied : &pick.legacy;
  if (!pick.accepted || (pick.route == EGL_DIRECT && !pick.direct_ok))
    LOG("[route] stream=%u test=%u n=16 cost=%u/%u span=%u/%u lag=%u/%u inputs=%u/%u",
      pick.stream,pick.route,w->cost,a->cost,w->span,a->span,w->latency,a->latency,w->inputs,a->inputs);
  if (!compatible(a,w)) {
    if (pick.accepted && (pick.route != EGL_DIRECT || pick.direct_ok)) memset(w,0,sizeof *w);
    else descend("different-input",0);
    return;
  }
  if (w->span > a->span + a->span/8 + 8 || w->latency > a->latency + 32 ||
      (pick.route == EGL_DIRECT ? w->cost > a->cost : w->cost >= a->cost)) {
    descend("cost-cadence-or-delay",1);
    return;
  }
  if (pick.route == EGL_SHARED && !pick.accepted) {
    pick.copied = *w;
    pick.accepted = 1;
    egl_result(EGL_SHARED,1);
    u32 info[6]; video_options(info);
    if (S90_DIRECT && !pick.no_lend && egl_can_direct() && info[2] &&
        info[1] >= info[2]+3 && (!info[0] || info[0] == info[2]+3))
      choose_route(EGL_DIRECT,"verified-shared-next-pool");
  } else if (pick.route == EGL_DIRECT && !pick.direct_ok) {
    pick.direct_ok = 1;
    egl_result(EGL_DIRECT,1);
  }
  memset(w,0,sizeof *w);
}

static void start_route(u32 stream)
{
  if (pick.stream == stream) return;
  memset(&pick,0,sizeof pick);
  pick.stream = stream;
  pick.no_lend = !egl_can_direct();
  pick.started = GetTickCount();
}

static int select_image(video_frame *f, int native)
{
  if (!native || !lifecycle || !owner || needs_close()) {
    if (pick.route) { pick.denied = 1; choose_route(0,"geometry-or-context"); }
    return 0;
  }
  if (!f->fresh) return pick.presented >= EGL_SHARED ? egl_repaint() : 0;
  if (pick.probe && !pick.checked) {
    pick.checked = 1;
    if (egl_prepare()) choose_route(EGL_SHARED,"pixels-ok");
    else descend("unsupported-or-pixels",0);
    return 0;
  }
  if (!pick.route || pick.denied) return 0;
  if ((!pick.accepted || (pick.route == EGL_DIRECT && !pick.direct_ok)) &&
      (GetTickCount()-pick.started > 3000 || ++pick.attempts > 100)) {
    descend("trial-timeout",0);
    return 0;
  }
  if (f->route < EGL_SHARED) return 0;
  int route = egl_bind(f,pick.route == EGL_DIRECT);
  if (route <= 0) descend("bind-or-fence",0);
  else if (route == EGL_SHARED && pick.route == EGL_DIRECT &&
           (pick.attempts > 24 || !egl_can_direct())) descend("direct-unavailable",0);
  return route;
}
#endif
