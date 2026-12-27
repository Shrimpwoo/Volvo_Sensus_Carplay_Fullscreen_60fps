/* video.c - the unit's own H.264 decoder (Renesas OpenMAX IL, libomxr_core.dll), used the way the unit's DecoderFilterH264.dll
 * uses it, and the pictures it makes. From SensusAuto, whose decoder this is.
 *
 *   carplay.c -> queue -> [decoder thread] -> OMX -> [picture thread]: copy -> one of four pictures -> the drawing thread
 *
 * The parameter numbers and structures were read out of the unit's DLLs. Structures are arrays of 32-bit words here. */
#include "internal.h"

enum { STATE_LOADED = 1, STATE_IDLE = 2, STATE_RUN = 3, CMD_STATE = 0 };
enum { P_VIDEO_INIT = 0x01000004, P_PORT = 0x02000001, P_FORMAT = 0x06000001, P_STORE_UNIT = 0x7F005000 };
enum { FLAG_EOS = 1, FLAG_END_OF_FRAME = 0x10, NV12 = 0x15, TRY_LATER = (int)0x80001011 };

typedef struct {                                       /* OMX_BUFFERHEADERTYPE */
  u32 size, version; u8 *data; u32 room, filled, offset; void *app, *platform, *in_private, *out_private, *mark, *mark_data;
  u32 ticks, pad, time_lo, time_hi, flags, out_port, in_port;
} omx_buffer;
typedef char buffer_check[__builtin_offsetof(omx_buffer, flags) == 0x40 && __builtin_offsetof(omx_buffer, ticks) == 0x30 ? 1 : -1];
typedef struct omx {                                   /* OMX_COMPONENTTYPE */
  u32 size, version; void *component, *app; void *get_version;
  int (*command)(struct omx *, u32, u32, void *);
  int (*get)(struct omx *, u32, void *); int (*set)(struct omx *, u32, void *);
  void *get_config, *set_config, *extension; int (*state)(struct omx *, u32 *); void *tunnel, *use;
  int (*allocate)(struct omx *, omx_buffer **, u32, void *, u32); int (*release)(struct omx *, u32, omx_buffer *);
  int (*empty)(struct omx *, omx_buffer *); int (*fill)(struct omx *, omx_buffer *);
} omx;
typedef char omx_check[__builtin_offsetof(omx, command) == 0x14 && __builtin_offsetof(omx, allocate) == 0x38 && __builtin_offsetof(omx, empty) == 0x40 ? 1 : -1];

/* ---- what is asked for ---- */
static struct { int w, h, x, y, cw, ch; } want, now;       /* now: what the open decoder was opened for */
static volatile int asked, wanted;                     /* asked: counts video_start and video_stop; wanted: 1 after a start */
static lock lk, handoff;
static HANDLE work, room, state_event, filled_event;
volatile unsigned video_pictures;
/* Keep the existing notification/watchdog counter separate. A decoded buffer
 * may be skipped if a newer one is already available. */
static u32 outputs, buffered;
unsigned video_decoded(void) { return __atomic_load_n(&outputs, __ATOMIC_RELAXED); }
unsigned video_buffered(void) { return __atomic_load_n(&buffered, __ATOMIC_ACQUIRE); }
void (*volatile video_came)(void);
volatile int video_failed;

/* ---- the queue from carplay.c ---- */
#define SLOTS 24
static struct input_slot { u8 *p; u32 n, cap, ts; int config; } slot[SLOTS];
static u32 slot_in, slot_out, slots_full;

/* ---- the pictures ---- */
static u8 *picture[4];
static u32 picture_room;
static u32 pic_came[4];                                /* when each came from the phone */
static int pic_w, pic_h, newest = -1, showing = -1, looking = -1, is_fresh, picture_mode;
static u32 published_at, taken_at, last_gap, next_gap;
static int deferred;

