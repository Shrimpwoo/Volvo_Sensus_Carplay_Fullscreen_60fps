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
/* The decoder may read these two flags. No Qt or GL calls here. */
int egl_can_direct(void);
int egl_pending(void);

/* All other functions are serialized by the Qt rendering thread. */
void egl_attrib_save(void);       /* before any change to vertex array zero */
void egl_attrib_restore(void);    /* before restoring the caller's array buffer */
int egl_prepare(void);            /* in the GL state guard, before first use */
int egl_testing(void);            /* current draw includes a probe */
enum { EGL_BUSY = -2 };           /* no free private surface, loan still owned */
int egl_bind(const video_frame *f, int attempt_direct);
/* Positive: bound route. Zero: still borrowed, retry this frame via legacy GL.
 * -1: unsafe to release a failed import, guard already consumed. */
int egl_repaint(void);            /* rebind last image, zero if unavailable */
int egl_submit(const video_frame *f);
/* Call after the HUD-aware draw, NULL for repaint. Consumes the guard only
 * on a fresh EGL_DIRECT bind (even if the fence failed). */
void egl_poll(void);
int egl_close(void);              /* zero keeps outstanding resources quarantined */
void egl_result(int route, int good);
#endif
