/* All sampling is on the GUI thread using the existing HUD window.
 * The worker owns the frozen record, disk I/O, compression and QR generation.
 * A single outstanding job, released/acquired through job, transfers ownership.
 * No telemetry is sent over a network. */
#include "internal.h"
#include "fps_test.h"
#include "test_qr.h"

enum { ROWS = 121, ORIGINAL = 32, FIELDS13 = 48, FIELDS14 = 72, FIELDS16 = 80, FIELDS18 = 96,
       FIELDS19 = 112, GAP_START = 136, FIELDS20 = 152, FIELDS21 = 168, FIELDS22 = 176,
       FIELDS23 = 224, FIELDS24 = 248, CHUNK = 370,
       CP12 = 0x32315043u, CP13 = 0x33315043u, CP14 = 0x34315043u,
       CP16 = 0x36315043u, CP17 = 0x37315043u, CP18 = 0x38315043u, CP19 = 0x39315043u,
       CP20 = 0x30325043u, CP21 = 0x31325043u, CP22 = 0x32325043u, CP23 = 0x33325043u,
       CP24 = 0x34325043u, CP25 = 0x35325043u, CP26 = 0x36325043u, CP27 = 0x37325043u,
       CP28 = 0x38325043u, CP29 = 0x39325043u, CP30 = 0x30335043u, CP31 = 0x31335043u };
typedef struct {
  u32 magic, sequence, seconds, hidden, n, intervals;
  int p95, p99;
  union {
    struct { int row[ROWS][ORIGINAL]; u32 checksum; } cp12;
    struct { int row[ROWS][FIELDS13]; u32 checksum; } cp13;
    struct { int row[ROWS][FIELDS14]; u32 checksum; } cp14;
    struct { int row[ROWS][FIELDS16]; u32 checksum; } cp16; /* also CP17 */
    struct { int row[ROWS][FIELDS18]; u32 checksum; } cp18;
    struct { int row[ROWS][FIELDS19]; u32 checksum; } cp19;
    struct { int row[ROWS][FIELDS20]; u32 checksum; } cp20;
    struct { int row[ROWS][FIELDS21]; u32 checksum; } cp21;
    struct { int row[ROWS][FIELDS22]; u32 checksum; } cp22;
    struct { int row[ROWS][FIELDS23]; u32 checksum; } cp23;
    struct { int row[ROWS][FIELDS24]; u32 checksum; } cp24;
    struct { int row[ROWS][FPS_FIELDS]; u32 checksum; } current;
  } data;
} recording;
#define SLOT_BYTES(fields) (32u + ROWS * (fields) * 4u + 4u)
typedef char size_check[sizeof(recording) == SLOT_BYTES(FPS_FIELDS) &&
                        __builtin_offsetof(recording, data.cp24.checksum) == SLOT_BYTES(FIELDS24) - 4 &&
                        __builtin_offsetof(recording, data.cp23.checksum) == SLOT_BYTES(FIELDS23) - 4 &&
                        __builtin_offsetof(recording, data.cp22.checksum) == SLOT_BYTES(FIELDS22) - 4 &&
                        __builtin_offsetof(recording, data.cp21.checksum) == SLOT_BYTES(FIELDS21) - 4 &&
                        __builtin_offsetof(recording, data.cp20.checksum) == SLOT_BYTES(FIELDS20) - 4 &&
                        __builtin_offsetof(recording, data.cp19.checksum) == SLOT_BYTES(FIELDS19) - 4 &&
                        __builtin_offsetof(recording, data.cp18.checksum) == SLOT_BYTES(FIELDS18) - 4 &&
                        __builtin_offsetof(recording, data.cp16.checksum) == SLOT_BYTES(FIELDS16) - 4 &&
                        __builtin_offsetof(recording, data.cp14.checksum) == SLOT_BYTES(FIELDS14) - 4 &&
                        __builtin_offsetof(recording, data.cp13.checksum) == SLOT_BYTES(FIELDS13) - 4 &&
                        __builtin_offsetof(recording, data.cp12.checksum) == SLOT_BYTES(ORIGINAL) - 4 ? 1 : -1];

static fps_view ui, result;
static recording session, saved;
static u32 job, sequence;
static int requested_page, disk_error;
static HANDLE trigger;
/* CP25 masks occupy 35 bytes per row. Only the duration delta can need
 * four bytes. All other values stay in [-1, 1000000], so their largest
 * zig-zag delta is 2000002, below 2^21 (three LEB128 bytes). */
#define WIRE_BYTES(fields) (20 + ROWS * ((fields) / 8 + 4 + ((fields) - 1) * 3))
static u8 wire[WIRE_BYTES(FPS_FIELDS)];
_Static_assert(WIRE_BYTES(FIELDS18) <= 99 * CHUNK, "two-digit legacy page numbers");
_Static_assert(WIRE_BYTES(FIELDS19) <= 115 * CHUNK, "CP19 page limit");
_Static_assert(WIRE_BYTES(FIELDS20) <= 156 * CHUNK, "CP20 page limit");
_Static_assert(WIRE_BYTES(FIELDS21) <= 173 * CHUNK, "CP21 page limit");
_Static_assert(WIRE_BYTES(FIELDS22) <= 181 * CHUNK, "CP22 page limit");
_Static_assert(FIELDS22 + 2 * DISPLAY_FIELDS == FIELDS23 &&
               sizeof result.display == 2 * DISPLAY_FIELDS * sizeof(int), "CP23 field count");
_Static_assert(WIRE_BYTES(FIELDS23) <= 230 * CHUNK, "CP23 page limit");
_Static_assert(FIELDS23 + PATH_FIELDS == FIELDS24 &&
               sizeof result.path == PATH_FIELDS * sizeof(int), "CP24 field count");
