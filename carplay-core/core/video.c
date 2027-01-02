/* video.c - the unit's own H.264 decoder (Renesas OpenMAX IL, libomxr_core.dll), used the way the unit's DecoderFilterH264.dll
 * uses it, and the pictures it makes. From SensusAuto, whose decoder this is.
 *
 *   carplay.c -> queue -> decoder -> OMX -> picture worker -> packed copy or borrowed NV12 -> drawing thread
 *
 * The parameter numbers and structures were read out of the unit's DLLs. Structures are arrays of 32-bit words here. */
#include "internal.h"
#include "egl_path.h"

enum { STATE_LOADED = 1, STATE_IDLE = 2, STATE_RUN = 3, CMD_STATE = 0 };
enum { P_VIDEO_INIT = 0x01000004, P_PORT = 0x02000001, P_FORMAT = 0x06000001,
       P_STORE_UNIT = 0x7F005000, P_REORDER = 0x7F004000 };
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
static lock lk, handoff, upload_guard;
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
/* Compressed data only. The six decoded buffers and GPU loans are independent.
 * A burst from a wireless adapter can outlive decoder startup. Allocate on
 * demand and leave room for a maximum-sized record before consuming it. */
enum { SLOTS = 128, STEADY_SLOTS = 24, BURST_MS = 1500, QUEUE_BUDGET = 8 * 1024 * 1024, PAGE_BYTES = 4096,
       MAX_RECORD = (INPUT_RING_BYTES + PAGE_BYTES - 1) & ~(PAGE_BYTES - 1) };
static struct input_slot { u8 *p; u32 n, cap, ts; int config; } slot[SLOTS];
static u32 slot_in, slot_out, slots_full, burst_at;
static int startup;
static u32 reserved;   /* only the producer allocates/frees, including storage swapped into decoder.current */
/* Lock acquisition only, excluding upload_guard and the copy itself. The
 * caller already owns lk. Millisecond ticks are coarse on the head unit. */
static struct { u32 samples, total, peak, depth; } take_cost;

void video_pipeline_log(void)
{
  if (!work) return;
  lock_in(&lk);
  u32 samples = take_cost.samples, total = take_cost.total, peak = take_cost.peak, depth = take_cost.depth;
  memset(&take_cost, 0, sizeof take_cost);
  lock_out(&lk);
  LOG("[speed] take_n=%u lock_ms=%u lock_max_ms=%u input_peak=%u reserved_kib=%u",
      samples, total, peak, depth, reserved / 1024);
}

/* ---- the pictures ---- */
static u8 *picture[4];
static u32 picture_room;
static int newest = -1, showing = -1, is_fresh, picture_mode;
static u32 taken_at, last_gap, next_gap, copy_lead;
static u32 skipped_total, replaced_total;
unsigned video_skipped(void) { return __atomic_load_n(&skipped_total, __ATOMIC_RELAXED); }
unsigned video_replaced(void) { return __atomic_load_n(&replaced_total, __ATOMIC_RELAXED); }
/* CP20 order. The picture worker holds lk while counting each skip once.
 * These lifetime totals survive stream changes and stats log resets. */
enum { SKIP_NEWER, SKIP_BUSY, SKIP_LAYOUT, SKIP_STATE, OFFER_OK };
static u32 skipped_by_reason[4];
void video_skip_counts(unsigned out[4])
{
  if (!work) { memset(out, 0, sizeof skipped_by_reason); return; }
  lock_in(&lk);
  memcpy(out, skipped_by_reason, sizeof skipped_by_reason);
  lock_out(&lk);
}
static int deferred;
/* At most one borrowed OMX output. The picture thread alone calls FillThisBuffer.
 * lk protects transitions, upload_guard protects the client's GL read from shut(). */
static omx_buffer *offered, *reading, *finished;
static video_frame latest;
static u32 direct_mode, taken_came, taken_valid, offered_at, stream_id, live_stream, taken_stream;
static u32 egl_mode;
static int opening;
/* EGL_DIRECT and P_REORDER are adapted from Sensus-CarPlay-Core
 * 460f10a4 (nis057489, GPL-2.0). Unlike that implementation, the drawing
 * thread must signal GPU completion for every individual lease. A cached
 * view can outlive the lease, but must never outlive the allocation. */
enum { LEND_SLOTS = 3 };
static struct held_image { omx_buffer *b; u32 stream, token; int done; } gpu[LEND_SLOTS];
static int gpu_count, quarantined, lendable;
unsigned video_stream_id(void) { return __atomic_load_n(&live_stream, __ATOMIC_ACQUIRE); }
void video_egl(int mode)
{
  if (!work) return;
  lock_in(&lk);
  if (!mode || (picture_mode && taken_stream && taken_stream == live_stream))
    egl_mode = (mode == EGL_SHARED || mode == EGL_DIRECT) ? (u32)mode : 0;
  lock_out(&lk);
  if (!mode) SetEvent(filled_event);
}
void video_direct(int mode)
{
  /* A late draw of the old packed texture must not tune a reopened decoder. */
  if (!work) return;
  lock_in(&lk);
  if (picture_mode && taken_stream && taken_stream == video_stream_id())
    __atomic_store_n(&direct_mode, (u32)mode, __ATOMIC_RELEASE);
  lock_out(&lk);
}

/* Published with picture_mode after OMX has returned the actual port layout.
 * The minimum is a declared requirement, not a live free-buffer count. */
static int layout[5];
void video_layout(int out[5])
{
  for (int i = 0; i < 5; ++i) out[i] = -1;
  if (!work) return;
  lock_in(&lk);
  if (picture_mode) memcpy(out, layout, sizeof layout);
  lock_out(&lk);
}

/* Per-stream negotiation and bulk comparison, lifetime copy counters.
 * All snapshots use the same lock as publishing a decoded picture. */
static u32 pool[3], abandoned, copies, copy_time, overlaps, bulk_n[2], bulk_ms[2];
enum { EP_OFF, EP_READY, EP_LAYOUT, EP_BUDGET, EP_DRIVER, EP_ALLOCATION };
static u32 egl_pool;
static u32 reorder_status, reorder_original;
enum { ORDER_OFF, ORDER_DEFAULT, ORDER_APPLIED, ORDER_UNSUPPORTED, ORDER_REFUSED,
       ORDER_READBACK, ORDER_SETUP, ORDER_INVERSION, ORDER_STALLED };
static u32 order_fallback, order_was = ~0u, last_input, order_bad;
static int unsorted, have_input;
void video_options(u32 out[6])
{
  memset(out, 0, sizeof(u32) * 6);
  out[5] = ~0u;
  if (!work) return;
  lock_in(&lk);
  if (picture_mode) {
    out[0] = pool[1]; out[1] = (u32)layout[2]; out[2] = (u32)layout[3];
    out[3] = reorder_status; out[4] = pool[2]; out[5] = reorder_original;
  }
  lock_out(&lk);
}
void video_transfer(unsigned out[12])
{
  out[11] = EP_OFF;
  for (int i = 0; i < 11; ++i) out[i] = i < 3 ? ~0u : 0;
  if (!work) return;
  lock_in(&lk);
  if (picture_mode) memcpy(out, pool, sizeof pool);
  if (picture_mode) out[11] = egl_pool;
  out[3] = abandoned; out[4] = copies; out[5] = copy_time; out[6] = overlaps;
  for (int i = 0; i < 2; ++i) { out[7 + 2*i] = bulk_n[i]; out[8 + 2*i] = bulk_ms[i]; }
  lock_out(&lk);
}

