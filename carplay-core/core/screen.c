/* screen.c - the iPhone's picture, two OpenGL ES 2 textures (brightness, and colour in pairs), drawn over Qt's own drawing.
 *
 * It runs inside Qt's afterRendering signal, with Qt's context current, and leaves every setting as it was. The
 * functions are looked up in the library that the unit's Qt itself uses. None that takes a float is called: the
 * unit's libraries want those in other registers than this compiler puts them. From SensusAuto. */
#include "internal.h"
#include "fps_test.h"
#include "egl_path.h"

enum {
  TRIANGLE_STRIP = 5, UNSIGNED_BYTE = 0x1401, FLOAT = 0x1406, LUMINANCE = 0x1909, LUMINANCE_ALPHA = 0x190A, TEXTURE_2D = 0x0DE1, LINEAR = 0x2601, CLAMP = 0x812F,
  MAG = 0x2800, MIN = 0x2801, WRAP_S = 0x2802, WRAP_T = 0x2803, BLEND = 0x0BE2, DEPTH = 0x0B71, SCISSOR = 0x0C11, CULL = 0x0B44,
  STENCIL = 0x0B90, VIEWPORT = 0x0BA2, PROGRAM = 0x8B8D, ARRAY_BUFFER = 0x8892, ARRAY_BINDING = 0x8894, TEXTURE0 = 0x84C0,
  ACTIVE = 0x84E0, TEX_BINDING = 0x8069, ATTRIB_ENABLED = 0x8622, FRAGMENT = 0x8B30, VERTEX = 0x8B31, COMPILED = 0x8B81, LINKED = 0x8B82,
  ALIGNMENT = 0x0CF5, ROW_LENGTH = 0x0CF2, SKIP_ROWS = 0x0CF3, SKIP_PIXELS = 0x0CF4, EXTENSIONS = 0x1F03
};

#define GL(X) \
  X(unsigned, CreateShader, (unsigned)) X(void, ShaderSource, (unsigned, int, const char *const *, const int *)) \
  X(void, CompileShader, (unsigned)) X(void, GetShaderiv, (unsigned, unsigned, int *)) X(void, GetShaderInfoLog, (unsigned, int, int *, char *)) \
  X(unsigned, CreateProgram, (void)) X(void, AttachShader, (unsigned, unsigned)) X(void, BindAttribLocation, (unsigned, unsigned, const char *)) \
  X(void, LinkProgram, (unsigned)) X(void, GetProgramiv, (unsigned, unsigned, int *)) X(void, UseProgram, (unsigned)) \
  X(int, GetUniformLocation, (unsigned, const char *)) X(void, Uniform1i, (int, int)) X(void, Uniform2fv, (int, int, const float *)) X(void, Uniform3fv, (int, int, const float *)) \
  X(void, GenTextures, (int, unsigned *)) X(void, BindTexture, (unsigned, unsigned)) X(void, ActiveTexture, (unsigned)) \
  X(void, TexParameteri, (unsigned, unsigned, int)) X(void, PixelStorei, (unsigned, int)) \
  X(void, TexImage2D, (unsigned, int, int, int, int, int, unsigned, unsigned, const void *)) \
  X(void, TexSubImage2D, (unsigned, int, int, int, int, int, unsigned, unsigned, const void *)) \
  X(void, Viewport, (int, int, int, int)) X(void, GetIntegerv, (unsigned, int *)) X(unsigned char, IsEnabled, (unsigned)) \
  X(void, Enable, (unsigned)) X(void, Disable, (unsigned)) X(void, BindBuffer, (unsigned, unsigned)) \
  X(void, GetVertexAttribiv, (unsigned, unsigned, int *)) X(void, EnableVertexAttribArray, (unsigned)) X(void, DisableVertexAttribArray, (unsigned)) \
  X(void, VertexAttribPointer, (unsigned, int, unsigned, unsigned char, int, const void *)) X(void, DrawArrays, (unsigned, int, int)) \
  X(unsigned, GetError, (void))
#define X(ret, name, args) static ret (*gl##name) args;
GL(X)
#undef X

static volatile int px, py, pw, ph, prows, hx, hy, hr;
static int state;                                      /* 0 not set up, 1 ready, -1 it cannot be done */
typedef struct { unsigned id; int part, hole; } shader_program;
typedef struct { unsigned id[2]; int w, h; } planes;
static shader_program plain, masked, padded;
static planes textures[2];                            /* 0.1.9 double buffering */
static int current, single, mask_failed, unpack_rows;
static const char *(*extension_string)(unsigned);
/* The draw and swap callbacks alone write the active trial. The GUI reads
 * only the last complete snapshot, even when the user arms after warm-up. */
typedef struct { u32 n, span, input, last, received; } cadence;
static struct {
  u32 warm, packed_cost, packed_gl, direct_n, direct_cost;
  u32 samples, bulk_n, bulk_cost, bulk_gl;
  u32 watch_n, watch_gl, stream, round, start, stop, stopped_ms, watch_average;
  u32 motion_n, motion_gl, motion_at, motion_inputs;
  int no_direct, last_path, watching;
  cadence rate[3];                                 /* row / direct / block */
} trial;
static unsigned decision, reported, before_test, review;
static int last_trial[13];
typedef struct { u32 y, uv; int allocated; } transfer;
static void (*delete_textures)(int, const unsigned *);
static void (*delete_shader)(unsigned), (*delete_program)(unsigned);
static void *(*current_context)(void);
static void *owner;
static int lifecycle;
static u32 closing, ended;
void screen_lifecycle(int available) { lifecycle = available; }
static int needs_close(void) { return __atomic_load_n(&closing,__ATOMIC_ACQUIRE) != 0; }
int screen_cleanup_requested(void)
{
  /* GUI only. Bound redraw requests, never the duration of GPU ownership. */
  static unsigned requests, previous;
  if (!needs_close()) { requests = 0; return 0; }
  unsigned tick = GetTickCount();
  u32 delay = requests < 12 ? 16 : requests < 20 ? 250 : 1000;
  if (requests >= 23 || (requests && tick-previous < delay)) return 0;
  previous = tick;
  ++requests;
  return 1;
}
volatile unsigned screen_drawn;
static lock timing_lock, request_lock;
/* Only the renderer can query GL. Cache the parent Qt viewport, before
 * glViewport selects the smaller phone picture. Do not carry a measurement
 * through context loss or into a different stream. */
static struct { int box[4], valid; u32 stream; } parent_view;

static void remember_viewport(const int *box, u32 stream)
{
  lock_in(&request_lock);
  parent_view.valid = box != 0;
  if (box) memcpy(parent_view.box, box, sizeof parent_view.box);
  parent_view.stream = stream;
  lock_out(&request_lock);
}

int screen_viewport(int *out, int live)
{
  u32 stream = live ? video_stream_id() : 0;
  lock_in(&request_lock);
  int valid = parent_view.valid && parent_view.stream == stream && (!live || stream);
  if (valid) memcpy(out, parent_view.box, sizeof parent_view.box);
  lock_out(&request_lock);
  return valid;
}
static screen_timing times;
/* Protected by timing_lock. Do not sample renderer-owned pick on the GUI
 * thread. Freeze pre-Start counts once, even across decoder restarts. */
static struct { u32 stream, state, reason, flags; } route_info;
static struct { u32 stream, shared, imported; } stream_totals;
static u32 pre_shared, pre_imported;
static u32 measurement, began, last_gl_path;
#include "screen_trace.h"
static int probed, interval_seen;

