/* screen.c - the iPhone's picture, two OpenGL ES 2 textures (brightness, and colour in pairs), drawn over Qt's own drawing.
 *
 * It runs inside Qt's afterRendering signal, with Qt's context current, and leaves every setting as it was. The
 * functions are looked up in the library that the unit's Qt itself uses. None that takes a float is called: the
 * unit's libraries want those in other registers than this compiler puts them. From SensusAuto. */
#include "internal.h"

enum {
  TRIANGLE_STRIP = 5, UNSIGNED_BYTE = 0x1401, FLOAT = 0x1406, LUMINANCE = 0x1909, LUMINANCE_ALPHA = 0x190A, TEXTURE_2D = 0x0DE1, LINEAR = 0x2601, CLAMP = 0x812F,
  MAG = 0x2800, MIN = 0x2801, WRAP_S = 0x2802, WRAP_T = 0x2803, BLEND = 0x0BE2, DEPTH = 0x0B71, SCISSOR = 0x0C11, CULL = 0x0B44,
  STENCIL = 0x0B90, VIEWPORT = 0x0BA2, PROGRAM = 0x8B8D, ARRAY_BUFFER = 0x8892, ARRAY_BINDING = 0x8894, TEXTURE0 = 0x84C0,
  ACTIVE = 0x84E0, TEX_BINDING = 0x8069, ATTRIB_ENABLED = 0x8622, FRAGMENT = 0x8B30, VERTEX = 0x8B31, COMPILED = 0x8B81, LINKED = 0x8B82,
  ALIGNMENT = 0x0CF5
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
static shader_program plain, masked;
static planes textures[2];                            /* one Y/UV pair per in-flight frame */
static int current, single, mask_failed;
static void (*delete_textures)(int, const unsigned *);
volatile unsigned screen_drawn;
static lock timing_lock;
static screen_timing times;

void screen_read_timing(screen_timing *out)
{
  lock_in(&timing_lock);
  *out = times;
  memset(&times, 0, sizeof times);
  lock_out(&timing_lock);
}

int screen_start(void)
{
  lock_init(&timing_lock);
  HANDLE dll = LoadLibraryW(L"libGLESv2.dll");
  if (!dll) { LOGE("[screen] libGLESv2.dll cannot be loaded, error %u", GetLastError()); return 0; }
#define X(ret, name, args) if (!(gl##name = GetProcAddressW(dll, L"gl" L## #name))) { LOGE("[screen] no gl%s", #name); return 0; }
  GL(X)
#undef X
  delete_textures = GetProcAddressW(dll, L"glDeleteTextures"); /* optional, on allocation failure only */
  return 1;
}

static void screen_place(int x, int y, int w, int h, int rows) { pw = 0; px = x; py = y; ph = h; prows = rows; pw = w; }
void screen_hole(int x, int y, int r) { hr = 0; hx = x; hy = y; hr = r; }

static const char vertex_text[] =
  "attribute highp vec2 p; uniform highp vec2 part; varying highp vec2 v;"
  "void main() { v = vec2(p.x * 0.5 + 0.5, 1.0 - (p.y * 0.5 + 0.5) * part.y); gl_Position = vec4(p, 0.0, 1.0); }";
/* The normal app never opens a hole. Keep distance/discard out of its shader. */
#define SAMPLERS "uniform sampler2D y; uniform sampler2D c; varying highp vec2 v;"
#define CONVERT_BT601 \
  "  mediump float l = (texture2D(y, v).r - 0.0627) * 1.1644; mediump vec2 d = texture2D(c, v).ra - 0.502;" \
  "  gl_FragColor = vec4(l + 1.596 * d.y, l - 0.3918 * d.x - 0.813 * d.y, l + 2.0172 * d.x, 1.0);"
static const char fragment_text[] = SAMPLERS "void main() {" CONVERT_BT601 "}";
static const char hole_text[] = SAMPLERS "uniform highp vec3 hole; void main() {"
  "  if (distance(gl_FragCoord.xy, hole.xy) < hole.z) discard;" CONVERT_BT601 "}";

static unsigned shader(unsigned kind, const char *text)
{
  static char why[256];
  int ok = 0;
  unsigned s = glCreateShader(kind);
  glShaderSource(s, 1, &text, 0);
  glCompileShader(s);
  glGetShaderiv(s, COMPILED, &ok);
  if (!ok) { glGetShaderInfoLog(s, sizeof why, 0, why); LOGE("[screen] shader: %s", why); }
  return ok ? s : 0;
}

static int make(shader_program *program, const char *fragment)
{
  int ok = 0;
  unsigned v = shader(VERTEX, vertex_text), f = shader(FRAGMENT, fragment);
  if (!v || !f) { LOGE("[screen] a shader does not compile"); return 0; }
  unsigned p = glCreateProgram();
  glAttachShader(p, v);
  glAttachShader(p, f);
  glBindAttribLocation(p, 0, "p");
  glLinkProgram(p);
  glGetProgramiv(p, LINKED, &ok);
  if (!ok) { LOGE("[screen] the shaders do not link"); return 0; }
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

/* Keep the previous pair bound on a Qt-only repaint. Never rotate on a repeat. */
static int upload(planes *p, int w, int h, const u8 *y, const u8 *uv, int fresh)
{
  int resize = w != p->w || h != p->h;
  if (!p->id[0] && !create_planes(p)) { glGetError(); return 0; }
  glActiveTexture(TEXTURE0 + 1);
  glBindTexture(TEXTURE_2D, p->id[1]);
  if (resize) glTexImage2D(TEXTURE_2D, 0, LUMINANCE_ALPHA, w / 2, h / 2, 0, LUMINANCE_ALPHA, UNSIGNED_BYTE, uv);
  else if (fresh) glTexSubImage2D(TEXTURE_2D, 0, 0, 0, w / 2, h / 2, LUMINANCE_ALPHA, UNSIGNED_BYTE, uv);
  glActiveTexture(TEXTURE0);
  glBindTexture(TEXTURE_2D, p->id[0]);
  if (resize) glTexImage2D(TEXTURE_2D, 0, LUMINANCE, w, h, 0, LUMINANCE, UNSIGNED_BYTE, y);
  else if (fresh) glTexSubImage2D(TEXTURE_2D, 0, 0, 0, w, h, LUMINANCE, UNSIGNED_BYTE, y);
  if (resize) {
    unsigned error = glGetError();
    LOG("[screen] textures of %dx%d, OpenGL error %u", w, h, error);
    if (error) { p->w = p->h = 0; return 0; }
    p->w = w; p->h = h;
  }
  return 1;
}

static int bind_picture(int w, int h, const u8 *y, const u8 *uv, int fresh)
{
  int next = fresh && !single && textures[current].w ? 1 - current : current;
  if (!upload(&textures[next], w, h, y, uv, fresh)) {
    if (single || !textures[0].id[0]) return 0;
    /* The second pair is optional. Release it before retrying even if the
     * failure was a resize of the first pair with both pairs allocated. */
    single = 1;
    if (delete_textures) delete_textures(2, textures[1].id);
    memset(&textures[1], 0, sizeof textures[1]);
    LOG("[screen] single texture pair fallback");
    next = 0;
    if (!upload(&textures[0], w, h, y, uv, 1)) return 0;
  }
  current = next;
  return 1;
}

/* Draw and swap are direct callbacks from the same render loop. The
 * GUI reads atomic counters and a short locked snapshot of the times. */
static u32 requested, fresh_swaps, fps_corner;
unsigned screen_fresh_draws(void) { return __atomic_load_n(&screen_drawn, __ATOMIC_RELAXED); }
unsigned screen_fresh_swaps(void) { return __atomic_load_n(&fresh_swaps, __ATOMIC_RELAXED); }
void screen_fps_corner(int on) { __atomic_store_n(&fps_corner, !!on, __ATOMIC_RELAXED); }
static struct { u32 ready, end, wait, upload, submit; int waited; } pending;
static struct {
  u32 start, last, fresh, gaps, late, idle, max, waits, wait, upload, submit, swap;
} pace;

void screen_requested(void)
{
  u32 empty = 0, now = GetTickCount();
  __atomic_compare_exchange_n(&requested, &empty, now, 0, __ATOMIC_RELAXED, __ATOMIC_RELAXED);
}

static u32 average(u32 total, u32 count) { return count ? (total + count / 2) / count : 0; }

void screen_swapped(void)
{
  if (!pending.ready) return;
  pending.ready = 0;
  /* Never count a repaint of the counter itself, or a repeat of the last frame. */
  __atomic_add_fetch(&fresh_swaps, 1u, __ATOMIC_RELAXED);
  u32 now = GetTickCount();
  /* Host elapsed time only. Never force completion of asynchronous GL work. */
  lock_in(&timing_lock);
  times.swaps++;
  if (pending.waited) { times.waits++; times.wait += pending.wait; }
  times.upload += pending.upload;
  times.submit += pending.submit;
  times.swap += now - pending.end;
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
  pace.upload += pending.upload;
  pace.submit += pending.submit;
  pace.swap += now - pending.end;
  u32 span = now - pace.start;
  if (span < 5000) return;
  LOG("[pace] span=%u fresh=%u gaps=%u late=%u idle=%u wait=%u upload=%u submit=%u swap=%u max=%u pairs=%u",
      span, pace.fresh, pace.gaps, pace.late, pace.idle, average(pace.wait, pace.waits),
      average(pace.upload, pace.fresh), average(pace.submit, pace.fresh), average(pace.swap, pace.fresh),
      pace.max, textures[1].w ? 2u : 1u);
  memset(&pace, 0, sizeof pace);
  pace.start = pace.last = now;
}

/* afterRendering paints over QML. Leave exactly the opaque QML badge uncovered,
 * without adding a full-screen fragment test, another draw call or a rescale.
 * UVs are derived from position in the vertex shader, including the two bends. */
#define CUT_X (1.0f - 2.0f * 288 / FULL_W)
#define CUT_Y (1.0f - 2.0f * 48 / FULL_H)
static const float with_counter[] = { -1, 1, CUT_X, 1, -1, -1, CUT_X, CUT_Y, 1, -1, 1, CUT_Y };

void screen_draw(void)
{
  static const float corners[] = { -1, -1, 1, -1, -1, 1, 1, 1 };
  static const unsigned switches[] = { BLEND, DEPTH, SCISSOR, CULL, STENCIL };
  static u32 told, slow;
  int fresh = 0, w = pw, h = ph, rows = prows, cw = 0, ch = 0, view[4], prog, buffer, unit, bound, bound1, attrib, align;
  unsigned char on[5];
  const u8 *uv = 0;
  u32 request = __atomic_exchange_n(&requested, 0, __ATOMIC_RELAXED);
  pending.ready = 0;
  if (state < 0 || w <= 0 || h <= 0) return;
  const u8 *luma = video_take(&uv, &cw, &ch, &fresh);
  if (!luma) return;
  u32 t = GetTickCount(), upload_ms = 0;

  glGetIntegerv(VIEWPORT, view);
  glGetIntegerv(PROGRAM, &prog);
  glGetIntegerv(ARRAY_BINDING, &buffer);
  glGetIntegerv(ACTIVE, &unit);
  glGetIntegerv(ALIGNMENT, &align);
  glActiveTexture(TEXTURE0 + 1);
  glGetIntegerv(TEX_BINDING, &bound1);
  glActiveTexture(TEXTURE0);
  glGetIntegerv(TEX_BINDING, &bound);
  glGetVertexAttribiv(0, ATTRIB_ENABLED, &attrib);
  for (int i = 0; i < 5; i++) if ((on[i] = glIsEnabled(switches[i]))) glDisable(switches[i]);

  int first = !state;
  if (first) {
    state = make(&plain, fragment_text) || make(&masked, hole_text) ? 1 : -1;
    LOG("[screen] set up, OpenGL error %u", glGetError());
  }
  if (state > 0) {
    int radius = hr;
    if (radius && !masked.id && !mask_failed) mask_failed = !make(&masked, hole_text);
    shader_program *program = (radius && masked.id) || !plain.id ? &masked : &plain;
    glUseProgram(program->id);
    glPixelStorei(ALIGNMENT, cw & 3 ? 1 : 4);
    u32 begin = GetTickCount();
    if (!bind_picture(cw, ch, luma, uv, fresh)) {
      LOGE("[screen] texture allocation failed");
      goto restore;
    }
    upload_ms = GetTickCount() - begin;
    const float part[2] = { 1.0f, rows > 0 && rows < ch ? (float)rows / (float)ch : 1.0f };
    glUniform2fv(program->part, 1, part);
    if (program == &masked) {
      const float hole[3] = { (float)hx, (float)(view[3] - hy), (float)radius };
      glUniform3fv(program->hole, 1, hole);
    }
    glViewport(px, view[3] - py - h, w, h);            /* OpenGL counts from the bottom */
    glBindBuffer(ARRAY_BUFFER, 0);
    glEnableVertexAttribArray(0);
    int counter = !rows && w == FULL_W && h == FULL_H && px == FULL_X && py == FULL_Y
                  && __atomic_load_n(&fps_corner, __ATOMIC_RELAXED);
    glVertexAttribPointer(0, 2, FLOAT, 0, 0, counter ? with_counter : corners);
    glDrawArrays(TRIANGLE_STRIP, 0, counter ? 6 : 4);
    if (fresh) {
      __atomic_add_fetch(&screen_drawn, 1u, __ATOMIC_RELAXED);
      video_drawn();
      pending.ready = 1;
    }
    if (first) LOG("[screen] first picture drawn at %d,%d %dx%d, window %dx%d, OpenGL error %u", px, py, w, h, view[2], view[3], glGetError());
  }

restore:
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
    pending.wait = t - request;
    pending.waited = request && pending.wait < 1000;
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
  if (place == PLACE_NONE || carplay_live != LIVE_YES || !cw || w <= 0 || h <= 0) { screen_place(0, 0, 0, 0, 0); return 0; }
  if (place == PLACE_FULL) { screen_place(carplay_x, carplay_y, cw, ch, 0); return 1; }
  int rows = (int)((u32)(h * cw) / (u32)w);
  if (rows > ch) { rows = ch; h = (int)((u32)(w * ch) / (u32)cw); }
  screen_place(x, y, w, h, rows);
  return 1;
}
