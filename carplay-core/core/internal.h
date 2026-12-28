/* internal.h - what the files of the core share among themselves. Apps use carplay_core.h only. */
#pragma once
#include "carplay_core.h"
#include "util.h"

/* ---- log.c ---- */
extern const core_app *core;
typedef struct { int cs[8]; } lock;                    /* CRITICAL_SECTION */
#define lock_init(l) InitializeCriticalSection(l)
#define lock_in(l) EnterCriticalSection(l)
#define lock_out(l) LeaveCriticalSection(l)
HANDLE thread_start(const char *name, DWORD (*fn)(void *), void *arg, DWORD stack, int priority);     /* 251: normal; smaller is more urgent */
void *dll_function(HANDLE dll, const char *name);      /* with a line in the log if it is not there */
HANDLE dll_load(const char *name);
extern void *(*copy_fast)(void *, const void *, size_t);    /* the unit's own memcpy */
void touch_stack(int pages);                           /* before a function with large frames runs on a thread */

/* ---- carplay.c ---- */
void carplay_on(int place);                            /* PLACE_... Only in full view are touches passed on */
enum { START_W = 144, START_H = 64, TIMER_W = 88, BADGE_H = 48, COUNTER_W = 288 };
int screen_start_contact(u32 now, u32 down);           /* includes a queued press just before Start disappeared */
void set_start_codes(u8 *p, u32 n);                    /* in place of each unit's length */

/* ---- video.c ---- */
extern volatile int video_failed;                      /* 1: the decoder cannot be had */
void video_start(int width, int height, int crop_x, int crop_y, int crop_w, int crop_h);     /* a new stream */
void video_push(const u8 *p, u32 n, u32 ts, int config);
int video_room(void);                                  /* how many more video_push takes now */
void video_stop(void);
void video_drawn(void);                                /* the picture that video_take gave has been drawn: for the log */
/* Packed-path reason for the HUD, ordered as in main.qml. */
enum { PACKED, NO_ROWS, NO_SPARES, BAD_LAYOUT, LOAN_BUSY, TOO_SLOW, DRIVER_ERROR, WARMING, TRIAL_TIMEOUT,
       PADDED_COPY, COPY_LIMIT, PAD_BOUNDS };
enum { TRANSFER_PACK, TRANSFER_TIGHT, TRANSFER_ROWS, TRANSFER_WIDE, TRANSFER_BULK };
enum { MAX_PITCH = 832, OMX_BUFFER_LIMIT = 32 };
enum { ROUTE_ROW, ROUTE_PAD, ROUTE_DIR, EGL_SHARED, EGL_DIRECT, ROUTES };
void upload_clock_init(void);
void upload_clock_begin(void);
int upload_clock_end(void);
typedef struct {
  const u8 *y, *uv;
  int w, h, pitch, fresh, direct;
  u32 age, copy, path;
  u32 route, stream, number, received, decoded, valid;
  u32 rows, token, extent, allocated, output_index, published;
} video_frame;
void fps_inputs_since_swap(u32 *count, u32 *longest);
void video_egl(int mode);
void video_gpu_hold(const video_frame *f);
void video_gpu_done(u32 stream, u32 token);
void video_options(u32 out[6]);
int screen_can_lend(void);
int screen_buffers_gone(u32 stream);
/* Render thread only. A direct frame borrows an OMX output. Call
 * video_uploaded after both client-memory reads, including failure paths. */
int video_take(video_frame *frame);
void video_uploaded(void);
void video_direct(int mode);
unsigned video_stream_id(void);                       /* identifies the current decoder configuration */
void video_upload_begin(u32 tick);
void video_upload_end(u32 elapsed);
