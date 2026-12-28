/* egl_path.c - optional, render-thread-only NV12 imports for IHU 3.2.
 * Adapted from nis057489/Sensus-CarPlay-Core@460f10a4a0f9149c384a7d5e0751bf88496d4f23
 * core/{shared,display,screen}.c. GPL-2.0, see ../NOTICE.txt and ../LICENSE.
 *
 * Only the program address of a pixmap allocated to this app, or a buffer
 * allocated to this decoder, may back an image. No display layer, register,
 * kernel memory mapping, or physical address is used here.
 *
 * Only the render thread uses GL. A view lives for an OMX allocation, a
 * token for one completed frame. Only a live loan can be sampled. A fence
 * or glFinish must complete before returning the loan for refill. All
 * cached views must be detached before OMX frees the underlying storage.
 */
#include "egl_path.h"
#if S90_SHARED

enum {
  PIXMAP = 0x30b0, PRESERVED = 0x30d2, NONE = 0x3038, EGL_EXTENSIONS = 0x3055,
  FENCE = 0x30f9, SIGNALED = 0x30f6, TIMEOUT = 0x30f5, GL_EXTENSIONS = 0x1f03,
  TEXTURE0 = 0x84c0, TEX = 0x0de1, MAG = 0x2800, MIN = 0x2801, WRAP_S = 0x2802, WRAP_T = 0x2803,
  NEAREST = 0x2600, CLAMP = 0x812f, VERTEX = 0x8b31, FRAGMENT = 0x8b30, COMPILED = 0x8b81,
  LINKED = 0x8b82, FRAMEBUFFER = 0x8d40, PREV_FRAMEBUFFER = 0x8ca6, COLOR = 0x8ce0,
  COMPLETE = 0x8cd5, RGBA = 0x1908, BYTE_TYPE = 0x1401, FLOAT_TYPE = 0x1406, STRIP = 5,
  ARRAY_BUFFER = 0x8892, ATTRIB_BUFFER = 0x889f, ATTRIB_POINTER = 0x8645,
  ATTRIB_SIZE = 0x8623, ATTRIB_STRIDE = 0x8624, ATTRIB_TYPE = 0x8625, ATTRIB_NORMALIZED = 0x886a,
  PACK_ALIGNMENT = 0x0d05, SHARES = 4, STRIDE = 768, Y_ROWS = 896,
  ALL_ROWS = Y_ROWS * 3 / 2, TEST_H = 16, SAMPLE_STEP = 34
};

/* Resolve optional functions separately from the 0.1.14 renderer. No float
 * crosses the CE ABI by value. Keep the module handles for the program life. */
#define GL_API(X) \
  X(const char *,GetString,(u32)) X(u32,GetError,(void)) X(void,GetIntegerv,(u32,int *)) \
  X(void,GetVertexAttribiv,(u32,u32,int *)) X(void,GetVertexAttribPointerv,(u32,u32,void **)) \
  X(void,VertexAttribPointer,(u32,int,u32,u8,int,const void *)) X(void,BindBuffer,(u32,u32)) \
  X(void,EnableVertexAttribArray,(u32)) X(void,DrawArrays,(u32,int,int)) X(void,Viewport,(int,int,int,int)) \
  X(void,GenTextures,(int,u32 *)) X(void,BindTexture,(u32,u32)) X(void,ActiveTexture,(u32)) \
  X(void,TexParameteri,(u32,u32,int)) X(void,DeleteTextures,(int,const u32 *)) \
  X(void,TexImage2D,(u32,int,int,int,int,int,u32,u32,const void *)) \
  X(void,GenFramebuffers,(int,u32 *)) X(void,DeleteFramebuffers,(int,const u32 *)) \
  X(void,BindFramebuffer,(u32,u32)) X(void,FramebufferTexture2D,(u32,u32,u32,u32,int)) \
  X(u32,CheckFramebufferStatus,(u32)) X(void,ReadPixels,(int,int,int,int,u32,u32,void *)) \
  X(void,PixelStorei,(u32,int)) X(void,Flush,(void)) X(void,Finish,(void)) \
  X(u32,CreateShader,(u32)) X(void,ShaderSource,(u32,int,const char *const *,const int *)) \
  X(void,CompileShader,(u32)) X(void,GetShaderiv,(u32,u32,int *)) X(void,DeleteShader,(u32)) \
  X(u32,CreateProgram,(void)) X(void,AttachShader,(u32,u32)) X(void,LinkProgram,(u32)) \
  X(void,BindAttribLocation,(u32,u32,const char *)) X(void,GetProgramiv,(u32,u32,int *)) \
  X(void,DeleteProgram,(u32)) X(void,UseProgram,(u32)) X(int,GetUniformLocation,(u32,const char *)) \
  X(void,Uniform1i,(int,int)) X(void,Uniform2fv,(int,int,const float *))
#define DECL(ret,name,args) static ret (*gl##name) args;
GL_API(DECL)
#undef DECL
static struct {
  void *(*display)(void), *(*context)(void), *(*find)(const char *);
  const char *(*query)(void *, int);
  void *(*make)(void *, void *, u32, void *, const int *);
  u32 (*end)(void *,void *);
  void (*target)(u32,void *);
  void *(*fence)(void *,u32,const int *);
  int (*poll)(void *,void *,int,u64);
  u32 (*discard)(void *,void *);
  void *(*allocate)(int,int,u32 *), *(*release)(void *);
  DWORD (*region)(const void *,void *,DWORD);
} api;

