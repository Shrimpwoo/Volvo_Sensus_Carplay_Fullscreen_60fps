/* Offline performance recorder. No text, identifiers, screen contents or touches. */
#pragma once
#ifdef __cplusplus
extern "C" {
#endif

enum { FPS_IDLE, FPS_ARMED, FPS_ACTIVE, FPS_SAVE, FPS_QR, FPS_LOAD };
typedef struct {
  int state, duration, remaining, hidden, error, ready;
  int elapsed, samples, avg10, low, high, p95, p99, low_ms, high_ms, gaps, pages, partial;
} fps_view;

/* GUI thread only. */
const fps_view *fps_status(void);
void fps_init(void);
int fps_poll(void);
void fps_command(int command, int value, int available);
void fps_begin(void);
void fps_capture(const int values[32]);
void fps_finish(void);
/* Cross-thread histogram is synchronized by the renderer's timing lock. */
void screen_fps_gaps(int start, unsigned *count, int *p95, int *p99);
#ifdef __cplusplus
}
#endif