int screen_direct_status(void)
{
  if (!S90_DIRECT || carplay_w != FULL_W || carplay_h != FULL_H) return 0;
  lock_in(&timing_lock);
  int status = -1;
  if (route_info.stream && route_info.stream == video_stream_id()) {
    if (route_info.state == 4) status = (int)route_info.reason;
#if S90_DIRECT
    else if (route_info.state == 3 && (route_info.flags & 32) &&
             egl_pending() && !needs_close()) status = 0;
#endif
  }
  lock_out(&timing_lock);
  return status;
}

void screen_read_timing(screen_timing *out, int review_window)
{
  lock_in(&timing_lock);
  *out = times;
  out->egl_flags = S90_SHARED | (S90_DIRECT << 1) | (S90_DIRECT << 12);
  if (route_info.stream && route_info.stream == video_stream_id()) {
    out->egl_state = route_info.state;
    out->egl_reason = route_info.reason;
    out->egl_flags |= route_info.flags;
  }
  out->pre_shared = pre_shared;
  out->pre_imported = pre_imported;
#if S90_DIRECT
  out->cached = egl_cached();
#endif
#if S90_TRACE
  trace_row row = trace;
  memset(&trace,0,sizeof trace);
  trace.session = row.session;
  trace.interval = row.interval + (review_window != 0);
#endif
  memcpy(out->trial, last_trial, sizeof last_trial);
  out->trial[12] = last_trial[8] && reported == before_test;
  if (!last_trial[8]) out->trial[9] = out->trial[10] = -1;
  if (review_window > 0 && last_trial[8]) __atomic_store_n(&review, reported, __ATOMIC_RELEASE);
  if (!probed) out->unpack_rows = ~0u;
  else out->unpack_rows = (u32)unpack_rows;
  if (!interval_seen) out->max_swap_ms = ~0u;
  interval_seen = 0;
  memset(&times, 0, sizeof times);
  lock_out(&timing_lock);
#if S90_TRACE
  if (row.session && review_window > 0) trace_report(&row,out);
  if (row.session && review_window < 0)
    LOG("[s90] session=%u window=%u gap=1",row.session,row.interval);
#endif
}

int screen_start(void)
{
  lock_init(&timing_lock);
  lock_init(&request_lock);
  HANDLE dll = LoadLibraryW(L"libGLESv2.dll");
  if (!dll) { LOGE("[screen] libGLESv2.dll cannot be loaded, error %u", GetLastError()); return 0; }
#define X(ret, name, args) if (!(gl##name = GetProcAddressW(dll, L"gl" L## #name))) { LOGE("[screen] no gl%s", #name); return 0; }
  GL(X)
#undef X
  delete_textures = GetProcAddressW(dll, L"glDeleteTextures"); /* optional, on allocation failure only */
  delete_shader = GetProcAddressW(dll, L"glDeleteShader");
  delete_program = GetProcAddressW(dll, L"glDeleteProgram");
  HANDLE egl = LoadLibraryW(L"libEGL.dll");
  if (egl) current_context = GetProcAddressW(egl, L"eglGetCurrentContext");
  upload_clock_init();
  extension_string = GetProcAddressW(dll, L"glGetString");
  return 1;
}

static int has_extension(const char *s, const char *name)
{
  size_t n = strlen(name);
  while (s && *s) {
    while (*s == ' ') ++s;
    const char *begin = s;
    while (*s && *s != ' ') ++s;
    if ((size_t)(s - begin) == n && !memcmp(begin, name, n)) return 1;
  }
  return 0;
}

/* Query only in Qt's current context. No native buffer type, ownership or
 * EGL image source can be inferred from an extension string. */
static void probe_extensions(void)
{
  const char *ext = extension_string ? extension_string(EXTENSIONS) : 0;
  unpack_rows = has_extension(ext, "GL_EXT_unpack_subimage");
  lock_in(&timing_lock);
  probed = 1;
  lock_out(&timing_lock);
  int image = has_extension(ext, "GL_OES_EGL_image");
  int external = has_extension(ext, "GL_OES_EGL_image_external");
  int base = -1;
  if (image || external) {
    HANDLE egl = LoadLibraryW(L"libEGL.dll");
    if (egl) {
      void *(*display)(void) = GetProcAddressW(egl, L"eglGetCurrentDisplay");
      const char *(*query)(void *, int) = GetProcAddressW(egl, L"eglQueryString");
      void *d = display ? display() : 0;
      const char *e = d && query ? query(d, 0x3055) : 0;
      if (e) base = has_extension(e, "EGL_KHR_image") || has_extension(e, "EGL_KHR_image_base");
    }
  }
  LOG("[transfer] unpack_rows=%d gl_image=%d external=%d egl_image_base=%d", unpack_rows, image, external, base);
}

static void screen_place(int x, int y, int w, int h, int rows) { pw = 0; px = x; py = y; ph = h; prows = rows; pw = w; }
void screen_hole(int x, int y, int r) { hr = 0; hx = x; hy = y; hr = r; }

static const char vertex_text[] =
  "attribute highp vec2 p; uniform highp vec2 part; varying highp vec2 v;"
  "void main() { v = vec2((p.x * 0.5 + 0.5) * part.x, 1.0 - (p.y * 0.5 + 0.5) * part.y); gl_Position = vec4(p, 0.0, 1.0); }";
/* The normal app never opens a hole. Keep distance/discard out of its shader. */
#define SAMPLERS "uniform sampler2D y; uniform sampler2D c; varying highp vec2 v;"
#define RGB_BT601 \
  "  gl_FragColor = vec4(l + 1.596 * d.y, l - 0.3918 * d.x - 0.813 * d.y, l + 2.0172 * d.x, 1.0);"
#define CONVERT_BT601 \
  "  mediump float l = (texture2D(y, v).r - 0.0627) * 1.1644; mediump vec2 d = texture2D(c, v).ra - 0.502;" RGB_BT601
static const char fragment_text[] = SAMPLERS "void main() {" CONVERT_BT601 "}";
/* Only used for 748x856 linear NV12. Preserve the original pixel centres
 * and CLAMP_TO_EDGE on the visible subimage, including the last half-width
 * UV sample. Texture wrap alone would blend padding into the right edge. */
static const char padded_text[] = SAMPLERS "uniform highp vec2 part; void main() {"
  "  highp vec2 a = vec2(min(v.x, part.x * (747.5 / 748.0)), v.y);"
  "  highp vec2 b = vec2(min(v.x, part.x * (747.0 / 748.0)), v.y);"
  "  mediump float l = (texture2D(y, a).r - 0.0627) * 1.1644; mediump vec2 d = texture2D(c, b).ra - 0.502;"
  RGB_BT601 "}";
static const char hole_text[] = SAMPLERS "uniform highp vec3 hole; void main() {"
  "  if (distance(gl_FragCoord.xy, hole.xy) < hole.z) discard;" CONVERT_BT601 "}";

static unsigned shader(unsigned kind, const char *text)
{
  static char why[256];
  int ok = 0;
  unsigned s = glCreateShader(kind);
  if (!s) return 0;
  glShaderSource(s, 1, &text, 0);
  glCompileShader(s);
  glGetShaderiv(s, COMPILED, &ok);
  if (!ok) { glGetShaderInfoLog(s, sizeof why, 0, why); LOGE("[screen] shader: %s", why); }
  if (!ok && delete_shader) delete_shader(s);
  return ok ? s : 0;
}

