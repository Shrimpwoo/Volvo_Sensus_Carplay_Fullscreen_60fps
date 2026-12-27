/* Worker thread only. The returned PNG is valid until the next call.
 * Accepts 1..620 ASCII characters from A-Z, 0-9 and ':'.
 * Returns the byte count, or zero with *png cleared on failure. */
#pragma once
#ifdef __cplusplus
extern "C" {
#endif
int test_qr_png(const char *text, const unsigned char **png);
#ifdef __cplusplus
}
#endif
