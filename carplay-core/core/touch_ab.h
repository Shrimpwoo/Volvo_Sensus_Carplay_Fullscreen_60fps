/* CP31. One user-armed attempt on the projected map. No Qt mouse
 * construction or per-process input injection. The CE API returns void.
 * Record requests separately from observations, including an empty result. */
enum { CE_TOUCH = 0x00100000u, CE_ABS_DOWN = 0x8003u, CE_ABS_UP = 0x8005u };

static int drag_target(POINT point)
{
  HWND w = probe.own_window;
  if (!w || !probe.gui || !input_api.foreground || !input_api.owner ||
      input_api.foreground() != w || input_api.owner(w, 0) != probe.gui ||
      !path_api.client || !path_api.map || !input_api.rect || !input_api.at) return 0;
  RECT client, frame;
  POINT origin = {0, 0};
  if (!path_api.client(w, &client) || client.left || client.top ||
      client.right != P_SCREEN_W || client.bottom != P_SCREEN_H ||
      !input_api.rect(w, &frame) || frame.left || frame.top ||
      !path_api.map(w, &origin)) return 0;
  /* CE may report 1x1 for both the desktop and GDI. Do not scale by it.
   * The CP29 IHU has a decorated window and a full-panel client area. */
  int decorated = frame.right == 774 && frame.bottom == 1051 &&
                  origin.x == 3 && origin.y == 24;
  int plain = frame.right == P_SCREEN_W && frame.bottom == P_SCREEN_H &&
              !origin.x && !origin.y;
  if (!plain && !decorated) return 0;
  int tiny = probe.info.width == 1 && probe.info.height == 1;
  if (!tiny && (probe.info.width != P_SCREEN_W || probe.info.height != P_SCREEN_H)) return 0;
  HWND raw = input_api.at(point);
  POINT mapped = point;
  if (!path_api.map(w, &mapped) || mapped.x != point.x + origin.x ||
      mapped.y != point.y + origin.y) return 0;
  HWND hit = input_api.at(mapped);
  if ((raw && raw != w) || (hit && hit != w)) return 0;
  return tiny || raw == w || hit == w;
}

static int drag_guard(u32 now, POINT p)
{
  if (!probe_owned(now)) return P_OWNER;
  if (!probe.worker_at || (int)(now - probe.worker_at) > P_LIMIT_MS) return P_LATE;
  if (!drag_target(p)) return P_FOCUS;
  u32 tick = GetTickCount();
  if (tick - now > 50 || (probe.needs_up && tick - probe.previous > P_LIMIT_MS)) return P_LATE;
  if (!probe_owned(tick)) return P_OWNER;
  return 0;
}

/* Observe the previous request on the next GUI beat that advances the
 * gesture. Retain only counts and comparisons in the diagnostic record.
 * Missing cursor support does not change the CP30 drag decision. */
enum { SAMPLE_PRE, SAMPLE_HELD, SAMPLE_POST };
static int drag_sample(int phase)
{
  drag_diagnostics *d = &probe.diag;
  POINT p;
  if (input_api.cursor && input_api.cursor(&p)) {
    if (d->cursor_samples && (p.x != probe.cursor_last.x || p.y != probe.cursor_last.y))
      ++d->cursor_changes;
    ++d->cursor_samples;
    probe.cursor_last = p;
    if (phase == SAMPLE_PRE) {
      probe.cursor_before = p;
      d->flags |= D_CURSOR_PRE;
    } else if (phase == SAMPLE_POST) {
      d->flags |= D_CURSOR_POST;
      if ((d->flags & D_CURSOR_PRE) && (p.x != probe.cursor_before.x || p.y != probe.cursor_before.y))
        d->flags |= D_CURSOR_DIFF;
    }
  }
  int down = !!(input_api.key(1) & 0x8000);
  ++d->key_samples;
  if (phase == SAMPLE_PRE) d->flags |= D_KEY_PRE;
  if (phase == SAMPLE_POST) d->flags |= D_KEY_POST;
  if (down) {
    ++d->key_downs;
    d->flags |= phase == SAMPLE_PRE ? D_DOWN_PRE : phase == SAMPLE_POST ? D_DOWN_POST : D_DOWN_DURING;
  }
  return down;
}

