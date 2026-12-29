"""CarPlay v1 diagnostic fields, in the order written by fps_test.c."""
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
EGL_FIELDS = (
    "egl_shared egl_direct egl_state egl_reason egl_pool egl_flags egl_pre_shared egl_pre_direct"
).split()
BOTTLENECK_FIELDS = (
    "egl_create_n egl_create_ms egl_destroy_n egl_destroy_ms egl_reuse_n "
    "finish_n finish_ms finish_max_ms touch_n touch_queue_n touch_queue_ms touch_queue_max_ms "
    "touch_wait_n touch_wait_ms touch_wait_max_ms egl_cached"
).split()
UPDATE_FIELDS = (
    "notify_merged update_held update_retry touch_held touch_retry update_n update_ms update_max_ms "
    "sync_n sync_ms sync_max_ms render_ms render_max_ms touch_sync_n touch_sync_ms touch_render_ms"
).split()
PROFILE_FIELDS = (
    "profile qt_flags move_n first_signal first_move first_timer retry_signal retry_move retry_timer "
    "retry_early skip_newer skip_busy skip_layout skip_other hud_saved hud_writes "
    "signal_wait_n signal_wait_ms move_wait_n move_wait_ms timer_wait_n timer_wait_ms sync_gt16 sync_gt40"
).split()
GAP_FIELDS = (
    "gap_ms gap_flags gap_source gap_retries gap_input_max_ms gap_inputs gap_received_ms gap_decoded_ms "
    "gap_buf_ms gap_request_ms gap_sync_ms gap_draw_ms gap_submit_ms gap_beat_ms gap_retry_ms gap_end_ms"
).split()
PROBE_FIELDS = (
    "probe_mode probe_state probe_reason probe_caps probe_sent probe_up "
    "probe_down_n probe_move_n probe_release_n probe_cancel_n probe_contacts probe_forwarded "
    "probe_start_ms probe_end_ms probe_active probe_expected"
).split()
PROBE_DETAIL_FIELDS = (
    "probe_apis probe_checks probe_route probe_width probe_height probe_attempts probe_up_attempts probe_rejected"
).split()
# CP23 preserves both 24-value snapshots in wire order. Rectangles use
# unsigned, offset-binary origins to keep -1 reserved for missing intervals.
DISPLAY_SOURCES = ("metrics", "gdi", "window", "qt", "sysui", "gl")
DISPLAY_FIELDS = ["mask"]
for source in DISPLAY_SOURCES:
    if source not in ("metrics", "gdi"):
        DISPLAY_FIELDS.extend((source + "_x_bias", source + "_y_bias"))
    DISPLAY_FIELDS.extend((source + "_w", source + "_h"))
DISPLAY_FIELDS.extend(("target_flags", "path_matches", "ms"))
BEFORE_FIELDS = ["before_" + name for name in DISPLAY_FIELDS]
LIVE_FIELDS = ["live_" + name for name in DISPLAY_FIELDS]
# CP24. The six mutually exclusive bins also define point kinds 1 to 6.
# A point kind of zero means no query, distinct from WindowFromPoint returning NULL.
HIT_KINDS = ("null", "own", "child", "gui", "other", "unknown")
RAW_FIELDS = ["raw_" + k for k in HIT_KINDS]
MAPPED_FIELDS = ["mapped_" + k for k in HIT_KINDS]
START_FIELDS = ["start_flags", "start_raw", "start_mapped"]
MANUAL_FIELDS = ["manual_flags", "manual_raw", "manual_mapped"]
COORD_FIELDS = (["coord_flags", "client_w", "client_h", "coord_origin_x_bias", "coord_origin_y_bias"]
                + RAW_FIELDS + MAPPED_FIELDS + ["coord_round_trips"] + START_FIELDS + MANUAL_FIELDS)