_Static_assert(WIRE_BYTES(FIELDS24) <= 254 * CHUNK, "CP24 page limit");
_Static_assert(FPS_FIELDS == FIELDS24 + 32 && sizeof wire <= 287 * CHUNK, "CP25 page limit");
enum { QR_CHARS = sizeof("CP25:FFFFFFFF:287:287:") - 1 + (CHUNK * 8 + 4) / 5 };
_Static_assert(QR_CHARS <= 620, "prefix and unpadded Base32 must fit test_qr_png");
static u32 length, packet_id;

static u32 crc32_data(const void *p, u32 n)
{
  const u8 *b = p;
  u32 value = ~0u;
  while (n--) {
    value ^= *b++;
    for (int j = 0; j < 8; ++j) value = (value >> 1) ^ ((value & 1) ? 0xedb88320u : 0);
  }
  return ~value;
}

static void path_for(wchar_t *path, const wchar_t *name)
{
  wsprintfW(path, L"%s%s", core->data, name);
}

static int write_file(const wchar_t *name, const void *bytes, u32 n)
{
  wchar_t path[340];
  path_for(path, name);
  HANDLE f = CreateFileW(path, GENERIC_WRITE, 0, 0, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, 0);
  if (f == INVALID_HANDLE_VALUE) return 0;
  DWORD done = 0;
  int ok = WriteFile(f, bytes, n, &done, 0) && done == n && FlushFileBuffers(f);
  CloseHandle(f);
  if (!ok) DeleteFileW(path);
  return ok;
}

static int normal_duration(int sec) { return sec == 30 || sec == FPS_MANUAL_SECONDS || sec == 120; }
static const wchar_t *slot_name(u32 seq) { return seq & 1 ? L"fps-1.bin" : L"fps-0.bin"; }

/* CP16 and CP17 have the same slot size. The magic selects the flag limit. */
static int field_count(u32 magic)
{
  if (magic == CP12) return ORIGINAL;
  if (magic == CP13) return FIELDS13;
  if (magic == CP14) return FIELDS14;
  if (magic == CP16 || magic == CP17) return FIELDS16;
  if (magic == CP18) return FIELDS18;
  if (magic == CP19) return FIELDS19;
  if (magic == CP20) return FIELDS20;
  if (magic == CP21) return FIELDS21;
  if (magic == CP22) return FIELDS22;
  if (magic == CP23) return FIELDS23;
  if (magic == CP24) return FIELDS24;
  if (magic == CP25 || magic == CP26 || magic == CP27 || magic == CP28 || magic == CP29 || magic == CP30 || magic == CP31) return FPS_FIELDS;
  return 0;
}

static const int *row_at(const recording *r, u32 i)
{
  if (r->magic == CP12) return r->data.cp12.row[i];
  if (r->magic == CP13) return r->data.cp13.row[i];
  if (r->magic == CP14) return r->data.cp14.row[i];
  if (r->magic == CP16 || r->magic == CP17) return r->data.cp16.row[i];
  if (r->magic == CP18) return r->data.cp18.row[i];
  if (r->magic == CP19) return r->data.cp19.row[i];
  if (r->magic == CP20) return r->data.cp20.row[i];
  if (r->magic == CP21) return r->data.cp21.row[i];
  if (r->magic == CP22) return r->data.cp22.row[i];
  if (r->magic == CP23) return r->data.cp23.row[i];
  if (r->magic == CP24) return r->data.cp24.row[i];
  return r->data.current.row[i];
}

/* Nonnegative counts, totals and maxima are capped at one million.
 * Compare ceil(total / n) to peak to avoid overflowing n * peak. */
static int within_peak(int n, int total, int peak)
{
  return n ? (total + n - 1) / n <= peak : total == 0;
}

static int timing_ok(int n, const int *ms)
{
  return ms[1] <= ms[0] && within_peak(n, ms[0], ms[1]);
}

/* Only fresh swaps with an ordered request, sync and draw contribute
 * to either split time. The touch subset shares both overall maxima. */
static int schedule_ok(const int *v)
{
  int updates = v[101], syncs = v[104], touches = v[109];
  return v[99] <= v[97] && v[100] <= v[98] && v[98] <= updates &&
         timing_ok(updates, v + 102) && syncs <= v[31] &&
         timing_ok(syncs, v + 105) && timing_ok(syncs, v + 107) &&
         touches <= syncs && v[110] <= v[105] && v[111] <= v[107] &&
         within_peak(touches, v[110], v[106]) && within_peak(touches, v[111], v[108]);
}

/* Requests are counted on the GUI thread. Waits belong to the later swap,
 * which may occur in a different window. Do not equate these populations. */
static int profile_ok(const int *v)
{
  int first = v[115] + v[116] + v[117], retries = v[118] + v[119] + v[120];
  if (v[112] > 3 || v[113] > 7 || retries != v[98] || first + retries != v[101] || v[121] > retries)
    return 0;
  for (int j = 128; j <= 132; j += 2)
    if (v[j+1] > 999 * v[j]) return 0; /* counts capped at one million */
  return v[128] + v[130] + v[132] <= v[30] && v[135] <= v[134] && v[134] <= v[104];
}

/* One snapshot per window. Ages run backwards from the closing swap.
 * A newer buffer may arrive after the first request, so the two paths
 * are ordered independently up to the draw. Zero is a valid age. */