static HANDLE gl_library, egl_library;
static u32 sync_flags;
u32 egl_sync_flags(void) { return sync_flags; }
static int testing, issue, synchronous;
int egl_issue(void) { return issue; }
int egl_sync_only(void) { return synchronous; }
static int libraries(void)
{
  static int tried;
  if (tried) return tried > 0;
  tried = -1;
  HANDLE gl = LoadLibraryW(L"libGLESv2.dll"), e = LoadLibraryW(L"libEGL.dll");
  HANDLE ce = LoadLibraryW(L"coredll.dll");
  if (!gl || !e || !ce) return 0;
  api.region = GetProcAddressW(ce,L"VirtualQuery");
  if (!api.region) return 0;
  gl_library = gl;
  egl_library = e;
#define RESOLVE(ret,name,args) if (!(gl##name = GetProcAddressW(gl,L"gl" L## #name))) return 0;
  GL_API(RESOLVE)
#undef RESOLVE
  api.display = GetProcAddressW(e, L"eglGetCurrentDisplay");
  api.context = GetProcAddressW(e, L"eglGetCurrentContext");
  api.query = GetProcAddressW(e, L"eglQueryString");
  api.find = GetProcAddressW(e, L"eglGetProcAddress");
  if (!api.display || !api.context || !api.query || !api.find) return 0;
  return tried = 1;
}

static int has(const char *s, const char *extension)
{
  size_t n = strlen(extension);
  while (s && *s) {
    while (*s == ' ') ++s;
    const char *begin = s;
    while (*s && *s != ' ') ++s;
    if ((size_t)(s - begin) == n && !memcmp(begin, extension, n)) return 1;
  }
  return 0;
}

static int extensions(void *display)
{
  const char *gl = glGetString(GL_EXTENSIONS), *e = api.query(display, EGL_EXTENSIONS);
  issue = E_EXTENSION;
  if (!has(gl,"GL_OES_EGL_image") ||
      !(has(e,"EGL_KHR_image") || (has(e,"EGL_KHR_image_base") && has(e,"EGL_KHR_image_pixmap")))) return 0;
  issue = E_LIBRARY;
  api.make = api.find("eglCreateImageKHR");
  api.end = api.find("eglDestroyImageKHR");
  api.fence = api.find("eglCreateSyncKHR");
  api.poll = api.find("eglClientWaitSyncKHR");
  api.discard = api.find("eglDestroySyncKHR");
  int advertised = has(e,"EGL_KHR_fence_sync");
  if (advertised) {
    if (!api.fence) api.fence = GetProcAddressW(egl_library,L"eglCreateSyncKHR");
    if (!api.poll) api.poll = GetProcAddressW(egl_library,L"eglClientWaitSyncKHR");
    if (!api.discard) api.discard = GetProcAddressW(egl_library,L"eglDestroySyncKHR");
  }
  sync_flags = (advertised ? 256u : 0) | (api.fence ? 512u : 0) |
               (api.poll ? 1024u : 0) | (api.discard ? 2048u : 0);
  api.target = api.find("glEGLImageTargetTexture2DOES");
  if (!api.target) api.target = GetProcAddressW(gl_library, L"glEGLImageTargetTexture2DOES");
  if (!api.make || !api.end || !api.target) return 0;
  synchronous = !advertised || !api.fence || !api.poll || !api.discard;
  if (!api.allocate) {
    HANDLE g = LoadLibraryW(L"GraphicsLib.dll");
    if (!g) return 0;
    api.allocate = GetProcAddressW(g, L"NGFX_CreatePixmapSurface");
    api.release = GetProcAddressW(g, L"NGFX_DeletePixmapSurface");
  }
  return api.allocate && api.release;
}

/* screen_draw restores the original array binding, attribute enable flag,
 * GL program, viewport, texture units and tests after drawing the same HUD
 * strips for all paths. Save the attribute's pointer and own binding too. */
static struct { int valid, buffer, size, stride, type, normalized; void *pointer; } attrib;
void egl_attrib_save(void)
{
  testing = 0;
  attrib.valid = 0;
  if (!libraries() || !api.context()) return;
  glGetVertexAttribiv(0,ATTRIB_BUFFER,&attrib.buffer);
  glGetVertexAttribiv(0,ATTRIB_SIZE,&attrib.size);
  glGetVertexAttribiv(0,ATTRIB_STRIDE,&attrib.stride);
  glGetVertexAttribiv(0,ATTRIB_TYPE,&attrib.type);
  glGetVertexAttribiv(0,ATTRIB_NORMALIZED,&attrib.normalized);
  glGetVertexAttribPointerv(0,ATTRIB_POINTER,&attrib.pointer);
  attrib.valid = attrib.size >= 1 && attrib.size <= 4 && attrib.type && attrib.stride >= 0;
}
void egl_attrib_restore(void)
{
  if (!attrib.valid) return;
  glBindBuffer(ARRAY_BUFFER,(u32)attrib.buffer);
  glVertexAttribPointer(0,attrib.size,(u32)attrib.type,(u8)attrib.normalized,attrib.stride,attrib.pointer);
  attrib.valid = 0;
}

/* Journal each kind of risky import separately. Only a failed trial or a
 * second interrupted launch disables it persistently. A prior success never
 * waives this context's pixel, sync, layout, and performance checks. */