/* Reuse the CP29 B displacement and timing. The origin is now the left
 * end of our existing centre test path, inside the 748x856 projection.
 * CE requires TOUCH to be sent alone. Use separate absolute button
 * transitions, not undocumented flag combinations. No retries or taps. */
static void drag_step(u32 now)
{
  ab_result *b = &probe.drag;
  const int up = b->sent == P_STEPS + 1;
  const int step = up ? P_STEPS : b->sent;
  POINT p = probe_point(P_STEPS);
  int delta = step * DRAG_TRAVEL / P_STEPS;
  p.x += delta;
  if (b->status == AB_DRAG && now - probe.previous < DRAG_STEP_MS) return;
  int down = drag_sample(step ? SAMPLE_HELD : SAMPLE_PRE);
  int reason = drag_guard(now, p);
  if (reason) { probe_stop(GetTickCount(), reason); return; }
  if (!step && (probe.held || down)) {
    probe_stop(now, P_HELD);
    return;
  }
  DWORD nx = (p.x * 65535u + 383) / (P_SCREEN_W - 1);
  DWORD ny = (p.y * 65535u + 511) / (P_SCREEN_H - 1);
  if (up) {
    probe.needs_up = 0;
    input_api.mouse(CE_ABS_UP, nx, ny, 0, 0);
    b->up = 1;
    ab_finish(b, AB_SENT, GetTickCount());
    probe.state = P_OBSERVE;
    return;
  }
  u32 start = GetTickCount();
  if (!step && start - probe.origin > DRAG_DELAY_MS + P_LIMIT_MS) {
    probe_stop(start, P_LATE);
    return;
  }
  input_api.mouse(CE_TOUCH, nx, ny, 0, 0);
  if (!step) {
    /* The CE call is global. Check focus again before pressing. */
    reason = drag_guard(now, p);
    if (reason || (input_api.key(1) & 0x8000)) {
      probe_stop(GetTickCount(), reason ? reason : P_HELD);
      return;
    }
    b->start = start - probe.origin;
    b->status = AB_DRAG;
    probe.state = P_DRAG;
    probe.needs_up = b->requested = 1;
    input_api.mouse(CE_ABS_DOWN, nx, ny, 0, 0);
  }
  ++b->sent;
  b->pixels = delta;
  probe.previous = GetTickCount();
}

void carplay_ab_tick(u32 now, int stop_reason)
{
  lock_in(&probe_lock);
  if (probe.mode != PROBE_AB || probe.state >= P_DONE) { lock_out(&probe_lock); return; }
  u32 elapsed = now - probe.origin;
  ab_result *b = &probe.drag;
  if (stop_reason) probe_stop(now, stop_reason);
  else if (!probe_owned(now)) probe_stop(now, P_OWNER);
  else if (probe.needs_up && now - probe.previous > P_LIMIT_MS) probe_stop(now, P_LATE);
  else if (b->status < AB_SENT && input_api.foreground &&
           input_api.foreground() != probe.own_window) probe_stop(now, P_FOCUS);
  else if (elapsed >= FPS_PROBE_SECONDS * 1000u) {
    if (probe.held || probe.needs_up) probe_stop(now, P_HELD);
    else if (b->status != AB_SENT) probe_stop(now, P_LATE);
    else probe.state = P_DONE;
  } else if (elapsed >= DRAG_DELAY_MS && b->status < AB_SENT) {
    if (!b->sent && elapsed > DRAG_DELAY_MS + P_LIMIT_MS) probe_stop(now, P_LATE);
    else drag_step(now);
  } else if (b->status == AB_SENT && !probe.after_sampled &&
             elapsed >= (u32)b->end + 150 && input_api.foreground() == probe.own_window) {
    probe.after_sampled = 1;
    drag_sample(SAMPLE_POST);
  }
  lock_out(&probe_lock);
}