static int gap_ok(const int *v)
{
  if (v[44] < 0 || v[44] > v[31]) return 0;
  if (!v[44]) {
    for (int j = GAP_START; j < FIELDS20; ++j) if (v[j]) return 0;
    return 1;
  }
  int flags = v[137], request = v[145], sync = v[146], draw = v[147], retry = v[150];
  if (v[136] <= 100 || v[136] != v[42] || flags > 31 || v[138] > 3 || draw < v[148]) return 0;
  if (flags & 1) {
    if (v[142] < v[143] || v[143] < v[144] || v[144] < draw) return 0;
  } else if (v[142] || v[143] || v[144]) return 0;
  if (flags & 2) {
    if (request < draw) return 0;
  } else if (request || v[138] || v[139] || (flags & 12)) return 0;
  if ((flags & 4) ? (sync > request || sync < draw) : sync) return 0;
  if (v[139] ? (retry > request || retry < draw) : retry) return 0;
  return (flags & 16) || !v[149];
}

/* The probe records totals since Start. A duration-only gap carries no
 * snapshot, so compare successive valid rows even when they straddle a gap. */
static int probe_ok(const int *v, const int *prev, int fields)
{
  int mode = v[152];
  if (fields == FPS_FIELDS) {
    if (mode != PROBE_AB && (mode != PROBE_VISIT || (v[153] != 2 && v[153] != 3 && v[153] != 4 && v[153] != 6))) return 0;
  } else if (mode < 1 || mode > (fields >= FIELDS23 ? PROBE_SCREEN : 2)) return 0;
  if (v[153] < 1 || v[153] > 7 ||
      v[154] > 15 || v[155] > 255 || v[156] > 32 || v[157] > 1 ||
      v[166] > 1 || v[167] != (mode == 2 ? 22 : 0)) return 0;
  if (mode != 2 && (v[156] || v[157])) return 0;
  if (mode == PROBE_SCREEN && v[153] != 3 && v[153] != 4 && v[153] != 6) return 0;
  if (prev) {
    if (mode != prev[152]) return 0;
    for (int j = 156; j <= 163; ++j) if (v[j] < prev[j]) return 0;
  }
  return 1;
}

/* Count every OS call, including a rejected DOWN or MOVE and either UP
 * attempt. An UP can only follow an accepted DOWN. */
static int diagnostics_ok(const int *v, const int *prev)
{
  int sent = v[156], up = v[157], calls = v[173], ups = v[174], rejected = v[175];
  if (v[168] > 1023 || v[169] > 1023 || v[170] > 3 || v[171] > 65535 || v[172] > 65535 ||
      calls > 23 || ups > 2 || rejected > 3 || (v[152] != 2 && calls) ||
      calls != sent + rejected || up > ups || ups > calls || ups - up > rejected ||
      rejected - (ups - up) > 1 || calls - ups > 21 || (ups && sent <= up)) return 0;
  if (prev)
    for (int j = 173; j <= 175; ++j) if (v[j] < prev[j]) return 0;
  return 1;
}

/* Availability and a usable reading are distinct. The first two sources
 * carry width and height. Each subsequent source also has an origin
 * biased by 32768 so even negative offsets survive the gap sentinel. */
static int display_ok(const int *d)
{
  if (d[0] > 4095 || ((d[0] >> 6) & ~d[0])) return 0;
  int j = 1;
  for (int source = 0; source < 6; ++source) {
    int valid = d[0] & (64 << source);
    int end = j + (source < 2 ? 2 : 4);
    if (valid && (!d[end - 2] || !d[end - 1])) return 0;
    for (; j < end; ++j)
      if (d[j] > 65535 || (!valid && d[j])) return 0;
  }
  int flags = d[21], hits = d[22];
  return flags <= 63 && (flags & 3) != 2 && (flags & 12) != 8 &&
         hits <= 21 && (!hits || (flags & 16)) && !!(flags & 32) == (hits == 21);
}

static int displays_ok(const int *v, const int *prev)
{
  const int *before = v + FIELDS22, *live = before + DISPLAY_FIELDS;
  if (before[21] || before[22] || before[23] || !display_ok(before) || !display_ok(live)) return 0;
  if (prev) {
    for (int j = 0; j < DISPLAY_FIELDS; ++j) if (before[j] != prev[FIELDS22 + j]) return 0;
    if (live[23] < prev[FIELDS23 - 1]) return 0;
  }
  return 1;
}

/* CP24 classifies a queried point by its relationship to our own window.
 * Zero denotes an unavailable query, distinct from a successful NULL result. */
static int kind_ok(int kind, int apis, int flags)
{
  if (!kind) return 1;
  if (kind > 6 || !(apis & 8)) return 0;                  /* WindowFromPoint */
  if ((kind == 3 || kind == 4) && !(flags & 8)) return 0; /* IsChild */
  return (kind != 4 && kind != 5) || (apis & 16);         /* thread owner */
}

static int point_ok(const int *p, int apis, int flags)
{
  /* Observed -> converted -> reversed -> exact. A press can be observed
   * even when the OS cannot identify its target. */
  int bits = p[0];
  if (bits != 0 && bits != 1 && bits != 3 && bits != 7 && bits != 15) return 0;
  if ((bits & 2 && !(flags & 2)) || (bits & 4 && !(flags & 4))) return 0;
  return (!p[1] || (bits & 1)) && !!p[2] == (p[1] && (bits & 2)) &&
         kind_ok(p[1], apis, flags) && kind_ok(p[2], apis, flags);
}