static int make(shader_program *program, const char *fragment)
{
  int ok = 0;
  unsigned v = shader(VERTEX, vertex_text), f = shader(FRAGMENT, fragment);
  unsigned p = v && f ? glCreateProgram() : 0;
  if (!p) {
    if (delete_shader && v) delete_shader(v);
    if (delete_shader && f) delete_shader(f);
    LOGE("[screen] a shader does not compile");
    return 0;
  }
  glAttachShader(p, v);
  glAttachShader(p, f);
  if (delete_shader) { delete_shader(v); delete_shader(f); }
  glBindAttribLocation(p, 0, "p");
  glLinkProgram(p);
  glGetProgramiv(p, LINKED, &ok);
  if (!ok) { if (delete_program) delete_program(p); LOGE("[screen] the shaders do not link"); return 0; }
  glUseProgram(p);
  glUniform1i(glGetUniformLocation(p, "y"), 0);
  glUniform1i(glGetUniformLocation(p, "c"), 1);
  program->id = p;
  program->part = glGetUniformLocation(p, "part");
  program->hole = glGetUniformLocation(p, "hole");
  return 1;
}

static int create_planes(planes *p)
{
  glGenTextures(2, p->id);
  if (!p->id[0] || !p->id[1]) return 0;
  for (int i = 0; i < 2; i++) {
    glBindTexture(TEXTURE_2D, p->id[i]);
    glTexParameteri(TEXTURE_2D, MIN, LINEAR);
    glTexParameteri(TEXTURE_2D, MAG, LINEAR);
    glTexParameteri(TEXTURE_2D, WRAP_S, CLAMP);
    glTexParameteri(TEXTURE_2D, WRAP_T, CLAMP);
  }
  return 1;
}

/* With ROW_LENGTH we upload only visible pixels. Without it, upload whole
 * validated rows and crop via the padded shader. On repaint the decoder
 * pointer has been returned, so the bound texture is the width authority. */
static int upload(planes *p, const video_frame *f, transfer *cost)
{
  int w = f->fresh ? (unpack_rows ? f->w : f->pitch) : p->w, h = f->h;
  int resize = w != p->w || h != p->h;
  if (!f->fresh && resize) return 0;
  if (w != f->w && (f->w != FULL_W || h != FULL_H || w < FULL_W || w > MAX_PITCH ||
                    (w & 3) || !padded.id || (trial.no_direct == DRIVER_ERROR && f->fresh))) return 0;
  if (!p->id[0] && !create_planes(p)) { glGetError(); return 0; }
  if (resize) cost->allocated = 1;
  for (int i = 1; i >= 0; --i) {
    glActiveTexture(TEXTURE0 + i);
    glBindTexture(TEXTURE_2D, p->id[i]);
    if (!f->fresh) continue;
    const u8 *data = i ? f->uv : f->y;
    unsigned format = i ? LUMINANCE_ALPHA : LUMINANCE;
    if (unpack_rows) glPixelStorei(ROW_LENGTH, f->pitch == w ? 0 : f->pitch >> i);
    u32 t = GetTickCount();
    if (resize) glTexImage2D(TEXTURE_2D, 0, format, w >> i, h >> i, 0, format, UNSIGNED_BYTE, data);
    else glTexSubImage2D(TEXTURE_2D, 0, 0, 0, w >> i, h >> i, format, UNSIGNED_BYTE, data);
    u32 span = GetTickCount() - t;
    if (i) cost->uv += span; else cost->y += span;
  }
  if (f->fresh) {
    unsigned error = glGetError();
    if (resize) LOG("[screen] textures of %dx%d, OpenGL error %u", w, h, error);
    if (error) {
      /* Even a subimage update may have changed just one plane. Neither
       * a repaint nor a subsequent retry may treat it as a complete pair. */
      p->w = p->h = 0;
      return 0;
    }
    p->w = w; p->h = h;
  }
  return 1;
}

static void release_pair(int index)
{
  planes *p = &textures[index];
  if (delete_textures && (p->id[0] || p->id[1])) delete_textures(2, p->id);
  memset(p, 0, sizeof *p);
}

enum {
  TR_BULK_COST = 1, TR_BULK_UP, TR_BULK_LATE, TR_DIRECT_COST, TR_DIRECT_LATE,
  TR_TIMEOUT, TR_DRIVER, TR_BULK_RATE, TR_DIRECT_RATE
};
static void stop_direct(int why, u32 detail)
{
  if (trial.stop == TR_DRIVER) return;
  trial.stop = detail;
  trial.stopped_ms = GetTickCount() - trial.start;
  trial.motion_n = trial.motion_gl = 0;
  ++decision;
  trial.no_direct = why;
  video_direct(0);
}

/* The original decoder buffer is still owned here. Retry the same picture on
 * a driver error, without allowing a partially changed texture to be drawn. */
static int repack(video_frame *f)
{
  static u8 *recovery;
  if (!recovery) recovery = ihu_alloc(FULL_W * FULL_H * 3 / 2);
  if (!recovery || f->w != FULL_W || f->h != FULL_H) return 0;
  u32 t = GetTickCount();
  u8 *uv = recovery + FULL_W * FULL_H;
  for (int i = 0; i < FULL_H; ++i) copy_fast(recovery + i * FULL_W, f->y + i * f->pitch, FULL_W);
  for (int i = 0; i < FULL_H / 2; ++i) copy_fast(uv + i * FULL_W, f->uv + i * f->pitch, FULL_W);
  f->copy = GetTickCount() - t;
  f->y = recovery; f->uv = uv; f->pitch = FULL_W; f->direct = 0;
  return 1;
}

static int bind_picture(video_frame *f, transfer *cost)
{
  int next = f->fresh && !single && textures[current].w ? 1 - current : current;
  for (;;) {
    if (upload(&textures[next], f, cost)) break;
    if (f->direct || (f->fresh && f->pitch != f->w)) {
      stop_direct(DRIVER_ERROR, TR_DRIVER);
      LOG("[transfer] upload rejected, retrying packed");
      if (!repack(f)) return 0;
      continue;
    }
    if (!f->fresh || single || (next == 0 && !textures[1].id[0])) return 0;
    single = 1;
    release_pair(1);
    LOG("[screen] single texture pair fallback");
    next = 0;
  }
  current = next;
  return 1;
}

static void reset_trial(u32 stream, u32 round, u32 tick)
{
  memset(&trial, 0, sizeof trial);
  trial.stream = stream;
  trial.round = round;
  trial.start = tick;
  trial.last_path = -1;
}

/* Snapshot under timing_lock. Store totals alongside sample counts so that
 * even a short comparison made before manual Start remains interpretable. */
static void publish_trial(void)
{
  reported = decision;
  last_trial[0] = trial.warm;
  last_trial[1] = trial.packed_cost - trial.packed_gl;
  last_trial[2] = trial.packed_gl;
  last_trial[3] = trial.direct_n;
  last_trial[4] = trial.direct_cost;
  last_trial[5] = trial.bulk_n;
  last_trial[6] = trial.bulk_cost - trial.bulk_gl;
  last_trial[7] = trial.bulk_gl;
  last_trial[8] = trial.stop;
  last_trial[9] = trial.stop ? (int)trial.stopped_ms : -1;
  last_trial[10] = trial.stop == TR_DIRECT_LATE || trial.stop == TR_BULK_LATE ? (int)trial.watch_average : -1;
  last_trial[11] = trial.round;
}

/* Compare fresh swaps only. Ignore resizing, transitions between paths,
 * long gaps and slow or dissimilar input. An extra veto can only turn off
 * an experimental transfer, never enable one on insufficient evidence. */
static void add_interval(int path, u32 tick)
{
  cadence *s = trial.rate + path;
  u32 in = carplay_inputs(), dt = tick - s->last;
  if (path == trial.last_path && dt && dt <= 100 && s->n < 15) {
    s->n++;
    s->span += dt;
    s->input += in - s->received;
  }
  trial.last_path = path;
  s->last = tick;
  s->received = in;
}