# CP25. Each phase has packed cumulative press / release / contact / route
# counts and an independent set of direction bits. The durations are fixed.
VISIT_PHASE_MS = 4000
VISIT_PHASES = ("손 떼고 대기", "왼쪽 1회", "오른쪽 1회", "위쪽 1회", "왼쪽 짧게 2회", "손 떼고 관찰")
VISIT_COUNTS = [f"visit_counts_{i}" for i in range(len(VISIT_PHASES))]
VISIT_DIRS = [f"visit_dirs_{i}" for i in range(len(VISIT_PHASES))]
ROUTE_COUNTS = ["route_zero_n", "route_nonzero_n"]
VISIT_FIELDS = (VISIT_COUNTS + VISIT_DIRS + ROUTE_COUNTS +
                "after_sync_n sync_body_ms sync_body_max_ms post_sync_ms post_sync_max_ms gap_after_age".split() +
                [f"gap{rank}_{name}" for rank in (2, 3)
                 for name in ("ms", "end_ms", "inputs", "sync_age", "after_age", "draw_age")])
# CP26 and CP27 share the CP24 prefix and the CP25 wire size. These two independent
# snapshots replace *all* visit fields, including the per-sample gap details.
AB_METHODS = ("qt_", "ce_")
AB_SUFFIXES = (
    "status sent up down_n move_n release_n cancel_n contacts forwarded zero_n nonzero_n "
    "hover_sent hover_seen start_ms end_ms accepted"
).split()
AB_FIELDS = [prefix + name for prefix in AB_METHODS for name in AB_SUFFIXES]
# CP28 replaces CE dispatch with a physical swipe. The former hover slots
# now hold availability and observation data. Keep CP26/27 labels intact.
QT_FIELDS = [f"qt_{k}" for k in AB_SUFFIXES[:11] + ["api_mask", "reserved"] + AB_SUFFIXES[13:]]
PANEL_FIELDS = QT_FIELDS + [f"panel_{k}" for k in AB_SUFFIXES[:11] + ["flags", "withheld"] + AB_SUFFIXES[13:]]
PANEL_STATUS = {0: "대기", 2: "관측 중", 3: "관측 종료", 5: "대상 창 또는 포커스 확인 실패", 8: "중단"}
# CP29 uses A's spare slot for QMouseEvent constructor lookups. A zero
# value belongs to the prototype. The one-based IDs follow the wire bits.
QT29_FIELDS = QT_FIELDS[:12] + ["qt_ctors"] + QT_FIELDS[13:]
QT_CTOR_LABELS = tuple(f"{kind} · QPointF {points}개" for kind in ("QFlags", "uint") for points in (1, 2, 3))
QT_CTOR_PRIORITY = (2, 3, 5, 6, 1, 4)
# B belongs to the in-app test widget only.
LOCAL_RESERVED = [f"local_reserved_{i}" for i in (7, 8, 9, 10, 12)]
LOCAL_FIELDS = ([f"local_{k}" for k in AB_SUFFIXES[:7]] + LOCAL_RESERVED[:4] +
                ["local_delta_px", LOCAL_RESERVED[4], "local_start_ms", "local_end_ms", "local_accepted"])
LOCAL_STATUS = {0: "대기", 2: "드래그 중", 3: "완료", 5: "대상 확인 실패", 7: "입력 거절", 8: "중단"}
# CP30 keeps the two wire slots but records a single NAVER drag. Only the
# format marker is populated in the first slot. There is no Qt dispatch.
CP30_RESERVED = [f"cp30_reserved_{i}" if i != 11 else "cp30_marker" for i in range(16)]
NAVER_FIELDS = (["naver_" + k for k in AB_SUFFIXES[:11]] +
                ["naver_delta_px", "naver_mouse_event", "naver_start_ms", "naver_end_ms", "naver_down_requested"])
NAVER_STATUS = {0: "대기", 2: "드래그 요청 중", 3: "요청 완료", 4: "mouse_event 없음",
                5: "대상 창 또는 포커스 확인 실패", 8: "중단"}
# CP31 replaces only the first slot. The CP30 requests and observations
# remain in the second slot, including the original held-move counter.
CP31_DIAGNOSTICS = (
    "win_down_n win_move_n win_up_n win_cancel_n qml_move_n "
    "read_attempts read_ok read_fail read_busy read_skip diag_flags cp31_marker "
    "cursor_samples cursor_changes key_samples key_downs"
).split()
NAVER_FORMATS = ("CP30", "CP31")
AB_FORMATS = {"CP26": AB_METHODS, "CP27": AB_METHODS, "CP28": ("qt_", "panel_"), "CP29": ("qt_", "local_"),
              "CP30": ("naver_",), "CP31": ("naver_",)}
