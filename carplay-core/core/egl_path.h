/* Optional central-screen EGL path. See egl_path.c for the ownership contract. */
#pragma once
#include "internal.h"

#if S90_SHARED
/* Stable CP16 reason codes. Zero means no issue seen in this stream. */
enum { E_OK, E_GEOMETRY, E_CONTEXT, E_BLOCKED, E_LIBRARY, E_EXTENSION,
       E_IMAGE, E_SHADER, E_PIXELS, E_BIND, E_SUBMIT, E_IMPORT, E_SOURCE,
       E_JOURNAL, E_GL };
int egl_issue(void);
int egl_sync_only(void);
u32 egl_sync_flags(void);
/* The decoder may read these two flags. No Qt or GL calls here. */
int egl_can_direct(void);
int egl_pending(void);
u32 egl_cached(void);    /* atomic count including idle DIRECT imports, also gates OMX free */
enum { COST_CREATE, COST_DESTROY, COST_REUSE, COST_FINISH };
void screen_egl_cost(int operation, u32 start, u32 elapsed);

/* All other functions are serialized by the Qt rendering thread. */
void egl_attrib_save(void);       /* before any change to vertex array zero */
void egl_attrib_restore(void);    /* before restoring the caller's array buffer */
int egl_prepare(void);            /* in the GL state guard, before first use */
int egl_testing(void);            /* current draw includes a probe */
enum { EGL_BUSY = -2 };           /* retry on a fresh frame, guard still owned */
int egl_bind(const video_frame *f, int height);
/* Positive: bound route. Zero: rejected, guard still owned.
 * -1: unsafe to release a failed import, guard already consumed. */
int egl_repaint(int height);      /* rebind last image, zero if unavailable */
int egl_submit(const video_frame *f);
/* Call after the HUD-aware draw, NULL for repaint. Consumes the guard only
 * on a fresh EGL_DIRECT bind (even if the fence failed). */
void egl_poll(void);
int egl_close(void);              /* zero keeps outstanding resources quarantined */
void egl_result(int route, int good);
#endif