static int slower_rate(int path)
{
  const cadence *a = trial.rate, *b = trial.rate + path;
  if (a->n < 12 || b->n < 12 || b->span <= 22 * b->n) return 0;
  if (a->input < 1 || b->input < 1 || a->input > 150 || b->input > 150 ||
      a->input * 1000 < 40 * a->span || b->input * 1000 < 40 * b->span) return 0;
  u32 x = a->input * b->span, y = b->input * a->span;
  if (5 * x < 4 * y || 5 * y < 4 * x) return 0;
  return 3 * b->span * a->n > 4 * a->span * b->n;
}

/* One new comparison if sustained work is different from startup. A full
 * GUI sample must have observed the initial rejection. Do not retry a GL
 * error or timeout, nor feed a transient busy-loan copy into the baseline. */
static void consider_motion(u32 ms, u32 tick)
{
  if (trial.round != 1 || !trial.stop || trial.stop == TR_DRIVER || trial.stop == TR_TIMEOUT ||
      __atomic_load_n(&review, __ATOMIC_ACQUIRE) != decision) return;
  if (!trial.motion_n) {
    trial.motion_at = tick;
    trial.motion_inputs = carplay_inputs();
  }
  trial.motion_gl += ms;
  if (++trial.motion_n < 16) return;
  u32 span = tick - trial.motion_at, in = carplay_inputs() - trial.motion_inputs;
  int slow = span >= 150 && span <= 1200 && in <= 120 && in * 1000 >= 40 * span && trial.motion_gl >= 16 * 17;
  trial.motion_n = trial.motion_gl = 0;
  if (!slow) return;
  video_direct(TRANSFER_PACK);
  reset_trial(trial.stream, 2, tick);
  LOG("[transfer] reviewing the packed baseline under sustained load");
}

/* Decisions run on fresh swaps after the decoder loan has been returned.
 * Neither glFinish nor another blocking graphics query is needed. */
static void tune_transfer(int direct, int wide, u32 copy, u32 ms, u32 tick)
{
  if (trial.stop == TR_DRIVER) return;
  if (trial.warm < 16) {
    if (wide || direct) return;
    add_interval(0, tick);
    trial.packed_gl += ms;
    trial.packed_cost += ms + copy;
    if (++trial.warm == 16 && !trial.no_direct) video_direct(unpack_rows ? TRANSFER_ROWS : TRANSFER_WIDE);
    return;
  }
  if (trial.no_direct && !wide && !direct) {
    consider_motion(ms, tick);
    return;
  }
  if (wide && !direct && (trial.no_direct || !trial.direct_n) && trial.bulk_n < 16) {
    add_interval(2, tick);
    trial.bulk_cost += ms + copy;
    trial.bulk_gl += ms;
    if (++trial.bulk_n == 16) {
      if (trial.bulk_cost > trial.packed_cost + 16) stop_direct(COPY_LIMIT, TR_BULK_COST);
      else if (trial.bulk_gl > 266 && trial.bulk_gl > trial.packed_gl + 16) stop_direct(COPY_LIMIT, TR_BULK_UP);
      else if (slower_rate(2)) stop_direct(COPY_LIMIT, TR_BULK_RATE);
      LOG("[transfer] packed=%u bulk=%u bulk_gl=%u", trial.packed_cost, trial.bulk_cost, trial.bulk_gl);
    }
    if (trial.no_direct == COPY_LIMIT) return;
  }
  if (wide && ((direct && !trial.no_direct && trial.direct_n == 16) ||
               (!direct && trial.no_direct != COPY_LIMIT && trial.bulk_n == 16))) {
    if (trial.watching != direct) {
      trial.watching = direct;
      trial.watch_gl = trial.watch_n = 0;
    }
    trial.watch_gl += ms;
    if (++trial.watch_n == 32) {
      if (trial.watch_gl > 32 * 32 && trial.watch_gl > 2 * trial.packed_gl + 32 * 4) {
        trial.watch_average = (trial.watch_gl + 16) / 32;
        stop_direct(direct ? TOO_SLOW : COPY_LIMIT, direct ? TR_DIRECT_LATE : TR_BULK_LATE);
        if (direct) video_direct(TRANSFER_BULK);
      }
      trial.watch_gl = trial.watch_n = 0;
    }
  }
  if (trial.no_direct || trial.direct_n >= 16) return;
  if (trial.direct_n && ++trial.samples >= 64) {
    stop_direct(TRIAL_TIMEOUT, TR_TIMEOUT);
    if (wide) video_direct(TRANSFER_BULK);
    LOG("[transfer] insufficient direct samples, switching to copies");
    return;
  }
  if (direct) {
    add_interval(1, tick);
    trial.direct_cost += ms;
    if (++trial.direct_n == 16) {
      /* Worker copies can overlap rendering. Do not move that work onto
       * an overloaded render thread just to lower aggregate time. */
      if (trial.direct_cost > trial.packed_cost + 16 || trial.direct_cost > 16 * 48 ||
          (trial.direct_cost > 266 && trial.direct_cost > trial.packed_gl + 16))
        stop_direct(TOO_SLOW, TR_DIRECT_COST);
      else if (slower_rate(1)) stop_direct(TOO_SLOW, TR_DIRECT_RATE);
      if (trial.no_direct && wide) video_direct(TRANSFER_BULK);
      LOG("[transfer] 16 frames packed=%u packed_gl=%u direct=%u enabled=%d",
          trial.packed_cost, trial.packed_gl, trial.direct_cost, !trial.no_direct);
    }
  }
}

/* Draw and swap are direct callbacks from the same render loop. The
 * GUI reads atomic counters and a short locked snapshot of the times. */
static u32 fresh_swaps, fps_corner, heartbeat;
void screen_beat(u32 tick) { __atomic_store_n(&heartbeat, tick, __ATOMIC_RELAXED); }
/* A draw takes ownership of the entire request, including reminders.
 * Keep this lock separate from GPU accounting. Never call Qt under it. */
typedef struct {
  u32 id, first, source, touching, reminders, last;
} update_request;
static update_request outstanding;
static u32 syncing;                                    /* under request_lock, for the GUI reminder only */
unsigned screen_fresh_draws(void) { return __atomic_load_n(&screen_drawn, __ATOMIC_RELAXED); }
unsigned screen_fresh_swaps(void) { return __atomic_load_n(&fresh_swaps, __ATOMIC_RELAXED); }
static u32 start_closed;
void screen_fps_corner(int flags)
{
  if ((__atomic_load_n(&fps_corner, __ATOMIC_RELAXED) & HUD_START) && !(flags & HUD_START))
    __atomic_store_n(&start_closed, GetTickCount(), __ATOMIC_RELAXED);
  __atomic_store_n(&fps_corner, (u32)flags, __ATOMIC_RELEASE);
}

int screen_start_contact(u32 now, u32 down)
{
  if (__atomic_load_n(&fps_corner, __ATOMIC_ACQUIRE) & HUD_START) return 1;
  u32 closed = __atomic_load_n(&start_closed, __ATOMIC_RELAXED);
  return closed && now - closed <= 1500 && (int)(closed - down) >= 0;
}
static struct {
  u32 ready, end, wait, upload, submit, age, copy, y, uv, pairs;
  int waited, touching, direct, cpu, wide;
  u32 synced, to_sync, paired, to_after;
  u32 path, stream, testable, route, number, received, decoded, valid, measurement, submitted;
  u32 published, drawn;
  update_request origin;
  int native;
} pending;
#include "screen_trial.h"
static struct {
  u32 start, last, fresh, gaps, late, idle, max, waits, wait, upload, uploads, submit, swap;
} pace;