static int path_ok(const int *v, const int *prev)
{
  const int *p = v + FIELDS23;
  int mode = v[152], apis = v[168], flags = p[0];
  if (mode == 2) {
    /* Auto uses only the original guard and CP23 display readings. */
    for (int j = 0; j < PATH_FIELDS; ++j) if (p[j]) return 0;
    return 1;
  }
  if (flags > 511) return 0;
  for (int j = 1; j <= 4; ++j) if (p[j] > 65535) return 0;
  if (flags & 16 ? !(flags & 1) || !p[1] || !p[2] : p[1] || p[2]) return 0;
  if (flags & 32 ? !(flags & 2) : p[3] || p[4]) return 0;
  int raw = 0, mapped = 0;
  for (int j = 0; j < 6; ++j) {
    raw += p[5 + j];
    mapped += p[11 + j];
    if ((p[5 + j] || p[11 + j]) && !kind_ok(j + 1, apis, flags)) return 0;
  }
  /* Both raw totals describe the very same set of 21 calls. Conversions
   * can fail individually, so never fill missing results with NULL. */
  if (!!(flags & 64) != !!(v[221] & 16) || raw != (flags & 64 ? 21 : 0) || p[6] != v[222]) return 0;
  if (mapped > raw || (mapped && !(flags & 2)) || !!(flags & 128) != (mapped == 21) ||
      !!(flags & 256) != (mapped && (flags & 4)) || p[17] > (flags & 256 ? mapped : 0)) return 0;
  if (!point_ok(p + 18, apis, flags) || !point_ok(p + 21, apis, flags) ||
      (p[21] && ((mode != 1 && mode != PROBE_VISIT) || !v[158]))) return 0;
  if (prev) {
    /* Screen check and visit repeat the path. Start and the first manual
     * press are latched, including across a duration-only gap. */
    const int *old = prev + FIELDS23;
    for (int j = (mode == PROBE_SCREEN || mode == PROBE_VISIT) ? 18 : 0; j < (old[21] ? PATH_FIELDS : 21); ++j)
      if (old[j] != p[j]) return 0;
  }
  return 1;
}

/* Per-stage counts are four unsigned nibbles. A value of 15 is a
 * lower bound. Totals, routing returns and masks are cumulative. */
static int visit_ok(const int *v, const int *prev)
{
  static const int totals[] = {158, 160, 162, 163};
  int sum[4] = {0}, saturated[4] = {0};
  for (int i = 0; i < 6; ++i) {
    int counts = v[248+i], dirs = v[254+i];
    if (counts > 65535 || dirs > 31 || (dirs && !(counts & 15))) return 0;
    if (prev && (prev[254+i] & ~dirs)) return 0;
    for (int j = 0; j < 4; ++j) {
      int n = (counts >> (4*j)) & 15;
      if (prev && n < ((prev[248+i] >> (4*j)) & 15)) return 0;
      sum[j] += n;
      saturated[j] |= n == 15;
    }
  }
  for (int j = 0; j < 4; ++j)
    if (saturated[j] ? sum[j] > v[totals[j]] : sum[j] != v[totals[j]]) return 0;
  if (v[260] + v[261] != v[163] || (prev && (v[260] < prev[260] || v[261] < prev[261]))) return 0;
  if (v[262] > v[104] || v[263] + v[265] > v[107] || v[264] > v[108] || v[266] > v[108] ||
      !timing_ok(v[262], v+263) || !timing_ok(v[262], v+265)) return 0;
  if (v[267] && (!(v[137] & 4) || v[267]-1 < v[147] || v[267]-1 > v[146])) return 0;
  int longest = v[136];
  for (int rank = 2; rank <= 3; ++rank) {
    const int *g = v + 268 + (rank-2)*6;
    if (v[44] < rank) {
      for (int j = 0; j < 6; ++j) if (g[j]) return 0;
    } else {
      if (g[0] <= 100 || g[0] > longest || g[1] < g[0] || !g[5] ||
          (g[3] && g[3] < g[5]) || (g[4] && (g[4] > g[3] || g[4] < g[5]))) return 0;
      longest = g[0];
    }
  }
  return 1;
}

/* A local pointer is received by exactly one app widget. Validate the
 * displacement against the steps actually received, including early STOP. */
static int slider_ok(const int *a)
{
  if (a[0] != 0 && a[0] != 2 && a[0] != 3 && a[0] != 5 && a[0] != 7 && a[0] != 8) return 0;
  if (a[3] > 1 || a[4] > 20 * a[3] || a[5] != a[2] || a[5] + a[6] > a[3] ||
      a[7] || a[8] || a[9] || a[10] || a[12] || a[11] != a[4] * 12 ||
      a[15] != a[3] + a[4] + a[5] || a[3] + a[4] > a[1]) return 0;
  return a[0] != 3 || (a[3] == 1 && a[4] == 20 && a[5] == 1);
}

/* CP30 carries a single live test in the old B row. A requested
 * gesture may have no corresponding Qt events or panel observations. */
static int naver_ok(const int *a)
{
  int status = a[0], n = a[1], up = a[2], api = a[12];
  if (api > 1 || a[15] != !!n || a[11] != (n ? (n - 1) * 12 : 0) ||
      (n ? (!api || a[13] < 3000 || a[13] > 3150) : a[13] != 0)) return 0;
  switch (status) {
    case 0: return api && !n && !a[14];
    case 2: return api && n && !up && !a[14];
    case 3: return api && n == 21 && up;
    case 4: return !api && !n;
    case 5: case 8: return up == !!n;
    default: return 0;
  }
}

/* Read the CP31 diagnostics separately: its first 16 words are not
 * an input method. Counts are cumulative; flags can only be added. */