void video_push(const u8 *p, u32 n, u32 ts, int config)
{
  lock_in(&lk);
  if (slot_in - slot_out >= SLOTS || !wanted) {
    if (slots_full++ < 5) LOGE("[video] a picture is lost: %s", wanted ? "the decoder does not keep up" : "nothing is started");
    lock_out(&lk);
    return;
  }
  u32 i = slot_in % SLOTS;
  if (slot[i].cap < n) {
    u32 cap = (n + 65536) & ~65535u;
    if (slot[i].p) ihu_free(slot[i].p);
    slot[i].p = ihu_alloc(cap);
    slot[i].cap = slot[i].p ? cap : 0;
  }
  if (slot[i].cap >= n) { copy_fast(slot[i].p, p, n); slot[i].n = n; slot[i].ts = ts; slot[i].config = config; slot_in++; }
  else LOGE("[video] no memory for a picture of %u bytes", n);
  lock_out(&lk);
  SetEvent(work);
}

int video_room(void) { return SLOTS - (int)(slot_in - slot_out); }

/* ---- the decoder ---- */
static struct {
  HANDLE dll; int (*init)(void), (*deinit)(void), (*get)(omx **, const char *, void *, void *), (*release)(omx *), (*log_mode)(u32);
} lib;
#ifndef SECOND
int omx_open;                                          /* decoders of both copies of this file: OMX_Deinit ends it for all of them */
#else
extern int omx_open;
#endif
static omx *dec;
static volatile u32 at_state;
static volatile int broken;                            /* errors since the last picture */
#define PORT_WORDS 24
static u32 port[2][PORT_WORDS];
static u32 first_port;
#define MOST 32
static omx_buffer *in_all[MOST], *out_all[MOST];
static omx_buffer *in_free[MOST], *out_full[64];
static u32 output_at[64];                             /* callback time, before any coalescing */
static volatile u32 in_put, in_got, out_put, out_got;
static u32 fed, fed_bytes, ready_told;

static int on_omx_event(omx *h, void *app, u32 event, u32 a, u32 b, void *p)
{
  (void)h; (void)app; (void)p;
  if (event == 0) { LOGD("[video] done: command %u, %u", a, b); if (a == CMD_STATE) { at_state = b; SetEvent(state_event); } }
  else if (event == 1) { LOGE("[video] the decoder reports error %x (%u)", a, b); if (a != 0x80001005u) broken++; }
  else if (event == 3) LOG("[video] the decoder has new settings for port %u (%x)", a, b);
  else LOGD("[video] decoder event %u: %x %x", event, a, b);
  return 0;
}
static int on_emptied(omx *h, void *app, omx_buffer *b) { (void)h; (void)app; lock_in(&lk); in_free[in_put++ % MOST] = b; lock_out(&lk); SetEvent(room); return 0; }
static int on_filled(omx *h, void *app, omx_buffer *b)
{
  (void)h; (void)app;
  lock_in(&lk);
  if (picture_mode) {
    if (b->filled) __atomic_add_fetch(&outputs, 1u, __ATOMIC_RELAXED);
    output_at[out_put % 64] = GetTickCount();
    out_full[out_put++ % 64] = b;
  }
  lock_out(&lk);
  SetEvent(filled_event);
  return 0;
}
static void *const callbacks[3] = { (void *)on_omx_event, (void *)on_emptied, (void *)on_filled };

static int go_to(u32 state, const char *name)
{
  ResetEvent(state_event);
  int e = dec->command(dec, CMD_STATE, state, 0);
  LOGD("[video] to state %s: %x", name, e);
  return e;
}
static int reached(u32 state, const char *name)
{
  for (u32 t = GetTickCount(); GetTickCount() - t < 2000; ) { if (at_state == state) return 1; WaitForSingleObject(state_event, 50); }
  LOGE("[video] the decoder does not reach the state %s", name);
  return 0;
}

static void show_port(const char *when, const u32 *p)
{
  LOG("[video] port %u, %s: %u buffers (at least %u) of %u bytes, %ux%u, row %d, rows %u, coding %x, colour %x", p[2], when, p[4], p[5], p[6], p[12], p[13], (int)p[14], p[15], p[19], p[20]);
}