int screen_requested(int touching, u32 source, int slow_retry, u32 *ticket, u32 *delay)
{
  static u32 serial;
  int action = UPDATE_HELD;
  *ticket = *delay = 0;
  lock_in(&request_lock);
  u32 now = GetTickCount();
  if (!outstanding.id) {
    if (!++serial) ++serial;
    outstanding = (update_request){serial, now, source, !!touching, 0, now};
    syncing = 0;
    action = UPDATE_FIRST;
  } else {
    u32 elapsed = now - outstanding.last;
    if (elapsed >= 40 || (!slow_retry && touching && !outstanding.reminders && elapsed >= 16)) {
      ++outstanding.reminders;
      outstanding.last = now;
      action = elapsed < 40 ? UPDATE_EARLY : UPDATE_RETRY;
    } else if (touching && !slow_retry && !outstanding.reminders && !syncing) {
      /* A second publication got here just before the touch deadline.
       * Do not wait another entire frame for a third publication. */
      *ticket = outstanding.id;
      *delay = 16 - elapsed;
    }
  }
  lock_out(&request_lock);
  return action;
}

int screen_touch_retry(u32 ticket)
{
  int action = UPDATE_HELD;
  lock_in(&request_lock);
  if (ticket && outstanding.id == ticket && !syncing && !outstanding.reminders) {
    u32 now = GetTickCount(), age = now - outstanding.first;
    if (age >= 16 && age < 1000) {
      ++outstanding.reminders;
      outstanding.last = now;
      action = age < 40 ? UPDATE_EARLY : UPDATE_RETRY;
    }
  }
  lock_out(&request_lock);
  return action;
}

/* Both callbacks run directly on the scene graph thread. Require the same
 * request at both edges. A later request cannot explain time already spent
 * synchronizing. Missing signals leave the original WAIT series intact. */
static u32 sync_request, sync_tick, after_request, after_tick;
void screen_sync(void)
{
  lock_in(&request_lock);
  sync_request = outstanding.id;
  syncing = sync_request;
  after_request = 0;
  lock_out(&request_lock);
  if (sync_request) sync_tick = GetTickCount();
}

/* A missing signal leaves the legacy sync-to-draw interval intact.
 * Both Qt signals and draw are direct calls on the same rendering thread. */
void screen_after_sync(void)
{
  if (sync_request && !after_request) {
    after_tick = GetTickCount();
    after_request = sync_request;
  }
}

static u32 average(u32 total, u32 count) { return count ? (total + count / 2) / count : 0; }

/* Only fresh swaps enter the histogram. Never sort, allocate or do I/O here. */
static struct {
  int enabled, seen;
  u32 last, count, bins[2502]; /* 2501 is the overflow bin */
} gaps;

#if S90_SHARED
/* CP18 measures operations, including redraws without a fresh swap.
 * Driver calls and GPU waits always finish outside the timing lock. */
void screen_egl_cost(int operation, u32 start, u32 elapsed)
{
  lock_in(&timing_lock);
  if (gaps.enabled && (int)(start - began) >= 0) {
    switch (operation) {
    case COST_CREATE: ++times.create_n; times.create_ms += elapsed; break;
    case COST_DESTROY: ++times.destroy_n; times.destroy_ms += elapsed; break;
    case COST_REUSE: ++times.reuse_n; break;
    case COST_FINISH:
      ++times.finish_n;
      times.finish_ms += elapsed;
      if (elapsed > times.finish_max) times.finish_max = elapsed;
      break;
    }
  }
  lock_out(&timing_lock);
}
#endif

/* The primary record retains all CP20 fields. CP25 also keeps two
 * smaller records ranked by duration. Encoded ages reserve zero for
 * unavailable signals. Keep the first sample on ties. */
static void extra_gap(u32 ms, u32 end, u32 inputs, u32 sync, u32 after, u32 draw)
{
  u32 *row = times.extra_gaps[1];
  if (ms <= row[0]) return;
  if (ms > times.extra_gaps[0][0]) {
    memcpy(row, times.extra_gaps[0], sizeof times.extra_gaps[0]);
    row = times.extra_gaps[0];
  }
  row[0] = ms; row[1] = end; row[2] = inputs;
  row[3] = sync; row[4] = after; row[5] = draw;
}

/* Ages run backwards from
 * the closing fresh swap, so 0 ms is meaningful even at tick rollover.
 * The latest buffer may have been published AFTER the original request. */
static void describe_gap(u32 now, u32 delta, u32 inputs, u32 longest)
{
  u32 *d = times.gap;
  u32 after = pending.paired ? now - (pending.origin.first + pending.to_after) + 1 : 0;
  if (delta <= d[0]) {
    u32 sync = pending.synced ? now - (pending.origin.first + pending.to_sync) + 1 : 0;
    extra_gap(delta, now - began, inputs, sync, after, now - pending.drawn + 1);
    return;
  }
  if (d[0]) extra_gap(d[0], d[15], d[5], (d[1] & 4) ? d[10] + 1 : 0, times.gap_after_age, d[11] + 1);
  memset(d, 0, sizeof times.gap);
  times.gap_after_age = 0;
  d[0] = delta;
  d[4] = longest;
  d[5] = inputs;
  d[11] = now - pending.drawn;
  d[12] = now - pending.submitted;
  d[15] = now - began;
  u32 received = now - pending.received, decoded = now - pending.decoded, buf = now - pending.published;
  if (pending.valid && received <= d[15] && received >= decoded && decoded >= buf && buf >= d[11]) {
    d[1] |= 1u;
    d[6] = received; d[7] = decoded; d[8] = buf;
  }
  const update_request *r = &pending.origin;
  u32 request = now - r->first, retry = now - r->last;
  if (r->id && request <= d[15] && request >= retry && retry >= d[11]) {
    d[1] |= 2u | (r->touching ? 8u : 0u);
    d[2] = r->source;
    d[3] = r->reminders;
    d[9] = request;
    if (r->reminders) d[14] = retry;
    if (pending.synced) {
      d[1] |= 4u;
      d[10] = request - pending.to_sync;
      times.gap_after_age = after;
    }
  }
  u32 age = now - __atomic_load_n(&heartbeat, __ATOMIC_RELAXED);
  if (age <= d[15]) { d[1] |= 16u; d[13] = age; }
}

static void fps_swap_tick(u32 now)
{
  if (!gaps.enabled) return;
  u32 inputs, longest;
  fps_inputs_since_swap(&inputs, &longest);
  if (gaps.seen) {
    u32 delta = now - gaps.last;
    interval_seen = 1;
    if (delta > times.max_swap_ms) times.max_swap_ms = delta;
    if (delta > 100) {
      ++times.swap_long;
      describe_gap(now, delta, inputs, longest);
    }
    ++gaps.bins[delta > 2500 ? 2501 : delta];
    ++gaps.count;
  }
  gaps.seen = 1;
  gaps.last = now;
}

void screen_fps_gaps(int start, unsigned *count, int *p95, int *p99)
{
  /* One GUI owner. Inspect the bins only while the render callback is gated. */
  lock_in(&timing_lock);
  __atomic_add_fetch(&measurement,1u,__ATOMIC_RELEASE);
#if S90_TRACE
  if (start) {
    if (!++next_session) ++next_session;
    memset(&trace,0,sizeof trace);
    trace.session = next_session;
    trace.interval = 1;
  } else {
    LOG("[s90-end] session=%u windows=%u tail=%u",trace.session,trace.interval-1,times.swaps);
    trace.session = 0;
  }
#endif
  if (start) {
    began = GetTickCount();
    lock_in(&request_lock);
    outstanding.id = 0;
    lock_out(&request_lock);
    u32 stream = video_stream_id();
    pre_shared = stream_totals.stream == stream ? stream_totals.shared : 0;
    pre_imported = stream_totals.stream == stream ? stream_totals.imported : 0;
    before_test = reported;
    __atomic_store_n(&review, 0, __ATOMIC_RELEASE);
    memset(&gaps, 0, sizeof gaps);
    gaps.enabled = 1;
    lock_out(&timing_lock);
    return;
  }
  gaps.enabled = 0;
  lock_out(&timing_lock);
  *count = gaps.count;
  *p95 = *p99 = -1;
  if (!gaps.count) return;
  u32 sum = 0;
  for (int i = 0; i <= 2501; ++i) {
    sum += gaps.bins[i];
    if (*p95 < 0 && sum * 100 >= gaps.count * 95) *p95 = i;
    if (sum * 100 >= gaps.count * 99) { *p99 = i; break; }
  }
}