_Static_assert(sizeof(drag_diagnostics) == 16 * sizeof(int), "CP31 diagnostics");
static int drag_diag_ok(const int *a, const int *prev)
{
  drag_diagnostics d;
  memcpy(&d, a, sizeof d);
  int f = d.flags;
  if (d.marker != CP31_MARKER || f > D_ALL || d.attempts != d.ok + d.failures + d.busy ||
      (d.attempts && !(f & D_PANEL)) || ((f & D_PANEL_DURING) && !d.ok)) return 0;
  if (!(f & D_WINDOW) && (a[0] || a[1] || a[2] || a[3])) return 0;
  if (d.cursor_samples > 23 || (d.cursor_changes && d.cursor_changes >= d.cursor_samples) ||
      (d.cursor_samples && !(f & D_CURSOR)) ||
      ((f & (D_CURSOR_PRE | D_CURSOR_POST)) && !d.cursor_samples) ||
      ((f & D_CURSOR_DIFF) && (!(f & D_CURSOR_PRE) || !(f & D_CURSOR_POST) || !d.cursor_changes))) return 0;
  if (d.key_samples > 23 || d.key_downs > d.key_samples || (d.key_samples && !(f & D_KEY)) ||
      ((f & (D_KEY_PRE | D_KEY_POST)) && !d.key_samples) ||
      ((f & D_DOWN_PRE) && !(f & D_KEY_PRE)) || ((f & D_DOWN_POST) && !(f & D_KEY_POST)) ||
      !!(f & (D_DOWN_PRE | D_DOWN_DURING | D_DOWN_POST)) != !!d.key_downs) return 0;
  if (prev) {
    if ((prev[10] & ~f) || ((prev[10] ^ f) & (D_WINDOW | D_CURSOR | D_KEY))) return 0;
    for (int j = 0; j < 16; ++j) if (a[j] < prev[j]) return 0;
  }
  return 1;
}

static int ab_ok(const int *v, const int *previous, u32 magic)
{
  if (v[152] != PROBE_AB || v[164] || v[165] || v[242] || v[245]) return 0;
  for (int i = FIELDS24; i < FPS_FIELDS; i += 16) {
    const int *a = v + i;
    if (magic == CP31 && i == FIELDS24) {
      if (!drag_diag_ok(a, previous ? previous + i : 0)) return 0;
      continue;
    }
    int panel = magic == CP28 && i != FIELDS24;
    if (a[0] > 10 || a[1] > 21 || a[2] > 1 || a[9] + a[10] != a[8] ||
        (a[14] && a[14] < a[13]) || (a[2] && !a[1])) return 0;
    if (magic == CP30 || magic == CP31) {
      if (i == FIELDS24) {
        for (int j = 0; j < 16; ++j) if (a[j] != (j == 11 ? 2048 : 0)) return 0;
      } else if (!naver_ok(a) || (previous && previous[i + 12] != a[12])) return 0;
    } else if (magic == CP29 && i != FIELDS24) {
      if (!slider_ok(a)) return 0;
    } else if (magic == CP28 || magic == CP29) {
      if (a[0] == 1 || a[0] == 6) return 0;
      if (panel) {
        if (!(a[0] == 0 || a[0] == 2 || a[0] == 3 || a[0] == 5 || a[0] == 8) ||
            a[1] || a[2] || a[15] || a[11] > 255 || a[12] != a[3] ||
            (previous && (previous[i + 11] & a[11]) != previous[i + 11]) ||
            ((a[11] & 128) && !(a[11] & 64))) return 0;
      } else {
        if (a[11] < (magic == CP29 ? 1536 : 512) || a[11] > (magic == CP29 ? 2047 : 1023) ||
            (previous && (previous[i + 11] != a[11] || previous[i + 12] != a[12]))) return 0;
        if (a[12]) {
          unsigned found = a[12] & 63;
          if (magic != CP29 || a[12] != qt_ctor_record(found) ||
              !!found != !!(a[11] & 32) || (found && !(a[11] & 2))) return 0;
        }
      }
    } else {
      if (a[11] > (i == FIELDS24 ? 0 : 2) || a[12] > a[11]) return 0;
      if (magic == CP27 && (a[11] || a[0] == 1 || a[0] == 6)) return 0;
      if (i != FIELDS24 && (a[0] == 10 || (magic == CP26 && a[1] && a[12] != 2))) return 0;
    }
    if (a[15] > a[1] + a[2] + (magic == CP26 ? a[11] : 0)) return 0;
    if (!panel && a[0] == 3 && (a[1] != 21 || !a[2])) return 0;
    if (previous && (previous[i] < 3 ? a[0] < previous[i] : a[0] != previous[i] && a[0] != 9)) return 0;
    if (previous) for (int j = 1; j < 16; ++j)
      if (a[j] < previous[i+j]) return 0;
  }
  return 1;
}