typedef struct {
  const wchar_t *attempt, *once, *good, *bad;
  int checked, active, denied, passed;
} journal;
/* 0.1.15 also cached timing vetoes as bad. Carry forward interruptions,
 * but give this release one pixel-checked initialization of its own. */
static journal share = { L"s90-egl-share-try", L"s90-egl-share-twice", L"s90-egl-share-good", L"s90-egl-share-bad16", 0,0,0,0 };
static journal direct = { L"s90-egl-direct-try", L"s90-egl-direct-twice", L"s90-egl-direct-good", L"s90-egl-direct-bad16", 0,0,0,0 };
static int pending, can_direct;
static u32 imports;
u32 egl_cached(void) { return __atomic_load_n(&imports,__ATOMIC_ACQUIRE); }
int egl_testing(void) { return testing; }
int egl_pending(void) { return __atomic_load_n(&pending,__ATOMIC_ACQUIRE); }
int egl_can_direct(void) { return __atomic_load_n(&can_direct,__ATOMIC_ACQUIRE); }
static void allow_direct(int yes) { __atomic_store_n(&can_direct,yes,__ATOMIC_RELEASE); }

static int mark(const wchar_t *name, int set)
{
  wchar_t path[340];
  int i = 0;
  if (!core || !core->data) return 0;
  for (; core->data[i] && i < 300; ++i) path[i] = core->data[i];
  if (i == 300) return 0;
  for (; *name; ++name) path[i++] = *name;
  path[i] = 0;
  int exists = GetFileAttributesW(path) != ~0u;
  if (set < 0 || exists == set) return exists || !set;
  if (!set) return DeleteFileW(path);
  HANDLE file = CreateFileW(path, GENERIC_WRITE, 0, 0, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, 0);
  if (file == INVALID_HANDLE_VALUE || !file) return 0;
  int ok = FlushFileBuffers(file);
  CloseHandle(file);
  return ok;
}
static int permitted(journal *j)
{
  if (j->checked) return !j->denied;
  j->checked = 1;
  if (mark(j->attempt,-1)) {
    int repeated = mark(j->once,-1);
    if (mark(repeated ? j->bad : j->once,1)) mark(j->attempt,0);
    LOG("[egl] interrupted route=%d repeated=%d",j == &direct ? EGL_DIRECT : EGL_SHARED,repeated);
    j->denied = 1;
  } else {
    j->denied = mark(j->bad,-1);
    if (j == &direct && mark(L"s90-egl-reuse-bad18",-1)) j->denied = 1;
    if (!j->denied && mark(j->once,-1))
      j->denied = mark(j == &share ? L"s90-egl-share-bad" : L"s90-egl-direct-bad",-1);
    LOG("[egl] cache route=%d good=%d bad=%d",j == &direct ? EGL_DIRECT : EGL_SHARED, mark(j->good,-1),j->denied);
  }
  return !j->denied;
}
static int begin(journal *j)
{
  if (j->active) return 1;
  if (permitted(j) && mark(j->attempt,1)) return j->active = 1;
  j->denied = 1;
  return 0;
}
void egl_result(int route, int good)
{
  journal *j = route == EGL_DIRECT ? &direct : &share;
  if (j->passed == good && !j->active && (good || j->denied)) return;
  j->passed = good;
  if (!good) j->denied = 1;
  if (!good || mark(j->good,1)) {
    if (good) mark(j->once,0);
    else { mark(j->good,0); mark(j->bad,1); }
    if (j->active) mark(j->attempt,0);
    j->active = 0;
  }
  allow_direct(S90_DIRECT && share.passed && !share.denied && permitted(&direct));
  LOG("[egl] result route=%d good=%d at=%u",route,good,GetTickCount());
}

/* A 192-wide texel row holds 768 NV12 bytes. Luma is sampled exactly
 * one-to-one. Reproduce linear UV filtering at pixel centres, clamping
 * neighbours to the visible image before the packed texture is sampled. */
static const char vertex_code[] =
  "attribute highp vec2 p; uniform highp vec2 part; varying highp vec2 v;"
  "void main() { v = vec2(p.x * 0.5 + 0.5, 1.0 - (p.y * 0.5 + 0.5) * part.y); gl_Position = vec4(p, 0.0, 1.0); }";
#define COLOURS \
  "  l = (l - 0.0627) * 1.1644; d -= 0.502;" \
  "  gl_FragColor = vec4(l + 1.596 * d.y, l - 0.3918 * d.x - 0.813 * d.y, l + 2.0172 * d.x, 1.0);" \
  "}"
#define SHARE_HEAD "uniform sampler2D y; uniform highp vec2 size; uniform highp vec2 rows; varying highp vec2 v;" \
  "mediump vec4 four(highp float at, highp float row) { return texture2D(y, vec2((at + 0.5) / 192.0, (row + 0.5) / rows.y)).BYTES; }" \
  "mediump vec2 pair(highp vec2 p) {" \
  "  p = clamp(p, vec2(0.0), size * 0.5 - 1.0);" \
  "  highp float at = floor(p.x * 0.5); mediump vec4 t = four(at, rows.x + p.y);" \
  "  return p.x - at * 2.0 < 0.5 ? t.xy : t.zw;" \
  "}"