void screen_swapped(void)
{
  if (!pending.ready) return;
  pending.ready = 0;
  if (!pending.stream || pending.stream != video_stream_id() || pw <= 0) return;
  /* Never count a repaint of the counter itself, or a repeat of the last frame. */
  if (pending.measurement != __atomic_load_n(&measurement,__ATOMIC_ACQUIRE)) return;
  u32 now = GetTickCount();
#if S90_SHARED
  sample_route();
#endif
  if (pending.route < EGL_SHARED && pending.testable && pending.stream == video_stream_id()) {
    tune_transfer(pending.direct, pending.wide, pending.copy, pending.upload, now);
    if (trial.no_direct) pending.path = (u32)trial.no_direct;
  }
  /* Host elapsed time only. Never force completion of asynchronous GL work. */
  lock_in(&timing_lock);
  static u32 last_stream, last_number;
  if (pending.measurement != __atomic_load_n(&measurement,__ATOMIC_ACQUIRE) ||
      pending.stream != video_stream_id() ||
      (last_stream == pending.stream && (int)(pending.number-last_number) <= 0) ||
      (gaps.enabled && (int)((pending.valid ? pending.received : pending.decoded)-began) < 0)) {
    lock_out(&timing_lock);
    return;
  }
  if (last_stream != pending.stream) last_gl_path = 0;
  last_stream = pending.stream;
  last_number = pending.number;
  __atomic_add_fetch(&fresh_swaps,1u,__ATOMIC_RELAXED);
  publish_trial();
  times.swaps++;
  if (stream_totals.stream != pending.stream) {
    stream_totals.stream = pending.stream;
    stream_totals.shared = stream_totals.imported = 0;
  }
  if (pending.route == EGL_SHARED) ++stream_totals.shared;
  if (pending.route == EGL_DIRECT) ++stream_totals.imported;
#if S90_TRACE
  trace_frame(pending.stream,pending.number,pending.route,pending.valid,pending.received,
              pending.decoded,pending.submitted,now);
#endif
  fps_swap_tick(now);
  if (pending.waited) {
    times.waits++; times.wait += pending.wait;
    u32 slot = pending.origin.source - 1;
    if (slot < 3) {
      ++times.by_source[slot][0];
      times.by_source[slot][1] += pending.wait;
    }
  }
  if (pending.waited && pending.touching) {
    ++times.touch_waits;
    times.touch_wait += pending.wait;
    if (pending.wait > times.touch_wait_max) times.touch_wait_max = pending.wait;
  }
  if (pending.synced) {
    u32 before = pending.to_sync, after = pending.wait - before;
    ++times.sync_n;
    if (pending.paired) {
      u32 body = pending.to_after - pending.to_sync, post = pending.wait - pending.to_after;
      ++times.after_n;
      times.sync_body += body;
      times.post_sync += post;
      if (body > times.sync_body_max) times.sync_body_max = body;
      if (post > times.post_sync_max) times.post_sync_max = post;
    }
    if (before > 16) ++times.sync_gt16;
    if (before > 40) ++times.sync_gt40;
    times.sync_ms += before;
    times.render_ms += after;
    if (before > times.sync_max) times.sync_max = before;
    if (after > times.render_max) times.render_max = after;
    if (pending.touching) {
      ++times.touch_sync_n;
      times.touch_sync_ms += before;
      times.touch_render_ms += after;
    }
  }
  times.submit += pending.submit;
  times.swap += now - pending.end;
  times.age += pending.age;
  if (pending.route == EGL_SHARED) ++times.shared;
  else if (pending.route == EGL_DIRECT) ++times.imported;
  else {
    times.upload += pending.upload;
    times.y += pending.y;
    times.uv += pending.uv;
    times.pairs = pending.pairs;
    last_gl_path = pending.path;
    if (pending.cpu >= 0) {
      ++times.cpu_samples;
      times.cpu_ms += (unsigned)pending.cpu;
      times.cpu_wall += pending.upload;
    }
    if (pending.route == ROUTE_DIR) {
      ++times.direct;
      times.direct_upload += pending.upload;
      if (pending.wide) ++times.wide_direct;
    } else {
      ++times.copies;
      times.copy += pending.copy;
      if (pending.wide) { ++times.bulk; times.bulk_copy += pending.copy; }
    }
  }
  times.path = last_gl_path;
  lock_out(&timing_lock);
  /* Count intervals, not both endpoints. Carry the last swap into the
   * next window and start over after a long pause or a switch of apps. */
  u32 gap = now - pace.last;
  if (!pace.start || gap > 5000) {
    memset(&pace, 0, sizeof pace);
    pace.start = pace.last = now;
    return;
  }
  if (gap > 100) pace.idle++;
  else {
    pace.gaps++;
    if (gap >= 25) pace.late++;
    if (gap > pace.max) pace.max = gap;
  }
  pace.last = now;
  pace.fresh++;
  if (pending.waited) { pace.waits++; pace.wait += pending.wait; }
  if (pending.route < EGL_SHARED) { pace.upload += pending.upload; ++pace.uploads; }
  pace.submit += pending.submit;
  pace.swap += now - pending.end;
  u32 span = now - pace.start;
  if (span < 5000) return;
  LOG("[pace] span=%u fresh=%u gaps=%u late=%u idle=%u wait=%u upload=%u submit=%u swap=%u max=%u pairs=%u",
      span, pace.fresh, pace.gaps, pace.late, pace.idle, average(pace.wait, pace.waits),
      average(pace.upload, pace.uploads), average(pace.submit, pace.fresh), average(pace.swap, pace.fresh),
      pace.max, single ? 1u : 2u);
  memset(&pace, 0, sizeof pace);
  pace.start = pace.last = now;
}

/* afterRendering paints over QML. Reserve only the visible controls. The shader
 * still derives UVs from position, with the same scale and one draw per frame. */
#define RIGHT_EDGE(w) (1.0f - 2.0f * (w) / FULL_W)
#define BELOW(h)      (1.0f - 2.0f * (h) / FULL_H)
#define LEFT_X        (-RIGHT_EDGE(TIMER_W))
#define RIGHT_X       RIGHT_EDGE(COUNTER_W)
#define CUT_Y         BELOW(BADGE_H)
#define TOP_RIGHT(x,y) { -1, 1, x, 1, -1, -1, x, y, 1, -1, 1, y }
static const float with_counter[] = TOP_RIGHT(RIGHT_X, CUT_Y);
static const float with_timer[] = { 1, 1, LEFT_X, 1, 1, -1, LEFT_X, CUT_Y, -1, -1, -1, CUT_Y };
/* Three columns. Collinear triangles at their shared edges draw no pixels. */
static const float with_both[] = {
  -1, CUT_Y, -1, -1, LEFT_X, CUT_Y, LEFT_X, -1,
  LEFT_X, 1, LEFT_X, -1, RIGHT_X, 1, RIGHT_X, -1,
  RIGHT_X, CUT_Y, RIGHT_X, -1, 1, CUT_Y, 1, -1
};
#define START_X (-RIGHT_EDGE(START_W))
static const float with_start[] = {
  -1, BELOW(START_H), -1, -1, START_X, BELOW(START_H), START_X, -1,
  START_X, 1, START_X, -1, RIGHT_X, 1, RIGHT_X, -1,
  RIGHT_X, CUT_Y, RIGHT_X, -1, 1, CUT_Y, 1, -1
};