/* Never overwrite the latest successful save before the replacement is complete. */
static void read_slot(u32 index)
{
  wchar_t path[340];
  path_for(path, slot_name(index));
  HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, 0, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, 0);
  if (f == INVALID_HANDLE_VALUE) return;
  DWORD done = 0, bytes = GetFileSize(f, 0);
  int ok = bytes >= SLOT_BYTES(ORIGINAL) && bytes <= sizeof session && ReadFile(f, &session, bytes, &done, 0);
  CloseHandle(f);
  if (!ok || done != bytes) return;
  u32 magic = session.magic;
  int fields = field_count(magic);
  if (!fields || bytes != SLOT_BYTES(fields) || !session.n || session.n > ROWS ||
      (magic == CP25 ? session.seconds != FPS_VISIT_SECONDS :
       fields >= FIELDS21 ? session.seconds != FPS_PROBE_SECONDS : !normal_duration(session.seconds)) ||
      session.hidden > 1 || (session.sequence & 1) != index ||
      session.sequence <= sequence || session.p95 < -1 || session.p99 < session.p95 || session.p99 > 2501 ||
      (magic == CP12 ? session.data.cp12.checksum : magic == CP13 ? session.data.cp13.checksum :
       magic == CP14 ? session.data.cp14.checksum : fields == FIELDS16 ? session.data.cp16.checksum :
       magic == CP18 ? session.data.cp18.checksum : magic == CP19 ? session.data.cp19.checksum :
       magic == CP20 ? session.data.cp20.checksum : magic == CP21 ? session.data.cp21.checksum :
       magic == CP22 ? session.data.cp22.checksum : magic == CP23 ? session.data.cp23.checksum :
       magic == CP24 ? session.data.cp24.checksum : session.data.current.checksum) !=
          crc32_data(&session, bytes - 4)) return;
  const int *first = 0, *previous = 0;
  u32 span = 0;
  for (u32 i = 0; i < session.n; ++i) {
    const int *v = row_at(&session, i);
    if (span >= session.seconds * 1000) return;
    span += (u32)v[0];
    if (v[0] < 1 || v[0] > 3600000 || v[31] > 1000 || (v[0] > 2500) != (v[6] == -1)) return;
    for (int j = 1; j < fields; ++j)
      if (v[j] < -1 || v[j] > 1000000) return;
    if (fields < FIELDS16) continue;
    if (v[0] > 2500) {
      for (int j = 1; j < fields; ++j) if (v[j] != -1) return;
      continue;
    }
    /* The two pre-Start counters are fixed across the whole capture, even
     * across gaps. Only per-window route counts contribute to fresh swaps. */
    for (int j = FIELDS14; j < fields; ++j) if (v[j] < 0) return;
    if (v[17] < 0 || v[18] < 0 || v[17] + v[18] + v[72] + v[73] != v[31]) return;
    if (v[74] > 4 || v[75] > 14 || v[76] > 5 || v[77] > (magic == CP16 ? 255 : 8191)) return;
    if (fields >= FIELDS18 && ((!v[80] && v[81]) || (!v[82] && v[83]) || v[95] > 32 ||
                              !timing_ok(v[85], v + 86) || !timing_ok(v[89], v + 90) ||
                              !timing_ok(v[92], v + 93))) return;
    if (fields >= FIELDS19 && !schedule_ok(v)) return;
    if (!first) first = v;
    if (fields >= FIELDS20 && (v[112] != first[112] || !profile_ok(v) || !gap_ok(v))) return;
    if (fields >= FIELDS21 && !probe_ok(v, previous, fields)) return;
    if (fields >= FIELDS22 && !diagnostics_ok(v, previous)) return;
    if (fields >= FIELDS23 && !displays_ok(v, previous)) return;
    if (fields >= FIELDS24 && !path_ok(v, previous)) return;
    if (magic == CP25 && (v[152] != PROBE_VISIT || !visit_ok(v, previous))) return;
    if ((magic == CP26 || magic == CP27 || magic == CP28 || magic == CP29 || magic == CP30 || magic == CP31) && !ab_ok(v, previous, magic)) return;
    if (v[78] != first[78] || v[79] != first[79]) return;
    previous = v;
  }
  saved = session;
  sequence = saved.sequence;
}

static void put16(u32 n) { wire[length++] = (u8)n; wire[length++] = (u8)(n >> 8); }
static void put32(u32 n) { put16(n); put16(n >> 16); }

/* Each group starts with its own little-endian mask, then signed deltas
 * (zig-zag unsigned LEB128). Every field fits in four bytes even at its cap. */
static void put_changes(const int *v, int *last, int fields)
{
  u32 mask = 0;
  for (int j = 0; j < fields; ++j) if (v[j] != last[j]) mask |= 1u << j;
  for (int i = 0; i < fields; i += 8) wire[length++] = (u8)(mask >> i);
  for (int j = 0; j < fields; ++j) if (mask & (1u << j)) {
    int d = v[j] - last[j];
    last[j] = v[j];
    u32 z = (u32)(d < 0 ? -2 * d - 1 : 2 * d);
    while (z >= 128) { wire[length++] = (u8)(z | 128); z >>= 7; }
    wire[length++] = (u8)z;
  }
}

