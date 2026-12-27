/* One offline report page. Version 17-M gives 85 modules, a four-module
 * white border and an exact 6-pixel grid on the IHU's 558 x 558 image. */
#include "test_qr.h"
#define IHU_QR 1
#include "qrcodegen/qrcodegen.c"  /* MIT, see qrcodegen/LICENSE.txt */

enum {
  VERSION = 17, MODULES = VERSION * 4 + 17, BORDER = 4, SCALE = 6,
  SIDE = (MODULES + 2 * BORDER) * SCALE,
  STRIDE = 1 + (SIDE + 7) / 8,         /* filter byte, then 1-bit grayscale */
  RAW = STRIDE * SIDE, IDAT = 2 + 5 + RAW + 4,
  PNG_SIZE = 8 + 25 + 12 + IDAT + 12
};
_Static_assert(RAW <= 65535, "one stored DEFLATE block");
static u8 work[qrcodegen_BUFFER_LEN_FOR_VERSION(VERSION)];
static u8 symbol[qrcodegen_BUFFER_LEN_FOR_VERSION(VERSION)];
static u8 image[PNG_SIZE];

static void big_endian(u8 *p, u32 v)
{
  p[0] = (u8)(v >> 24); p[1] = (u8)(v >> 16); p[2] = (u8)(v >> 8); p[3] = (u8)v;
}

/* Data is already at p + 8. PNG checksums cover the type and data. */
static u8 *finish_chunk(u8 *p, const char *name, u32 length)
{
  big_endian(p, length);
  memcpy(p + 4, name, 4);
  u32 crc = 0xFFFFFFFFu;
  for (u32 i = 4; i < 8 + length; ++i) {
    crc ^= p[i];
    for (int j = 0; j < 8; ++j) crc = (crc >> 1) ^ ((crc & 1) ? 0xEDB88320u : 0);
  }
  big_endian(p + 8 + length, ~crc);
  return p + 12 + length;
}

static void draw_rows(u8 *row)
{
  for (int y = -BORDER; y < MODULES + BORDER; ++y) {
    row[0] = 0;
    memset(row + 1, 0xFF, STRIDE - 1);
    if (y >= 0 && y < MODULES) {
      for (int x = 0; x < MODULES; ++x) {
        if (!qrcodegen_getModule(symbol, x, y)) continue;
        int first = (x + BORDER) * SCALE;
        for (int i = first; i < first + SCALE; ++i)
          row[1 + (i >> 3)] &= (u8)~(0x80u >> (i & 7));
      }
    }
    for (int i = 1; i < SCALE; ++i) memcpy(row + STRIDE * i, row, STRIDE);
    row += STRIDE * SCALE;
  }
}

int test_qr_png(const char *text, const unsigned char **png)
{
  if (!png) return 0;
  *png = 0;
  if (!text || !*text) return 0;
  for (int i = 0; text[i]; ++i) {
    char c = text[i];
    if (i >= 620 || !(('A' <= c && c <= 'Z') || ('0' <= c && c <= '9') || c == ':')) return 0;
  }
  if (!qrcodegen_encodeText(text, work, symbol, qrcodegen_Ecc_MEDIUM,
                            VERSION, VERSION, qrcodegen_Mask_AUTO, false)) return 0;

  memcpy(image, "\x89PNG\r\n\x1A\n", 8);
  u8 *p = image + 8, *header = p + 8;
  big_endian(header, SIDE);
  big_endian(header + 4, SIDE);
  header[8] = 1;
  memset(header + 9, 0, 4);
  p = finish_chunk(p, "IHDR", 13);

  /* RFC 1950 zlib stream with one uncompressed block and Adler-32. */
  u8 *z = p + 8, *raw = z + 7;
  z[0] = 0x78; z[1] = 0x01; z[2] = 1;
  z[3] = (u8)RAW; z[4] = (u8)(RAW >> 8);
  z[5] = (u8)~z[3]; z[6] = (u8)~z[4];
  draw_rows(raw);
  u32 a = 1, b = 0;
  for (int i = 0; i < RAW; ++i) {
    a += raw[i];
    if (a >= 65521u) a -= 65521u;
    b += a;
    if (b >= 65521u) b -= 65521u;
  }
  big_endian(raw + RAW, (b << 16) | a);
  p = finish_chunk(p, "IDAT", IDAT);
  finish_chunk(p, "IEND", 0);
  *png = image;
  return PNG_SIZE;
}