#define FROM_ONE \
  "  highp vec2 spot = floor(v * size); highp float at = floor(spot.x * 0.25), k = spot.x - at * 4.0;" \
  "  mediump vec4 t = four(at, spot.y); mediump float l = k < 1.5 ? (k < 0.5 ? t.x : t.y) : (k < 2.5 ? t.z : t.w);" \
  "  highp vec2 p = spot * 0.5 - 0.25, p0 = floor(p); mediump vec2 f = p - p0;" \
  "  mediump vec2 d = mix(mix(pair(p0), pair(p0 + vec2(1.0, 0.0)), f.x), mix(pair(p0 + vec2(0.0, 1.0)), pair(p0 + vec2(1.0, 1.0)), f.x), f.y);"

#define SHADER(order) "#define BYTES " order "\n" SHARE_HEAD "void main() {" FROM_ONE COLOURS
static const char *const fragments[] = { SHADER("bgra"), SHADER("rgba") };

typedef struct {
  void *surface, *image, *sync;
  u32 texture, address, rows, stream, token, allocated, descriptor[8], pixmap[4];
#if S90_DIRECT
  u8 initial[FULL_H / TEST_H][(FULL_W + SAMPLE_STEP - 1)/SAMPLE_STEP];
#endif
  int uncertain;
} slot;
static struct {
  void *display, *context;
  slot shared[SHARES], output[OMX_BUFFER_LIMIT], *current, *previous, *bound;
  u32 program, target, fb, verified, checks, copied, lent, used, reuse_checked;
  int part, size, rows, ready, disabled, looks, order;
} g;

static int current(void) { return g.context && api.context() == g.context && api.display() == g.display; }
static int error(void)
{
  u32 e = glGetError();
  if (!e) return 0;
  for (int i = 0; i < 8 && glGetError(); ++i) {}
  LOG("[egl] gl_error=%x",e);
  return 1;
}
static u32 compile(u32 kind, const char *text)
{
  int ok = 0;
  u32 id = glCreateShader(kind);
  if (!id) return 0;
  glShaderSource(id,1,&text,0);
  glCompileShader(id);
  glGetShaderiv(id,COMPILED,&ok);
  if (!ok) { glDeleteShader(id); return 0; }
  return id;
}
static int link_program(int order)
{
  if (g.program) { glDeleteProgram(g.program); g.program = 0; }
  u32 vs = compile(VERTEX,vertex_code), fs = compile(FRAGMENT,fragments[order]);
  int ok = 0;
  if (vs && fs && (g.program = glCreateProgram())) {
    glAttachShader(g.program,vs);
    glAttachShader(g.program,fs);
    glBindAttribLocation(g.program,0,"p");
    glLinkProgram(g.program);
    glGetProgramiv(g.program,LINKED,&ok);
  }
  if (vs) glDeleteShader(vs);
  if (fs) glDeleteShader(fs);
  if (!ok) return 0;
  glUseProgram(g.program);
  int sampler = glGetUniformLocation(g.program,"y");
  g.part = glGetUniformLocation(g.program,"part");
  g.size = glGetUniformLocation(g.program,"size");
  g.rows = glGetUniformLocation(g.program,"rows");
  if (sampler < 0 || g.part < 0 || g.size < 0 || g.rows < 0) return 0;
  glUniform1i(sampler,0);
  g.order = order;
  return !error();
}
static int texture(u32 *name)
{
  glGenTextures(1,name);
  if (!*name) return 0;
  glBindTexture(TEX,*name);
  glTexParameteri(TEX,MIN,NEAREST); glTexParameteri(TEX,MAG,NEAREST);
  glTexParameteri(TEX,WRAP_S,CLAMP); glTexParameteri(TEX,WRAP_T,CLAMP);
  return !error();
}
static int image(slot *s, u32 address, u32 rows)
{
  static const int attributes[] = { PRESERVED,1,NONE };
  if (address < 65536 || (address & 15) || rows < FULL_H || rows > 1024 ||
      (rows & 1) || address > ~0u - STRIDE * rows * 3/2) return 0;
  s->address = address; s->rows = rows;
  s->pixmap[0] = STRIDE / 4; s->pixmap[1] = rows * 3/2;
  s->pixmap[2] = 2; s->pixmap[3] = address;
  /* A non-preserved import could destroy a live OMX frame. */
  s->image = api.make(g.display,0,PIXMAP,s->pixmap,attributes);
  /* We fill the private pixmap after import. Never discard OMX contents. */
  if (!s->image && s->surface) s->image = api.make(g.display,0,PIXMAP,s->pixmap,0);
  if (!s->image || !texture(&s->texture)) return 0;
  api.target(TEX,s->image);
  return !error();
}
/* Only query the exact virtual address returned for our own surface. CE's
 * 32-bit MEMORY_BASIC_INFORMATION describes a run of equally protected
 * pages. Reject an ambiguous or split region before even writing a pattern. */