/* Qt owns the context. Never delete a stale numeric name in its successor. */
static void forget_gl(int owned)
{
  shader_program *all[] = { &plain, &masked, &padded };
  for (int i = 0; i < 3; ++i) {
    if (owned && delete_program && all[i]->id) delete_program(all[i]->id);
    memset(all[i], 0, sizeof *all[i]);
  }
  if (owned) { release_pair(0); release_pair(1); }
  else memset(textures, 0, sizeof textures);
  state = mask_failed = single = current = 0;
  owner = 0;
  pending.ready = 0;
  trial.stream = 0;
}

void screen_release(void)
{
  remember_viewport(0, 0);
  sync_request = 0;
  video_egl(0);
#if S90_SHARED
  if (egl_close()) __atomic_store_n(&closing,0u,__ATOMIC_RELEASE);
  else __atomic_store_n(&closing,1u,__ATOMIC_RELEASE);
  memset(&pick,0,sizeof pick);
#endif
  forget_gl(owner && current_context && owner == current_context());
}

void screen_end(void)
{
  __atomic_store_n(&ended, 1u, __ATOMIC_RELEASE);
  video_egl(0);
#if S90_SHARED
  if (egl_pending()) __atomic_store_n(&closing,1u,__ATOMIC_RELEASE);
#endif
}

int screen_can_lend(void)
{
#if S90_DIRECT
  return lifecycle && current_context && !needs_close();
#else
  return 0;
#endif
}

int screen_buffers_gone(u32 stream)
{
#if S90_SHARED
  if (egl_pending()) {
    /* No handoff/upload_guard/lk here. A direct connection on the render
     * thread releases GPU references; the GUI timer requests a final draw.
     * A timeout never authorizes OMX release. The decoder checks its ledger. */
    __atomic_store_n(&closing,1u,__ATOMIC_RELEASE);
    for (int i = 0; i < 40 && egl_pending(); ++i) Sleep(5);
    if (egl_pending()) {
      LOG("[route] stream=%u pending GPU cleanup",stream);
      return 0;
    }
  }
#else
  (void)stream;
#endif
  return 1;
}

