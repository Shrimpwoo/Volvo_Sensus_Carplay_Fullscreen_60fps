/* Offline performance recorder. No text, identifiers, screen contents or touch coordinates. */
#pragma once
#ifdef __cplusplus
extern "C" {
#endif

enum { FPS_IDLE, FPS_ARMED, FPS_ACTIVE, FPS_SAVE, FPS_QR, FPS_LOAD };
/* CP16 appends shared and direct swap counts, state, reason, pool, flags,
 * and the two pre-Start swap counts. CP17 keeps this layout and extends
 * the flags at index 77 from eight to thirteen bits. CP18 adds one group
 * at 80..95 for EGL object reuse, finish and touch timings, and the
 * current direct import count. CP19 appends merged notices, held and
 * retried updates (96..100), update call timings (101..103), request
 * to sync and sync to draw timings (104..108), and the corresponding
 * touch subset (109..111). CP20 adds the profile and request sources
 * (112..121), skip causes and HUD writes (122..127), source wait times
 * and sync thresholds (128..135), and a snapshot of the longest fresh
 * swap interval over 100 ms in each window (136..151). CP21 adds
 * cumulative touch probe observations (152..167). CP22 adds API and
 * target checks, display dimensions and input attempt counts (168..175).
 * CP23 adds two display snapshots, taken at arm (176..199) and on
 * connected video (200..223). CP24 adds a path comparison, window
 * categories and local press checks (224..247), without touch coordinates.
 * CP25 is the 24 s parked visit. Six sets of stage counts and direction
 * masks (248..259), routing returns (260..261), Qt sync detail (262..267)
 * and two further long swap intervals (268..279). A sample over 2500 ms
 * stores -1 for every metric. CP26..30 use two groups of 16 at 248..279.
 * CP28 uses 259 for the Qt API mask, 275 for panel flags and 276 for
 * withheld Qt presses. CP29 adds 1024 to the mask. Index 260 records the six
 * constructor lookups and selection (zero on early local builds). CP29
 * stores local slider travel in 275 and reserves 271..274 and 276 as zero. These local widget
 * events do not contribute to the hardware counters. CP30 stores 2048 at 259,
 * the live NAVER test at 264..279 (observations at 267..274; requested
 * distance 275, API 276, start/end 277/278, DOWN requested 279).
 * CP31 preserves the B row and reuses the 16 reserved fields at 248:
 * window press/move/release/cancel, QML moves, panel read attempts, OK,
 * failures, busy, skips, flags, marker, valid cursor samples, changes,
 * key samples, samples with the button down. No pointer positions on disk.
 * Other 10 s probes use CP24. */
enum {
  CP31_MARKER = 4096,
  D_WINDOW = 1, D_PANEL = 2, D_CURSOR = 4, D_KEY = 8,
  D_CURSOR_PRE = 16, D_CURSOR_POST = 32, D_DOWN_PRE = 64, D_DOWN_DURING = 128,
  D_DOWN_POST = 256, D_CURSOR_DIFF = 512, D_KEY_PRE = 1024, D_KEY_POST = 2048,
  D_PANEL_DURING = 4096, D_ALL = 8191
};
typedef struct {
  int window[4], qml_moves;
  int attempts, ok, failures, busy, skipped;
  int flags, marker, cursor_samples, cursor_changes, key_samples, key_downs;
} drag_diagnostics;
/* IDs 1..3 use QFlags, 4..6 use uint. Each group takes 1, 2 or 3 points.
 * Prefer explicit screen coordinates, then fall back to local-only. */
static inline int qt_ctor_choice(unsigned found)
{
  static const unsigned char order[] = {2, 3, 5, 6, 1, 4};
  for (unsigned i = 0; i < sizeof order; ++i)
    if (found & (1u << (order[i] - 1))) return order[i];
  return 0;
}
static inline int qt_ctor_record(unsigned found)
{
  return 512 | (qt_ctor_choice(found) << 6) | (int)found;
}
enum { FPS_FIELDS = 280 };
enum { FPS_MANUAL_SECONDS = 60, FPS_PROBE_SECONDS = 10, FPS_VISIT_SECONDS = 24 };
typedef struct {
  int state, duration, remaining, hidden, error, ready;
  int elapsed, samples, avg10, low, high, p95, p99, low_ms, high_ms, gaps, pages, partial;
  int probe_mode, probe_state, probe_reason; /* Last valid probe snapshot, otherwise zero. */
  int probe_sent, probe_up;
  int probe_down, probe_release, probe_contacts, probe_forwarded, probe_nonzero;
  /* CP22 diagnostics. CP21 summaries use -1 for these eight unavailable fields. */
  int probe_apis, probe_checks, probe_route, probe_width, probe_height;
  int probe_attempts, probe_up_attempts, probe_rejected;
  int display[48]; /* Last valid CP23 pair, zero for earlier formats. */
  int ab[32];
  int path[24]; /* CP24 counts and classifications. Never used for authorization. */
} fps_view;

/* GUI thread only. */
const fps_view *fps_status(void);
void fps_init(void);
int fps_poll(void);
void fps_command(int command, int value, int available);
int fps_begin(int start_pressed); /* one transition per arm, rejects the wrong trigger */
void fps_begin_ab(void);
void fps_capture(const int values[FPS_FIELDS]);
void fps_finish(void);
/* Input intervals use the timestamps of the existing ring reads. */
void fps_input_track(int enabled);
unsigned fps_input_sample(int *max_ms, int *over_100);
int upload_clock_state(void);    /* -1 unconfirmed, 0 unavailable, 1 usable */
/* Cross-thread histogram is synchronized by the renderer's timing lock. */
void screen_fps_gaps(int start, unsigned *count, int *p95, int *p99);
#ifdef __cplusplus
}
#endif
