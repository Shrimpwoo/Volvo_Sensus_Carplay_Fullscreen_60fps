/* Portable offline tests. No macOS frameworks and no pointer access. */
#include "drag.h"
#include <assert.h>
#include <stdio.h>

typedef struct {
    double ms, delay;
    int checks, fail_at, count, cleanup;
    Sample sent[EVENTS];
    Point2 up;
} Mock;

static double now(void *p) { return ((Mock *)p)->ms; }
static void wait_until(void *p, double t) { Mock *m = p; m->ms = t + m->delay; }
static bool safe(void *p, Point2 point)
{
    Mock *m = p;
    assert(point.x >= 254 && point.x <= 494 && point.y == 428);
    return ++m->checks != m->fail_at;
}
static void post(void *p, Sample s)
{
    Mock *m = p;
    assert(m->count < EVENTS);
    m->sent[m->count++] = s;
}
static void cancel_up(void *p, Point2 point)
{
    Mock *m = p;
    m->up = point;
    ++m->cleanup;
}

int main(void)
{
    Sample plan[EVENTS];
    View frame = {{-1500, -200}, {2000, 1100}};
    assert(!make_plan(frame, (View){{100, 200}, {50, 100}}, plan));
    assert(!make_plan(frame, (View){{0, 0}, {239, 500}}, plan));
    assert(!make_plan(frame, (View){{0, 0}, {500, 179}}, plan));
    assert(!make_plan(frame, (View){{0, 0}, {2000, 500}}, plan));
    assert(!make_plan(frame, (View){{-1501, -200}, {500, 500}}, plan));
    assert(!make_plan(frame, (View){{0, NAN}, {500, 500}}, plan));
    assert(make_plan(frame, (View){{-900, -100}, {-526, 328}}, plan));
    assert(plan[0].screen.x == -773 && plan[20].screen.x == -653);
    assert(plan[0].screen.y == 114 && plan[21].screen.y == 114);
    assert(make_plan(frame, (View){{20, 100}, {1300, 820}}, plan));
    assert(plan[10].screen.x == 660 && plan[10].screen.y == 460);
    assert(make_plan(frame, (View){{0, 0}, {748, 856}}, plan));

    Mock m = {0};
    Driver d = {&m, now, wait_until, safe, post, cancel_up};
    Result r = run_plan(plan, false, d);
    assert(r.outcome == PREVIEW && !m.count && !m.cleanup && m.checks == 21);
    m = (Mock){0};
    r = run_plan(plan, true, d);
    assert(r.outcome == COMPLETE && r.posted == 22 && m.count == 22 && !m.cleanup);
    for (int i = 0; i < 22; ++i) {
        Sample s = m.sent[i];
        assert(s.phase == (i == 0 ? PRESS : i == 21 ? RELEASE : MOVE));
        assert(s.image.x == (i <= 20 ? 254 + 12 * i : 494) && s.image.y == 428);
        assert(s.image.x == s.screen.x && s.image.y == s.screen.y);
        assert(s.ms == 50 * i && r.times[i] == s.ms);
    }
    /* Lose focus, permissions, or the calibrated window at every possible check. */
    for (int i = 1; i <= 21 + 22; ++i) {
        m = (Mock){.fail_at = i};
        r = run_plan(plan, true, d);
        assert(r.outcome == CHANGED && m.checks == i);
        assert(m.count == (i <= 22 ? 0 : i - 22) && r.posted == m.count);
        assert(m.cleanup == (m.count > 0));
        if (m.cleanup) assert(m.up.x == 254 + 12 * (m.count - 1) && m.up.y == 428);
    }
    m = (Mock){.delay = 101};
    r = run_plan(plan, true, d);
    assert(r.outcome == LATE && m.count == 1 && m.cleanup == 1 && m.up.x == 254);
    m = (Mock){.delay = 7};
    r = run_plan(plan, true, d);
    assert(r.outcome == COMPLETE && r.times[21] == 21 * 57 && !m.cleanup);
    puts("OK · geometry, preview, 22 events, 43 cancellation points and timing");
    return 0;
}