static int shut(void)
{
  if (!dec) return 0;
  LOG("[video] closing the decoder, %u pictures were given to it, %u kB", fed, fed_bytes >> 10);
  /* Finish the current output copy and return before changing OMX state.
   * A deferred output belongs to the queue, never to a sleeping worker. */
  lock_in(&handoff);
  lock_in(&lk);
  picture_mode = deferred = is_fresh = 0;
  out_got = out_put;
  /* The render thread may still be reading showing after video_take()
   * returned. Reserve that slot across a quick reopen until the next take. */
  newest = -1;
  lock_out(&lk);
  lock_out(&handoff);
  SetEvent(filled_event);
  if (at_state == STATE_RUN && !go_to(STATE_IDLE, "idle")) reached(STATE_IDLE, "idle");
  if (at_state == STATE_IDLE) go_to(STATE_LOADED, "loaded");
  for (int i = 0; i < MOST; i++) {
    if (in_all[i]) dec->release(dec, first_port, in_all[i]);
    if (out_all[i]) dec->release(dec, first_port + 1, out_all[i]);
    in_all[i] = out_all[i] = 0;
  }
  reached(STATE_LOADED, "loaded");
  int e = lib.release(dec), f = __sync_sub_and_fetch(&omx_open, 1) == 0 && lib.deinit ? lib.deinit() : 0;
  LOGD("[video] released: %x %x", e, f);
  dec = 0;
  return 0;
}

#define TRY(what, call) do { int e_ = (call); LOGD("[video] " what ": %x", e_); if (e_) { LOGE("[video] " what " failed: %x", e_); return 0; } } while (0)

static int open_decoder(int w, int h)
{
  u32 init[4] = { 16, 0 }, unit[4] = { 16, 0 };
  if (!lib.dll) {
    if (!(lib.dll = dll_load("libomxr_core.dll"))) return 0;
    lib.init = dll_function(lib.dll, "OMX_Init"); lib.deinit = dll_function(lib.dll, "OMX_Deinit");
    lib.get = dll_function(lib.dll, "OMX_GetHandle"); lib.release = dll_function(lib.dll, "OMX_FreeHandle"); lib.log_mode = dll_function(lib.dll, "OMXR_SetLogMode");
    if (!lib.init || !lib.get || !lib.release) { lib.dll = 0; return 0; }
  }
  if (lib.log_mode) lib.log_mode(0);
  broken = 0; at_state = STATE_LOADED;
  lock_in(&lk);
  in_put = in_got = out_put = out_got = 0;
  lock_out(&lk);
  fed = fed_bytes = ready_told = 0;
  TRY("OMX_Init", lib.init());
  TRY("OMX_GetHandle", lib.get(&dec, "OMX.RENESAS.VIDEO.DECODER.H264", 0, (void *)callbacks));
  if (!dec) return 0;
  __sync_add_and_fetch(&omx_open, 1);
  TRY("video ports", dec->get(dec, P_VIDEO_INIT, init));
  first_port = init[3];
  LOGD("[video] %u ports from %u", init[2], init[3]);
  for (u32 i = 0; i < 2; i++) {
    u32 *p = port[i];
    memset(p, 0, sizeof port[i]);
    p[0] = 0x60; p[2] = first_port + i;
    TRY("port settings", dec->get(dec, P_PORT, p));
    show_port("as it was", p);
    p[12] = (u32)w; p[13] = (u32)h;
    if (i) { p[14] = (u32)((w + 31) & ~31); p[15] = (u32)((h + 31) & ~31); p[20] = NV12; }
    TRY("port settings wanted", dec->set(dec, P_PORT, p));
  }
  u32 f[7] = { 0x1C, 0, first_port + 1, 0, 0, NV12, 0 };
  int e = dec->set(dec, P_FORMAT, f);
  LOGD("[video] output colour NV12: %x", e);
  unit[2] = first_port;
  e = dec->get(dec, P_STORE_UNIT, unit);
  if (!e) { unit[3] = 0; e = dec->set(dec, P_STORE_UNIT, unit); }
  LOGD("[video] whole pictures at a time: %x", e);
  for (u32 i = 0; i < 2; i++) { port[i][0] = 0x60; port[i][2] = first_port + i; TRY("port settings read back", dec->get(dec, P_PORT, port[i])); show_port("now", port[i]); }
  if (port[0][4] > MOST || port[1][4] > MOST || !port[0][4] || !port[1][4]) { LOGE("[video] a number of buffers that cannot be"); return 0; }

  if (go_to(STATE_IDLE, "idle")) return 0;
  for (u32 k = 0; k < 2; k++) for (u32 i = 0; i < port[k][4]; i++) {
    omx_buffer *b = 0;
    int r = dec->allocate(dec, &b, first_port + k, 0, port[k][6]);
    if (r || !b) { LOGE("[video] buffer %u of port %u: %x", i, first_port + k, r); return 0; }
    if (!i) LOGD("[video] buffers of port %u: header size %x version %x, %u bytes at %x", first_port + k, b->size, b->version, b->room, (u32)b->data);
    (k ? out_all : in_all)[i] = b;
    if (!k) { lock_in(&lk); in_free[in_put++ % MOST] = b; lock_out(&lk); }
  }
  if (!reached(STATE_IDLE, "idle")) return 0;
  if (go_to(STATE_RUN, "running") || !reached(STATE_RUN, "running")) return 0;
  lock_in(&lk);
  taken_at = GetTickCount();
  last_gap = next_gap = 0;
  picture_mode = 1;
  lock_out(&lk);
  for (u32 i = 0; i < port[1][4]; i++) {
    int r = dec->fill(dec, out_all[i]);
    if (r) { LOGE("[video] giving output buffer %u: %x", i, r); return 0; }
  }
  LOG("[video] the decoder runs");
  return 1;
}