static int writable_surface(u32 address)
{
  enum { COMMITTED = 0x1000, RW = 4, NOCACHE = 0x200, WRITECOMBINE = 0x400 };
  struct { u32 base, allocation, initial, bytes, state, protection, type; } m = {0};
  if (address < 65536 || (address & 15) || address > ~0u - STRIDE*ALL_ROWS) return 0;
  if (api.region((const void *)address,&m,sizeof m) != sizeof m || m.state != COMMITTED ||
      (m.protection & ~(NOCACHE | WRITECOMBINE)) != RW || !m.base || m.base > address ||
      !m.allocation || m.allocation > m.base || m.bytes > ~0u - m.base) return 0;
  return address + STRIDE*ALL_ROWS <= m.base + m.bytes;
}
static int surface(int index)
{
  slot *s = &g.shared[index];
  u32 *d = s->descriptor;
  s->surface = api.allocate(STRIDE / 4,ALL_ROWS,d);
  if (!s->surface || d[0] != STRIDE / 4 || d[1] != ALL_ROWS || (d[2] != 0 && d[2] != 2) ||
      !writable_surface(d[3])) return 0;
  for (int i = 0; i < index; ++i) {
    u32 a = g.shared[i].address, b = d[3];
    if ((a > b ? a-b : b-a) < STRIDE * ALL_ROWS) return 0;
  }
  return image(s,d[3],Y_ROWS);
}
static int bind(const slot *s, int height, int end)
{
  const float part[2] = { 1, (float)height / (float)end };
  const float size[2] = { FULL_W, (float)end };
  const float rows[2] = { (float)s->rows, (float)(s->rows * 3/2) };
  glActiveTexture(TEXTURE0);
  glUseProgram(g.program);
  glUniform2fv(g.part,1,part);
  glUniform2fv(g.size,1,size);
  glUniform2fv(g.rows,1,rows);
  glBindTexture(TEX,s->texture);
  return !error();
}

/* Fixed scratch memory is shared by all tests on the Qt thread. The last
 * row of UV is clamped, the first needs its preceding neighbour. */
static u8 expected_y[TEST_H][FULL_W], expected_uv[TEST_H/2 + 1][FULL_W];
static u8 got[TEST_H][FULL_W][4];
static void publish_bytes(const u8 *end)
{
  __atomic_thread_fence(__ATOMIC_SEQ_CST);
  (void)*(volatile const u8 *)(end - 1);
}
static void pattern(const slot *s, int end, int n)
{
  u8 *y = (u8 *)s->address + (end - TEST_H) * STRIDE;
  u8 *uv = (u8 *)s->address + (Y_ROWS + (end - TEST_H)/2) * STRIDE;
  for (int row = 0; row < TEST_H; ++row) {
    for (int x = 0; x < FULL_W; ++x) expected_y[row][x] = (u8)(16 + (x*13 + row*29 + n*57) % 220);
    copy_fast(y + row*STRIDE,expected_y[row],FULL_W);
    memset(y + row*STRIDE + FULL_W,0xff,STRIDE-FULL_W);
  }
  for (int row = -(end > TEST_H); row < TEST_H/2; ++row) {
    for (int x = 0; x < FULL_W; ++x) expected_uv[row+1][x] = (u8)(64 + (x*37 + (row+1)*11 + n*23) % 128);
    copy_fast(uv + row*STRIDE,expected_uv[row+1],FULL_W);
    memset(uv + row*STRIDE + FULL_W,0,STRIDE-FULL_W);
  }
  if (end == TEST_H) memcpy(expected_uv[0],expected_uv[1],FULL_W);
  publish_bytes(uv + TEST_H/2*STRIDE);
}
static int chroma(const u8 *const uv[], int x, int y, int channel)
{
  int px = x/2, py = y/2+1, qx = px + ((x&1) ? 1 : -1), qy = py + ((y&1) ? 1 : -1);
  if (qx < 0 || qx >= FULL_W/2) qx = px;
  if (qy > TEST_H/2) qy = py;
  int a = 2*px + channel, b = 2*qx + channel;
  return 9*uv[py][a] + 3*uv[py][b] + 3*uv[qy][a] + uv[qy][b] - 16*128;
}
static int mismatch(int actual, int reference)
{
  reference = reference < 0 ? 0 : reference > 255 ? 255 : reference;
  return actual > reference + 3 || actual < reference - 3;
}
/* Only draw after verifying that the nonzero test FBO really is bound.
 * Keep it around for the direct probe. Saving PACK_ALIGNMENT is important
 * with tightly packed readback. A failed GL read cannot validate old data. */
static int offscreen(void)
{
  if (!g.target) {
    if (!texture(&g.target)) return 0;
    glTexImage2D(TEX,0,RGBA,FULL_W,TEST_H,0,RGBA,BYTE_TYPE,0);
    glGenFramebuffers(1,&g.fb);
  }
  if (!g.fb || error()) return 0;
  glBindFramebuffer(FRAMEBUFFER,g.fb);
  int actual = 0;
  glGetIntegerv(PREV_FRAMEBUFFER,&actual);
  if ((u32)actual != g.fb || error()) return 0;
  glFramebufferTexture2D(FRAMEBUFFER,COLOR,TEX,g.target,0);
  return glCheckFramebufferStatus(FRAMEBUFFER) == COMPLETE && !error();
}
static int test(slot *s, int end, const video_frame *loan)
{
  static const float corners[] = { -1,-1, 1,-1, -1,1, 1,1 };
  int previous = 0, pack = 4, match = 0;
  glGetIntegerv(PREV_FRAMEBUFFER,&previous);
  glGetIntegerv(PACK_ALIGNMENT,&pack);
  if (error()) return 0;
  ++g.checks;
  if (offscreen() && bind(s,TEST_H,end)) {
    glPixelStorei(PACK_ALIGNMENT,4);
    glViewport(0,0,FULL_W,TEST_H);
    glBindBuffer(ARRAY_BUFFER,0);
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0,2,FLOAT_TYPE,0,0,corners);
    memset(got,0,sizeof got);
    s->uncertain = 1;
    glDrawArrays(STRIP,0,4);
    glReadPixels(0,0,FULL_W,TEST_H,RGBA,BYTE_TYPE,got);
    if (!error()) {
      s->uncertain = 0;
      match = 1;
      /* Compare the probe in place, while the renderer still owns the
       * decoder output. Never stage even the sample in a second NV12 buffer. */
      int first = end - TEST_H;
      const u8 *uv[TEST_H/2 + 1];
      for (int i = 0; i <= TEST_H/2; ++i) {
        int row = first/2 + i - 1;
        uv[i] = loan ? loan->uv + (row < 0 ? 0 : row)*STRIDE : expected_uv[i];
      }
      for (int y = 0; y < TEST_H; ++y) {
        const u8 *line = loan ? loan->y + (first+y)*STRIDE : expected_y[y];
        for (int x = 0; x < FULL_W; ++x) {
          const u8 *p = got[TEST_H-1-y][x];
          int l = (line[x] - 16)*298;
          int u = chroma(uv,x,y,0), v = chroma(uv,x,y,1);
          if (mismatch(p[0],(l + 409*v/16)/256) || mismatch(p[1],(l - (100*u + 208*v)/16)/256) ||
              mismatch(p[2],(l + 516*u/16)/256) || p[3] != 255) match = 0;
        }
      }
    }
  }
  glBindFramebuffer(FRAMEBUFFER,(u32)previous);
  glPixelStorei(PACK_ALIGNMENT,pack);
  if (error()) { g.disabled = 1; return 0; }
  return match;
}