void screen_draw(void)
{
  static const float corners[] = { -1, -1, 1, -1, -1, 1, 1, 1 };
  static const unsigned switches[] = { BLEND, DEPTH, SCISSOR, CULL, STENCIL };
  static u32 told, slow;
  int fresh = 0, w = pw, h = ph, rows = prows, cw = 0, ch = 0, view[4], prog, buffer, unit, bound, bound1, attrib, align;
  unsigned char on[5];
  video_frame f;
  transfer cost = {0};
  int old_row = 0, old_rows = 0, old_pixels = 0;
  lock_in(&request_lock);
  update_request request = outstanding;
  outstanding.id = 0;
  lock_out(&request_lock);
  u32 same_request = request.id && request.id == sync_request;
  sync_request = 0;
  pending.ready = 0;
  void *ctx = current_context ? current_context() : 0;
  if (owner && owner != ctx) screen_release();
#if S90_SHARED
  if (egl_pending() && (needs_close() || !w || !h || (rows && !S90_DIRECT) || !video_stream_id() ||
                        (pick.stream && pick.stream != video_stream_id()))) {
    video_egl(0);
    if (egl_close()) {
      __atomic_store_n(&closing,0u,__ATOMIC_RELEASE);
      if (pick.denied && pick.stream == video_stream_id()) pick.presented = 0;
      else memset(&pick,0,sizeof pick);
    } else __atomic_store_n(&closing,1u,__ATOMIC_RELEASE);
  } else if (egl_pending()) egl_poll();
  else __atomic_store_n(&closing,0u,__ATOMIC_RELEASE);
  /* Pending close may just be a fence timeout during a layout transition.
   * Do not claim a new loan or permanently reject the stream while draining. */
  if (S90_DIRECT && needs_close()) return;
#endif
  if (__atomic_load_n(&ended, __ATOMIC_ACQUIRE)) return;
  if (carplay_link == LINK_READY && carplay_live <= LIVE_NO) {
    int idle_view[4] = {0};
    if (ctx) glGetIntegerv(VIEWPORT, idle_view);
    remember_viewport(ctx ? idle_view : 0, 0);
  }
  if ((!S90_DIRECT && state < 0) || w <= 0 || h <= 0) return;
  owner = ctx;
  pending.measurement = __atomic_load_n(&measurement,__ATOMIC_ACQUIRE);
  if (!video_take(&f)) return;
  u32 stream = f.stream;
  if (!stream || stream != video_stream_id()) { if (f.direct) video_uploaded(); return; }
  int borrowed = f.direct;
  fresh = f.fresh; cw = f.w; ch = f.h;
  u32 t = GetTickCount(), upload_ms = 0;
  if (fresh && stream != trial.stream) reset_trial(stream, 1, t);

  glGetIntegerv(VIEWPORT, view);
  if (__atomic_load_n(&fps_corner, __ATOMIC_ACQUIRE) & HUD_START)
    remember_viewport(view, stream);
  glGetIntegerv(PROGRAM, &prog);
  glGetIntegerv(ARRAY_BINDING, &buffer);
  glGetIntegerv(ACTIVE, &unit);
  glGetIntegerv(ALIGNMENT, &align);
  glActiveTexture(TEXTURE0 + 1);
  glGetIntegerv(TEX_BINDING, &bound1);
  glActiveTexture(TEXTURE0);
  glGetIntegerv(TEX_BINDING, &bound);
  glGetVertexAttribiv(0, ATTRIB_ENABLED, &attrib);
#if S90_SHARED
  egl_attrib_save();
#endif
  for (int i = 0; i < 5; i++) if ((on[i] = glIsEnabled(switches[i]))) glDisable(switches[i]);

  int strict = S90_DIRECT && cw == FULL_W && ch == FULL_H;
  int first = !state;
  if (strict && !probed) probe_extensions();
  if (first && !strict) {
    probe_extensions();
    state = make(&plain, fragment_text) || make(&masked, hole_text) ? 1 : -1;
    LOG("[screen] set up, OpenGL error %u", glGetError());
  }
  if (strict || state > 0) {
    int radius = hr;
    int native = !radius && !rows && cw == FULL_W && ch == FULL_H && w == cw && h == ch &&
                 px == FULL_X && py == FULL_Y;
    int route = 0, texture_w = cw;
#if S90_SHARED
    start_route(stream);
    if (strict || !S90_DIRECT) {
      int tile = strict && !radius && rows > 0 && rows <= ch;
      route = select_image(&f,native || tile,tile ? rows : FULL_H);
      fresh = f.fresh;
    }
    if (route < 0) {
      pick.denied = 1;
      video_egl(0);
      __atomic_store_n(&closing,1u,__ATOMIC_RELEASE);
      borrowed = 0;
      goto restore;
    }
    if (route) {
      pending.cpu = -1;
      goto draw_quad;
    }
    if (strict) goto restore;
    /* A failed import can still use this same live loan. Never feed an
     * unvalidated stride to GL or count it as a legacy DIR experiment. */
    if (fresh && f.route >= EGL_SHARED && !repack(&f)) goto restore;
    if (!fresh && pick.presented >= EGL_SHARED) goto restore;
#endif
    if (radius && !masked.id && !mask_failed) mask_failed = !make(&masked, hole_text);
    shader_program *program = (radius && masked.id) || !plain.id ? &masked : &plain;
    if (!unpack_rows && fresh && f.pitch > cw && !padded.id && trial.no_direct != DRIVER_ERROR) {
      if (!make(&padded, padded_text) || padded.part < 0) {
        if (padded.id && delete_program) delete_program(padded.id);
        padded.id = 0;                                  /* bind_picture retries the same image packed */
        stop_direct(DRIVER_ERROR, TR_DRIVER);
        glGetError();
      }
    }
    glUseProgram(program->id);
    glPixelStorei(ALIGNMENT, cw & 3 ? 1 : 4);
    if (unpack_rows && fresh) {
      glGetIntegerv(ROW_LENGTH, &old_row);
      glGetIntegerv(SKIP_ROWS, &old_rows);
      glGetIntegerv(SKIP_PIXELS, &old_pixels);
      if (old_rows) glPixelStorei(SKIP_ROWS, 0);
      if (old_pixels) glPixelStorei(SKIP_PIXELS, 0);
    }
    /* Probe one in four fresh uploads. Compare CPU and elapsed time over
     * exactly the same samples, keeping the ordinary UP counter unchanged. */
    static u32 probe;
    int sampled = fresh && !(probe++ & 3);
    if (sampled) upload_clock_begin();
    u32 begin = GetTickCount();
    if (fresh) video_upload_begin(begin);
    int ok = bind_picture(&f, &cost);
    upload_ms = GetTickCount() - begin;
    if (fresh) video_upload_end(upload_ms);
    pending.cpu = sampled ? upload_clock_end() : -1;
    if (borrowed) { video_uploaded(); borrowed = 0; }
    if (unpack_rows && fresh) {
      glPixelStorei(ROW_LENGTH, old_row);
      if (old_rows) glPixelStorei(SKIP_ROWS, old_rows);
      if (old_pixels) glPixelStorei(SKIP_PIXELS, old_pixels);
    }
    if (!ok) {
      LOGE("[screen] texture allocation failed");
      goto restore;
    }
    texture_w = textures[current].w;
    if (texture_w > cw) { program = &padded; glUseProgram(program->id); }
    const float part[2] = { (float)cw / (float)texture_w, rows > 0 && rows < ch ? (float)rows / (float)ch : 1.0f };
    glUniform2fv(program->part, 1, part);
    if (program == &masked) {
      const float hole[3] = { (float)hx, (float)(view[3] - hy), (float)radius };
      glUniform3fv(program->hole, 1, hole);
    }
#if S90_SHARED
draw_quad:
#endif
    glViewport(px, view[3] - py - h, w, h);            /* OpenGL counts from the bottom */
    glBindBuffer(ARRAY_BUFFER, 0);
    glEnableVertexAttribArray(0);
    u32 hud = !rows && w == FULL_W && h == FULL_H && px == FULL_X && py == FULL_Y
              ? __atomic_load_n(&fps_corner, __ATOMIC_ACQUIRE) : 0;
    const float *strip = (hud & HUD_START) ? with_start : hud == HUD_TIMER ? with_timer :
                         hud == (HUD_TIMER | HUD_FPS) ? with_both : hud == HUD_FPS ? with_counter : corners;
    glVertexAttribPointer(0, 2, FLOAT, 0, 0, strip);
    glDrawArrays(TRIANGLE_STRIP, 0, (strip == with_both || strip == with_start) ? 12 : strip == corners ? 4 : 6);
    if (fresh) pending.submitted = GetTickCount();
#if S90_SHARED
    if (route) {
      int submitted = egl_submit(fresh ? &f : 0);
      if (fresh && route == EGL_DIRECT) borrowed = 0;
      if (borrowed) { video_uploaded(); borrowed = 0; }
      if (!submitted) {
        choose_route(0,E_SUBMIT);
        __atomic_store_n(&closing,1u,__ATOMIC_RELEASE);
        goto restore;
      }
    }
    if (fresh) pick.presented = (u32)route;
#endif
    if (fresh) {
      __atomic_add_fetch(&screen_drawn, 1u, __ATOMIC_RELAXED);
      video_drawn();
      pending.age = f.age; pending.copy = f.copy; pending.direct = !route && f.direct;
      pending.wide = texture_w > cw;
      pending.stream = stream;
      pending.route = route ? (u32)route : f.direct ? ROUTE_DIR : pending.wide ? ROUTE_PAD : ROUTE_ROW;
      pending.native = native;
      pending.number = f.number; pending.received = f.received;
      pending.decoded = f.decoded; pending.valid = f.valid;
      pending.published = f.published;
      pending.testable = !cost.allocated && cw == FULL_W && ch == FULL_H;
#if S90_SHARED
      if (egl_testing() || (!route && f.route >= EGL_SHARED)) pending.testable = 0;
#endif
      pending.path = trial.no_direct ? (u32)trial.no_direct : f.path;
      pending.y = cost.y; pending.uv = cost.uv;
      pending.pairs = 0;
      for (int i = 0; i < 2; ++i)
        if (textures[i].w == texture_w && textures[i].h == ch) ++pending.pairs;
      pending.ready = 1;
    }
    if (first && !strict) LOG("[screen] first picture drawn at %d,%d %dx%d, window %dx%d, OpenGL error %u", px, py, w, h, view[2], view[3], glGetError());
  }

restore:
  if (borrowed) video_uploaded();
#if S90_SHARED
  publish_route();
  egl_attrib_restore();
#endif
  if (!attrib) glDisableVertexAttribArray(0);
  for (int i = 0; i < 5; i++) if (on[i]) glEnable(switches[i]);
  glPixelStorei(ALIGNMENT, align);
  glActiveTexture(TEXTURE0 + 1);
  glBindTexture(TEXTURE_2D, (unsigned)bound1);
  glActiveTexture(TEXTURE0);
  glBindTexture(TEXTURE_2D, (unsigned)bound);
  glActiveTexture((unsigned)unit);
  glBindBuffer(ARRAY_BUFFER, (unsigned)buffer);
  glUseProgram((unsigned)prog);
  glViewport(view[0], view[1], view[2], view[3]);
  u32 end = GetTickCount();
  if (pending.ready) {
    pending.end = end;
    pending.drawn = t;
    pending.origin = request;
    pending.wait = t - request.first;
    pending.touching = (int)request.touching;
    pending.waited = request.id && pending.wait < 1000;
    pending.to_sync = sync_tick - request.first;
    pending.synced = same_request && pending.waited && pending.to_sync <= pending.wait;
    pending.to_after = after_tick - request.first;
    pending.paired = pending.synced && request.id == after_request &&
                     pending.to_sync <= pending.to_after && pending.to_after <= pending.wait;
    pending.upload = upload_ms;
    pending.submit = end - t - upload_ms;
  }
  t = end - t;
  if (t > 25) slow++;
  if (++told == 600) { LOGD("[screen] of 600 pictures %u took more than 25 ms to hand to OpenGL", slow); told = slow = 0; }
}

int carplay_place(int place, int x, int y, int w, int h)
{
  int cw = carplay_w, ch = carplay_h;                  /* the other thread takes carplay_w away first */
  carplay_on(place);
#if S90_SHARED
  if ((place != PLACE_FULL && !(S90_DIRECT && place == PLACE_TILE)) || carplay_live != LIVE_YES || !cw || !w || !h) {
    video_egl(0);
    if (egl_pending()) __atomic_store_n(&closing,1u,__ATOMIC_RELEASE);
  }
#endif
  if (place == PLACE_NONE || carplay_live != LIVE_YES || !cw || w <= 0 || h <= 0) { screen_place(0, 0, 0, 0, 0); return 0; }
  if (place == PLACE_FULL) { screen_place(carplay_x, carplay_y, cw, ch, 0); return 1; }
  int rows = (int)((u32)(h * cw) / (u32)w);
  if (rows > ch) { rows = ch; h = (int)((u32)(w * ch) / (u32)cw); }
  screen_place(x, y, w, h, rows);
  return 1;
}