static omx_buffer *free_input(void)
{
  for (u32 t = GetTickCount(); GetTickCount() - t < 1000; ) {
    omx_buffer *b = 0;
    lock_in(&lk); if (in_got != in_put) b = in_free[in_got++ % MOST]; lock_out(&lk);
    if (b) return b;
    WaitForSingleObject(room, 50);
  }
  LOGE("[video] the decoder has not taken a picture for a second");
  return 0;
}

/* one picture, or the stream's settings and the picture after them: in pieces if it is larger than a buffer */
static int give(const u8 *a, u32 an, const u8 *b, u32 bn, u32 ts)
{
  u32 at = 0, all = an + bn;
  u64 us = (u64)ts * 1000u;
  while (at < all) {
    omx_buffer *q = free_input();
    if (!q) return 0;
    u32 n = 0;
    while (n < q->room && at < all) {
      const u8 *from = at < an ? a + at : b + (at - an);
      u32 k = at < an ? an - at : all - at;
      if (k > q->room - n) k = q->room - n;
      copy_fast(q->data + n, from, k);
      n += k; at += k;
    }
    q->filled = n; q->offset = 0; q->ticks = 0;
    q->time_lo = (u32)us; q->time_hi = (u32)(us >> 32);
    q->flags = at == all ? FLAG_END_OF_FRAME : 0;
    int e;
    for (int i = 0; (e = dec->empty(dec, q)) == TRY_LATER && i < 100; i++) Sleep(5);
    if (e) {
      LOGE("[video] the decoder does not take %u bytes: %x", n, e);
      lock_in(&lk); in_free[in_put++ % MOST] = q; lock_out(&lk);
      return 0;
    }
  }
  fed++; fed_bytes += all;
  return 1;
}