/* On slow transfers give the existing latest-picture queue a chance to
 * coalesce during the start of an upload. Neither GL nor OMX waits on us. */
static u32 uploading_at, previous_upload, upload_epoch;
void video_upload_begin(u32 tick)
{
  __atomic_add_fetch(&upload_epoch, 1u, __ATOMIC_ACQ_REL);
  __atomic_store_n(&uploading_at, tick, __ATOMIC_RELEASE);
}
void video_upload_end(u32 elapsed)
{
  __atomic_store_n(&previous_upload, elapsed, __ATOMIC_RELAXED);
  __atomic_store_n(&uploading_at, 0, __ATOMIC_RELEASE);
  __atomic_add_fetch(&upload_epoch, 1u, __ATOMIC_RELEASE);
}

void video_push(const u8 *p, u32 n, u32 ts, int config)
{
  /* One producer also owns start/stop. The decoder swaps a slot out under
   * lk and keeps slot_out pinned until it is through with that input. It
   * cannot see the producer's slot before the final increment of slot_in. */
  lock_in(&lk);
  int generation = asked, active = wanted, full = slot_in - slot_out >= SLOTS;
  if (slot_in == slot_out) slot_in = slot_out = 0;
  u32 i = slot_in % SLOTS;
  lock_out(&lk);
  if (full || !active || !n || n > INPUT_RING_BYTES) {
    if (slots_full++ < 5) LOGE("[video] a picture is lost: %s", active ? "no room" : "nothing is started");
    return;
  }
  if (slot[i].cap < n) {
    u32 cap = (n + PAGE_BYTES - 1) & ~(PAGE_BYTES - 1);
    if (reserved - slot[i].cap + cap > QUEUE_BUDGET) { LOGE("[video] input budget exceeded"); return; }
    reserved -= slot[i].cap;
    if (slot[i].p) ihu_free(slot[i].p);
    slot[i].p = ihu_alloc(cap);
    slot[i].cap = slot[i].p ? cap : 0;
    reserved += slot[i].cap;
  }
  if (!slot[i].p) { LOGE("[video] no memory for a picture of %u bytes", n); return; }
  copy_fast(slot[i].p, p, n);
  slot[i].n = n; slot[i].ts = ts; slot[i].config = config;
  lock_in(&lk);
  if (generation == asked && wanted) {
    u32 depth = ++slot_in - slot_out;
    if (depth > take_cost.depth) take_cost.depth = depth;
  }
  lock_out(&lk);
  SetEvent(work);
}

/* Producer only. The consumer can only grow the free interval while we
 * trim stale buffers. Never free the in-flight input or a published slot. */
int video_room(void)
{
  if (!work) return SLOTS;
  /* Absorb startup bursts only. Let an existing backlog drain in order
   * before admitting more input under the normal low-latency limit. */
  if (startup && GetTickCount() - burst_at >= BURST_MS) startup = 0;
  lock_in(&lk);
  u32 first = slot_in, used = slot_in - slot_out, free_slots = SLOTS - used;
  int active = wanted;
  lock_out(&lk);
  if (!active) return SLOTS;
  for (u32 k = free_slots; k && reserved > QUEUE_BUDGET - MAX_RECORD; --k) {
    struct input_slot *s = &slot[(first + k - 1) % SLOTS];
    if (s->p) { reserved -= s->cap; ihu_free(s->p); *s = (struct input_slot){0}; }
  }
  if (reserved > QUEUE_BUDGET - MAX_RECORD) return 0;
  if (!startup) return used >= STEADY_SLOTS ? 0 : STEADY_SLOTS - (int)used;
  return (int)free_slots;
}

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
#define MOST OMX_BUFFER_LIMIT
static omx_buffer *in_all[MOST], *out_all[MOST];
static omx_buffer *in_free[MOST], *out_full[64];
/* Header ownership changes only on an actual Empty/Fill and its single
 * matching callback. A duplicate callback cannot steal a live EGL lease. */
static u8 in_owned[MOST], out_owned[MOST], *out_data[MOST];
static u32 component_tag;
static int retained;
static volatile u32 in_put, in_got, out_put, out_got;
/* Match OMX timestamps to recent submissions instead of subtracting a
 * truncated 64-bit timestamp. Tick zero and the 32-bit tick wrap are legal.
 * A missing, old or repeated stamp has no latency sample. The frame number
 * is assigned on output before coalescing, so even untimed pictures have
 * a distinct identity within the decoder generation. All access under lk. */
typedef struct { u32 number, received, decoded, valid, input; } receipt;
static receipt output_at[64];
static struct submission { u64 us; u32 received, pending; } submitted[128];
static u32 submitted_count, duplicate_ms;
static receipt came_at(const omx_buffer *b)
{
  receipt frame = { .number = out_put + 1, .decoded = GetTickCount() };
  if (!b->filled) return frame;
  u64 us = (u64)b->time_hi << 32 | b->time_lo;
  for (u32 i = 0; i < 128; ++i) {
    u32 number = submitted_count - i;
    struct submission *s = &submitted[number % 128];
    if (!s->pending || s->us != us) continue;
    s->pending = 0;
    frame.input = number;
    frame.received = s->received;
    frame.valid = frame.decoded - frame.received <= 5000;
    break;
  }
  return frame;
}
static u32 fed, fed_bytes, ready_told;
static u32 image_row, image_rows, visible_bytes;
static int last_aborted;

/* One consistent bound for selecting a newer output and for actually copying
 * it. A queued empty/short output never displaces the last complete picture. */
static u32 image_size(u32 row, u32 rows)
{
  u32 w = (u32)now.cw, h = (u32)now.ch, x = (u32)now.x, y = (u32)now.y;
  if (!w || !h || row > 8192 || rows > 8192 || w > row || h > rows ||
      x > row - w || y > rows - h || ((w | h | x | y) & 1)) return 0;
  return row * (rows + y / 2 + h / 2 - 1) + x + w;
}

static int complete(const omx_buffer *b)
{
  u32 capacity = b->room && b->room < port[1][6] ? b->room : port[1][6];
  return b->data && visible_bytes && (u32)b->data <= ~0u - capacity && b->offset <= capacity &&
         b->filled >= visible_bytes && b->filled <= capacity - b->offset;
}

/* Caller holds lk. Only the output worker can remove these entries. */
static int newer_output(u32 from)
{
  for (u32 i = from; i != out_put; ++i)
    if (complete(out_full[i % 64])) return 1;
  return 0;
}

