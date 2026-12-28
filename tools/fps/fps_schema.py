"""CP12 and CP13 v1 numeric fields, in the order written by fps_test.c."""
BASE_FIELDS = (
    "span_ms in dec buf ui gl fps queue wait upload submit swap age copy y uv "
    "pairs direct packed reason skip replaced beatmax cpu wall samples stalls timer "
    "peak signals waits swaps"
).split()
EXTRA_FIELDS = (
    "pitch slice_height buffers min_buffers spare wide_direct bulk bulk_ms row_ms "
    "max_in_ms max_swap_ms in_long swap_long cpu_state unpack_rows direct_ms"
).split()
FIELDS = BASE_FIELDS + EXTRA_FIELDS
VERSIONS = {"CP12": "0.1.12", "CP13": "0.1.13"}
REASONS = ("PAIR", "ROW", "BUF", "FMT", "BUSY", "PERF", "ERR", "WARM", "TIME", "PAD", "LIMIT", "BOUND")