/* ---- the thread that feeds the decoder ---- */
static DWORD decoder(void *unused)
{
  static u8 config[1024];
  struct input_slot current = {0};
  u32 config_n = 0, config_all = 0;
  int seen = 0, open = 0, bad = 0;
  (void)unused;
  touch_stack(16);
  for (;;) {
    WaitForSingleObject(work, 250);
    if (seen != asked) {
      seen = asked;
      shut();
      config_n = config_all = 0; open = 0; bad = 0;
      lock_in(&lk);
      if (!wanted) { newest = -1; is_fresh = 0; slot_out = slot_in; }
      lock_out(&lk);
    }
    while (wanted && seen == asked) {
      /* A restart may reset slot_out while give() waits for decoder space.
       * Swap ownership, so the producer cannot reuse the in-flight bytes. */
      lock_in(&lk);
      if (!wanted || seen != asked || slot_in == slot_out) { lock_out(&lk); break; }
      u32 i = slot_out % SLOTS;
      struct input_slot spare = current;
      current = slot[i];
      slot[i] = spare;
      if (!open) now = want;
      lock_out(&lk);
      if (!open) {
        open = open_decoder(now.w, now.h) ? 1 : -1;
        if (open < 0) { LOGE("[video] there will be no picture"); video_failed = 1; shut(); }
      }
      if (current.config) {
        char h[200];
        LOG("[video] the stream's settings, %u bytes: %s", current.n, hex_text(h, sizeof h, current.p, current.n, 48));
        if (current.n <= sizeof config) { memcpy(config, current.p, current.n); config_n = config_all = current.n; } else LOGE("[video] settings too large");
      } else if (open > 0) {
        if (fed < 3 || current.n > 200000) { char h[80]; LOGD("[video] picture %u, %u bytes, time %u: %s", fed, current.n, current.ts, hex_text(h, sizeof h, current.p, current.n, 16)); }
        if (give(config, config_n, current.p, current.n, current.ts)) { config_n = 0; bad = 0; } else bad++;
        if (bad > 3 || broken > 20) {
          LOGE("[video] the decoder is started anew");
          shut(); open = 0; bad = 0; config_n = config_all;
        }
      }
      lock_in(&lk); if (seen == asked) slot_out++; lock_out(&lk);
    }
  }
  return 0;
}

/* ---- the thread that takes the pictures ---- */

/* 64 bytes with each access. The decoder's memory is slow to read, in small pieces most of all. n: a multiple of 4 */
static void copy_large(u8 *to, const u8 *from, u32 n)
{
  u32 left = n / 64;
  if (left) __asm__ volatile("1: vldmia %1!, {d0-d7}\n vstmia %0!, {d0-d7}\n subs %2, %2, #1\n bne 1b"
    : "+r"(to), "+r"(from), "+r"(left) : : "d0", "d1", "d2", "d3", "d4", "d5", "d6", "d7", "cc", "memory");
  /* 748 = 11 * 64 + 44. Finish in exactly 11 words, without a call into
   * coredll for each of the 1284 Y/UV rows or reading the stride padding. */
  if (n % 64 == 44) {
    __asm__ volatile("vldmia %1, {s0-s10}\n vstmia %0, {s0-s10}"
      : : "r"(to), "r"(from) : "d0", "d1", "d2", "d3", "d4", "d5", "memory");
  } else if (n % 64) copy_fast(to, from, n % 64);
}

/* which of the two ways is the faster one on this unit: the first pictures are taken over in both in turn */
enum { TRIES = 60 };
static u32 tried, took[2];
/* In a timer-resolution tie prefer the inline path on the standard 748-byte rows. */
static int way(void) { return tried < TRIES ? (int)(tried & 1) : took[1] < took[0] || (took[1] == took[0] && now.cw == 748); }
static void way_took(u32 ms)
{
  if (tried >= TRIES) return;
  took[tried & 1] += ms;
  if (++tried == TRIES) LOG("[video] taking %u pictures over: %u ms the unit's way, %u ms in large pieces, which is used from now on: %s", TRIES / 2, took[0], took[1], way() ? "large pieces" : "the unit's way");
}

/* how old the pictures are, counted from when they came from the phone */
/* Writers are on two threads. Snapshot under the existing lock and log outside it. */
static struct frame_stats {
  u32 n, decoded, max_decode, draws, drawn, max_draw, skipped, replaced;
  u32 copies, copy_ms, max_copy, slow;
} stats;
void video_drawn(void)
{
  lock_in(&lk);
  u32 a = showing >= 0 ? GetTickCount() - pic_came[showing] : 99999;
  if (a <= 5000) {
    stats.drawn += a; stats.draws++;
    if (a > stats.max_draw) stats.max_draw = a;
  }
  if (stats.draws < 200) { lock_out(&lk); return; }
  struct frame_stats s = stats;
  memset(&stats, 0, sizeof stats);
  lock_out(&lk);
  LOG("[delay] a picture is decoded %u ms after it came (at most %u), and drawn after %u ms (at most %u); %u were left out for newer ones",
      s.n ? s.decoded / s.n : 0, s.max_decode, s.drawn / s.draws, s.max_draw, s.skipped);
  LOG("[copy] n=%u avg=%u max=%u slow=%u skipped=%u replaced=%u", s.copies,
      s.copies ? (s.copy_ms + s.copies / 2) / s.copies : 0, s.max_copy, s.slow, s.skipped, s.replaced);
}
static u32 came_at(const omx_buffer *b)               /* give() has put it there, and the decoder hands it on */
{
  u32 now = GetTickCount();
  u64 us = (u64)now * 1000u - ((u64)b->time_hi << 32 | b->time_lo);
  return us >> 32 ? 0 : now - (u32)us / 1000u;         /* a division of 64 bits is not to be had here */
}