AB_STATUS = (
    "대기", "누르기 전 위치 확인 중", "드래그 중", "전송 종료", "필수 기능 없음", "대상 창 또는 포커스 확인 실패",
    "누르기 전 위치 미확인", "입력 거절", "중단", "해제 실패", "Qt 누름 미확인",
)


def visit_counts(packed):
    """Four independent counters, each saturating at 15."""
    return tuple((packed >> shift) & 15 for shift in (0, 4, 8, 12))


PROBE_COUNTERS = PROBE_FIELDS[4:12] + PROBE_DETAIL_FIELDS[5:]
PROBE_APIS = ("SendInput", "GetSystemMetrics", "GetForegroundWindow", "WindowFromPoint",
              "GetWindowThreadProcessId", "GetAsyncKeyState", "GetCurrentThreadId",
              "QThread::currentThreadId", "QWindow::winId", "Qt 이동 필터")
PROBE_ROUTES = ("선택 안 됨", "CE GUI 스레드", "Qt GUI 스레드", "Qt 창의 소유 스레드")
PROBE_STATES = ("", "시작 대기", "드래그 중", "반응 관측 중", "측정 종료", "지원 조건 미충족", "시험 중단", "입력 실패")
PROBE_REASONS = (
    "기록된 문제 없음", "SendInput 함수 없음", "사전 검사에 필요한 기능 또는 스레드 정보 부족", "해상도 또는 화면 배치 불일치",
    "전면 창·소유 스레드·드래그 경로 검사 중단", "차량 화면 준비 미완료 또는 가림", "사용자가 중지함", "추가 접촉 또는 개입 감지",
    "시험 타이머 지연", "운영체제가 입력 거절", "운영체제가 해제 거절", "터치 취소",
    "연결 종료 또는 화면 전환", "이미 눌린 버튼 감지", "Qt 이동 필터 없음", "내부 오류",
)
PROBE_CAPS = ("SendInput", "화면 정보 조회", "768 × 1024 해상도", "창 확인 기능",
              "앱 소유 전면 창", "Qt 이동 필터", "CarPlay 화면 준비 및 소유", "GetAsyncKeyState")
SOURCES = ("signal", "move", "timer")
SOURCE_LABELS = ("영상 알림", "이동 이벤트", "타이머")
CP13_FIELDS = BASE_FIELDS + EXTRA_FIELDS
CP14_FIELDS = CP13_FIELDS + TRIAL_FIELDS
CP17_FIELDS = CP14_FIELDS + EGL_FIELDS
CP18_FIELDS = CP17_FIELDS + BOTTLENECK_FIELDS
CP19_FIELDS = CP18_FIELDS + UPDATE_FIELDS
CP20_FIELDS = CP19_FIELDS + PROFILE_FIELDS + GAP_FIELDS
CP21_FIELDS = CP20_FIELDS + PROBE_FIELDS
CP22_FIELDS = CP21_FIELDS + PROBE_DETAIL_FIELDS
CP23_FIELDS = CP22_FIELDS + BEFORE_FIELDS + LIVE_FIELDS
CP24_FIELDS = CP23_FIELDS + COORD_FIELDS
CP25_FIELDS = CP24_FIELDS + VISIT_FIELDS
CP26_FIELDS = CP24_FIELDS + AB_FIELDS
CP27_FIELDS = CP26_FIELDS  # Direct CE drag. Both hover counters are reserved at zero.
CP28_FIELDS = CP24_FIELDS + PANEL_FIELDS
CP29_FIELDS = CP24_FIELDS + QT29_FIELDS + LOCAL_FIELDS
CP30_FIELDS = CP24_FIELDS + CP30_RESERVED + NAVER_FIELDS
CP31_FIELDS = CP24_FIELDS + CP31_DIAGNOSTICS + NAVER_FIELDS
FORMATS = {"CP12": BASE_FIELDS, "CP13": CP13_FIELDS, "CP14": CP14_FIELDS,
           "CP16": CP17_FIELDS, "CP17": CP17_FIELDS, "CP18": CP18_FIELDS, "CP19": CP19_FIELDS,
           "CP20": CP20_FIELDS, "CP21": CP21_FIELDS, "CP22": CP22_FIELDS, "CP23": CP23_FIELDS, "CP24": CP24_FIELDS,
           "CP25": CP25_FIELDS, "CP26": CP26_FIELDS, "CP27": CP27_FIELDS, "CP28": CP28_FIELDS,
           "CP29": CP29_FIELDS, "CP30": CP30_FIELDS, "CP31": CP31_FIELDS}
