"""CP12, CP13 and CP14 v1 fields, in the order written by fps_test.c."""
BASE_FIELDS = (
    "span_ms in dec buf ui gl fps queue wait upload submit swap age copy y uv "
    "pairs direct packed reason skip replaced beatmax cpu wall samples stalls timer "
    "peak signals waits swaps"
).split()
EXTRA_FIELDS = (
    "pitch slice_height buffers min_buffers spare wide_direct bulk bulk_ms row_ms "
    "max_in_ms max_swap_ms in_long swap_long cpu_state unpack_rows direct_ms"
).split()
TRIAL_FIELDS = (
    "default_buffers requested_buffers buffer_result aborted all_copies all_copy_ms overlap_copies "
    "fast_n fast_total_ms large_n large_total_ms trial_row_n trial_row_cp trial_row_up "
    "trial_direct_n trial_direct_up trial_bulk_n trial_bulk_cp trial_bulk_up "
    "trial_stop stop_ms watch_up trial_round trial_before"
).split()
CP13_FIELDS = BASE_FIELDS + EXTRA_FIELDS
FIELDS = CP13_FIELDS + TRIAL_FIELDS
FORMATS = {"CP12": BASE_FIELDS, "CP13": CP13_FIELDS, "CP14": FIELDS}
VERSIONS = {"CP12": "0.1.12", "CP13": "0.1.13", "CP14": "0.1.14"}
REASONS = ("PAIR", "ROW", "BUF", "FMT", "BUSY", "PERF", "ERR", "WARM", "TIME", "PAD", "LIMIT", "BOUND")
BUFFER_RESULTS = ("기본값 유지", "요청 수락", "개수 조정", "요청 거절", "설정 실패 후 기본값 복귀", "정체 후 기본값 복귀")
ROUNDS = ("시작 전", "초기 시험", "화면 움직임 감지 후 재시험")
STOPS = (
    "중단 기록 없음", "블록 복사와 업로드 합계가 큼", "블록 방식의 업로드가 느림",
    "블록 방식의 업로드 지연 지속", "직접 업로드 시험이 느림", "직접 업로드 지연 지속",
    "직접 업로드 시험 시간 초과", "GL 오류", "블록 방식의 프레임 간격 기준 미충족",
    "직접 업로드의 프레임 간격 기준 미충족",
)
