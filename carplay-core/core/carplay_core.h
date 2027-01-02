/* carplay_core.h - all that an app needs to show CarPlay by itself on a Volvo Sensus head unit (IHU 3.2).
 *
 * The unit's own programs go on doing the talking with the iPhone. This makes them ask it for a larger picture at up to 60 a second, reads the
 * H.264 stream along with them, decodes it, draws it into your window and passes touches on. docs/how-it-works.md says how.
 *
 * In the order in which example/ uses it:
 *
 *   core_start(&app);                    the log. First of all, as everything else writes into it
 *   carplay_start();                     as early as you can, before Qt: the iPhone may connect meanwhile
 *   screen_start();                      then connect screen_draw to QQuickWindow::afterRendering, as a direct connection
 *   video_came = f;                      f: have the window drawn again
 *   carplay_show(1);                     you want CarPlay on the screen
 *   carplay_place(PLACE_FULL, ...);      each time that your app's place on the screen, or carplay_live, has changed
 *   carplay_press();                     from your MouseArea's onPressed
 *   carplay_end();                       when your app ends: the unit gets its own size back
 *
 * Everything is C and may be called from the window's thread; none of it waits, except carplay_end (2 seconds at most) and log_sync. */
#pragma once
#include <ihu/ihu.h>
#ifdef __cplusplus
extern "C" {
#endif

/* ---- start ---- */
typedef struct {
  const wchar_t *data;                                 /* a folder that your app may write to, with a \ at its end. It has to be there already */
  const wchar_t *stick_logs;                           /* the logs are copied to a USB stick that has a folder of this name; 0: never */
} core_app;
void core_start(const core_app *app);                  /* app has to stay where it is */

/* ---- how things stand. Read them whenever you like; nothing calls you when they change ---- */
enum {
  LINK_RIVAL = -3,                                     /* another app shows CarPlay in this way already. Goes on by itself when that has ended */
  LINK_OTHER,                                          /* this unit has another DiPO.exe than the one this was made for. Nothing was changed */
  LINK_CLOSED,                                         /* DiPO.exe cannot be read or written */
  LINK_NONE, LINK_READY, LINK_PHONE                    /* not found yet; there; there, with an iPhone */
};
extern volatile int carplay_link;
extern volatile int carplay_size;                      /* the iPhone's picture. 0: the unit's own size; 1: large from the next connection on; 2: large; 3: the unit's own from the next connection on */
enum { LIVE_NO_DECODER = -4, LIVE_NO_PICTURE, LIVE_NO_ANSWER, LIVE_NO_RING, LIVE_NO, LIVE_ASKED, LIVE_YES };
extern volatile int carplay_live;                      /* LIVE_YES: there is a picture. Below 0: why it ended; carplay_show(1) tries once more */
extern volatile int carplay_x, carplay_y, carplay_w, carplay_h;      /* the picture, and where it is in full view. carplay_w 0: there is none */

/* ---- CarPlay ---- */
void carplay_start(void);
void carplay_resize(void);                             /* the large size from the next connection on. carplay_start does it too, unless the last start ended badly */
int carplay_restore_status(void);                     /* 0 idle, 1 queued, 2 checking, 3 ready, -1 unconfirmed */
void carplay_show(int on);                             /* 1: shown whenever your app is on the screen, until 0 or until it fails */
/* GUI only. A camera interruption may have left this app in a home tile.
 * The core never asks for a layout. Consume the indication at most once. */
int carplay_camera_ready(void);
int carplay_camera_consume(void);
int carplay_allow_full_request(void);                  /* gate page requests during camera dismissal */
void carplay_end(void);

/* ---- the picture ---- */
enum { FULL_X = 10, FULL_Y = 56, FULL_W = 748, FULL_H = 856 };       /* the place that an app gets in full view, and the size that the iPhone is asked for */
enum { PLACE_NONE, PLACE_TILE, PLACE_FULL };           /* not on the screen, opened on the home screen, full view */

/* Where the picture goes, in pixels of the screen; gives 1 if there is one now.
 * PLACE_FULL: the whole picture, in the middle of the full view, whatever x, y, w and h are.
 * PLACE_TILE: as wide as w, and as much of its lower part as fits into h, because the iPhone cannot be asked for another shape before it connects
 * anew. No touches are passed on there: the unit turns the pages of its home screen with the same swipes (docs/how-it-works.md). */
int carplay_place(int place, int x, int y, int w, int h);
int screen_start(void);                                /* 0: OpenGL ES cannot be had */
void screen_lifecycle(int available);
void screen_release(void);                            /* sceneGraphInvalidated, render thread */
void screen_end(void);                                /* GUI teardown, never assumes a current context */
int screen_cleanup_requested(void);
int screen_direct_status(void);                       /* -1 waiting, 0 ready/other size, >0 stopped reason */
void screen_draw(void);                                /* on the drawing thread, with Qt's context: draws over what Qt has drawn, and leaves its settings alone */
enum { UPDATE_HELD, UPDATE_FIRST, UPDATE_RETRY, UPDATE_EARLY };
enum { REQUEST_SIGNAL = 1, REQUEST_MOVE, REQUEST_TIMER };
int screen_requested(int touching, unsigned source, int slow_retry, unsigned *ticket, unsigned *delay);
int screen_touch_retry(unsigned ticket);
void screen_beat(unsigned tick);
void screen_sync(void);                                 /* optional direct beforeSynchronizing callback */
void screen_after_sync(void);                          /* optional direct afterSynchronizing callback */
void screen_swapped(void);                             /* drawing thread, direct frameSwapped signal */
typedef struct {
  unsigned swaps, waits, wait, upload, submit, swap;
  unsigned age, copies, copy, y, uv, pairs, direct;
  unsigned path, cpu_ms, cpu_wall, cpu_samples;
  unsigned wide_direct, bulk, bulk_copy, direct_upload;
  unsigned shared, imported;                           /* successful fresh swaps in this window */
  unsigned egl_state, egl_reason, egl_flags, pre_shared, pre_imported;
  unsigned create_n, create_ms, destroy_n, destroy_ms, reuse_n, finish_n, finish_ms, finish_max, cached;
  unsigned touch_waits, touch_wait, touch_wait_max;
  unsigned sync_n, sync_ms, sync_max, render_ms, render_max;
  unsigned touch_sync_n, touch_sync_ms, touch_render_ms;
  unsigned by_source[3][2], sync_gt16, sync_gt40;
  unsigned gap[16];                                    /* longest >100 ms interval in this window */
  unsigned after_n, sync_body, sync_body_max, post_sync, post_sync_max;
  unsigned gap_after_age, extra_gaps[2][6];            /* CP25. Encoded ages are ms + 1. */
  unsigned max_swap_ms, swap_long, unpack_rows;        /* ~0u = no interval / no query */
  int trial[13];                                      /* latest transfer comparison, including pre-Start results */
} screen_timing;
void video_layout(int out[5]);                        /* pitch, slice height, output count, minimum, nominal spare */
void video_transfer(unsigned out[12]);                /* negotiation, workload, copy trials, EGL pool */
void screen_read_timing(screen_timing *out, int review_window);
/* Monotonic totals, sampled from the GUI thread. Take unsigned differences.
 * The input is read from the head unit's ring, not measured on the phone. */
unsigned carplay_inputs(void);                         /* H.264 records with picture data, excluding configuration-only records */
unsigned carplay_queue_stalls(void);                   /* read passes stopped by the decoder queue with unread data */
unsigned video_decoded(void);                          /* nonempty decoder outputs, before dropping older frames */
unsigned video_buffered(void);                         /* frames published for display, packed or direct */
unsigned video_skipped(void);                          /* superseded before publication */
void video_skip_counts(unsigned out[4]);               /* newer, busy, layout, other */
unsigned video_replaced(void);                         /* published but not taken */
unsigned screen_fresh_draws(void);                     /* new frames submitted to GL */
unsigned screen_fresh_swaps(void);                     /* completed swaps containing a new video frame */
enum { HUD_FPS = 1, HUD_START = 2, HUD_TIMER = 4 };
void screen_fps_corner(int flags);                     /* left Start or timer, independent right FPS badge */
void screen_hole(int x, int y, int r);                 /* a round place left out of the picture, for a button of yours; r 0: none */
extern void (*volatile video_came)(void);              /* called for each decoded picture, on the decoder's thread: only pass a signal on */
extern volatile unsigned video_pictures, screen_drawn; /* how many have been decoded, and drawn */

/* ---- touches ---- */
void carplay_press(void);                              /* a finger has come down on the picture in full view; where, the core finds out itself */

/* One opt-in, fixed map gesture. Only the GUI may call these. The test
 * never supplies contacts to DiPO or synthesizes Qt's observations. */
enum { PROBE_PRESS = 1, PROBE_MOVE, PROBE_RELEASE, PROBE_CANCEL };
/* Identity candidates come only from the GUI thread's own QQuickView.
 * Never accept identifiers from QML or export them. */
enum { PROBE_CE_ID = 64, PROBE_QT_ID = 128, PROBE_WIN_ID = 256, PROBE_FILTER = 512 };
typedef struct {
  unsigned apis, ce_id, qt_id;
  void *own_window;
} probe_identity;
typedef struct { int apis, checks, route, width, height, reason; } probe_info;
enum { DISPLAY_FIELDS = 24, PATH_FIELDS = 24, PROBE_SCREEN = 3, PROBE_VISIT = 4, PROBE_AB = 5 };
/* Read-only measurements of the app window and the drawing surface.
 * Never feed these observations back into automatic input checks. */
typedef struct {
  int qt_available, qt[4], layout_available, layout[4];
} display_boxes;
void carplay_probe_display(const probe_identity *id, const display_boxes *boxes,
                           const probe_info *preflight, unsigned elapsed, int *out, int *path);
/* Use a local press only for a read-only comparison. Keep three result
 * words, never the coordinates. No part of input generation uses these. */
void carplay_probe_compare(const probe_identity *id, int x, int y, int *out);
int screen_viewport(int *out, int live);
void carplay_probe_preflight(const probe_identity *id, probe_info *info);
void carplay_probe_begin(int mode, unsigned now, const probe_identity *id);
int carplay_probe_note(int event);  /* false withholds a press outside the armed gesture */
enum { PROBE_QML_MOVE = 5 };
void carplay_probe_observe(int event); /* GUI only, never routes or consumes an event */
void carplay_probe_tick(unsigned now, int stop_reason);
/* Only the GUI may advance the one-shot, parked NAVER drag. */
void carplay_ab_tick(unsigned now, int stop_reason);
void carplay_probe_direction(int bit);
void carplay_probe_snapshot(int *fields, int *visit);   /* CP22, 24 fields + optional 14 CP25 or 32 CP26..31 fields */
void carplay_probe_finish(void);

/* ---- the log: <data>out\view-NNNN.log, of the last three runs. %d %u %x %s %c, and %S for 16-bit text ---- */
enum { LOG_ERROR, LOG_INFO, LOG_DETAIL };
void log_line(int level, const char *f, ...);          /* from any thread, never waits for the disk. Nothing private belongs into it */
void log_sync(void);                                   /* waits until all of it is on the disk, a second at most: before a step that may end badly */
#define LOGE(...) log_line(LOG_ERROR, __VA_ARGS__)
#define LOG(...) log_line(LOG_INFO, __VA_ARGS__)
#define LOGD(...) log_line(LOG_DETAIL, __VA_ARGS__)
#ifdef __cplusplus
}
#endif
