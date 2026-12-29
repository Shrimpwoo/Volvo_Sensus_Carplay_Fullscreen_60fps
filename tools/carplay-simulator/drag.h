/* Sensus CarPlay 0.1.30 · the fixed CP29 B rhythm in a 748 x 856 reference view.
 * This part has no window-system dependencies. It never accepts a custom path. */
#ifndef CARPLAY_SIMULATOR_DRAG_H
#define CARPLAY_SIMULATOR_DRAG_H

#include <stdbool.h>
#include <math.h>

enum { VIEW_W = 748, VIEW_H = 856, MOVES = 20, STRIDE = 12,
       STEP_MS = 50, LIMIT_MS = 150, EVENTS = MOVES + 2 };
typedef struct { double x, y; } Point2;
typedef struct { Point2 top, bottom; } View;
typedef enum { PRESS, MOVE, RELEASE } Phase;
typedef struct { Phase phase; Point2 image, screen; int ms; } Sample;

static bool make_plan(View window, View content, Sample plan[EVENTS])
{
    const double w = content.bottom.x - content.top.x;
    const double h = content.bottom.y - content.top.y;
    if (!(isfinite(w) && isfinite(h) && w >= 240 && h >= 180 &&
          content.top.x >= window.top.x && content.top.y >= window.top.y &&
          content.bottom.x < window.bottom.x && content.bottom.y < window.bottom.y))
        return false;
    for (int i = 0; i < EVENTS; ++i) {
        int step = i > MOVES ? MOVES : i;
        Point2 p = {VIEW_W / 2 + (step - MOVES / 2) * STRIDE, VIEW_H / 2};
        Point2 q = {content.top.x + p.x * w / VIEW_W, content.top.y + p.y * h / VIEW_H};
        plan[i] = (Sample){i == 0 ? PRESS : i > MOVES ? RELEASE : MOVE, p, q, i * STEP_MS};
    }
    return true;
}

typedef struct {
    void *ctx;
    double (*now)(void *);
    void (*wait_until)(void *, double);
    bool (*safe)(void *, Point2);
    void (*post)(void *, Sample);
    void (*cancel_up)(void *, Point2);
} Driver;

typedef enum { PREVIEW, COMPLETE, CHANGED, LATE } Outcome;
typedef struct { Outcome outcome; int posted; double times[EVENTS]; } Result;

/* All positions must pass before pressing. While held, never catch up with
 * bursts. A failed check releases only at the last posted position. */
static Result run_plan(const Sample plan[EVENTS], bool confirmed, Driver d)
{
    Result r = { .outcome = CHANGED };
    for (int i = 0; i <= MOVES; ++i)
        if (!d.safe(d.ctx, plan[i].screen)) return r;
    if (!confirmed) {
        r.outcome = PREVIEW;
        return r;
    }
    double last = d.now(d.ctx);
    for (int i = 0; i < EVENTS; ++i) {
        if (i) d.wait_until(d.ctx, last + STEP_MS);
        if (!d.safe(d.ctx, plan[i].screen)) break;
        double t = d.now(d.ctx);
        if (t > last + LIMIT_MS || (i && t < last + STEP_MS)) {
            r.outcome = LATE;
            break;
        }
        d.post(d.ctx, plan[i]);
        r.times[r.posted++] = last = t;
    }
    if (r.posted == EVENTS) r.outcome = COMPLETE;
    else if (r.posted) d.cancel_up(d.ctx, plan[r.posted - 1].screen);
    return r;
}

#endif