static void finish_read(slot *s)
{
  u32 start = GetTickCount();
  glFinish();
  if (s->token) screen_egl_cost(COST_FINISH,start,GetTickCount()-start);
}

/* A slot can return to the CPU only when the fence for its LAST draw has
 * signalled. glFinish is an error path for a missing fence (or failed
 * readback). Drivers without fences complete every draw in egl_submit.
 * A timed-out fence never authorizes reuse. */
static int signalled(slot *s, u64 wait_ns)
{
  if (s->uncertain) {
    if (s->uncertain > 1 || !current()) return 0;
    finish_read(s);
    if (error() || !current()) { s->uncertain = 2; return 0; }
    s->uncertain = 0;
  }
  if (!s->sync) return 1;
  int status = api.poll(g.display,s->sync,0,wait_ns);
  if (status == TIMEOUT) return 0;
  if (status != SIGNALED || !api.discard(g.display,s->sync)) { g.disabled = 1; return 0; }
  s->sync = 0;
  return 1;
}

/* The idle view has no token. It must not be sampled again until OMX
 * hands us a new completed frame from that same allocation. */
static void retire(slot *s)
{
  if (s->token) {
    u32 token = s->token;
    s->token = 0;
    video_gpu_done(s->stream,token);
  }
}

static int destroy(slot *s)
{
  if (s->sync || s->uncertain) return 0;
  if (s->texture) {
    glDeleteTextures(1,&s->texture);
    if (error()) return 0;
    s->texture = 0;
  }
  if (s->image) {
    if (!api.end(g.display,s->image)) return 0;
    s->image = 0;
    if (!s->surface) __atomic_sub_fetch(&imports,1u,__ATOMIC_RELEASE);
  }
  if (s->surface) api.release(s->surface);
  retire(s);
  memset(s,0,sizeof *s);
  return 1;
}

static int detach(slot *s)
{
  if (!s->image || s->surface) return destroy(s);
  u32 start = GetTickCount();
  int ok = destroy(s);
  screen_egl_cost(COST_DESTROY,start,GetTickCount()-start);
  return ok;
}

void egl_poll(void)
{
  if (!g.ready || g.disabled) return;
  if (!current()) { g.disabled = 1; allow_direct(0); return; }
  for (u32 i = 0; i < g.used; ++i) {
    slot *s = g.output + i;
    if (s->token && s != g.current && s != g.previous && signalled(s,0)) retire(s);
  }
  for (int i = 0; i < SHARES; ++i) {
    slot *s = g.shared + i;
    if (s != g.current && s != g.previous) signalled(s,0);
  }
  if (g.disabled) allow_direct(0);
}

int egl_close(void)
{
  if (!egl_pending()) return 1;
  g.ready = 0;
  /* Never delete old GL names in a different context, or treat losing
   * Qt's context as permission to recycle an outstanding decoder loan. */
  if (!current()) { allow_direct(0); return 0; }
  error();
  int drained = 1;
  for (u32 i = 0; i < g.used; ++i) {
    slot *s = g.output + i;
    if (!signalled(s,2000000) || !detach(s)) drained = 0;
  }
  for (int i = 0; i < SHARES; ++i) {
    slot *s = g.shared + i;
    if (!signalled(s,2000000) || !detach(s)) drained = 0;
  }
  if (!drained) return 0;
  if (g.fb) glDeleteFramebuffers(1,&g.fb);
  if (g.target) glDeleteTextures(1,&g.target);
  if (g.program) glDeleteProgram(g.program);
  if (share.active) { mark(share.attempt,0); share.active = 0; }
  if (direct.active) { mark(direct.attempt,0); direct.active = 0; }
  LOG("[egl] close checks=%u shared_copies=%u direct_loans=%u",g.checks,g.copied,g.lent);
  memset(&g,0,sizeof g);
  __atomic_store_n(&pending,0,__ATOMIC_RELEASE);
  return 1;
}

