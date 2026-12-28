/* The first native frame prepares EGL. The first presented shared image
 * unlocks direct import in the SAME decoder when it already has headroom.
 * Never rank these paths using elapsed time, motion or input rate. */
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
  if (pick.denied || pending.stream != pick.stream || !pending.native) return;
  if (pending.route == EGL_SHARED && !pick.accepted) {
    pick.accepted = 1;
    egl_result(EGL_SHARED,1);
#if S90_DIRECT
    if (!egl_sync_only()) {
      u32 info[6]; video_options(info);
      if (egl_can_direct() && info[2] && info[1] >= info[2]+3)
        choose_route(EGL_DIRECT,E_OK);
      else if (!egl_can_direct()) {
        pick.reason = E_BLOCKED;
        pick.flags |= FELL_BACK;
      }
    }
#endif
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

static int select_image(video_frame *f, int native)
{
  if (pick.denied) return 0;
  if (!native || !lifecycle || !owner || needs_close()) {
    pick.reason = !native ? E_GEOMETRY : E_CONTEXT;
    if (pick.route) choose_route(0,pick.reason);
    return 0;
  }
  if (!f->fresh) return pick.presented >= EGL_SHARED ? egl_repaint() : 0;
  if (!pick.route) {
    pick.flags |= PREPARED_TRY;
    if (!egl_prepare()) choose_route(0,egl_issue());
    else {
      pick.flags |= SHARED_READY | (egl_sync_only() ? SYNC_ONLY : 0);
      pick.reason = egl_issue();
      choose_route(EGL_SHARED,E_OK);
    }
    return 0;  /* current frame was already prepared for ordinary GL */
  }
  if (f->route < EGL_SHARED) return 0;
  int attempt = pick.route == EGL_DIRECT && f->route == EGL_DIRECT;
  if (attempt) pick.flags |= IMPORT_TRY;
  int route = egl_bind(f,attempt);
  if (route == EGL_BUSY) {
    /* Keep all fences intact and retry EGL on the next fresh image. */
    pick.reason = E_BIND;
    pick.flags |= FELL_BACK;
    return 0;
  }
  if (route <= 0) {
    choose_route(0,route < 0 ? E_IMPORT : E_BIND);
    __atomic_store_n(&closing,1u,__ATOMIC_RELEASE);
  } else if (route == EGL_DIRECT) {
    pick.flags |= IMPORT_OK;
  } else if (pick.route == EGL_DIRECT) {
    /* Uninformative content can be shown shared while waiting for a sample.
     * No decoder allocation is referenced directly without a valid extent. */
    if (!egl_can_direct())
      choose_route(EGL_SHARED,egl_issue() == E_JOURNAL ? E_JOURNAL : E_IMPORT);
    else pick.reason = E_SOURCE;
  }
  return route;
}
#endif