/* Keep each slot's original magic and emit only the groups it recorded. */
static void describe(void)
{
  memset(&result, 0, sizeof result);
  length = 0;
  if (!saved.n) return;
  result.samples = saved.n;
  result.p95 = saved.p95;
  result.p99 = saved.p99;
  result.low = -1;
  result.high = -1;
  u32 ms = 0, swaps = 0;
  put32(saved.magic);
  wire[length++] = 1;
  wire[length++] = 0;
  wire[length++] = (u8)saved.seconds;
  wire[length++] = (u8)saved.n;
  put32(saved.intervals);
  put16(saved.p95);
  put16(saved.p99);
  put32(saved.sequence);
  int last[FPS_FIELDS] = {0};
  int fields = field_count(saved.magic);
  for (u32 i = 0; i < saved.n; ++i) {
    const int *v = row_at(&saved, i);
    int span = v[0], fps = v[6];
    result.elapsed += span;
    if (fps < 0) ++result.gaps;
    else {
      ms += span;
      swaps += v[31];
      if (result.low < 0 || fps < result.low) result.low = fps;
      if (fps > result.high) result.high = fps;
      if (fps < 20) result.low_ms += span;
      if (fps >= 30) result.high_ms += span;
      if (fields >= FIELDS21) {
        result.probe_mode = v[152];
        result.probe_state = v[153];
        result.probe_reason = v[154];
        result.probe_sent = v[156];
        result.probe_up = v[157];
        result.probe_apis = fields >= FIELDS22 ? v[168] : -1;
        result.probe_checks = fields >= FIELDS22 ? v[169] : -1;
        result.probe_route = fields >= FIELDS22 ? v[170] : -1;
        result.probe_width = fields >= FIELDS22 ? v[171] : -1;
        result.probe_height = fields >= FIELDS22 ? v[172] : -1;
        result.probe_attempts = fields >= FIELDS22 ? v[173] : -1;
        result.probe_up_attempts = fields >= FIELDS22 ? v[174] : -1;
        result.probe_rejected = fields >= FIELDS22 ? v[175] : -1;
        if (fields >= FIELDS23) memcpy(result.display, v + FIELDS22, sizeof result.display);
        result.probe_down = v[158];
        result.probe_release = v[160];
        result.probe_contacts = v[162];
        result.probe_forwarded = v[163];
        result.probe_nonzero = saved.magic == CP25 ? v[261] : -1;
        if (saved.magic == CP26 || saved.magic == CP27 || saved.magic == CP28 || saved.magic == CP29 || saved.magic == CP30 || saved.magic == CP31) memcpy(result.ab, v + FIELDS24, sizeof result.ab);
        if (fields >= FIELDS24) memcpy(result.path, v + FIELDS23, sizeof result.path);
      }
    }
    put_changes(v, last, ORIGINAL);
    if (fields >= FIELDS13) put_changes(v + ORIGINAL, last + ORIGINAL, FIELDS13 - ORIGINAL);
    if (fields >= FIELDS14) put_changes(v + FIELDS13, last + FIELDS13, FIELDS14 - FIELDS13);
    if (fields >= FIELDS16) put_changes(v + FIELDS14, last + FIELDS14, FIELDS16 - FIELDS14);
    if (fields >= FIELDS18) put_changes(v + FIELDS16, last + FIELDS16, FIELDS18 - FIELDS16);
    if (fields >= FIELDS19) put_changes(v + FIELDS18, last + FIELDS18, FIELDS19 - FIELDS18);
    if (fields >= FIELDS20) {
      put_changes(v + FIELDS19, last + FIELDS19, GAP_START - FIELDS19);
      put_changes(v + GAP_START, last + GAP_START, FIELDS20 - GAP_START);
    }
    if (fields >= FIELDS21) put_changes(v + FIELDS20, last + FIELDS20, FIELDS21 - FIELDS20);
    if (fields >= FIELDS22) put_changes(v + FIELDS21, last + FIELDS21, FIELDS22 - FIELDS21);
    if (fields >= FIELDS23)
      for (int j = FIELDS22; j < FIELDS23; j += DISPLAY_FIELDS)
        put_changes(v + j, last + j, DISPLAY_FIELDS);
    if (fields >= FIELDS24) put_changes(v + FIELDS23, last + FIELDS23, PATH_FIELDS);
    if (fields == FPS_FIELDS) put_changes(v + FIELDS24, last + FIELDS24, FPS_FIELDS - FIELDS24);
  }
  result.avg10 = ms ? (int)((swaps * 10000 + ms / 2) / ms) : -1;
  result.partial = (u32)result.elapsed < saved.seconds * 1000;
  wire[5] = (u8)(result.partial | (saved.hidden << 1));
  result.pages = (length + CHUNK - 1) / CHUNK;
  packet_id = crc32_data(wire, length);
}