static int on_omx_event(omx *h, void *app, u32 event, u32 a, u32 b, void *p)
{
  (void)p;
  if (h != dec || (app && (u32)app != component_tag)) return 0;
  if (event == 0) { LOGD("[video] done: command %u, %u", a, b); if (a == CMD_STATE) { at_state = b; SetEvent(state_event); } }
  else if (event == 1) { LOGE("[video] the decoder reports error %x (%u)", a, b); if (a != 0x80001005u) broken++; }
  else if (event == 3) LOG("[video] the decoder has new settings for port %u (%x)", a, b);
  else LOGD("[video] decoder event %u: %x %x", event, a, b);
  return 0;
}
static u32 buffer_index(omx_buffer *const *buffers, omx_buffer *b)
{
  if (b) for (u32 i = 0; i < MOST; ++i) if (buffers[i] == b) return i;
  return MOST;
}
static int current_component(omx *h, void *app)
{
  return picture_mode && h == dec && (!app || (u32)app == component_tag);
}
static int on_emptied(omx *h, void *app, omx_buffer *b)
{
  lock_in(&lk);
  u32 i = current_component(h, app) ? buffer_index(in_all, b) : MOST;
  if (i < MOST && in_owned[i]) { in_owned[i] = 0; in_free[in_put++ % MOST] = b; }
  lock_out(&lk);
  SetEvent(room);
  return 0;
}
static int on_filled(omx *h, void *app, omx_buffer *b)
{
  lock_in(&lk);
  u32 i = current_component(h, app) ? buffer_index(out_all, b) : MOST;
  if (i < MOST && out_owned[i]) {
    out_owned[i] = 0;
    if (b->data != out_data[i]) b->filled = 0;
    if (b->filled) __atomic_add_fetch(&outputs, 1u, __ATOMIC_RELAXED);
    receipt stamp = came_at(b);
    if (unsorted && stamp.valid) {
      /* Match submission identities rather than wall times: the input
       * tick can repeat and can wrap while this stream is running. */
      if (have_input && (int)(stamp.input - last_input) <= 0) {
        __atomic_store_n(&order_bad, 1, __ATOMIC_RELEASE);
        b->filled = 0;                               /* recycle, never paint a reversal */
      } else {
        last_input = stamp.input;
        have_input = 1;
      }
    }
    output_at[out_put % 64] = stamp;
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
  /* Close admission first. The worker takes handoff -> lk, the renderer
   * takes upload_guard -> lk. Drain those two guards separately, never
   * wait for another thread while owning one of its locks. Both threads
   * check picture_mode under lk before taking any new client memory. */
  lock_in(&lk);
  picture_mode = 0;
  __atomic_store_n(&live_stream, 0, __ATOMIC_RELEASE);
  lock_out(&lk);
  lock_in(&handoff); lock_out(&handoff);
  lock_in(&upload_guard); lock_out(&upload_guard);
  lock_in(&lk);
  deferred = is_fresh = 0;
  offered = reading = finished = 0;
  memset(&latest, 0, sizeof latest);
  out_got = out_put;
  /* The render thread may still be reading showing after video_take()
   * returned. Reserve that slot across a quick reopen until the next take. */
  newest = -1;
  lock_out(&lk);
  SetEvent(filled_event);
#if S90_SHARED
  /* No decoder lock may be held across Qt cleanup. A missed shutdown
   * notification is not evidence that the GPU has finished. An app-owned
   * shared surface no longer refers to OMX, but every direct loan does. */
  screen_buffers_gone(stream_id);
  lock_in(&lk);
  for (int i = 0; i < LEND_SLOTS; ++i) {
    if (gpu[i].b && gpu[i].done) { gpu[i].b = 0; --gpu_count; }
  }
  /* Even an idle texture still refers to its decoder allocation. Never
   * rely only on the active lease count after a partial/failed teardown. */
  int unsafe = retained = gpu_count || quarantined || egl_cached();
  lock_out(&lk);
  if (unsafe) {
    LOG("[video] decoder retained until GPU release, stream=%u", stream_id);
    return -1;
  }
#endif
  if (at_state == STATE_RUN && (go_to(STATE_IDLE, "idle") || !reached(STATE_IDLE, "idle"))) return -1;
  if (at_state == STATE_IDLE && go_to(STATE_LOADED, "loaded")) return -1;
  for (int i = 0; i < MOST; i++) {
    if (in_all[i]) dec->release(dec, first_port, in_all[i]);
    if (out_all[i]) dec->release(dec, first_port + 1, out_all[i]);
    in_all[i] = out_all[i] = 0;
  }
  if (!reached(STATE_LOADED, "loaded")) return -1;
  int e = lib.release(dec), f = __sync_sub_and_fetch(&omx_open, 1) == 0 && lib.deinit ? lib.deinit() : 0;
  LOGD("[video] released: %x %x", e, f);
  dec = 0;
  return e;
}

/* A delayed signal after the GUI cleanup window is still meaningful.
 * Drain an inactive decoder on the decoder thread without waiting for a
 * reconnect, and without repeatedly waiting on a never-signalled fence. */
static int late_release(void)
{
  if (!retained || quarantined) return 0;
  lock_in(&lk);
  int ready = 1;
#if S90_DIRECT
  if (egl_cached()) ready = 0;
#endif
  for (int i = 0; i < LEND_SLOTS; ++i) if (gpu[i].b && !gpu[i].done) ready = 0;
  lock_out(&lk);
  return ready;
}

/* Only the decoder thread changes this policy. On failure, use the original
 * allocation on this and subsequent opens, never retry within the same run.
 * The component may accept SetParameter but ignore or clamp its value. */
enum { POOL_DEFAULT, POOL_RAISED, POOL_CLAMPED, POOL_REFUSED, POOL_SETUP, POOL_STALLED };
enum { TARGET_BUFFERS = 5 };
static u32 original_count, original_min, pool_target, pool_fallback;
static int expanded;
static int full_picture(void)
{
  return now.cw == FULL_W && now.ch == FULL_H && !now.x && !now.y;
}

/* MemoryKB=65536. Keep the two OMX ports within 16 MiB before trying
 * optional extra buffers. The rest reserves 13 MiB for the 25 input
 * slots and ring, 5 for packed fallback, 5 for shared surfaces, 4 for
 * textures/recovery and 21 for Qt, stacks, the driver, probes and QR.
 * Count is validated before multiplying. Check actual allocation sizes
 * again after AllocateBuffer; capacities are not valid output lengths. */
enum { PORT_BUDGET = 16 * 1024 * 1024 };
static int fits(u32 count)
{
  u32 inputs = port[0][4], in_size = port[0][6], out_size = port[1][6];
  if (!inputs || !in_size || !count || !out_size || in_size > PORT_BUDGET / inputs) return 0;
  return out_size <= (PORT_BUDGET - inputs * in_size) / count;
}

#if S90_DIRECT
static int direct_candidate;
static int can_lend(void)
{
  const u32 *p = port[1];
  if (!direct_candidate || p[4] < p[5] + LEND_SLOTS || !fits(p[4])) return 0;
  u32 left = PORT_BUDGET, bytes = p[14] * p[15] * 3 / 2;
  for (int k = 0; k < 2; ++k) for (u32 i = 0; i < port[k][4]; ++i) {
    omx_buffer *b = (k ? out_all : in_all)[i];
    if (!b->data || !b->room || b->room > left || (u32)b->data > ~0u - b->room) return 0;
    if (k && ((u32)b->data % 16 || b->room < bytes || b->room > p[6])) return 0;
    /* Every output must own a distinct backing range for its full lifetime. */
    if (k) for (u32 j = 0; j < i; ++j) {
      omx_buffer *a = out_all[j];
      if ((u32)a->data < (u32)b->data + b->room && (u32)b->data < (u32)a->data + a->room) return 0;
    }
    left -= b->room;
  }
  return 1;
}
#endif

static int select_pool(u32 report[3])
{
  u32 *p = port[1];
  report[0] = p[4]; report[1] = 0; report[2] = POOL_DEFAULT;
  lendable = 0;
#if S90_DIRECT
  direct_candidate = 0;
#endif
  if (!full_picture() || !p[5] || p[5] > p[4]) return 1;
  if (pool_fallback) {
    if (p[5] != original_min) return 1;
    report[0] = original_count; report[1] = pool_target; report[2] = pool_fallback;
    return p[4] == original_count;
  }
  if (p[20] != NV12 ||
      p[12] != (u32)now.w || p[13] != (u32)now.h ||
      p[14] < FULL_W || p[14] > MAX_PITCH || (p[14] & 3) ||
      p[15] < FULL_H || p[15] > 8192 || (p[15] & 1) ||
      p[6] < p[14] * (p[15] + FULL_H / 2)) return 1;

  u32 target = TARGET_BUFFERS;
#if S90_DIRECT
  /* Reserve on first open. Allocation alone never authorizes a GPU loan. */
  if (p[14] == 768 && p[15] <= 1024 && p[5] == 3 &&
      p[6] >= p[14] * p[15] * 3 / 2 && fits(p[5] + LEND_SLOTS) && screen_can_lend()) {
    target = p[5] + LEND_SLOTS;
    direct_candidate = 1;
    if (p[4] >= target) return 1;
  } else
#endif
  if (p[5] != 3 || (p[4] != 3 && p[4] != 4) || !fits(target)) return 1;

  original_count = p[4]; original_min = p[5];
  pool_target = report[1] = target;
  u32 request[PORT_WORDS], actual[PORT_WORDS] = { 0x60, 0, first_port + 1 };
  memcpy(request, p, sizeof request);
  request[4] = target;
  expanded = 1;                                      /* any uncertainty requires a fresh component */
  int err = dec->set(dec, P_PORT, request);
  if (dec->get(dec, P_PORT, actual)) return 0;
  show_port("after optional buffer request", actual);
  if (actual[2] != p[2] || actual[3] != p[3] || actual[5] != p[5] || actual[6] != p[6] ||
      actual[12] != p[12] || actual[13] != p[13] || actual[14] != p[14] ||
      actual[15] != p[15] || actual[19] != p[19] || actual[20] != p[20]) return 0;
  if (actual[4] == original_count) {
    expanded = 0;
    report[2] = pool_fallback = POOL_REFUSED;
    return 1;
  }
  if (err || actual[4] < original_count || actual[4] > target || !fits(actual[4])) return 0;
  report[2] = actual[4] == target ? POOL_RAISED : POOL_CLAMPED;
  memcpy(p, actual, sizeof actual);
  return 1;
}

/* Renesas' P_STORE_UNIT controls the INPUT framing. P_REORDER is a
 * distinct OUTPUT setting. Only change a known enabled value on the
 * central full-size NV12 stream. After an ambiguous write start over
 * with a clean component, before the initial SPS/IDR has been submitted. */
static u32 select_order(void)
{
#if S90_REORDER
  const u32 *p = port[1];
  if (!full_picture() || p[20] != NV12 || p[12] != (u32)now.w || p[13] != (u32)now.h ||
      p[14] < FULL_W || p[14] > MAX_PITCH || p[15] < FULL_H || p[15] > 1024 ||
      (p[15] & 1) || p[6] < p[14] * (p[15] + FULL_H / 2)) return ORDER_OFF;
  if (order_fallback) return order_fallback;
  u32 order[4] = { 16, 0, first_port + 1, ~0u };
  order_was = ~0u;
  if (dec->get(dec, P_REORDER, order) || order[0] != 16 || order[2] != first_port + 1 || order[3] > 1)
    return order_fallback = ORDER_UNSUPPORTED;
  if (!(order_was = order[3])) return ORDER_DEFAULT;
  order[3] = 0;
  int error = dec->set(dec, P_REORDER, order);
  u32 actual[4] = { 16, 0, first_port + 1, ~0u };
  if (!dec->get(dec, P_REORDER, actual) && actual[0] == 16 && actual[2] == first_port + 1) {
    if (actual[3] == order_was) return order_fallback = ORDER_REFUSED;
    if (!error && actual[3] == 0) return ORDER_APPLIED;
  }
  return order_fallback = ORDER_READBACK;
#else
  return ORDER_OFF;
#endif
}

#define TRY(what, call) do { int e_ = (call); LOGD("[video] " what ": %x", e_); if (e_) { LOGE("[video] " what " failed: %x", e_); return 0; } } while (0)

static int setup_decoder(int w, int h)
{
  u32 init[4] = { 16, 0 }, unit[4] = { 16, 0 };
  u32 report[3];
  expanded = unsorted = have_input = 0;
  __atomic_store_n(&order_bad, 0, __ATOMIC_RELAXED);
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
  memset(in_owned, 0, sizeof in_owned); memset(out_owned, 0, sizeof out_owned);
  submitted_count = duplicate_ms = 0;
  memset(submitted, 0, sizeof submitted);
  lock_out(&lk);
  fed = fed_bytes = ready_told = 0;
  TRY("OMX_Init", lib.init());
  if (++component_tag == 0) ++component_tag;
  TRY("OMX_GetHandle", lib.get(&dec, "OMX.RENESAS.VIDEO.DECODER.H264", (void *)component_tag, (void *)callbacks));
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
    if (i && full_picture() && pool_fallback && p[5] == original_min) p[4] = original_count;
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

  int first_order = !order_fallback;
  u32 order = select_order();
  unsorted = order == ORDER_APPLIED || (first_order && order == ORDER_READBACK);
  if (order != ORDER_OFF)
    LOG("[video] reorder original=%d result=%u", (int)order_was, order);
  if (unsorted && order == ORDER_READBACK) return 0;
  if (!select_pool(report)) return 0;
  if (go_to(STATE_IDLE, "idle")) return 0;
  for (u32 k = 0; k < 2; k++) for (u32 i = 0; i < port[k][4]; i++) {
    omx_buffer *b = 0;
    int r = dec->allocate(dec, &b, first_port + k, 0, port[k][6]);
    if (r || !b) { LOGE("[video] buffer %u of port %u: %x", i, first_port + k, r); return 0; }
    if (!i) LOGD("[video] buffers of port %u: header size %x version %x, %u bytes", first_port + k, b->size, b->version, b->room);
    (k ? out_all : in_all)[i] = b;
    if (k) out_data[i] = b->data;
    if (!k) { lock_in(&lk); in_free[in_put++ % MOST] = b; lock_out(&lk); }
  }
#if S90_DIRECT
  lendable = can_lend();
  if (direct_candidate) LOG("[video] lendable=%d actual=%u minimum=%u", lendable, port[1][4], port[1][5]);
#endif
  if (!reached(STATE_IDLE, "idle")) return 0;
  if (go_to(STATE_RUN, "running") || !reached(STATE_RUN, "running")) return 0;
  lock_in(&lk);
  taken_at = GetTickCount();
  last_gap = next_gap = 0;
  copy_lead = 8;
  const u32 *out = port[1];
  layout[0] = out[14] && out[14] <= 8192 ? (int)out[14] : -1;
  layout[1] = out[15] && out[15] <= 8192 ? (int)out[15] : -1;
  layout[2] = (int)out[4];
  layout[3] = out[5] && out[5] <= out[4] ? (int)out[5] : -1;
  layout[4] = layout[3] < 0 ? -1 : layout[2] - layout[3];
  image_row = out[14] ? out[14] : (u32)((now.w + 31) & ~31);
  image_rows = out[15] ? out[15] : out[13];
  visible_bytes = image_size(image_row, image_rows);
  last_aborted = 0;
  taken_stream = egl_mode = 0;
  memcpy(pool, report, sizeof pool);
#if S90_DIRECT
  egl_pool = pool_fallback ? EP_DRIVER :
             direct_candidate ? (lendable ? EP_READY :
                 out[4] < out[5] + LEND_SLOTS ? EP_DRIVER : EP_ALLOCATION) :
             out[5] == 3 && !fits(out[5] + LEND_SLOTS) ? EP_BUDGET : EP_LAYOUT;
#endif
  reorder_status = order; reorder_original = order ? order_was : ~0u;
  bulk_n[0] = bulk_n[1] = bulk_ms[0] = bulk_ms[1] = 0;
  __atomic_store_n(&direct_mode, TRANSFER_PACK, __ATOMIC_RELEASE);
  if (++stream_id == 0) ++stream_id;
  if (wanted && opening == asked) __atomic_store_n(&live_stream, stream_id, __ATOMIC_RELEASE);
  picture_mode = 1;                                   /* accept callbacks from the initial FillThisBuffer calls */
  lock_out(&lk);
  for (u32 i = 0; i < port[1][4]; i++) {
    lock_in(&lk); out_owned[i] = 1; lock_out(&lk);
    int r = dec->fill(dec, out_all[i]);
    if (r) { LOGE("[video] giving output buffer %u: %x", i, r); return 0; }
  }
  LOG("[video] the decoder runs, output buffers default=%u request=%u result=%u", report[0], report[1], report[2]);
  return 1;
}

static int open_decoder(int w, int h)
{
  if (setup_decoder(w, h)) return 1;
  if (!expanded && !unsorted) return 0;
  /* No compressed data has been submitted. Reopen once with the original
   * count, retaining the initial SPS and first picture in the input queue. */
  if (expanded) pool_fallback = POOL_SETUP;
  if (unsorted && !order_fallback) order_fallback = ORDER_SETUP;
  LOG("[video] optional setup failed, reopen pool=%u reorder=%u", pool_fallback, order_fallback);
  if (shut()) return 0;
  return setup_decoder(w, h);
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
  /* The ring can be drained several pictures in the same millisecond.
   * Preserve the millisecond supplied by the reader, disambiguating ties
   * in the otherwise unused microsecond portion of the OMX timestamp. */
  lock_in(&lk);
  duplicate_ms = submitted_count && submitted[submitted_count % 128].received == ts ? (duplicate_ms + 1) % 1000 : 0;
  u64 us = (u64)ts * 1000u + duplicate_ms;
  submitted[++submitted_count % 128] = (struct submission){ us, ts, 1 };
  lock_out(&lk);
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
    u32 index = buffer_index(in_all, q);
    if (index >= MOST) return 0;
    lock_in(&lk); in_owned[index] = 1; lock_out(&lk);
    int e;
    for (int i = 0; (e = dec->empty(dec, q)) == TRY_LATER && i < 100; i++) Sleep(5);
    if (e) {
      LOGE("[video] the decoder does not take %u bytes: %x", n, e);
      lock_in(&lk);
      if (in_owned[index]) { in_owned[index] = 0; in_free[in_put++ % MOST] = q; }
      lock_out(&lk);
      return 0;
    }
  }
  fed++; fed_bytes += all;
  return 1;
}