VERSIONS = {fmt: "0.1." + fmt[2:] for fmt in FORMATS}
EGL_STATES = ("꺼짐 또는 대기", "전체화면 대기", "EGL_SHARED 선택", "EGL_DIRECT 선택", "기존 GL 복귀")
EGL_REASONS = (
    "기록된 문제 없음", "화면 크기 또는 배치", "화면 수명 주기 또는 컨텍스트",
    "이전 차단 기록 또는 중단된 시도", "라이브러리 또는 진입점", "필수 확장 미지원",
    "픽스맵 또는 이미지", "셰이더", "픽셀 확인", "영상 소스·동기화·바인딩",
    "제출 또는 펜스", "직접 참조 가져오기 실패 또는 거절", "직접 참조에 부적합한 소스",
    "상태 기록 쓰기 실패", "GL 상태",
)
EGL_POOLS = (
    "꺼짐 또는 시작 전", "직접 참조 버퍼 요청 또는 충분한 버퍼 확보", "버퍼 배치 불일치",
    "메모리 예산 초과", "드라이버 복귀·거절 또는 수량 부족", "할당된 버퍼 부적합",
)
# In bit order, least significant first. Selection or a bind does not prove a swap.
EGL_FLAGS = (
    "공유 기능 빌드", "직접 참조 기능 빌드", "준비 시도", "공유 준비 완료",
    "직접 바인딩 시도", "직접 바인딩 확인", "대체 경로 전환", "공유 표면 동기 완료",
)
CP17_FLAGS = (
    "공유 표면 검사 기능 빌드", "직접 참조 기능 빌드", "준비 시도", "화면 밖 이미지 검사 성공",
    "직접 바인딩 시도", "직접 바인딩 확인", "경로 중단 또는 전환", "직접 참조 동기화 방식 선택(glFinish)",
    "EGL_KHR_fence_sync 확장", "eglCreateSyncKHR", "eglClientWaitSyncKHR", "eglDestroySyncKHR",
    "전체화면 EGL_DIRECT 전용",
)
CP17_STATES = (*EGL_STATES[:4], "직접 참조 실패·중단")
CP17_REASONS = (*EGL_REASONS[:5], "필수 확장 또는 펜스 기능 미지원", *EGL_REASONS[6:])
DIRECT_ONLY = 4096
SYNC_FINISH = 128
ROUTE_STOP = 64
REASONS = ("PAIR", "ROW", "BUF", "FMT", "BUSY", "PERF", "ERR", "WARM", "TIME", "PAD", "LIMIT", "BOUND")
BUFFER_RESULTS = ("기본값 유지", "요청 수락", "개수 조정", "요청 거절", "설정 실패 후 기본값 복귀", "정체 후 기본값 복귀")
ROUNDS = ("시작 전", "초기 시험", "화면 움직임 감지 후 재시험")
STOPS = (
    "중단 기록 없음", "블록 복사와 업로드 합계가 큼", "블록 방식의 업로드가 느림",
    "블록 방식의 업로드 지연 지속", "직접 업로드 시험이 느림", "직접 업로드 지연 지속",
    "직접 업로드 시험 시간 초과", "GL 오류", "블록 방식의 프레임 간격 기준 미충족",
    "직접 업로드의 프레임 간격 기준 미충족",
)