int egl_prepare(void)
{
  issue = E_CONTEXT;
  if (egl_pending()) return g.ready && !g.disabled && current();
  sync_flags = 0;
  if (!permitted(&share)) { issue = E_BLOCKED; return 0; }
  if (!libraries()) { issue = E_LIBRARY; return 0; }
  if (!attrib.valid) { issue = E_GL; return 0; }
  void *context = api.context(), *display = api.display();
  if (!context || !display || !extensions(display)) return 0;
  if (error()) { issue = E_GL; return 0; }
  if (!begin(&share)) { issue = E_JOURNAL; return 0; }
  testing = 1;
  g.context = context; g.display = display;
  __atomic_store_n(&pending,1,__ATOMIC_RELEASE);
  glActiveTexture(TEXTURE0);
  issue = E_IMAGE;
  for (int i = 0; i < SHARES; ++i) if (!surface(i)) goto failed;
  for (int order = 0; order < 2; ++order) {
    issue = E_SHADER;
    if (!link_program(order)) goto failed;
    issue = E_PIXELS;
    /* Top and bottom, both horizontal edges, all four surfaces, then
     * overwrite the first. A stale texture or dirty padding cannot pass. */
    int pass = 1;
    for (int i = 0; i <= SHARES; ++i) {
      slot *s = &g.shared[i % SHARES];
      int end = i ? FULL_H : TEST_H;
      pattern(s,end,i);
      if (!test(s,end,0)) {
        if (i || s->uncertain || g.disabled) goto failed;
        pass = 0;
        break;
      }
    }
    if (pass) {
      LOG("[egl] verified order=%d tests=%u",order,g.checks);
      issue = synchronous ? E_EXTENSION : E_OK;
      g.ready = 1;
      return 1;
    }
  }
failed:
  LOG("[egl] shared initialization rejected checks=%u",g.checks);
  egl_result(EGL_SHARED,0);
  egl_close();
  return 0;
}

static int source(const video_frame *f)
{
  if (!f || !f->fresh || !f->direct || !f->token || !f->stream || f->stream != video_stream_id() ||
      (f->route != EGL_SHARED && f->route != EGL_DIRECT) || f->w != FULL_W || f->h != FULL_H ||
      f->pitch < FULL_W || f->pitch > MAX_PITCH || f->pitch % 4 ||
      f->rows < FULL_H || f->rows > 1024 || (f->rows & 1) ||
      (u32)f->y < 65536 || ((u32)f->y & 15) || f->extent > f->allocated ||
      (u32)f->y > ~0u - f->allocated || f->extent < (u32)f->pitch * (f->rows + FULL_H/2) ||
      f->uv != f->y + f->pitch*f->rows) return 0;
  /* The app surfaces are distinct from each decoder allocation. Reject
   * aliasing before writing any part of the destination. */
  for (int i = 0; i < SHARES; ++i) {
    u32 at = g.shared[i].address;
    if ((u32)f->y < at + STRIDE*ALL_ROWS && (u32)f->y + f->allocated > at) return 0;
  }
  return 1;
}

#if S90_DIRECT
/* Find visible variation, never count a blank image as evidence of import. */
static int sample(const video_frame *f)
{
  int last = 0, contrast = 40;
  for (int y = 0; y <= FULL_H - TEST_H; y += TEST_H) {
    const u8 *line = f->y + (y+3)*STRIDE;
    int low = 255, high = 0;
    for (int x = 0; x < FULL_W; x += 5) {
      if (line[x] < low) low = line[x];
      if (line[x] > high) high = line[x];
    }
    if (high-low > contrast) { contrast = high-low; last = y+TEST_H; }
  }
  return last;
}
/* Static screens can match a stale snapshot across many refills. Only
 * read back a reused view once the same allocation has changed. */