/* A component can acknowledge an optional buffer count and then stop
 * returning usable pictures. Count publications, not short OMX callbacks or
 * swaps. A still screen without incoming frames is not a stall. */
static int pool_stalled(void)
{
  static u32 last_count, last_fed, since;
  if ((!expanded && !unsorted) || !fed) return 0;
  u32 count = video_buffered(), t = GetTickCount();
  if (fed == 1 || count != last_count) {
    last_count = count; last_fed = fed; since = t;
    return 0;
  }
  return fed - last_fed >= 20 && t - since >= 1000;
}

/* ---- the thread that feeds the decoder ---- */
static DWORD decoder(void *unused)
{
  static u8 config[1024];
  struct input_slot current = {0};
  u32 config_n = 0, config_all = 0;
  int seen = 0, open = 0, bad = 0, restarted = 0;
  (void)unused;
  touch_stack(16);
  for (;;) {
    WaitForSingleObject(work, 250);
    if (late_release()) shut();
    if (seen != asked) {
      seen = asked;
      open = shut() ? -1 : 0;
      if (open < 0) video_failed = 1;
      config_n = config_all = 0; bad = restarted = 0;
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
      if (!open) { now = want; opening = seen; }
      lock_out(&lk);
      /* Detect a reversal before handing this access unit to the old
       * decoder. In particular it may be the last picture before a long
       * pause. No new input means no interruption of the displayed image. */
      if (open > 0 && unsorted && __atomic_load_n(&order_bad, __ATOMIC_ACQUIRE)) {
        order_fallback = ORDER_INVERSION;
        LOG("[video] restart pool=%u reorder=%u", pool_fallback, order_fallback);
        if (shut() || restarted++) { video_failed = 1; open = -1; }
        else open = 0;
        bad = 0; config_n = config_all;
      }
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
        if (bad >= ((expanded || unsorted) ? 2 : 4) || broken > 20 || pool_stalled()) {
          if (expanded) pool_fallback = POOL_STALLED;
          if (unsorted) order_fallback = ORDER_STALLED;
          LOG("[video] restart pool=%u reorder=%u", pool_fallback, order_fallback);
          /* A quiet screen never reaches here. One runtime retry per
           * stream, with the affected options disabled for this process. */
          if (shut() || restarted++) { video_failed = 1; open = -1; }
          else open = 0;
          bad = 0; config_n = config_all;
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

static void copy_rows(u8 *dst, const u8 *src, u32 count, u32 width, u32 pitch, int large)
{
  if (large) for (u32 i = 0; i < count; ++i) copy_large(dst + i * width, src + i * pitch, width);
  else for (u32 i = 0; i < count; ++i) copy_fast(dst + i * width, src + i * pitch, width);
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
  u32 a = GetTickCount() - taken_came;
  if (taken_valid && a <= 5000) {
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

/* Called only by the picture worker with handoff held and lk released. */
static void recycle(omx_buffer *b)
{
  if (!b) return;
  lock_in(&lk);
  u32 index = buffer_index(out_all,b);
  if (!picture_mode || index >= MOST || out_owned[index]) { lock_out(&lk); return; }
  out_owned[index] = 1;
  lock_out(&lk);
  b->filled = 0; b->offset = 0; b->flags = 0;
  int e = dec->fill(dec, b);
  if (e) LOGE("[video] giving an output buffer back: %x", e);
}

static void skipped_picture(unsigned reason)
{
  stats.skipped++;
  ++skipped_by_reason[reason];
  __atomic_add_fetch(&skipped_total, 1u, __ATOMIC_RELAXED);
}

/* With no spare outputs we must never wait for a better picture. Only quit
 * an unpublished copy if a complete replacement has already arrived AND
 * the last completed copy is still waiting for the renderer. After one
 * abort always finish the next copy. The caller recycles the output now. */
static int superseded(void)
{
  lock_in(&lk);
  int abort_copy = is_fresh && newer_output(out_got);
  if (abort_copy) {
    ++abandoned;
    last_aborted = 1;
    /* Separate from SKIP, where no CPU copy had started. */
    ++video_pictures;
  }
  lock_out(&lk);
  return abort_copy;
}

/* Publish while holding lk. An untaken direct candidate can be returned now.
 * A candidate already in use has moved to reading and is never recycled here. */
static void publish(omx_buffer *loan, const video_frame *f, int index)
{
  if (!picture_mode || !f->stream || f->stream != live_stream) { lock_out(&lk); return; }
  omx_buffer *stale = offered;
  if (is_fresh) {
    stats.replaced++;
    __atomic_add_fetch(&replaced_total, 1u, __ATOMIC_RELAXED);
  }
  latest = *f;
  offered = loan;
  offered_at = f->decoded;
  newest = index;
  is_fresh = 1;
  latest.published = GetTickCount();
  __atomic_add_fetch(&buffered, 1u, __ATOMIC_RELEASE);
  lock_out(&lk);
  recycle(stale);
  video_pictures++;
  if (video_came) video_came();
}

/* Allocate at most four packed fallback slots for the entire lifetime.
 * carplay.c rejects pictures larger than FULL_W x FULL_H. In particular a
 * 748x480 -> full-size transition must not orphan the first four slots. */
static int reserve_pictures(void)
{
  if (picture_room) return 1;
  const u32 bytes = MAX_PITCH * FULL_H * 3 / 2;
  for (int i = 0; i < 4; ++i) {
    picture[i] = ihu_alloc(bytes);
    if (!picture[i]) {
      while (i) { --i; ihu_free(picture[i]); picture[i] = 0; }
      LOGE("[video] no memory for pictures");
      return 0;
    }
  }
  picture_room = bytes;
  return 1;
}

#if S90_SHARED
/* Only an OMX allocation can be offered to EGL; never a cropped pointer
 * or a packed slot whose row padding and chroma origin were discarded.
 * Each loan has a distinct identity even when OMX reuses its address.
 * Capture the reason at the decision, before the renderer can release a
 * loan. A successful packed fallback is not a skip. */
static u32 lease;
static int offer_image(omx_buffer *b, video_frame *f)
{
  const u32 *p = port[1];
  u32 pitch = (u32)f->pitch;
  if (!f->stream) return SKIP_STATE;
  if (!full_picture() || !b->room || b->room > p[6] || p[20] != NV12 ||
      p[12] != (u32)now.w || p[13] != (u32)now.h || p[14] != pitch || p[15] != f->rows ||
      pitch < FULL_W || pitch > MAX_PITCH || pitch % 4 ||
      f->rows < FULL_H || f->rows > 1024 || f->rows % 2 || (u32)f->y % 16 ||
      f->extent < pitch * (f->rows + FULL_H / 2)) return SKIP_LAYOUT;
  lock_in(&lk);
  if ((!S90_DIRECT && !egl_mode) || f->stream != live_stream) {
    lock_out(&lk); return SKIP_STATE;
  }
  if (reading || finished || gpu_count == LEND_SLOTS) {
    lock_out(&lk); return SKIP_BUSY;
  }
#if S90_DIRECT
  /* Full allocation backs the pixmap. Only visible UV rows must be
   * initialized. The shader clamps UV coordinates before sampling. */
  f->output_index = buffer_index(out_all,b);
  if (!lendable || pitch != 768 || f->allocated < pitch * f->rows * 3 / 2 ||
      f->output_index >= p[4] || b->data != out_data[f->output_index]) {
    lock_out(&lk); return SKIP_LAYOUT;
  }
  f->route = EGL_DIRECT;
#else
  f->route = EGL_SHARED;
#endif
  if (++lease == 0) ++lease;
  f->token = lease;
  publish(b, f, -1);
  return OFFER_OK;
}

#if S90_DIRECT
/* Wake the renderer for fence polling and diagnostics without exposing a
 * pointer or retaining a buffer. Do not displace an existing valid loan. */
static int skip_direct(const receipt *stamp, unsigned reason)
{
  lock_in(&lk);
  skipped_picture(reason);
  if (offered || reading || finished) {
    lock_out(&lk);
    ++video_pictures;
    return 0;
  }
  video_frame notice = { .w = FULL_W, .h = FULL_H, .route = EGL_DIRECT,
      .stream = video_stream_id(), .number = stamp->number, .decoded = stamp->decoded,
      .path = !lendable ? BAD_LAYOUT : gpu_count == LEND_SLOTS ? LOAN_BUSY : PAD_BOUNDS };
  publish(0,&notice,-1);
  return 0;
}
#else
/* The screen can disappear while a new picture is waiting. Give back even
 * the last loan on a 3/3 port by preserving it in a private slot. This is
 * exclusively for untaken offers. It never revokes a client or GPU read.
 * handoff excludes OMX refill while the render thread may also take a
 * read-only snapshot of the offer. Keep the same publication and number. */
static int pack_if_hidden(u32 *wait)
{
  if (!offered || latest.route < EGL_SHARED || newer_output(out_got)) return 0;
  u32 age = GetTickCount() - latest.published;
  if (egl_mode && age < 80) { *wait = 80 - age; return 0; }
  omx_buffer *b = offered;
  video_frame f = latest;
  int to = showing == 0 ? 1 : 0;
  lock_out(&lk);
  u8 *dst = picture[to];
  u32 begin = GetTickCount();
  copy_rows(dst, f.y, FULL_H, FULL_W, (u32)f.pitch, 1);
  copy_rows(dst + FULL_W * FULL_H, f.uv, FULL_H / 2, FULL_W, (u32)f.pitch, 1);
  u32 ms = GetTickCount() - begin;
  lock_in(&lk);
  ++copies; copy_time += ms;
  if (offered == b) {
    latest.y = dst; latest.uv = dst + FULL_W * FULL_H;
    latest.pitch = FULL_W; latest.rows = FULL_H; latest.extent = latest.allocated = FULL_W * FULL_H * 3 / 2;
    latest.route = ROUTE_ROW; latest.direct = 0; latest.token = 0;
    latest.copy = ms; latest.age = begin - f.decoded;
    newest = to; offered = 0;
  } else b = 0;
  lock_out(&lk);
  recycle(b);
  return 1;
}
#endif
#endif

/* True transfers ownership of b until replacement or upload completion. */
static int keep(omx_buffer *b, const receipt *stamp)
{
  const u32 *p = port[1];
  u32 row = image_row, rows = image_rows, w = (u32)now.cw, h = (u32)now.ch, t = GetTickCount();
  static u32 slow, most, sum, count;
  int to;
  if (!complete(b) || w > FULL_W || h > FULL_H) {
    LOGE("[video] short NV12 buffer: %u bytes, row %u, rows %u", b->room, row, rows);
#if S90_DIRECT
    if (w == FULL_W && h == FULL_H) return skip_direct(stamp, SKIP_LAYOUT);
#endif
    return 0;
  }
  const u8 *y = b->data + b->offset + row * (u32)now.y + (u32)now.x;
  const u8 *uv = b->data + b->offset + row * rows + row * (u32)(now.y / 2) + (u32)now.x;
  video_frame f = { .y = y, .uv = uv, .w = (int)w, .h = (int)h, .pitch = (int)row,
                    .fresh = 1, .direct = 1, .path = PACKED, .route = ROUTE_DIR,
                    .stream = video_stream_id(), .number = stamp->number, .received = stamp->received,
                    .decoded = stamp->decoded, .valid = stamp->valid, .rows = rows,
                    .extent = b->filled, .allocated = b->room ? b->room - b->offset : 0 };
#if S90_DIRECT
  /* From the very first full-size output, including after a reconnect,
   * never reserve or fill a packed slot, even while EGL is warming up. */
  if (w == FULL_W && h == FULL_H) {
    int offer = offer_image(b, &f);
    if (offer == OFFER_OK) return 1;
    return skip_direct(stamp, offer);
  }
#endif
  if (!reserve_pictures()) return 0;
#if S90_SHARED && !S90_DIRECT
  if (offer_image(b, &f) == OFFER_OK) return 1;
#endif
  u32 mode = __atomic_load_n(&direct_mode, __ATOMIC_ACQUIRE);
  /* The ordinary packed path reads only the visible bytes. Both wide paths
   * read the last UV row's padding too. Verify its *entire* extent against
   * nFilledLen and nAllocLen before allowing either path. */
  int wide = row != w && (mode == TRANSFER_WIDE || mode == TRANSFER_BULK);
  int bulk = 0;
  if (!mode) f.path = WARMING;
  else if (!b->room || p[20] != NV12 || p[14] != row || p[15] != rows ||
           w != FULL_W || h != FULL_H || now.x || now.y || (row & 3)) f.path = BAD_LAYOUT;
  else if (wide && (row > MAX_PITCH || (rows & 1) || b->filled < row * (rows + h / 2))) f.path = PAD_BOUNDS;
  else if (row != w && !wide && mode != TRANSFER_ROWS) f.path = NO_ROWS;
  else if (mode == TRANSFER_BULK || p[4] < 4 || !p[5] || p[5] > p[4] - 2) {
    bulk = wide;
    f.path = NO_SPARES;
  }
  else {
    lock_in(&lk);
    if (!reading && !finished && gpu_count < LEND_SLOTS) {
      publish(b, &f, -1);
      return 1;
    }
    f.path = LOAN_BUSY;
    bulk = wide;                                      /* keep both texture allocations at the same width */
    lock_out(&lk);
  }
  lock_in(&lk);
  for (to = 0; to == newest || to == showing; to++) ;
  int check = is_fresh && !last_aborted && p[4] == 3 && p[5] == 3 && full_picture();
  lock_out(&lk);
  u8 *o = picture[to];
  int aligned = !((w | row | (u32)y | (u32)uv | (u32)o) & 3);
  int large = aligned && way(), sample = -1;
  /* Bulk and packed rows have different access patterns. Compare eight
   * complete, aligned plane pairs each, then retain the faster method. */
  if (bulk && aligned) {
    u32 n = bulk_n[0] + bulk_n[1];
    if (n < 16) large = sample = (int)(n & 1);
    else large = bulk_ms[1] < bulk_ms[0];
  }
  u32 epoch = __atomic_load_n(&upload_epoch, __ATOMIC_ACQUIRE);
  u32 begin = GetTickCount();
  if (bulk || row == w) {
    /* A packed plane can be copied in one pass. UV may still start after padded rows. */
    u32 n = row * h;
    if (large) { copy_large(o, y, n); copy_large(o + n, uv, n / 2); }
    else { copy_fast(o, y, n); copy_fast(o + n, uv, n / 2); }
    if (bulk) f.path = PADDED_COPY;
  } else {
    u32 n = check ? h / 2 : h;
    copy_rows(o, y, n, w, row, large);
    if (check) {
      if (superseded()) return 0;
      copy_rows(o + n*w, y + n*row, h - n, w, row, large);
      if (superseded()) return 0;
    }
    copy_rows(o + w*h, uv, h / 2, w, row, large);
  }
  u32 copied = GetTickCount() - begin;
  int overlap = (epoch & 1) || epoch != __atomic_load_n(&upload_epoch, __ATOMIC_ACQUIRE);
  lock_in(&lk);
  last_aborted = 0;
  ++copies; copy_time += copied;
  if (overlap) ++overlaps;
  if (sample >= 0) { ++bulk_n[sample]; bulk_ms[sample] += copied; }
  stats.copies++; stats.copy_ms += copied;
  /* Bounded moving estimate of the time needed for the next packed copy. */
  copy_lead = (3 * copy_lead + (copied > 24 ? 24 : copied) + 2) / 4;
  if (copied > stats.max_copy) stats.max_copy = copied;
  if (copied > 15) stats.slow++;
  f.pitch = (int)(bulk ? row : w);
  f.y = picture[to]; f.uv = picture[to] + f.pitch * h; f.direct = 0;
  f.route = bulk ? ROUTE_PAD : ROUTE_ROW;
  f.rows = h; f.extent = f.allocated = (u32)f.pitch * h * 3 / 2;
  f.age = begin - f.decoded; f.copy = copied;
  publish(0, &f, to);
  t = GetTickCount() - t;
  if (!bulk) way_took(copied);
  if (t > most) most = t;
  sum += t;
  if (t > 15) slow++;
  if (++count == 300) { LOGD("[video] taking a picture over: %u ms on average, %u at most, %u of 300 over 15 ms", sum / 300, most, slow); count = sum = most = slow = 0; }
  return 0;
}

/* The first picture after a take always wakes Qt immediately. When a packed
 * picture is already waiting, keep at most one newer output queued until its
 * copy would be useful. Never slide this deadline on incoming frames. Return
 * superseded buffers immediately. A take, flush or new output wakes the worker.
 * No extra buffer is retained on top of a direct loan or without a spare. */
static omx_buffer *next_output(u32 *wait, int *newer, receipt *stamp)
{
  deferred = 0;
  if (!picture_mode || out_got == out_put) return 0;
  omx_buffer *b = out_full[out_got % 64];
  if (b->filled) {
    *newer = newer_output(out_got + 1);
    if (!(S90_DIRECT && full_picture()) && !*newer && !offered && !reading && !finished &&
        next_gap >= 32 && out_put - out_got == 1 &&
        port[1][4] >= 3 && port[1][5] && port[1][4] > port[1][5]) {
      u32 t = GetTickCount(), age = t - latest.published, since = t - taken_at;
      u32 cutoff = next_gap - copy_lead - 5;  /* lead <= 24, plus scheduling margin */
      u32 start = __atomic_load_n(&uploading_at, __ATOMIC_ACQUIRE);
      if (!is_fresh && start && t - start < 6 && since < cutoff && copy_lead >= 16 &&
          __atomic_load_n(&previous_upload, __ATOMIC_RELAXED) >= 17) {
        *wait = 6 - (t - start);
        if (*wait > cutoff - since) *wait = cutoff - since;
        deferred = 1;
        return 0;
      }
      /* Cover a 125 ms cadence without doing an extra replacement just
       * before the predicted copy. At slower rates refresh at least once
       * every 120 ms even if the next take never arrives. */
      const u32 max_wait = 120;
      if (is_fresh && since < cutoff && age < max_wait) {
        *wait = cutoff - since;
        if (*wait > max_wait - age) *wait = max_wait - age;
        deferred = 1;
        return 0;
      }
    }
  }
  *stamp = output_at[out_got % 64];
  out_got++;
  return b;
}

static DWORD taker(void *unused)
{
  (void)unused;
  touch_stack(8);
  for (;;) {
    u32 wait = 250;
    receipt stamp;
    int newer = 0;
    lock_in(&handoff);
    lock_in(&lk);
    /* Completed leases go back on this worker, never on Qt's thread. */
    omx_buffer *retired = 0;
    for (int i = 0; i < LEND_SLOTS; ++i) if (picture_mode && gpu[i].b && gpu[i].done) {
      retired = gpu[i].b;
      gpu[i].b = 0;
      --gpu_count;
      break;
    }
    if (retired) {
      lock_out(&lk);
      recycle(retired);
      lock_out(&handoff);
      continue;
    }
    if (picture_mode && finished) {
      omx_buffer *done = finished;
      finished = 0;
      lock_out(&lk);
      recycle(done);
      lock_out(&handoff);
      continue;
    }
#if S90_SHARED && !S90_DIRECT
    if (picture_mode && pack_if_hidden(&wait)) { lock_out(&handoff); continue; }
#endif
    omx_buffer *b = next_output(&wait, &newer, &stamp);
    lock_out(&lk);
    if (!b) {
      lock_out(&handoff);
      WaitForSingleObject(filled_event, wait);
      continue;
    }
    if (b->filled) {
      if (!ready_told) { ready_told = 1; LOG("[video] first picture: bytes=%u room=%u offset=%u flags=%x", b->filled, b->room, b->offset, b->flags); }
      broken = 0;
      u32 a = stamp.decoded - stamp.received;
      lock_in(&lk);
      if (stamp.valid) { stats.decoded += a; stats.n++; if (a > stats.max_decode) stats.max_decode = a; }
      if (newer) skipped_picture(SKIP_NEWER);
      lock_out(&lk);
      if (newer) video_pictures++;
      else if (keep(b, &stamp)) b = 0;
    } else LOGD("[video] an empty buffer has come out, flags %x", b->flags);
    recycle(b);
    lock_out(&handoff);
  }
  return 0;
}

int video_take(video_frame *f)
{
  int wake = 0;
  if (!work) return 0;
  lock_in(&upload_guard);
  u32 wait_start = GetTickCount();
  lock_in(&lk);
  u32 acquired = GetTickCount();
  if (!picture_mode || !latest.w || !wanted || !live_stream || latest.stream != live_stream) {
    lock_out(&lk);
    lock_out(&upload_guard);
    return 0;
  }
  *f = latest;
  taken_stream = video_stream_id();
  f->fresh = is_fresh;
  f->direct = offered != 0;
  if (is_fresh) {
    u32 t = acquired, gap = t - taken_at;
    u32 elapsed = t - wait_start;
    ++take_cost.samples;
    take_cost.total += elapsed;
    if (elapsed > take_cost.peak) take_cost.peak = elapsed;
    if (gap > 250) gap = 0;
    next_gap = gap < last_gap ? gap : last_gap;
    last_gap = gap;
    taken_at = t;
    taken_came = f->received; taken_valid = f->valid;
    wake = deferred;
    showing = newest;
    is_fresh = 0;
    if (offered) {
      reading = offered;
      offered = 0;
      f->age = t - offered_at;
      /* Repaints use the two GL textures, never a returned decoder pointer. */
      latest.y = latest.uv = 0;
      latest.pitch = latest.w;
    }
  }
  lock_out(&lk);
  if (!f->direct) lock_out(&upload_guard);
  if (wake) SetEvent(filled_event);
  return 1;
}

void video_uploaded(void)
{
  lock_in(&lk);
  finished = reading;
  reading = 0;
  lock_out(&lk);
  lock_out(&upload_guard);
  SetEvent(filled_event);
}

/* Consumes video_take's guard. No pointer is made available for refill
 * until the renderer reports completion for this exact stream and token.
 * On an invariant failure, retain the component instead of guessing. */
void video_gpu_hold(const video_frame *f)
{
  lock_in(&lk);
  int i = 0;
  while (i < LEND_SLOTS && gpu[i].b) ++i;
  if (i < LEND_SLOTS && reading && f->stream == stream_id && f->token &&
      f->y == reading->data + reading->offset) {
    gpu[i] = (struct held_image){ reading, f->stream, f->token, 0 };
    ++gpu_count;
  } else {
    quarantined = 1;
    video_failed = 1;
    LOGE("[video] invalid GPU lease, decoder retained");
  }
  reading = 0;
  lock_out(&lk);
  lock_out(&upload_guard);
  SetEvent(filled_event);
}

void video_gpu_done(u32 stream, u32 token)
{
  if (!work || !stream || !token) return;
  lock_in(&lk);
  for (int i = 0; i < LEND_SLOTS; ++i) {
    if (gpu[i].b && gpu[i].stream == stream && gpu[i].token == token) {
      gpu[i].done = 1;
      break;
    }
  }
  int drain = !picture_mode;
  lock_out(&lk);
  if (drain) SetEvent(work);
  SetEvent(filled_event);
}

static void threads(void)
{
  if (work) return;
  lock_init(&lk);
  lock_init(&handoff);
  lock_init(&upload_guard);
  room = CreateEventW(0, 0, 0, 0); state_event = CreateEventW(0, 0, 0, 0); filled_event = CreateEventW(0, 0, 0, 0); work = CreateEventW(0, 0, 0, 0);
  thread_start("decoder", decoder, 0, 256 * 1024, 246);
  thread_start("pictures", taker, 0, 128 * 1024, 251);  /* 0.1.9: leave worker at OS default */
}

void video_start(int w, int h, int x, int y, int cw, int ch)
{
  threads();
  burst_at = GetTickCount(); startup = 1;
  lock_in(&lk);
  memset(&take_cost, 0, sizeof take_cost);
  want.w = w; want.h = h; want.x = x; want.y = y; want.cw = cw; want.ch = ch;
  __atomic_store_n(&live_stream, 0, __ATOMIC_RELEASE);
  slot_out = slot_in; slots_full = 0; video_failed = 0; wanted = 1; asked++;
  lock_out(&lk);
  SetEvent(work);
}

void video_stop(void)
{
  if (!work) return;
  lock_in(&lk);
  __atomic_store_n(&live_stream, 0, __ATOMIC_RELEASE);
  wanted = 0; asked++;
  lock_out(&lk);
  SetEvent(work);
}
