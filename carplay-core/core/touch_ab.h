/* Parked A/B, private to touch_probe.h. One fixed gesture per method.
 * B starts with one absolute MOVE | LEFTDOWN in our foreground view.
 * Observe Qt and DiPO delivery independently of CE acceptance. */
static int ab_target(void)
{
  HWND w = probe.own_window;
  if (!w || !probe.gui || !input_api.foreground || !input_api.owner ||
      input_api.foreground() != w || input_api.owner(w, 0) != probe.gui) return 0;
  RECT rect;
  return path_api.client && path_api.client(w, &rect) &&
         !rect.left && !rect.top && rect.right == P_SCREEN_W && rect.bottom == P_SCREEN_H;
}

/* Qt enters our event filter and QML synchronously. The observer, STOP
 * and the touch worker must always be able to acquire probe_lock. */
static int ab_local(ab_dispatch send, void *ctx, int type, int step)
{
  POINT p = probe_point(step);
  probe.dispatching = 1;
  lock_out(&probe_lock);
  int handled = send && send(ctx, type, p.x, p.y);
  lock_in(&probe_lock);
  probe.dispatching = 0;
  if (handled) ++probe.ab[0].accepted;
  return handled;
}

static void ab_qt_release(ab_dispatch send, void *ctx)
{
  if (!probe.qt_up || probe.dispatching) return;
  probe.qt_up = 0;
  ab_result *a = probe.ab;
  a->up = ab_local(send, ctx, 3, a->sent - 1);
  if ((!a->up && a->down_n) || probe.held) {
    ab_finish(a, AB_UP_FAILED, GetTickCount());
    probe_stop(GetTickCount(), P_UP_FAILED);
  }
}

static void ab_qt(u32 now, ab_dispatch send, void *ctx)
{
  ab_result *a = probe.ab;
  if (a->status == AB_WAIT) {
    a->start = now - probe.origin;
    if (!send) { ab_finish(a, AB_MISSING, now); return; }
    if (probe.held || (input_api.key && (input_api.key(1) & 0x8000))) {
      probe_stop(now, P_HELD);
      return;
    }
    a->status = AB_DRAG;
    probe.state = P_DRAG;
  } else if (now - probe.previous < 16) return;
  if (a->sent == P_STEPS + 1) {
    ab_qt_release(send, ctx);
    if (probe.state != P_ABORT) ab_finish(a, AB_SENT, GetTickCount());
    return;
  }
  probe.previous = now;
  int step = a->sent++;
  probe.qt_up = 1;
  int handled = ab_local(send, ctx, step ? 5 : 2, step);
  if (probe.state == P_ABORT) return;
  if (!handled || !probe.held) {
    ab_finish(a, !handled ? AB_REJECT : AB_NO_PRESS, GetTickCount());
    ab_qt_release(send, ctx);
  }
}

static int ab_ce_send(POINT p, unsigned flags)
{
  probe_input point = {
    .x = (p.x * 65535 + 383) / (P_SCREEN_W - 1),
    .y = (p.y * 65535 + 511) / (P_SCREEN_H - 1),
    .flags = flags
  };
  return input_api.send(1, &point, sizeof point) == 1;
}

static void ab_ce(u32 now)
{
  ab_result *a = &probe.ab[1];
  if (a->status == AB_WAIT) {
    a->start = now - probe.origin;
    if (!input_api.send || !input_api.key || !input_api.at) { ab_finish(a, AB_MISSING, now); return; }
    a->status = AB_DRAG;
    probe.state = P_DRAG;
  }
  if (!probe.needs_up && (probe.held || (input_api.key(1) & 0x8000))) {
    probe_stop(now, P_HELD);
    return;
  }
  if (a->sent && now - probe.previous < 16) return;
  if (a->sent == P_STEPS + 1) {
    if (!probe_release(now)) probe_stop(now, P_UP_FAILED);
    else ab_finish(a, AB_SENT, now);
    return;
  }
  POINT p = probe_point(P_STEPS - a->sent);
  /* The IHU can report 1x1 and return NULL here. Do not require a
   * positive hit, but stop on another window even before the first DOWN. */
  HWND hit = input_api.at(p);
  if (hit && hit != probe.own_window) { probe_stop(now, P_FOCUS); return; }
  u32 tick = GetTickCount();
  if (tick - now > 50 || !probe_owned(tick)) { probe_stop(tick, P_OWNER); return; }
  probe.previous = tick;
  ++a->sent;
  if (ab_ce_send(p, a->sent == 1 ? 0x8003u : 0x8001u)) {
    probe.needs_up = 1;
    ++a->accepted;
  } else if (!probe_release(tick)) probe_stop(tick, P_UP_FAILED);
  else ab_finish(a, AB_REJECT, tick);
}

void carplay_ab_tick(u32 now, int stop_reason, ab_dispatch send, void *ctx)
{
  lock_in(&probe_lock);
  if (probe.mode != PROBE_AB) { lock_out(&probe_lock); return; }
  u32 elapsed = now - probe.origin;
  if (stop_reason) probe_stop(now, stop_reason);
  if (probe.state < P_DONE && !probe_owned(now)) probe_stop(now, P_OWNER);
  if (probe.state < P_DONE && !ab_target()) probe_stop(now, P_FOCUS);
  if (probe.state < P_DONE && !probe.dispatching) {
    ab_result *a = &probe.ab[elapsed >= 6000];
    if ((probe.qt_up || probe.needs_up) && now - probe.previous > P_LIMIT_MS)
      probe_stop(now, P_LATE);
    else if (elapsed >= 10000) {
      if (probe.held || probe.needs_up || probe.qt_up) probe_stop(now, P_HELD);
      else probe.state = P_DONE;
    } else if (elapsed >= 2000 && a->status < AB_SENT) {
      if ((a->status == AB_WAIT && elapsed > (elapsed < 6000 ? 2150u : 6150u)) ||
          elapsed > (elapsed < 6000 ? 3500u : 8000u)) probe_stop(now, P_LATE);
      else if (elapsed < 6000) ab_qt(now, send, ctx);
      else if (!probe.worker_at || (int)(now - probe.worker_at) > P_LIMIT_MS) probe_stop(now, P_LATE);
      else ab_ce(now);
    }
    if (probe.state < P_DONE && a->status >= AB_SENT) probe.state = P_OBSERVE;
  }
  if (probe.state == P_ABORT) ab_qt_release(send, ctx);
  lock_out(&probe_lock);
}