static int changed_band(slot *s, const video_frame *f, int hit)
{
  for (int y = 0; y <= FULL_H - TEST_H; y += TEST_H) {
    const u8 *line = f->y + (y+3)*STRIDE;
    int low = 255, high = 0, changes = 0;
    u8 *initial = s->initial[y/TEST_H];
    for (int x = 0; x < FULL_W; x += SAMPLE_STEP) {
      int value = line[x];
      if (!hit) { initial[x/SAMPLE_STEP] = (u8)value; continue; }
      /* Ignore isolated noise and differences below the RGB tolerance. */
      int delta = value - initial[x/SAMPLE_STEP];
      if (delta >= 5 || delta <= -5) ++changes;
      if (value < low) low = value;
      if (value > high) high = value;
    }
    if (changes >= 2 && high-low > 40) return y+TEST_H;
  }
  return 0;
}
static void take(slot *s, const video_frame *f)
{
  s->stream = f->stream;
  s->token = f->token;
  video_gpu_hold(f);
  ++g.lent;
}
static int direct_bind(const video_frame *f, int height)
{
  issue = E_SOURCE;
  if (f->route != EGL_DIRECT || !egl_can_direct() || f->pitch != STRIDE ||
      f->allocated < STRIDE * f->rows * 3/2 || direct.denied) return 0;
  if (f->output_index >= OMX_BUFFER_LIMIT) return 0;
  slot *s = g.output + f->output_index;
  int hit = s->image != 0;
  if (s->token || s->sync || s->uncertain || s == g.current || s == g.previous ||
      (hit && (!s->texture || s->stream != f->stream || s->address != (u32)f->y ||
               s->rows != f->rows || s->allocated != f->allocated))) return 0;
  int end = 0;
  if (g.verified != f->stream) {
    /* A blank loading screen must not disable import for the whole drive. */
    if (g.looks >= 24) {
      if (++g.looks < 40) return EGL_BUSY;
      g.looks = 24;
    }
    testing = 1;
    end = sample(f);
    if (!end) {
      if (g.looks < 24 && ++g.looks == 24) LOG("[egl] waiting for informative pixels");
      return EGL_BUSY;
    }
    if (!begin(&direct)) { issue = E_JOURNAL; allow_direct(0); return 0; }
  }
  if (!g.reuse_checked) {
    int changed = changed_band(s,f,hit);
    if (changed) { end = changed; testing = 1; }
  }
  int ok = hit;
  if (!hit) {
    if (g.used <= f->output_index) g.used = f->output_index + 1;
    s->stream = f->stream;
    s->allocated = f->allocated;
    glActiveTexture(TEXTURE0);
    u32 start = GetTickCount();
    ok = image(s,(u32)f->y,f->rows);
    if (s->image) __atomic_add_fetch(&imports,1u,__ATOMIC_RELEASE);
    screen_egl_cost(COST_CREATE,start,GetTickCount()-start);
  }
  if (ok && (!end || test(s,end,f)) && bind(s,height,FULL_H)) {
    if (end) {
      if (hit) g.reuse_checked = 1;
      LOG("[egl] direct verified stream=%u checks=%u reused=%d",f->stream,g.checks,hit);
    }
    if (hit) screen_egl_cost(COST_REUSE,GetTickCount(),0);
    g.verified = f->stream;
    g.bound = s;
    return EGL_DIRECT;
  }
  issue = E_IMPORT;
  if (hit) {
    /* Keep a reuse failure separate from the 0.1.17 import journal. */
    direct.denied = 1;
    allow_direct(0);
    mark(L"s90-egl-reuse-bad18",1);
    if (direct.active) { mark(direct.attempt,0); direct.active = 0; }
  } else egl_result(EGL_DIRECT,0);
  error();
  if (!signalled(s,0) || !detach(s)) {
    /* Context loss cannot release an outstanding failed import. */
    take(s,f);
    g.disabled = 1;
    return -1;
  }
  return 0;
}
#endif

#if !S90_DIRECT
static void plane(u8 *dst, const u8 *src, u32 pitch, u32 rows)
{
  if (pitch == STRIDE) copy_fast(dst,src,pitch*rows);
  else for (u32 i = 0; i < rows; ++i) copy_fast(dst + i*STRIDE,src + i*pitch,FULL_W);
}
#endif
int egl_bind(const video_frame *f, int height)
{
  g.bound = 0;
  issue = E_BIND;
  if (!g.ready || g.disabled || !current() || error()) return 0;
  if (!source(f)) { issue = E_SOURCE; return 0; }
#if S90_DIRECT
  return direct_bind(f,height);
#else
  (void)height;
  for (int i = 0; i < SHARES; ++i) {
    slot *s = g.shared + i;
    if (s == g.current || s == g.previous || s->sync || s->uncertain) continue;
    u8 *dst = (u8 *)s->address, *uv = dst + STRIDE*Y_ROWS;
    plane(dst,f->y,(u32)f->pitch,FULL_H);
    plane(uv,f->uv,(u32)f->pitch,FULL_H/2);
    publish_bytes(uv + STRIDE*(FULL_H/2-1) + FULL_W);
    ++g.copied;
    if (!bind(s,FULL_H,FULL_H)) return 0;
    s->stream = f->stream;
    g.bound = s;
    return EGL_SHARED;
  }
  return EGL_BUSY;
#endif
}
int egl_repaint(int height)
{
  slot *s = g.current;
  if (!g.ready || !s || g.disabled || s->stream != video_stream_id() || !current() ||
      !bind(s,height,FULL_H)) return 0;
  g.bound = s;
  return s->token ? EGL_DIRECT : EGL_SHARED;
}

int egl_submit(const video_frame *f)
{
  slot *s = g.bound;
  if (!s) return 0;
  g.bound = 0;
#if S90_DIRECT
  if (f && !s->surface) take(s,f);
#endif
  /* A repaint supersedes the old fence in the SAME ordered context. The
   * newest fence always covers both reads. No Qt swap is used as a fence. */
  s->uncertain = 1;
  if (current() && !error()) {
    if (synchronous && (s->surface || s->token) && !s->sync) {
      finish_read(s);
      if (!error() && current()) s->uncertain = 0;
    } else if (!synchronous && (!s->sync || api.discard(g.display,s->sync))) {
      s->sync = api.fence(g.display,FENCE,0);
      if (s->sync) {
        glFlush();
        if (!error()) s->uncertain = 0;
      }
    }
  }
  if (s->uncertain) {
    g.disabled = 1;
    allow_direct(0);
    LOG("[egl] submission error; pool quarantined until verified completion");
    return 0;
  }
  if (f) {
    /* glFinish has completed all prior reads. Keep only the new image
     * for repaints so the worker has a spare even during the next finish. */
    int completed = synchronous && s->token;
    slot *retired = completed ? g.current : g.previous;
    g.previous = completed ? 0 : g.current;
    g.current = s;
    /* Release a retired loan here when it really is complete. Waiting
     * for the next draw would consume the last spare OMX buffer. */
    if (retired && retired->token && signalled(retired,0)) retire(retired);
  }
  return 1;
}
#endif