static void keep(const omx_buffer *b)
{
  const u32 *p = port[1];
  u32 row = p[14], rows = p[15] ? p[15] : p[13], w = (u32)now.cw, h = (u32)now.ch, t = GetTickCount(), need;
  static u32 slow, most, sum, count;
  int to;
  if (!row) row = (u32)((now.w + 31) & ~31);
  if (b->room && row * rows + row * h / 2 > b->room) { LOGE("[video] a picture smaller than it should be: %u bytes, row %u, rows %u", b->room, row, rows); return; }
  need = w * h * 3 / 2;
  if (picture_room < need) {
    lock_in(&lk);
    newest = showing = looking = -1;
    for (int i = 0; i < 4; i++) picture[i] = ihu_alloc(need);     /* the old ones are left: one may be on its way to the screen */
    picture_room = picture[0] && picture[1] && picture[2] && picture[3] ? need : 0;
    lock_out(&lk);
    if (!picture_room) { LOGE("[video] no memory for pictures"); return; }
  }
  lock_in(&lk);
  for (to = 0; to == newest || to == showing || to == looking; to++) ;
  lock_out(&lk);
  const u8 *y = b->data + b->offset + row * (u32)now.y + (u32)now.x, *uv = b->data + b->offset + row * rows + row * (u32)(now.y / 2) + (u32)now.x;
  u8 *o = picture[to];
  int large = way() && !((w | row | (u32)y | (u32)uv | (u32)o) & 3);
  u32 begin = GetTickCount();
  if (row == w) {
    /* A packed plane can be copied in one pass. UV may still start after padded rows. */
    if (large) { copy_large(o, y, w * h); copy_large(o + w * h, uv, w * h / 2); }
    else { copy_fast(o, y, w * h); copy_fast(o + w * h, uv, w * h / 2); }
  } else if (large) {
    for (u32 i = 0; i < h; i++, y += row, o += w) copy_large(o, y, w);
    for (u32 i = 0; i < h / 2; i++, uv += row, o += w) copy_large(o, uv, w);
  } else {
    for (u32 i = 0; i < h; i++, y += row, o += w) copy_fast(o, y, w);
    for (u32 i = 0; i < h / 2; i++, uv += row, o += w) copy_fast(o, uv, w);
  }
  u32 copied = GetTickCount() - begin;
  lock_in(&lk);
  stats.copies++; stats.copy_ms += copied;
  if (copied > stats.max_copy) stats.max_copy = copied;
  if (copied > 15) stats.slow++;
  if (newest >= 0 && is_fresh) stats.replaced++;
  pic_w = (int)w; pic_h = (int)h; newest = to; is_fresh = 1; pic_came[to] = came_at(b);
  published_at = begin + copied;
  __atomic_add_fetch(&buffered, 1u, __ATOMIC_RELEASE);
  lock_out(&lk);
  video_pictures++;
  if (video_came) video_came();
  t = GetTickCount() - t;
  way_took(copied);
  if (t > most) most = t;
  sum += t;
  if (t > 15) slow++;
  if (++count == 300) { LOGD("[video] taking a picture over: %u ms on average, %u at most, %u of 300 over 15 ms", sum / 300, most, slow); count = sum = most = slow = 0; }
}

/* Only coalesce under sustained presentation pressure. Stop waiting 12 ms
 * before the next expected take, or 40 ms after publication, whichever is
 * earlier. A take wakes us immediately. Empty outputs never displace a frame. */