static int export_page(int page)
{
  static const char alphabet[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  char text[QR_CHARS + 1];
  if (page < 1 || page > result.pages) return 0;
  u32 first = (page - 1) * CHUNK, end = first + CHUNK;
  if (end > length) end = length;
  const char *prefix = saved.magic == CP12 ? "CP12:%08x:%02d:%02d:" :
                       saved.magic == CP13 ? "CP13:%08x:%02d:%02d:" :
                       saved.magic == CP14 ? "CP14:%08x:%02d:%02d:" :
                       saved.magic == CP16 ? "CP16:%08x:%02d:%02d:" :
                       saved.magic == CP17 ? "CP17:%08x:%02d:%02d:" :
                       saved.magic == CP18 ? "CP18:%08x:%02d:%02d:" :
                       saved.magic == CP19 ? "CP19:%08x:%03d:%03d:" :
                       saved.magic == CP20 ? "CP20:%08x:%03d:%03d:" :
                       saved.magic == CP21 ? "CP21:%08x:%03d:%03d:" :
                       saved.magic == CP22 ? "CP22:%08x:%03d:%03d:" :
                       saved.magic == CP23 ? "CP23:%08x:%03d:%03d:" :
                       saved.magic == CP24 ? "CP24:%08x:%03d:%03d:" :
                       saved.magic == CP25 ? "CP25:%08x:%03d:%03d:" :
                       saved.magic == CP26 ? "CP26:%08x:%03d:%03d:" :
                       saved.magic == CP27 ? "CP27:%08x:%03d:%03d:" :
                       saved.magic == CP28 ? "CP28:%08x:%03d:%03d:" : saved.magic == CP29 ? "CP29:%08x:%03d:%03d:" :
                       saved.magic == CP30 ? "CP30:%08x:%03d:%03d:" : "CP31:%08x:%03d:%03d:";
  int n = fmt(text, sizeof text, prefix, packet_id, page, result.pages);
  for (int i = 5; i < 13; ++i)
    if (text[i] >= 'a' && text[i] <= 'f') text[i] -= 'a' - 'A';
  u32 acc = 0;
  int bits = 0;
  for (u32 i = first; i < end; ++i) {
    acc = (acc << 8) | wire[i];
    bits += 8;
    while (bits >= 5) { bits -= 5; text[n++] = alphabet[(acc >> bits) & 31]; }
  }
  if (bits) text[n++] = alphabet[(acc << (5 - bits)) & 31];
  text[n] = 0;
  const unsigned char *png = 0;
  int size = test_qr_png(text, &png);
  return size > 0 && png && write_file(L"fps-qr.png", png, (u32)size);
}

static DWORD worker(void *unused)
{
  (void)unused;
  touch_stack(12);
  for (;;) {
    WaitForSingleObject(trigger, 0xffffffffu);
    u32 task = __atomic_load_n(&job, __ATOMIC_ACQUIRE);
    if (task == FPS_LOAD) {
      read_slot(0);
      read_slot(1);
      describe();
    } else if (task == FPS_SAVE) {
      session.sequence = sequence + 1;
      /* Keep CP20's row stride, CRC offset and exact file length on regular tests. */
      u32 bytes = SLOT_BYTES(field_count(session.magic));
      u32 checksum = crc32_data(&session, bytes - 4);
      if (session.magic == CP20) session.data.cp20.checksum = checksum;
      else if (session.magic == CP24) session.data.cp24.checksum = checksum;
      else session.data.current.checksum = checksum;
      saved = session;
      disk_error = !write_file(slot_name(session.sequence), &session, bytes);
      if (!disk_error) sequence = session.sequence;
      describe();
    } else if (task == FPS_QR) {
      result.ready = export_page(requested_page) ? requested_page : 0;
    }
    __atomic_store_n(&job, 0u, __ATOMIC_RELEASE);
  }
  return 0;
}

static void launch(int state)
{
  ui.ready = 0;
  ui.state = state;
  __atomic_store_n(&job, (u32)state, __ATOMIC_RELEASE);
  SetEvent(trigger);
}

void fps_init(void)
{
  trigger = CreateEventW(0, 0, 0, 0);
  if (!trigger || !thread_start("fps-export", worker, 0, 128 * 1024, 252)) {
    trigger = 0;
    ui.error = 4;
    return;
  }
  launch(FPS_LOAD);
}

const fps_view *fps_status(void) { return &ui; }

int fps_poll(void)
{
  if (ui.state < FPS_SAVE || __atomic_load_n(&job, __ATOMIC_ACQUIRE)) return 0;
  int failed = ui.state == FPS_QR && !result.ready;
  ui = result;
  ui.error = failed ? 2 : disk_error;
  return 1;
}

void fps_command(int command, int value, int available)
{
  if (command == 4 && !value && ui.state == FPS_ARMED) {
    ui.state = ui.hidden = ui.remaining = ui.duration = 0;
    return;
  }
  if (ui.state != FPS_IDLE) return;
  ui.ready = 0;
  if (command == 5 && value > 0 && value <= ui.pages && trigger) {
    requested_page = value;
    launch(FPS_QR);
  } else if (command == 4 && (normal_duration(value) || value == -30 || value == -60 || value == -120 ||
                              value == FPS_VISIT_SECONDS || value == FPS_PROBE_SECONDS || value == -FPS_PROBE_SECONDS)) {
    if (!available || !trigger) { ui.error = 4; return; }
    ui.error = disk_error;
    ui.hidden = value < 0;
    ui.duration = ui.remaining = ui.hidden ? -value : value;
    ui.state = FPS_ARMED;
  }
}

static int elapsed;
int fps_begin(int start_pressed)
{
  int probe = ui.duration == FPS_PROBE_SECONDS || ui.duration == FPS_VISIT_SECONDS;
  if (ui.state != FPS_ARMED || (probe || ui.duration == FPS_MANUAL_SECONDS) != !!start_pressed) return 0;
  memset(&session, 0, sizeof session);
  session.magic = ui.duration == FPS_VISIT_SECONDS ? CP25 : probe ? CP24 : CP20;
  session.seconds = ui.duration;
  session.hidden = ui.hidden;
  elapsed = 0;
  fps_input_track(1);
  screen_fps_gaps(1, 0, 0, 0);
  ui.state = FPS_ACTIVE;
  return 1;
}

void fps_begin_ab(void)
{
  if (ui.state == FPS_ACTIVE && !session.n && session.magic == CP24) session.magic = CP31;
}

void fps_capture(const int values[FPS_FIELDS])
{
  if (ui.state != FPS_ACTIVE || values[0] <= 0 || session.n >= ROWS) return;
  int fields = field_count(session.magic);
  int *v = session.magic == CP20 ? session.data.cp20.row[session.n] :
           session.magic == CP24 ? session.data.cp24.row[session.n] : session.data.current.row[session.n];
  ++session.n;
  v[0] = values[0] > 3600000 ? 3600000 : values[0];
  for (int i = 1; i < fields; ++i) {
    int x = values[i];
    if (i >= FIELDS16 && x < 0) x = 0;
    v[i] = v[0] > 2500 || x < 0 ? -1 : x > 1000000 ? 1000000 : x;
  }
  if (v[31] > 1000) v[31] = 1000;
  elapsed += v[0];
  int remaining = ui.duration * 1000 - elapsed;
  ui.remaining = remaining > 0 ? (remaining + 999) / 1000 : 0;
  if (!ui.remaining || session.n == ROWS) fps_finish();
}

void fps_finish(void)
{
  if (ui.state != FPS_ACTIVE) return;
  fps_input_track(0);
  screen_fps_gaps(0, &session.intervals, &session.p95, &session.p99);
  ui.hidden = ui.remaining = 0;
  if (!session.n) {
    ui.state = FPS_IDLE;
    ui.error = 3;
    return;
  }
  launch(FPS_SAVE);
}
