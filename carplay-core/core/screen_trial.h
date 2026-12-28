/* Direct builds use the private synthetic pattern only for validation.
 * The first real 748x856 image must itself be a checked decoder loan. */
#if S90_SHARED
enum { PREPARED_TRY = 4, SHARED_READY = 8, IMPORT_TRY = 16, IMPORT_OK = 32,
       FELL_BACK = 64, SYNC_ONLY = 128 };
static struct {
  u32 stream, presented, route, flags, reason;
  int accepted, denied, direct_ok;
} pick;

static void choose_route(u32 route, u32 reason)
{
  LOG("[route] stream=%u old=%u next=%u reason=%u",pick.stream,pick.route,route,reason);
  pick.route = route;
  if (reason) pick.reason = reason;
  if (!route) pick.denied = 1;
  if (!route || reason) pick.flags |= FELL_BACK;
  video_egl((int)route);
}

static void publish_route(void)
{
  lock_in(&timing_lock);
  route_info.stream = pick.stream;
  route_info.state = pick.denied ? 4 : pick.route == EGL_DIRECT ? 3 :
                     pick.route == EGL_SHARED ? 2 : 1;
  route_info.reason = pick.reason;
  route_info.flags = pick.flags;
  lock_out(&timing_lock);
}

static void sample_route(void)
{
  if (pick.denied || pending.stream != pick.stream) return;
  if (pending.route == EGL_SHARED && !pick.accepted) {
    pick.accepted = 1;
    egl_result(EGL_SHARED,1);
    publish_route();
  } else if (pending.route == EGL_DIRECT && !pick.direct_ok) {
    pick.direct_ok = 1;
    egl_result(EGL_DIRECT,1);
  }
}

static void start_route(u32 stream)
{
  if (pick.stream == stream) return;
  memset(&pick,0,sizeof pick);
  pick.stream = stream;
}

static int select_image(video_frame *f, int eligible, int height)
{
  if (pick.denied) return 0;
  if (!eligible || !lifecycle || !owner || needs_close()) {
    pick.reason = !eligible ? E_GEOMETRY : E_CONTEXT;
    if (S90_DIRECT || pick.route) choose_route(0,pick.reason);
    return 0;
  }
#if S90_DIRECT
  if (f->fresh && (!f->direct || !f->token)) {
    if (f->path == BAD_LAYOUT) { choose_route(0,E_SOURCE); return 0; }
    pick.reason = f->path == LOAN_BUSY ? E_BIND : E_SOURCE;
    /* A short output or a busy decoder sends a pointer-free notification.
     * Redraw the current loan if available, without counting a new picture. */
    f->fresh = 0;
  }
#endif
  if (!f->fresh) {
    if (pick.presented < EGL_SHARED) return 0;
    int route = egl_repaint(height);
    if (!route && S90_DIRECT) {
      choose_route(0,E_BIND);
      __atomic_store_n(&closing,1u,__ATOMIC_RELEASE);
    }
    return route;
  }
  if (!pick.route) {
    pick.flags |= PREPARED_TRY;
    int ready = egl_prepare();
    pick.flags |= egl_sync_flags();
    if (!ready) {
      choose_route(0,egl_issue());
      if (egl_pending()) __atomic_store_n(&closing,1u,__ATOMIC_RELEASE);
      return 0;
    }
    pick.flags |= SHARED_READY | (egl_sync_only() ? SYNC_ONLY : 0);
    pick.reason = egl_issue();
#if S90_DIRECT
    egl_result(EGL_SHARED,1); /* offscreen probe only, no shared swap */
    u32 info[6]; video_options(info);
    if (!egl_can_direct() || !info[2] || info[1] < info[2]+3) {
      choose_route(0,egl_can_direct() ? E_SOURCE : E_BLOCKED);
      __atomic_store_n(&closing,1u,__ATOMIC_RELEASE);
      return 0;
    }
    choose_route(EGL_DIRECT,E_OK);
#else
    choose_route(EGL_SHARED,E_OK);
    return 0;
#endif
  }
  if (f->route < EGL_SHARED) return 0;
  if (S90_DIRECT) pick.flags |= IMPORT_TRY;
  int route = egl_bind(f,height);
  if (route == EGL_BUSY) {
    pick.reason = egl_issue();
    if (!S90_DIRECT) pick.flags |= FELL_BACK;
    return 0;
  }
  if (route <= 0) {
    choose_route(0,egl_issue());
    __atomic_store_n(&closing,1u,__ATOMIC_RELEASE);
  } else if (route == EGL_DIRECT) {
    pick.flags |= IMPORT_OK;
    pick.reason = egl_sync_only() ? E_EXTENSION : E_OK;
  }
  return route;
}
#endif
