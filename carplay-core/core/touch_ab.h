/* CP29: optional Qt drag on the app window, then a rightward drag on
 * the app's own slider. Only A gets a Qt event dispatch callback. */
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
static int ab_send_qt(ab_dispatch send, void *ctx, int type, int step)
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
  a->up = ab_send_qt(send, ctx, 3, a->sent - 1);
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
  int handled = ab_send_qt(send, ctx, step ? 5 : 2, step);
  if (probe.state == P_ABORT) return;
  if (!handled || !probe.held) {
    ab_finish(a, !handled ? AB_REJECT : AB_NO_PRESS, GetTickCount());
    ab_qt_release(send, ctx);
  }
}

/* The sender knows the fixed track, not the widget's resulting position.
 * One event per GUI tick, even when rendering is late. */
static void ab_slider(u32 now)
{
  ab_result *b = &probe.ab[1];
  if (b->status == AB_WAIT) {
    if (probe.held || (input_api.key && (input_api.key(1) & 0x8000))) {
      probe_stop(now, P_HELD);
      return;
    }
    b->start = now - probe.origin;
    b->status = AB_DRAG;
    probe.state = P_DRAG;
  } else if (now - probe.previous > P_LIMIT_MS) {
    probe_stop(now, P_LATE);
    return;
  } else if (now - probe.previous < LOCAL_STEP_MS) return;
  probe.previous = now;
  int step = b->sent;
  int release = step > P_STEPS;
  int event = release ? PROBE_RELEASE : step ? PROBE_MOVE : PROBE_PRESS;
  int x = 8 + (release ? LOCAL_TRAVEL : step * LOCAL_TRAVEL / P_STEPS);
  if (!release) ++b->sent;
  if (!slider_receive(&probe.slider, b, event, x)) {
    ab_finish(b, AB_REJECT, now);
    probe_stop(now, P_INTERNAL);
    return;
  }
  if (release) {
    b->up = 1;
    if (b->pixels != LOCAL_TRAVEL || b->down_n != 1 || b->move_n != P_STEPS || b->release_n != 1) {
      ab_finish(b, AB_REJECT, now);
      probe_stop(now, P_INTERNAL);
      return;
    }
    ab_finish(b, AB_SENT, now);
    probe.state = P_OBSERVE;
  }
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
    ab_result *qt = probe.ab, *local = qt + 1;
    if (probe.qt_up && now - probe.previous > P_LIMIT_MS)
      probe_stop(now, P_LATE);
    else if (elapsed >= 2000 && qt->status < AB_SENT) {
      if ((qt->status == AB_WAIT && elapsed > 2150) || elapsed > 3500)
        probe_stop(now, P_LATE);
      else ab_qt(now, send, ctx);
      if (probe.state < P_DONE && qt->status >= AB_SENT) probe.state = P_OBSERVE;
    } else if (elapsed >= FPS_PROBE_SECONDS * 1000u) {
      if (probe.held) probe_stop(now, P_HELD);
      else if (local->status != AB_SENT) probe_stop(now, P_LATE);
      else probe.state = P_DONE;
    } else if (elapsed >= LOCAL_MS && local->status < AB_SENT) {
      if (local->status == AB_WAIT && elapsed > LOCAL_MS + P_LIMIT_MS)
        probe_stop(now, P_LATE);
      else ab_slider(now);
    }
  }
  if (probe.state == P_ABORT) ab_qt_release(send, ctx);
  lock_out(&probe_lock);
}