static omx_buffer *next_output(u32 *wait, int *newer, u32 *decoded_at)
{
  deferred = 0;
  if (!picture_mode || out_got == out_put) return 0;
  omx_buffer *b = out_full[out_got % 64];
  if (b->filled) {
    for (u32 i = out_got + 1; i != out_put; i++) {
      if (out_full[i % 64]->filled) { *newer = 1; break; }
    }
    if (!*newer && is_fresh && next_gap >= 50 && port[1][4] >= 3 && out_put - out_got == 1) {
      u32 t = GetTickCount(), age = t - published_at, since = t - taken_at;
      if (since < next_gap - 12 && age < 40) {
        *wait = next_gap - 12 - since;
        if (*wait > 40 - age) *wait = 40 - age;
        deferred = 1;
        return 0;
      }
    }
  }
  *decoded_at = output_at[out_got % 64];
  out_got++;
  return b;
}

static DWORD taker(void *unused)
{
  (void)unused;
  touch_stack(8);
  for (;;) {
    u32 wait = 250, decoded_at = 0;
    int newer = 0;
    lock_in(&handoff);
    lock_in(&lk);
    omx_buffer *b = next_output(&wait, &newer, &decoded_at);
    lock_out(&lk);
    if (!b) {
      lock_out(&handoff);
      WaitForSingleObject(filled_event, wait);
      continue;
    }
    if (b->filled) {
      if (!ready_told) { ready_told = 1; LOG("[video] the first picture has come out: %u bytes, flags %x, brightness of its middle %u", b->filled, b->flags, b->data[b->offset + port[1][14] * (u32)(now.h / 2) + (u32)now.w / 2]); }
      broken = 0;
      u32 a = decoded_at - came_at(b);
      lock_in(&lk);
      if (a < 5000) { stats.decoded += a; stats.n++; if (a > stats.max_decode) stats.max_decode = a; }
      if (newer) stats.skipped++;
      lock_out(&lk);
      if (newer) video_pictures++; else keep(b);
    } else LOGD("[video] an empty buffer has come out, flags %x", b->flags);
    b->filled = 0; b->offset = 0; b->flags = 0;
    int e = dec->fill(dec, b);
    if (e) LOGE("[video] giving an output buffer back: %x", e);
    lock_out(&handoff);
  }
  return 0;
}

const u8 *video_take(const u8 **uv, int *w, int *h, int *fresh)
{
  const u8 *r = 0;
  int wake = 0;
  if (!work) return 0;
  lock_in(&lk);
  if (newest >= 0) {
    *fresh = is_fresh || showing != newest;
    if (*fresh) {
      u32 t = GetTickCount(), gap = t - taken_at;
      /* Two slow takes to engage. A single fast take or pause cancels it. */
      if (gap > 200) gap = 0;
      next_gap = gap < last_gap ? gap : last_gap;
      last_gap = gap;
      taken_at = t;
      wake = deferred;
    }
    is_fresh = 0; showing = newest;
    r = picture[newest]; *w = pic_w; *h = pic_h; *uv = r + pic_w * pic_h;
  }
  lock_out(&lk);
  if (wake) SetEvent(filled_event);
  return r;
}

static void threads(void)
{
  if (work) return;
  lock_init(&lk);
  lock_init(&handoff);
  room = CreateEventW(0, 0, 0, 0); state_event = CreateEventW(0, 0, 0, 0); filled_event = CreateEventW(0, 0, 0, 0); work = CreateEventW(0, 0, 0, 0);
  thread_start("decoder", decoder, 0, 256 * 1024, 246);
  thread_start("pictures", taker, 0, 128 * 1024, 251);  /* OS default, leave time for Qt */
}

void video_start(int w, int h, int x, int y, int cw, int ch)
{
  threads();
  lock_in(&lk);
  want.w = w; want.h = h; want.x = x; want.y = y; want.cw = cw; want.ch = ch;
  slot_out = slot_in; slots_full = 0; video_failed = 0; wanted = 1; asked++;
  lock_out(&lk);
  SetEvent(work);
}

void video_stop(void)
{
  if (!work) return;
  lock_in(&lk); wanted = 0; asked++; lock_out(&lk);
  SetEvent(work);
}
