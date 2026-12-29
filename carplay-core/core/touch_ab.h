/* CP28: one optional local Qt drag followed by a real panel swipe.
 * The second half observes the regular DiPO path without the Qt press hint. */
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

void carplay_ab_tick(u32 now, int stop_reason, ab_dispatch send, void *ctx)
{
  lock_in(&probe_lock);
  if (probe.mode != PROBE_AB) { lock_out(&probe_lock); return; }
  u32 elapsed = now - probe.origin;
  if (stop_reason) probe_stop(now, stop_reason);
  if (probe.state < P_DONE && !probe_owned(now)) probe_stop(now, P_OWNER);
  if (probe.state < P_DONE && !ab_target()) probe_stop(now, P_FOCUS);
  if (probe.state < P_DONE && !probe.dispatching) {
    ab_result *qt = probe.ab, *panel = qt + 1;
    if (probe.qt_up && now - probe.previous > P_LIMIT_MS)
      probe_stop(now, P_LATE);
    else if (elapsed >= 2000 && qt->status < AB_SENT) {
      if ((qt->status == AB_WAIT && elapsed > 2150) || elapsed > 3500)
        probe_stop(now, P_LATE);
      else ab_qt(now, send, ctx);
      if (probe.state < P_DONE && qt->status >= AB_SENT) probe.state = P_OBSERVE;
    } else if (elapsed >= FPS_PROBE_SECONDS * 1000u) {
      if (probe.held) probe_stop(now, P_HELD);
      else if (panel->status == AB_WAIT) probe_stop(now, P_LATE);
      else {
        ab_finish(panel, AB_SENT, now);  /* observation ended, inspect contacts/forwarded */
        probe.state = P_DONE;
      }
    } else if (elapsed >= PANEL_MS && panel->status == AB_WAIT) {
      panel->start = elapsed;
      panel->status = AB_DRAG;
      probe.state = P_DRAG;
    }
  }
  if (probe.state == P_ABORT) ab_qt_release(send, ctx);
  lock_out(&probe_lock);
}
