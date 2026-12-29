/* Test-only slider in the app's HUD. Positions are widget-local. There is
 * no system input, Qt dispatch or CarPlay routing from this receiver. */
typedef struct { int captured, grab; } local_slider;

static void slider_cancel(local_slider *s, ab_result *r)
{
  if (!s->captured) return;
  s->captured = 0;
  ++r->cancel_n;
}

static int slider_receive(local_slider *s, ab_result *r, int event, int x)
{
  if (event == PROBE_PRESS) {
    /* The knob is 16 px wide, initially at the left of the rail. */
    if (s->captured || x < r->pixels || x >= r->pixels + 16) return 0;
    s->grab = x - r->pixels;
    s->captured = 1;
    ++r->down_n;
  } else if (s->captured && event == PROBE_MOVE) {
    int dx = x - s->grab;
    r->pixels = dx < 0 ? 0 : dx > LOCAL_TRAVEL ? LOCAL_TRAVEL : dx;
    ++r->move_n;
  } else if (s->captured && event == PROBE_RELEASE) {
    s->captured = 0;
    ++r->release_n;
  } else return 0;
  ++r->accepted;
  return 1;
}
