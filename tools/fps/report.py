"""Render a decoded CarPlay performance recording as one offline Korean HTML report."""
from html import escape
import json
from string import Template

from fps_schema import (AB_FORMATS, AB_METHODS, AB_STATUS, LOCAL_STATUS, NAVER_FORMATS, NAVER_STATUS, PANEL_STATUS,
                        BUFFER_RESULTS, CP17_FIELDS, CP17_FLAGS, CP17_REASONS, CP17_STATES, COORD_FIELDS, DIRECT_ONLY, FORMATS,
                        DISPLAY_SOURCES, VISIT_COUNTS, VISIT_DIRS, VISIT_PHASE_MS, VISIT_PHASES, visit_counts,
                        EGL_FLAGS, EGL_POOLS, EGL_REASONS, EGL_STATES, MAPPED_FIELDS, RAW_FIELDS,
                        PROBE_APIS, PROBE_CAPS, PROBE_REASONS, PROBE_ROUTES, PROBE_STATES, QT_CTOR_LABELS, REASONS,
                        ROUNDS, ROUTE_STOP, SOURCES, SOURCE_LABELS, STOPS, SYNC_FINISH, TRIAL_FIELDS, VERSIONS)

_DASH = "—"


def _duration(rows):
    return sum(r["span_ms"] for r in rows)


def _seconds(ms):
    return f"{ms / 1000:.3f}".rstrip("0").rstrip(".") + "초"


def _mean(rows, key):
    # Use unrounded fresh swap counts for FPS. Other fields are interval
    # averages, and a missing measurement only affects its own denominator.
    source = "swaps" if key == "fps" else key
    known = [r for r in rows if r[source] >= 0]
    ms = _duration(known)
    if not ms:
        return _DASH
    if key == "fps":
        return f'{sum(r["swaps"] for r in known) * 1000 / ms:.1f}'
    return f'{sum(r[key] * r["span_ms"] for r in known) / ms:.1f}'


def _percent(ms, total):
    return f"{100 * ms / total:.1f}%" if total else _DASH


def _compare(groups):
    columns = ("in", "dec", "buf", "ui", "gl", "fps", "queue", "wait", "upload", "submit", "swap", "copy")
    cells = []
    for label, subset in groups:
        values = [_seconds(_duration(subset))] + [_mean(subset, key) for key in columns]
        cells.append(f'<tr><th scope="row">{label}</th>' + "".join(f"<td>{v}</td>" for v in values) + "</tr>")
    return "".join(cells)


def _unassigned(row):
    """CP14 has no EGL mode field. Missing/inconsistent counts are not zero."""
    total, direct, packed = (row[k] for k in ("swaps", "direct", "packed"))
    if min(total, direct, packed) < 0 or direct + packed > total:
        return -1
    return total - direct - packed


def _direct_summary(rows, direct, total, last, incomplete):
    """Verify the app's decoder-to-display path, including work discarded before a swap."""
    policy = all(r["egl_flags"] & DIRECT_ONLY for r in rows)
    copy_counts = [r[k] for r in rows for k in ("all_copies", "aborted", "overlap_copies")]
    if any(r["egl_state"] == 4 or r["egl_flags"] & ROUTE_STOP for r in rows):
        result = "실패 · 직접 참조 중단 기록"
    elif total != direct:
        result = "실패 · EGL_SHARED 또는 기존 GL 경로 사용"
    elif any(n > 0 for n in copy_counts):
        result = "실패 · CPU 복사 작업 기록"
    elif not total:
        result = "판정 보류 · 새 영상 교환 없음"
    elif not policy:
        result = "판정 보류 · 전체화면 전용 설정 미확인"
    elif any(n < 0 for n in copy_counts):
        result = "판정 보류 · CPU 복사 계측 누락"
    elif incomplete:
        result = "판정 보류 · 일부 기록 또는 측정 공백"
    else:
        result = "통과 · 모든 새 영상 직접 참조, CPU 복사 0장"
    features = " · ".join(f'{CP17_FLAGS[i]} {"확인" if last & (1 << i) else "미확인"}'
                          for i in range(8, 12))
    finish = "확인" if last & SYNC_FINISH else "미확인"
    return (
        f'<p><b>EGL_DIRECT {direct:,}장 / 전체 {total:,}장 ({_percent(direct, total)})</b> &nbsp; '
        f'전체화면 전용 설정 {"확인" if policy else "미확인"}</p>'
        f'<p><b>제로 카피 검증 · {result}</b></p>'
        f'<p>마지막 동기화 정보 · glFinish 방식 선택 {finish} · {features}</p>'
        '<p class="muted">디코더 출력부터 화면 교환까지 앱이 기록한 경로와 CPU 복사만 검사합니다. '
        '드라이버 내부 복사는 측정할 수 없습니다. 화면 밖 이미지 검사는 공유 재생 장수에서 제외합니다.</p>')


def _egl_summary(rows, direct_mode=False, incomplete=False):
    """Only completed fresh swaps count. Pre-recording totals are frozen snapshots."""
    if not rows:
        return '<p class="notice">EGL 사용 여부를 확인할 유효 구간이 없습니다.</p>'
    last = rows[-1]
    # Unplugging may clear the stream before the final capture. Retain that
    # window's swaps, but show the most recent observed stream diagnostics.
    if direct_mode:
        last = next((r for r in reversed(rows) if r["egl_state"] or r["egl_reason"]
                     or r["egl_flags"] & 4), last)
    shared = sum(r["egl_shared"] for r in rows)
    direct = sum(r["egl_direct"] for r in rows)
    total = sum(r["swaps"] for r in rows)
    count = shared + direct
    status = "EGL 사용 확인" if count else "EGL 사용 기록 없음" if total else "새 영상 교환 없음"
    states = CP17_STATES if direct_mode else EGL_STATES
    reason = _lookup(CP17_REASONS if direct_mode else EGL_REASONS, last["egl_reason"])
    if direct_mode and last["egl_reason"] == 5 and last["egl_flags"] & SYNC_FINISH:
        reason = "펜스 미지원 · glFinish 동기화 선택"
    check = _direct_summary(rows, direct, total, last["egl_flags"], incomplete) if direct_mode else ""
    return (
        f'<div class="transfer" id="egl-summary"><h2>{status}</h2>'
        f'<p><b>측정 중 EGL {count:,}장 / 전체 {total:,}장 ({_percent(count, total)})</b> &nbsp; '
        f'EGL_SHARED {shared:,}장 · EGL_DIRECT {direct:,}장</p>'
        f'{check}'
        f'<p>측정 시작 전 공유 {last["egl_pre_shared"]:,}장 · 직접 참조 {last["egl_pre_direct"]:,}장</p>'
        f'<p>마지막 상태 · {_lookup(states, last["egl_state"])} &nbsp; '
        f'최근 문제 · {reason} &nbsp; '
        f'버퍼 · {_lookup(EGL_POOLS, last["egl_pool"])}</p>'
        '<p class="muted">사용 여부는 유효 구간에 새 영상이 실제로 교환된 경로로 판정합니다. '
        '측정 전 교환과 준비·바인딩 시도는 집계에서 제외합니다. 구간별 상태와 전환 이력은 아래 그래프에서 확인하세요.</p></div>')


def _route_summary(rows, egl=False):
    """Keep the original time-weighted comparison; show counts separately."""
    known = [r for r in rows if _unassigned(r) >= 0]
    if not known:
        return '<p class="foot">전송 경로별 교환 횟수를 확인할 수 없습니다.</p>'
    total = sum(r["swaps"] for r in known)
    direct = sum(r["direct"] for r in known)
    packed = sum(r["packed"] for r in known)
    other = total - direct - packed
    missing = len(rows) - len(known)
    # UP is an already rounded mean of legacy GL uploads in this sample.
    # Count only actual samples; no upload on another path costs neither
    # zero milliseconds nor one sample. Do not estimate per-EGL times.
    uploaded = [(r["direct"] + r["packed"], r["upload"]) for r in known if r["upload"] >= 0]
    n = sum(count for count, _ in uploaded)
    mean = _per_frame(sum(count * value for count, value in uploaded), n)
    note = (f'경로별 횟수가 없거나 맞지 않는 {missing}개 구간은 이 집계에서만 제외했습니다. ' if missing else "")
    if other and not egl:
        note += ('미분류(EXT)는 새 영상 교환 중 DIR과 복사본으로 설명되지 않는 장수입니다. '
                 '공유 표면과 직접 참조의 구분 및 프레임별 지연 확인에는 같은 구간의 차량 로그가 필요합니다. ')
    label = "EGL" if egl else "미분류"
    return (f'<div class="transfer"><p><b>새 영상 교환 {total:,}장</b> &nbsp; '
            f'DIR {direct:,}장 · 복사본 {packed:,}장 · {label} {other:,}장 ({_percent(other, total)})</p>'
            f'<p><b>기존 GL 업로드</b> &nbsp; 표본 {n:,}장 · 장당 UP {mean}</p>'
            f'<p class="muted">{note}UP는 측정값이 있는 구간의 반올림된 평균을 DIR과 복사본의 합계로 가중한 근삿값입니다. '
            '아래 비교표의 시간 가중 평균과 다를 수 있습니다.</p></div>')


def _transfer_summary(rows):
    """Summarize observed events only. Never treat a missing row as zero."""
    def gaps(name, maximum, count):
        ends = [r[count] for r in rows if r[count] >= 0]
        times = [r[maximum] for r in rows if r[maximum] >= 0]
        return (f"{name} {sum(ends) if ends else _DASH}회"
                f" (최대 {str(max(times)) + 'ms' if times else _DASH})")

    def cost(label, key, number):
        known = [(number(r), r[key]) for r in rows if number(r) >= 0]
        samples = sum(n for n, ms in known if ms >= 0)
        avg = (f"{sum(n * ms for n, ms in known if ms >= 0) / samples:.1f}ms"
               if samples else _DASH)
        return f"{label} {sum(n for n, _ in known) if known else _DASH}장 · {avg}"

    def row_copies(r):
        return r["packed"] - r["bulk"] if r["bulk"] >= 0 and r["packed"] >= 0 else -1

    counts = [gaps("입력", "max_in_ms", "in_long"), gaps("새 영상 교환", "max_swap_ms", "swap_long")]
    costs = [cost("블록 복사", "bulk_ms", lambda r: r["bulk"]),
             cost("행별 복사", "row_ms", row_copies),
             cost("직접 업로드", "direct_ms", lambda r: r["direct"])]
    return ('<div class="transfer"><p><b>100ms 초과 간격</b> &nbsp; ' + " / ".join(counts) +
            '</p><p><b>처리 장수와 평균 시간</b> &nbsp; ' + " / ".join(costs) +
            '</p><p class="muted interactive">유효 구간에 기록된 값입니다. 복사는 CP, 직접 업로드는 UP의 구간 평균을 각 방식의 장수로 가중했습니다. 서로 다른 작업을 측정하므로 시간만으로 우열을 판단하기 어렵습니다.</p></div>')


def _unit(value, suffix=""):
    return f"{value:,}{suffix}" if value >= 0 else _DASH


def _lookup(labels, index):
    return labels[index] if 0 <= index < len(labels) else _DASH


def _per_frame(total, count):
    return f"{total / count:.1f}ms" if total >= 0 and count > 0 else _DASH


def _timing_table(title, stages, rows, low, high):
    """Stage times are window totals. The two halves of WAIT share one sample count."""
    def total(group, key):
        return sum(r[key] for r in group)

    body = []
    for label, key in stages:
        count = {"render": "sync_n", "touch_render": "touch_sync_n"}.get(key, key + "_n")
        n = total(rows, count)
        ms = _unit(total(rows, key + "_ms"), "ms") if n else _DASH
        peak = max(r.get(key + "_max_ms", -1) for r in rows) if n else -1
        avg, slow, fast = (_per_frame(total(group, key + "_ms"), total(group, count))
                           for group in (rows, low, high))
        body.append(f'<tr><th scope="row">{label}</th><td>{n:,}회</td><td>{ms}</td>'
                    f'<td>{avg}</td><td>{_unit(peak, "ms")}</td><td>{slow}</td><td>{fast}</td></tr>')
    return (
        f'<div class="scroll"><table aria-label="{title}">'
        '<thead><tr><th>작업</th><th>횟수</th><th>합계</th><th>평균</th><th>최대</th>'
        '<th>20 FPS 미만 평균</th><th>30 FPS 이상 평균</th></tr></thead><tbody>' + "".join(body) +
        '</tbody></table></div>')


def _update_summary(rows, low, high):
    def total(key):
        return sum(r[key] for r in rows)

    stages = (("영상 update() 호출", "update"), ("첫 요청 → 동기화", "sync"), ("동기화 → 그리기", "render"),
              ("터치 중 첫 요청 → 동기화", "touch_sync"), ("터치 중 동기화 → 그리기", "touch_render"))
    n, swaps = total("sync_n"), total("swaps")
    return (
        '<section id="updates"><h2>Qt 갱신 요청과 그리기 대기</h2>'
        f'<p>디코더 알림 병합 {total("notify_merged"):,}회 · 갱신 보류 {total("update_held"):,}회 '
        f'(터치 중 {total("touch_held"):,}회) · 재요청 {total("update_retry"):,}회 (터치 중 {total("touch_retry"):,}회)</p>'
        '<p class="foot">이전 알림이 대기 중이면 새 알림을 합칩니다. Qt에 이미 갱신을 요청했다면 추가 요청을 보류하고, '
        '대기 한도를 넘기면 다시 요청합니다. 이 횟수만으로 영상 누락 여부를 판단할 수 없습니다.</p>'
        f'<p><b>WAIT 구간 분리 {n:,}장 / 새 영상 교환 {swaps:,}장 ({_percent(n, swaps)})</b></p>'
        f'{_timing_table("Qt 갱신과 동기화 전후의 대기 시간", stages, rows, low, high)}'
        '<p class="foot">첫 갱신 요청부터 그리기 시작(screen_draw)까지 Qt 동기화 시작(beforeSynchronizing)을 확인한 '
        '새 영상만 두 단계로 나눕니다. 터치 여부는 첫 요청 시점으로 구분합니다. 표본이 없거나 최댓값을 기록하지 않은 칸은 — 로 표시합니다.</p>'
        '<p class="foot">영상 update()는 QQuickWindow::update() 호출 자체에 걸린 시간입니다. WAIT와 겹칠 수 있어 '
        '대기 시간에 더하지 마세요. 각 평균은 해당 구간의 시간 합계를 표본 수 합계로 나눈 값입니다.</p></section>')


def _probe_input(r):
    """Classify only the OS boundary. CP21 did not count attempts or retries."""
    if r["probe_mode"] == 3:
        return "읽기 전용 · SendInput 미시도 · 호출 0회"
    if r["probe_mode"] == 4:
        return "수동 통합 진단 · SendInput 미시도 · 호출 0회"
    if r["probe_mode"] == 1:
        if "coord_flags" in r:
            return "수동 기준 · SendInput 미시도 · 호출 0회"
        return "수동 시험에서는 자동 입력을 보내지 않습니다."
    sent, expected, up = r["probe_sent"], r["probe_expected"], r["probe_up"]
    attempts = r.get("probe_attempts")
    ups = r.get("probe_up_attempts")
    reason = r["probe_reason"]
    if attempts == 0 or (attempts is None and not sent and r["probe_state"] in (1, 5, 6)):
        return "SendInput 미시도 · 호출 0회" if attempts == 0 else "SendInput 미시도"
    if not sent:
        status = "첫 누름(DOWN) 거절" if attempts or reason == 9 else "입력 수락 기록 없음 · 시도 여부 미확인"
    elif sent == expected and up:
        status = "전체 입력 수락"
    elif reason == 9 or (attempts is not None and r["probe_rejected"] > ups - up):
        status = "이동(MOVE) 거절 · 드래그 미완료"
    else:
        status = "드래그 미완료"
    if ups == 2:
        status += " · 해제(UP) 재시도 " + ("수락" if up else "거절")
    elif reason == 10 or (ups and not up):
        status += " · 해제(UP) 거절"
    if attempts is not None:
        status += f' · 전체 시도 {attempts}회(해제 {ups}회 포함) · 거절 {r["probe_rejected"]}회'
    return status


def _probe_dependencies(rows, fmt):
    """CP21 grouped flags cannot identify exactly which dependency was missing."""
    r = rows[-1]
    caps = r["probe_caps"]
    if "probe_apis" not in r:
        if r["probe_reason"] != 2:
            return ""
        text = "사전 검사에서 중단되어 해상도와 창 소유권을 검사하지 않았습니다."
        if not caps & 8:
            text += " 창 확인 함수 또는 GUI 스레드 ID 중 하나 이상을 확보하지 못했습니다."
            sync = sum(row["sync_n"] for row in rows)
            if sync and not any(row["qt_flags"] & 6 for row in rows):
                text += (f" 동기화 {sync:,}건에서 스레드 비교 결과가 없어 GUI 스레드 ID 조회를 "
                         "먼저 확인할 만합니다.")
        return f'<p class="transfer">{text} CP21은 이 조건들을 묶어 기록하므로 정확한 원인은 알 수 없습니다.</p>'

    apis, checks = r["probe_apis"], r["probe_checks"]

    def api_list(available):
        return ", ".join(label for i, label in enumerate(PROBE_APIS)
                         if (fmt not in ("CP28", "CP29", *NAVER_FORMATS) or i) and bool(apis & (1 << i)) == available) or _DASH

    def check(run, bit):
        return ("통과" if checks & bit else "실패") if run else "미실행"

    width, height = r["probe_width"], r["probe_height"]
    geometry = "미실행"
    if checks & 16:
        geometry = f'{width or _DASH} × {height or _DASH} · ' + ("통과" if caps & 4 else "실패")
    target = checks & 512
    conflict = " · CE와 Qt 스레드 식별 결과 충돌" if checks & 256 else ""
    gates = (f'<p>전면 창 조회 {check(target, 32)} · 창 소유권 검사 {check(target and checks & 32, 64)} · '
             f'드래그 경로 검사 {check(target and checks & 64, 128)}</p>')
    if r["probe_mode"] == 3:
        gates = '<p>자동 입력용 대상 검사는 실행하지 않습니다. 위 표는 별도로 조회한 결과입니다.</p>'
    elif fmt in NAVER_FORMATS:
        gates = ("<p>mouse_event 사용 가능 여부와 요청 횟수는 위의 NAVER drag 결과에서 확인하세요. "
                 "아래 목록은 창과 입력 상태를 확인하는 데 쓰는 기능입니다.</p>")
    elif fmt == "CP29":
        gates = ("<p>A의 Qt 입력 준비 여부는 위의 함수 조회 결과를 확인하세요. "
                 "B는 앱 내부 위젯에서만 실행하므로 화면 크기와 좌표 조회 결과는 참고용입니다.</p>")
    elif fmt == "CP28":
        gates = ("<p>Qt 입력 준비 여부는 위의 함수 조회 결과를 확인하세요. "
                 "이 화면 크기는 참고용이며 패널 접촉 관측 결과와 별개입니다.</p>")
    elif r["probe_mode"] == 5:
        detail = ("B는 포인터 이동을 미리 확인하지 않고 누름부터 시도합니다." if fmt == "CP27" else
                  "B의 누름 전 위치 확인 결과는 위 표에 있습니다.")
        gates = ('<p>화면 크기의 통과 여부는 기존 Auto single drag의 기준입니다. A/B 시험은 앱 창과 '
                 f'소유 스레드, 앱 내부 크기를 따로 확인합니다. {detail}</p>')
    return (
        '<div class="transfer"><h3>자동 입력 사전 검사</h3>'
        f'<p>화면 크기 {geometry} · 창 확인 경로 {PROBE_ROUTES[r["probe_route"]]}{conflict}</p>'
        f'{gates}'
        f'<p>CE GUI 스레드 조회 {check(apis & 64, 1)} · Qt GUI 스레드 조회 {check(apis & 128, 2)} · '
        f'Qt 창 확인 {check(apis & 256, 4)} · 동기화 스레드 조회 {"확인" if checks & 8 else "미확인"}</p>'
        f'<p>사용 가능 · {api_list(True)}</p><p>사용 불가 · {api_list(False)}</p>'
        '<p class="foot">창과 경로는 마지막 검사 기준입니다. 동기화 스레드 조회는 한 번이라도 확인되면 표시합니다. '
        '창 핸들과 스레드 ID 값은 기록하지 않습니다.</p></div>')


def _display_values(r, stage):
    """Render sizes and signed origins without changing the original slot values."""
    mask = r[stage + "_mask"]
    values = []
    for i, source in enumerate(DISPLAY_SOURCES):
        prefix = stage + "_" + source
        if not mask & (1 << i):
            values.append("사용 불가" if source != "gl" else "표본 없음")
        elif not mask & (64 << i):
            values.append("측정값 없음")
        else:
            size = f'{r[prefix + "_w"]} × {r[prefix + "_h"]}'
            if prefix + "_x_bias" in r:
                x, y = r[prefix + "_x_bias"] - 32768, r[prefix + "_y_bias"] - 32768
                size += f" · ({x}, {y})"
            values.append(size)
    if stage == "before":
        return values + [_DASH] * 3
    flags = r["live_target_flags"]
    foreground = "미확인"
    if flags & 1 and r["probe_checks"] & 4:
        foreground = "일치" if flags & 2 else "불일치"
    values.extend((
        foreground,
        "일치" if flags & 8 else "불일치" if flags & 4 else "미실행",
        f'{r["live_path_matches"]}/21점 일치' if flags & 16 else "미실행",
    ))
    return values


def _display_summary(rows):
    """A matching window or viewport cannot establish SendInput coordinates."""
    labels = ("GetSystemMetrics", "GetDeviceCaps", "GetWindowRect", "QWindow", "SysUI 앱 영역",
              "GL 뷰포트", "전면 창과 앱 창", "앱 창 소유 스레드와 GUI", "앱 창의 경로 일치")
    before = _display_values(rows[0], "before")
    live = [_display_values(r, "live") for r in rows]
    table, changes = [], []
    repeated = len({r["live_ms"] for r in rows}) > 1
    for i, label in enumerate(labels):
        values = [sample[i] for sample in live]
        differing = [j for j in range(1, len(values)) if values[j] != values[j-1]]
        for j in differing:
            changes.append((rows[j]["live_ms"], label, values[j-1], values[j]))
        extra = f'<td>{values[-1]}</td><td>{len(differing)}회</td>' if repeated else ""
        table.append(f'<tr><th scope="row">{label}</th><td>{before[i]}</td><td>{values[0]}</td>{extra}</tr>')
    reasons = []
    readings = [(rows[0], "before")] + [(r, "live") for r in rows]
    metrics = [(r[s + "_metrics_w"], r[s + "_metrics_h"]) for r, s in readings]
    if before[0] != live[0][0]:
        reasons.append(f'연결 전후 GetSystemMetrics 변화 · {before[0]} → {live[0][0]}.')
    if "panel_flags" in rows[-1]:
        reasons.append("두 구간의 Qt 이벤트, 패널 접촉과 전달 호출은 위의 A/B 표를 확인하세요.")
    elif "local_delta_px" in rows[-1]:
        reasons.append("B의 이동 거리는 앱 내부 위젯의 좌표로 측정합니다.")
    elif "naver_delta_px" in rows[-1]:
        reasons.append("NAVER drag의 요청 거리는 앱에서 지정한 드래그 경로를 기준으로 계산합니다.")
    elif rows[-1]["probe_mode"] == 5:
        reasons.append("화면 크기와 경로 조회는 참고 정보입니다. 각 방식의 실제 전송 여부는 위 A/B 표에서 확인하세요.")
    elif (1, 1) in metrics:
        reasons.append("GetSystemMetrics가 1 × 1을 보고한 시점에는 자동 드래그의 768 × 1024 조건을 충족하지 않습니다.")
    elif any(size != (768, 1024) for size in metrics):
        reasons.append("GetSystemMetrics로 768 × 1024를 확인하지 못한 시점이 있습니다.")
    else:
        reasons.append("기록된 GetSystemMetrics는 모두 768 × 1024입니다.")
    if any(r[s + "_mask"] & 192 == 192 and size != (r[s + "_gdi_w"], r[s + "_gdi_h"])
           for (r, s), size in zip(readings, metrics)):
        reasons.append("GetSystemMetrics와 GetDeviceCaps의 결과가 서로 다른 시점이 있습니다.")
    reasons.append("창·영상 영역과 경로 일치만으로 실제 터치 좌표 범위나 아이폰의 입력 수신을 확인할 수 없습니다.")
    history = ""
    if changes:
        history = ('<details><summary>연결 중 변경 내역</summary>' +
                   "".join(f'<p>{_seconds(ms)} · {label} · {old} → {new}</p>'
                           for ms, label, old, new in sorted(changes)) + '</details>')
    columns = f'<th>연결 후 · {_seconds(rows[0]["live_ms"])}</th>'
    if repeated:
        columns = (f'<th>연결 후 처음 · {_seconds(rows[0]["live_ms"])}</th>'
                   f'<th>연결 후 마지막 · {_seconds(rows[-1]["live_ms"])}</th><th>연결 중 변경</th>')
    return (
        '<div id="display" class="transfer"><h3>연결 전후 화면과 창 비교</h3>'
        f'<p class="notice">{" ".join(reasons)}</p>'
        '<div class="scroll"><table aria-label="화면 크기와 앱 창의 연결 전후 관측값">'
        f'<thead><tr><th>조회 항목</th><th>연결 전</th>{columns}</tr></thead>'
        f'<tbody>{"".join(table)}</tbody></table></div>{history}'
        '<p class="foot">가로 × 세로 · (원점 x, y)로 표시합니다. SysUI는 앱에 할당한 영역이고 GL은 그리기 영역입니다. '
        '두 화면 크기 함수가 같은 정보를 이용할 수 있습니다. 경로는 예상 지점 21곳에서 앱 창이 확인된 수입니다. '
        '시간은 시험 시작 기준이며, 첫 유효 조회부터 마지막 유효 조회까지 관측된 변화만 셉니다.</p></div>')


_HITS = ("조회 안 됨", "창 없음(NULL)", "앱 창", "자식 창", "같은 GUI 스레드의 다른 창", "다른 스레드의 창", "소유 관계 미확인")


def _path_evidence(rows):
    """Count observations once, even when a later FPS row repeats a frozen snapshot."""
    samples = list({r["live_ms"]: r for r in rows}.values())
    n = len(samples)
    raw_n = 21 * sum(bool(s["coord_flags"] & 64) for s in samples)
    converted_n = sum(s[key] for s in samples for key in MAPPED_FIELDS)

    def ratio(key, total):
        return f'{sum(s[key] for s in samples)}/{total}건' if total else "조회 없음"

    counts = (f'서로 다른 {n}개 시점의 앱 창 일치 · 원래 좌표 {ratio("raw_own", raw_n)}'
              f' · 변환 후 {ratio("mapped_own", converted_n)}')
    exact = sum(s["coord_round_trips"] == 21 for s in samples)
    matched = sum(s["live_target_flags"] == 63 for s in samples)
    return (f'<p>{counts}</p><p>21점 모두 왕복 일치 {exact}/{n}회 · '
            f'전면 창, GUI 소유자와 원래 경로 21점 모두 일치 {matched}/{n}회</p>')


def _coordinate_verdict(rows):
    """Read-only findings cannot authorize an input or establish phone delivery."""
    r = rows[-1]
    auto, screen = r["probe_mode"] == 2, r["probe_mode"] == 3
    conditions = []
    if r["before_mask"] & 64 and (r["before_metrics_w"], r["before_metrics_h"]) != (768, 1024):
        conditions.append(f'연결 전 GetSystemMetrics {r["before_metrics_w"]} × {r["before_metrics_h"]}')
    if r["live_mask"] & 64 and (r["live_metrics_w"], r["live_metrics_h"]) != (768, 1024):
        conditions.append(f'연결 후 GetSystemMetrics {r["live_metrics_w"]} × {r["live_metrics_h"]}')
    if r["live_target_flags"] & 3 == 1 and r["probe_checks"] & 4:
        conditions.append("전면 창과 앱 창 불일치")
    if r["live_target_flags"] & 12 == 4:
        conditions.append("앱 창 소유 스레드와 GUI 스레드 불일치")
    if r["live_target_flags"] & 16 and r["live_path_matches"] < 21:
        conditions.append(f'원래 경로에서 앱 창 {r["live_path_matches"]}/21점')
    if auto and r["probe_attempts"]:
        guard = "자동 입력을 시도했습니다. 수락과 해제 결과는 아래 운영체제 기록을 확인하세요."
    elif conditions:
        guard = "자동 입력 차단 조건이 관측됐습니다. " + " · ".join(conditions)
    elif auto and r["probe_state"] == 5:
        guard = "자동 입력이 차단됐습니다. 사전 검사와 중단 사유를 확인하세요."
    else:
        guard = "이 기록만으로 자동 입력 가능 여부를 판단할 수 없습니다."

    evidence = "" if auto else _path_evidence(rows)
    if screen:
        touch = "화면 진단에서는 자동 입력과 손가락 드래그를 시험하지 않습니다."
        if r["probe_state"] != 4:
            next_step = "진단이 끝나기 전에 중단됐습니다. 중단 사유를 확인하세요."
        elif not all(s["live_target_flags"] == 63 and s["live_mask"] & 64 and
                     (s["live_metrics_w"], s["live_metrics_h"]) == (768, 1024) for s in rows):
            next_step = "자동 시험 보류 · 모든 시점에서 원래 경로와 화면 크기를 확인할 수 있어야 합니다."
        else:
            next_step = "연결 후 화면 크기와 원래 경로가 모든 관측 시점에서 일치했습니다. 자동 시험은 별도 검사가 필요합니다."
        next_step += " 실제 드래그와 비교할 때만 주차 중 Manual reference에서 한 번 밀고 지도 이동 여부를 확인하세요."
    else:
        if not r["probe_down_n"]:
            touch = "Qt 눌림이 관측되지 않았습니다."
        elif not r["probe_move_n"]:
            touch = "Qt 눌림은 관측됐지만 이동은 확인되지 않았습니다."
        elif r["probe_cancel_n"] or r["probe_active"] or not r["probe_release_n"]:
            touch = "Qt 이동은 관측됐지만 취소 또는 해제 상태를 확인해야 합니다."
        else:
            touch = "Qt에서 눌림·이동·해제를 관측했습니다."
        if r["probe_forwarded"]:
            touch += " DiPO 전달 호출이 있습니다."
            next_step = "실제 지도 이동을 화면에서 확인하세요."
        elif r["probe_move_n"]:
            touch += " DiPO 전달 호출은 없습니다."
            next_step = "실제 지도 이동을 화면에서 확인하세요. DiPO 새 접촉 수와 창 조회 결과도 확인하세요."
        elif auto and r["probe_sent"] and not r["probe_up"]:
            next_step = "해제 수락을 확인할 수 없습니다. 해제 기록과 실제 지도 이동을 화면에서 확인하세요."
        else:
            next_step = "주차 상태에서 Manual reference의 Drag left once가 표시되면 한 번 밀고 실제 지도 이동을 화면에서 확인하세요."
    if r["probe_mode"] == 4:
        next_step = "실제 지도 이동을 화면에서 확인하세요. 단계별로 관찰한 반응과 기록을 비교하세요."
    return (f'<div id="verdict" class="notice"><p><b>{guard}</b></p>{evidence}'
            f'<p>{touch} 아이폰 수신 여부는 미확인입니다.</p><p>{next_step}</p></div>')


def _coordinate_point(r, key, label):
    flags = r[key + "_flags"]
    if not flags:
        return f'<tr><th scope="row">{label}</th><td colspan="4">관측되지 않음</td></tr>'
    api = r["coord_flags"]
    forward = "성공" if flags & 2 else "변환 미확인" if api & 2 else "함수 없음"
    reverse = "일치" if flags & 8 else "불일치" if flags & 4 else (
        "미실행" if not flags & 2 else "역변환 미확인" if api & 4 else "함수 없음")
    return (f'<tr><th scope="row">{label}</th><td>{_HITS[r[key + "_raw"]]}</td><td>{forward}</td>'
            f'<td>{_HITS[r[key + "_mapped"]]}</td><td>{reverse}</td></tr>')


def _coordinate_reading(r):
    """Denominators count actual queries, including NULL returns but not conversion failures."""
    flags = r["coord_flags"]
    client = (f'{r["client_w"]} × {r["client_h"]}' if flags & 16 else
              "측정값 없음" if flags & 1 else "함수 없음")
    origin = (f'({r["coord_origin_x_bias"] - 32768}, {r["coord_origin_y_bias"] - 32768})' if flags & 32 else
              "변환값 없음" if flags & 2 else "함수 없음")
    mapped = sum(r[k] for k in MAPPED_FIELDS)
    trips = (f'{r["coord_round_trips"]}/{mapped}점 일치' if flags & 256 else
             "미실행" if flags & 4 else "함수 없음")
    return f'앱 내부 크기 {client} · 화면에서의 원점 {origin} · 왕복 변환 {trips}'


def _coordinate_summary(rows):
    r = rows[-1]
    title = '<div id="coordinates" class="transfer"><h3>좌표 변환과 WindowFromPoint 결과</h3>'
    if r["probe_mode"] == 2:
        return title + '<p>자동 시험에서는 추가 좌표 진단을 실행하지 않습니다. 원래 경로의 조회 결과는 아래 표에 있습니다.</p></div>'
    raw, mapped = sum(r[k] for k in RAW_FIELDS), sum(r[k] for k in MAPPED_FIELDS)
    if not raw:
        interpretation = "원래 경로를 조회하지 못했습니다. WindowFromPoint 사용 여부와 Qt 창 확인 결과를 살펴보세요."
    elif not mapped:
        interpretation = "변환 후 조회된 지점이 없습니다. ClientToScreen 사용 여부와 변환 결과를 확인하세요."
    elif mapped < 21:
        interpretation = f"변환 후 {mapped}/21점만 조회했습니다. 나머지 지점은 창 분류와 왕복 일치 수에서 제외합니다."
    elif r["mapped_own"] > r["raw_own"]:
        interpretation = "변환 후 앱 창이 더 많이 확인됐습니다. 앱 내부 좌표와 화면 좌표의 차이를 점검하세요."
    elif r["raw_null"] == r["mapped_null"] == 21:
        interpretation = "두 경로 모두 21곳에서 창을 찾지 못했습니다."
        if r["start_raw"] == 2:
            interpretation += " 시작 버튼에서는 앱 창이 확인됐습니다. 지도 영역에서의 조회 결과와 다릅니다."
        if r["manual_raw"] == 1 and r["probe_move_n"]:
            interpretation += " 실제 지도 누름에서도 창을 찾지 못했지만 Qt 이동은 관측됐습니다."
    elif r["raw_own"] == r["mapped_own"] == 21:
        interpretation = "두 경로 모두 21곳에서 앱 창을 확인했습니다."
    else:
        interpretation = ("앱 창과 일치하지 않은 지점의 창 종류를 확인하세요." if r["probe_mode"] == 5 else
                          "앱 창이 아닌 지점의 창 종류와 실제 누른 지점의 결과를 비교하세요.")
    if r["mapped_child"] or r["raw_child"]:
        interpretation += " 자식 창은 앱 창 자체와 구분해 집계합니다."
    bins = []
    for label, a, b in zip(_HITS[1:], RAW_FIELDS, MAPPED_FIELDS):
        bins.append(f'<tr><th scope="row">{label}</th><td>{r[a] if raw else _DASH}</td>'
                    f'<td>{r[b] if mapped else _DASH}</td></tr>')
    point_table = ""
    if r["probe_mode"] != 5:
        points = _coordinate_point(r, "start", "시작 버튼")
        if r["probe_mode"] in (1, 4):
            points += _coordinate_point(r, "manual", "첫 지도 누름")
        point_table = (
            '<div class="scroll"><table aria-label="실제 누름 지점의 창과 좌표 왕복 확인">'
            '<thead><tr><th>관측 지점</th><th>원래 좌표</th><th>화면 변환</th><th>변환 후</th><th>왕복</th></tr></thead>'
            f'<tbody>{points}</tbody></table></div>')
    history = ""
    readings = []
    for sample in rows:
        if not readings or any(sample[k] != readings[-1][k] for k in COORD_FIELDS[:18]):
            readings.append(sample)
    if len(readings) > 1:
        def counts(sample, fields):
            return ", ".join(f"{label} {sample[k]}점" for label, k in zip(_HITS[1:], fields) if sample[k]) or _DASH

        history = f'<details><summary>좌표 진단 변경 {len(readings)-1}회</summary>'
        for sample in readings:
            history += (f'<p><b>{_seconds(sample["live_ms"])}</b> · {_coordinate_reading(sample)}<br>'
                        f'원래 좌표 · {counts(sample, RAW_FIELDS)}<br>변환 후 · {counts(sample, MAPPED_FIELDS)}</p>')
        history += '</details>'
    apis = " · ".join(f'{api} {"있음" if r["coord_flags"] & (1 << bit) else "없음"}'
                      for bit, api in enumerate(("GetClientRect", "ClientToScreen", "ScreenToClient", "IsChild")))
    return (
        f'{title}<p>조회 시점 {_seconds(r["live_ms"])} · {_coordinate_reading(r)}</p>'
        f'<p>{interpretation}</p>'
        '<div class="scroll"><table aria-label="드래그 경로 21점의 창 분류">'
        f'<thead><tr><th>창 분류</th><th>원래 좌표 · {raw}/21점 조회</th>'
        f'<th>화면 좌표로 변환 후 · {mapped}/21점 조회</th></tr></thead><tbody>{"".join(bins)}</tbody></table></div>'
        f'{history}<p class="foot">원래 좌표는 경로의 각 지점을 그대로 사용합니다. 변환 후에는 앱 내부 좌표를 화면 좌표로 바꿔 조회합니다. '
        '왕복 일치는 변환 후 조회한 점 중 역변환으로 원래 좌표를 얻은 수입니다. '
        '변환 결과나 자식 창 일치는 자동 입력 허용 조건에 쓰지 않습니다.</p>'
        f'{point_table}'
        '<p class="foot">창 없음(NULL)은 조회했지만 창이 반환되지 않은 경우입니다. 조회 안 됨은 결과가 없음을 뜻합니다. '
        '실제 누른 위치의 좌표와 창 핸들은 저장하지 않습니다.</p>'
        f'<p class="foot">{apis}</p></div>')


def _visit_summary(rows):
    """Event counts use their native bins. Do not prorate frame rows across phase changes."""
    last = rows[-1]
    expected = (0, 1, 1, 1, 2, 0)
    direction = (0, 1, 2, 4, 1, 0)
    directions = ("왼쪽", "오른쪽", "위쪽", "아래쪽", "짧음·불명확")
    inputs, timings = [], []
    for i, name in enumerate(VISIT_PHASES):
        start, end = i * VISIT_PHASE_MS, (i + 1) * VISIT_PHASE_MS
        label = f'<th scope="row">{start//1000}~{end//1000}초 · {name}</th>'
        counts = visit_counts(last[VISIT_COUNTS[i]])
        bits = last[VISIT_DIRS[i]]
        seen = " · ".join(text for j, text in enumerate(directions) if bits & (1 << j)) or _DASH
        down, up, contact, call = ("15+" if v == 15 else v for v in counts)
        if last["end_ms"] <= start and not any(counts) and not bits:
            inputs.append(f'<tr>{label}<td colspan="4">기록 없음</td></tr>')
        else:
            if last["end_ms"] < end:
                check = "일부 기록"
            elif 15 in counts:
                check = "집계 한도"
            elif not expected[i]:
                check = "접촉 흔적" if any(counts) or bits else "입력 없음"
            elif counts[0] != counts[1]:
                check = "경계·해제 확인"
            elif not counts[0]:
                check = "Qt 누름 없음"
            elif counts[0] != expected[i]:
                check = "횟수 확인"
            elif bits != direction[i]:
                check = "방향 확인"
            elif counts[2:] != counts[:2]:
                check = "접촉·호출 확인"
            else:
                check = "횟수·방향 관측"
            inputs.append(f'<tr>{label}<td>{down} / {up}</td><td>{seen}</td>'
                          f'<td>{contact} / {call}</td><td>{check}</td></tr>')
        phase = [r for r in rows if start <= r["end_ms"] - r["span_ms"] and r["end_ms"] <= end]
        if not phase:
            timings.append(f'<tr>{label}<td colspan="6">전체가 이 단계에 속하는 유효 표본 없음</td></tr>')
            continue
        n = sum(r["after_sync_n"] for r in phase)
        body = _per_frame(sum(r["sync_body_ms"] for r in phase), n)
        post = _per_frame(sum(r["post_sync_ms"] for r in phase), n)
        timings.append(f'<tr>{label}<td>{_seconds(_duration(phase))}</td>'
                       f'<td>{_mean(phase, "in")}</td><td>{_mean(phase, "dec")}</td>'
                       f'<td>{_mean(phase, "fps")}</td><td>{n}</td><td>{body} / {post}</td></tr>')
    count, synced = (sum(r[k] for r in rows) for k in ("after_sync_n", "sync_n"))
    split = "동기화 종료 표식과 연결된 영상이 없어 두 구간을 분리할 수 없습니다."
    if count:
        body, post = (max(r[k] for r in rows) for k in ("sync_body_max_ms", "post_sync_max_ms"))
        split = f"동기화 시작 → 종료 최대 {body}ms · 종료 → 그리기 최대 {post}ms. 서로 다른 프레임의 최댓값일 수 있습니다."
    return (
        '<div id="visit" class="transfer"><h3>단계별 손가락 입력과 전달 호출</h3>'
        '<div class="scroll"><table aria-label="지시한 동작과 실제 입력"><thead><tr><th>안내 동작</th>'
        '<th>Qt 누름 / 해제</th><th>관측 방향</th><th>DiPO 접촉 / 호출</th><th>확인 사항</th></tr></thead>'
        f'<tbody>{"".join(inputs)}</tbody></table></div>'
        f'<p>DiPO 전달 함수 반환값 · 0은 {last["route_zero_n"]}회, 0 이외는 {last["route_nonzero_n"]}회입니다. '
        '반환값으로 아이폰 수신이나 실제 지도 이동을 판정할 수 없습니다.</p>'
        '<p class="foot">Qt 누름과 해제는 각 이벤트 시각, 방향은 누름 시각, DiPO는 접촉 시작 시각으로 분류합니다. '
        '단계 경계에서 누름과 해제가 서로 다른 행에 기록될 수 있습니다. 방향은 손가락의 시작·끝 위치로 구분하며 '
        '같은 방향 여러 번은 하나로 표시합니다. 15+는 15회 이상입니다.</p>'
        '<h3 class="transfer">단계별 영상과 Qt 동기화</h3>'
        f'<p>동기화 종료 표식 확인 {count:,}장 / 시작 표식 확인 {synced:,}장. {split}</p>'
        '<div class="scroll"><table aria-label="단계별 프레임과 동기화 평균"><thead><tr><th>안내 동작</th>'
        '<th>비교 시간</th><th>입력 FPS</th><th>디코드 FPS</th><th>교환 FPS</th><th>분리 장수</th>'
        f'<th>동기화 / 이후</th></tr></thead><tbody>{"".join(timings)}</tbody></table></div>'
        '<p class="foot">단계를 걸치는 영상 표본은 단계별 비교에서 제외합니다. 교환 FPS는 비교 시간에 포함된 새 영상 교환 횟수를 사용합니다. '
        '마지막 열은 동기화 시작부터 종료까지와 종료부터 그리기까지의 장당 평균입니다. '
        '두 표식이 모두 있는 영상만 포함합니다. 공백별 시각은 아래 표에서 확인하세요.</p></div>')


def _visit_gaps(data):
    """The three largest gaps of each sample have per-event sync timestamps."""
    total = sum(r["swap_long"] for r in data if r["gap_ms"] > 0)
    title = f'<section id="gaps"><h2>100ms 초과 교환 공백 · {total:,}회</h2>'
    if not total:
        return title + '<p>유효 구간에 100ms를 초과한 새 영상 교환 간격이 없습니다.</p></section>'
    body = []
    for i, r in enumerate(data):
        for rank in range(1, min(3, r["swap_long"]) + 1):
            p = "gap" if rank == 1 else f"gap{rank}"
            end, length, inputs = (r[p + "_" + k] for k in ("end_ms", "ms", "inputs"))
            after = r[p + "_after_age"] - 1
            time = _seconds(end)
            if rank == 1:
                time = (f'<button type="button" class="jump" data-gap-at="{i}" '
                        f'aria-label="{time} 구간 보기">{time}</button>')
                sync = r["gap_sync_ms"] if r["gap_flags"] & 4 else -1
                draw = r["gap_draw_ms"]
                pre = _unit(r["gap_request_ms"] - sync, "ms") if sync >= 0 else _DASH
            else:
                sync, draw = (r[p + suffix] - 1 for suffix in ("_sync_age", "_draw_age"))
                pre = _DASH
            wait = _unit(sync - draw, "ms") if sync >= 0 else _DASH
            split = f'{sync - after}ms / {after - draw}ms' if after >= 0 else _DASH
            body.append(f'<tr><th scope="row">{time}</th><td>{length}ms</td><td>{inputs}장</td><td>{pre}</td>'
                        f'<td>{wait}</td><td>{split}</td><td>{draw}ms</td></tr>')
    return (
        title + f'<p>표본별 최장 3건까지 상세 기록 {len(body)}건 · 나머지 {total - len(body)}건은 횟수만 기록</p>'
        '<div class="scroll"><table aria-label="교환 공백별 동기화 구간"><thead><tr><th>종료 시각</th><th>공백</th>'
        '<th>영상 입력</th><th>요청 → 동기화</th><th>동기화 시작 → 그리기</th><th>동기화 / 이후</th><th>그리기 → 교환</th>'
        '</tr></thead><tbody>' + "".join(body) + '</tbody></table></div>'
        '<p class="foot">공백을 끝낸 영상의 동기화 시작 → 그리기를 동기화 시작 → 종료, 종료 → 그리기로 나눕니다. '
        '— 는 해당 시각을 확인할 수 없는 경우입니다. 요청 시각은 표본의 최장 공백에만 있습니다. '
        '갱신 요청이 공백보다 먼저 발생할 수 있습니다. 교환 공백을 터치 반응 시간으로 해석할 수 없습니다.</p>'
        '<p class="foot interactive">표본별 최장 공백의 종료 시각을 누르면 해당 표본의 세부 기록을 볼 수 있습니다.</p></section>')


def _qt_lookups(r):
    """CP28 and CP29 share the same nine Qt lookup bits."""
    m = r["qt_api_mask"]
    checks = (
        (1, "Qt5Core.dll", 0), (2, "Qt5Gui.dll", 0), (4, "Qt5Quick.dll", 0),
        (8, "QQuickItem::x() · double", 4), (16, "QQuickItem::x() · float", 4),
        (32, "QMouseEvent 생성자", 2), (64, "QMouseEvent 소멸자", 2),
        (128, "QCoreApplication::sendEvent", 1), (256, "QCoreApplication::notifyInternal", 1),
    )
    def api_row(bit, label, library):
        if not library:
            result = "불러옴" if m & bit else "로드 실패"
        elif not m & library:
            result = "DLL 로드 실패로 조회 불가"
        else:
            result = "찾음" if m & bit else "찾지 못함"
        return f'<tr><th scope="row">{label}</th><td>{result}</td></tr>'

    missing = [name for bit, name, _ in checks if bit in (1, 2, 4) and not m & bit]
    if m & 4 and not m & 24:
        missing.append("QQuickItem::x()의 두 반환형")
    if m & 2:
        missing.extend(name for bit, name, _ in checks if bit in (32, 64) and not m & bit)
    if m & 1 and not m & 384:
        missing.append("sendEvent와 notifyInternal 모두")
    qt = ("확인되지 않은 필수 항목 · " + ", ".join(missing) if missing else
          "Qt 이벤트 생성과 전달에 필요한 함수 조합을 찾았습니다.")
    apis = "".join(api_row(*check) for check in checks)
    return (
        '<h3>A · Qt 함수 조회</h3>'
        f'<p class="notice">{qt}</p>'
        f'<p>누름·이동 요청 {r["qt_sent"]}회 · 해제 수락 {r["qt_up"]}회 · 해제 포함 수락 {r["qt_accepted"]}회</p>'
        '<div class="scroll"><table aria-label="Qt 함수별 조회"><thead><tr><th>라이브러리 또는 함수</th>'
        f'<th>조회 결과</th></tr></thead><tbody>{apis}</tbody></table></div>'
        '<p class="foot">x()는 double과 float 중 하나가 필요합니다. sendEvent가 없을 때는 notifyInternal을 '
        '사용할 수 있습니다. 조회 실패는 해당 이름과 형식의 함수를 찾지 못했다는 뜻입니다.</p>')


def _qt_constructors(r):
    """Only the CP29 release records a choice and all six lookup results."""
    packed = r["qt_ctors"]
    if not packed:
        return '<p class="foot">초기 CP29 기록에는 QMouseEvent 생성자별 조회 결과와 선택 번호가 없습니다.</p>'
    choice = (packed >> 6) & 7
    selected = f"{choice}번 {QT_CTOR_LABELS[choice - 1]}" if choice else "없음"
    rows = []
    for i, label in enumerate(QT_CTOR_LABELS, 1):
        result = "찾음" if packed & (1 << (i - 1)) else "찾지 못함"
        if not r["qt_api_mask"] & 2:
            result = "DLL 로드 실패로 조회 불가"
        rows.append(f'<tr><th scope="row">{i}번 {label}</th><td>{result}</td></tr>')
    return (
        '<h3>QMouseEvent 생성자 6종</h3>'
        f'<p class="notice">선택된 생성자 · {selected}</p>'
        '<div class="scroll"><table aria-label="QMouseEvent 생성자별 조회"><thead><tr>'
        '<th>번호 · 플래그 형식 · 좌표 수</th><th>조회 결과</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
        '<p class="foot">찾은 형식 중 2 → 3 → 5 → 6 → 1 → 4번 순서로 하나를 선택합니다. '
        '다른 필수 함수가 없어도 선택 번호는 기록됩니다. 선택만으로 생성자 호출이나 아이폰 수신을 확인할 수 없습니다.</p>')


def _naver_diagnostics(r):
    """CP31. Missing readings are distinct from a valid sample with a clear button bit."""
    flags = r["diag_flags"]

    def seen(bit):
        return "확인" if flags & bit else "미확인"

    def button(sampled, down):
        if not flags & sampled:
            return "표본 없음"
        return "눌림" if flags & down else "눌리지 않음"

    def events(label, fields):
        cells = "".join(f'<td>{r[key]:,}</td>' for key in fields)
        return f'<tr><th scope="row">{label}</th>{cells}</tr>'

    cursor = ("다름" if flags & 512 else "같음") if flags & 48 == 48 else "비교 불가"
    during = "눌림 확인" if flags & 128 else "눌림 미확인"
    window = events("Qt 창", ("win_down_n", "win_move_n", "win_up_n", "win_cancel_n"))
    qml = events("QML", ("naver_down_n", "qml_move_n", "naver_release_n", "naver_cancel_n"))
    return (
        '<div id="diagnostics"><h3>커서와 왼쪽 버튼</h3>'
        f'<p>커서 조회 기능 {seen(4)} · 유효 표본 {r["cursor_samples"]}개 · 직전 표본과 다른 위치 {r["cursor_changes"]}회</p>'
        f'<p>커서 위치 · 누르기 전 {seen(16)} · 해제 후 {seen(32)} · 전후 위치 {cursor}</p>'
        f'<p>버튼 조회 기능 {seen(8)} · 표본 {r["key_samples"]}개 · 눌림 표본 {r["key_downs"]}개</p>'
        f'<p>왼쪽 버튼 · 누르기 전 {button(1024, 64)} · 드래그 중 {during} · 해제 후 {button(2048, 256)}</p>'
        '<p class="foot">커서 좌표는 저장하지 않습니다. 표본 수는 버튼을 누른 횟수와 다릅니다.</p>'
        '<h3>Qt 창과 QML에서 관측한 입력</h3>'
        '<div class="scroll"><table aria-label="Qt 창과 QML 입력 횟수"><thead><tr>'
        '<th>관측 위치</th><th>누름</th><th>이동</th><th>해제</th><th>취소</th></tr></thead>'
        f'<tbody>{window}{qml}</tbody></table></div>'
        f'<p>Qt 창 필터 {seen(1)} · 기존 Qt 필터의 누름 중 이동 {r["naver_move_n"]:,}회</p>'
        '<p class="foot">Qt 창은 누르지 않은 상태의 이동도 셉니다. 터치와 마우스 이벤트가 중복될 수 있습니다. '
        'QML은 누른 동안의 이동을 따로 셉니다. 각 관측값을 더하지 마세요.</p>'
        '<h3>DiPO 읽기와 전달</h3>'
        f'<p>인터페이스 준비 {seen(2)} · 드래그 중 읽기 성공 {seen(4096)}</p>'
        f'<p>읽기 시도 {r["read_attempts"]:,}회 · 성공 {r["read_ok"]:,}회 · 실패 {r["read_fail"]:,}회 · '
        f'사용 중 {r["read_busy"]:,}회 · 시도 전 건너뜀 {r["read_skip"]:,}회</p>'
        '<p class="foot">읽기 성공에는 접촉이 없는 응답도 포함됩니다. 준비 전이나 일시 정지 중 건너뛴 횟수는 '
        '읽기 시도에서 제외합니다.</p></div>')


def _naver_summary(r):
    """CP30 and CP31. Keep request progress, input observations and DiPO calls distinct."""
    status = NAVER_STATUS[r["naver_status"]]
    down, sent, up = r["naver_down_requested"], r["naver_sent"], r["naver_up"]
    start, end = (_seconds(r[k]) if r[k] else _DASH for k in ("naver_start_ms", "naver_end_ms"))
    available = "있음" if r["naver_mouse_event"] else "없음"
    if "diag_flags" in r:
        inputs = _naver_diagnostics(r)
        observation = ("누름 요청이 기록되지 않았습니다." if not sent else
                       "DiPO 전달 호출이 관측됐습니다." if r["naver_forwarded"] else
                       "DiPO 전달 호출은 없습니다.")
    else:
        inputs = ('<h3>입력 경로에서 관측한 값</h3>'
                  f'<p>Qt 관측 · 누름 {r["naver_down_n"]:,}회 · 이동 {r["naver_move_n"]:,}회 · '
                  f'해제 {r["naver_release_n"]:,}회 · 취소 {r["naver_cancel_n"]:,}회</p>')
        if not sent:
            observation = "누름 요청이 기록되지 않았습니다."
        elif r["naver_move_n"] and r["naver_forwarded"]:
            observation = "Qt 이동과 DiPO 전달 호출이 모두 관측됐습니다."
        elif r["naver_move_n"]:
            observation = "Qt 이동이 관측됐습니다. DiPO 전달 호출은 없습니다."
        elif r["naver_forwarded"]:
            observation = "DiPO 전달 호출이 관측됐습니다. Qt 이동은 확인되지 않았습니다."
        else:
            observation = "Qt 이동과 DiPO 전달 호출이 모두 확인되지 않았습니다."
    return (
        '<div id="naver" class="transfer">'
        f'<h3>드래그 요청 · {status}</h3>'
        f'<p>mouse_event · {available} · 시작 {start} · 종료 {end}</p>'
        f'<p>누름 요청 {down}/1회 · 이동 요청 {sent-down}/20회 · 해제 요청 {up}/1회 · '
        f'오른쪽 요청 거리 {r["naver_delta_px"]}/240px</p>'
        '<p class="foot">계획된 동작은 3초 대기 후 50ms 이상 간격으로 오른쪽으로 12px씩 20회 이동하는 것입니다. '
        '요청 거리는 이동 요청 횟수에 12px를 곱한 값입니다.</p>'
        f'{inputs}'
        f'<p>DiPO 관측 · 접촉 {r["naver_contacts"]:,}건 · 전달 호출 {r["naver_forwarded"]:,}회 · '
        f'반환값 0은 {r["naver_zero_n"]:,}회, 0 이외는 {r["naver_nonzero_n"]:,}회</p>'
        f'<p id="verdict" class="notice">{observation} 실제 지도 이동을 화면에서 확인하세요. '
        '아이폰 수신 여부는 미확인입니다. 네이버 지도가 움직인 거리도 QR로 알 수 없습니다.</p>'
        '<p class="foot">요청은 누름·이동·해제 동작별로 셉니다. 관측값에는 다른 접촉이나 늦게 도착한 입력이 '
        '포함될 수 있습니다. DiPO의 반환값별 횟수는 성공률을 뜻하지 않습니다.</p></div>')


def _local_summary(r):
    """CP29. Only the local widget can confirm B. Its counters never enter A or the totals."""
    def times(prefix):
        return " / ".join(_seconds(r[prefix + field]) if r[prefix + field] else _DASH
                          for field in ("start_ms", "end_ms"))

    def events(prefix):
        return " / ".join(str(r[prefix + k + "_n"]) for k in ("down", "move", "release", "cancel"))

    status = LOCAL_STATUS[r["local_status"]]
    verdict = ("앱 내부 위젯에서 오른쪽 240px 드래그를 완료했습니다." if r["local_status"] == 3 else
               f"로컬 드래그 {status} · 완료를 확인하지 못했습니다.")
    return (
        '<div id="ab" class="transfer"><div class="scroll"><table aria-label="Qt와 앱 내부 위젯의 입력 기록">'
        '<thead><tr><th>확인 항목</th><th>A · Qt</th><th>B · Local drag</th></tr></thead><tbody>'
        f'<tr><th scope="row">상태</th><td>{AB_STATUS[r["qt_status"]]}</td><td>{status}</td></tr>'
        f'<tr><th scope="row">시작 / 종료</th><td>{times("qt_")}</td><td>{times("local_")}</td></tr>'
        f'<tr><th scope="row">누름 / 이동 / 해제 / 취소</th><td>{events("qt_")}</td><td>{events("local_")}</td></tr>'
        '</tbody></table></div>'
        '<p class="foot">A는 약 2초에 왼쪽으로, B는 약 5초에 오른쪽으로 자동 드래그를 시도합니다. '
        'A는 지도에서 관측한 Qt 이벤트, B는 앱 내부 위젯에서 받은 이벤트입니다.</p>'
        f'{_qt_lookups(r)}{_qt_constructors(r)}'
        f'<p>A 구간의 새 접촉 {r["qt_contacts"]}건 · 전달 호출 {r["qt_forwarded"]}회 · '
        f'반환 0 / 그 외 {r["qt_zero_n"]} / {r["qt_nonzero_n"]}회</p>'
        '<p class="foot">A의 아이폰 수신 여부는 미확인입니다. 실제 지도 이동을 화면에서 확인하세요.</p>'
        '<h3>B · Local drag</h3>'
        f'<p id="verdict" class="notice">{verdict}</p>'
        f'<p>누름·이동 요청 {r["local_sent"]}/21회 · 해제 수락 {r["local_up"]}/1회 · '
        f'해제 포함 수락 {r["local_accepted"]}/22회 · 오른쪽 이동 {r["local_delta_px"]}/240px</p>'
        '<p class="foot">B는 위젯 안에서만 실행됩니다. 운영체제나 아이폰으로 입력을 보내지 않으며 '
        'B의 이동 거리는 실제 지도 이동을 뜻하지 않습니다. 위젯 이벤트는 아래 집계에서 제외합니다.</p></div>')


def _panel_summary(r):
    """CP28. Display lookups, panel evidence and phone routing independently."""
    f = r["panel_flags"]
    def observed(bit):
        return "확인" if f & bit else "미확인"

    ipi = " · ".join(f"{name} {observed(1 << i)}" for i, name in enumerate(
        ("IPILib.dll", "GetInstance", "IPI_ExternalInterface 초기화", "NotifyTouchEvent", "전달 준비")))
    def pair(prefix, *fields):
        return " / ".join(str(r[prefix + field]) for field in fields)

    def times(prefix):
        return " / ".join(_seconds(r[prefix + field]) if r[prefix + field] else _DASH
                          for field in ("start_ms", "end_ms"))

    label = PANEL_STATUS[r["panel_status"]]
    snapshots = [
        ("상태", AB_STATUS[r["qt_status"]], label),
        ("시작 / 종료", times("qt_"), times("panel_")),
    ]
    for title, fields in (("Qt 누름 / 이동 / 해제 / 취소", ("down_n", "move_n", "release_n", "cancel_n")),
                          ("DiPO 접촉 / 전달 호출", ("contacts", "forwarded")),
                          ("DiPO 반환 0 / 그 외", ("zero_n", "nonzero_n"))):
        snapshots.append((title, pair("qt_", *fields), pair("panel_", *fields)))
    body = "".join(f'<tr><th scope="row">{title}</th><td>{a}</td><td>{b}</td></tr>'
                   for title, a, b in snapshots)
    if r["panel_forwarded"]:
        verdict = "B에서 DiPO 전달 호출을 관측했습니다."
    elif r["panel_contacts"]:
        verdict = "B에서 접촉이 관측됐지만 전달 호출은 없었습니다."
    elif not r["panel_start_ms"]:
        verdict = "B 구간의 시작이 확인되지 않았습니다."
    elif not f & 32:
        verdict = "B에서 DiPO 접촉 목록의 상태를 읽었는지 확인할 수 없습니다."
    else:
        verdict = "B에서 전달 후보가 되는 새 접촉을 관측하지 못했습니다."
    return (
        '<div id="ab" class="transfer"><div class="scroll"><table aria-label="Qt와 DiPO 관측">'
        '<thead><tr><th>확인 항목</th><th>A · Qt 자동 입력</th><th>B · 직접 밀기</th></tr></thead>'
        f'<tbody>{body}</tbody></table></div>'
        f'{_qt_lookups(r)}'
        '<h3>B · DiPO 패널 접촉</h3>'
        f'<p>{ipi}</p><p>접촉 목록 상태 조회 {observed(32)} · 밀기 감지 {observed(64)} · 오른쪽 이동 {observed(128)}</p>'
        f'<p>전달 판단에서 제외한 Qt 누름 알림 {r["panel_withheld"]}회</p>'
        '<p class="foot">2초에 A가 왼쪽으로 드래그를 시도합니다. 5~10초에는 사용자가 오른쪽으로 한 번 밀어야 합니다. '
        'B에서는 Qt 누름을 집계하고 DiPO가 감지한 밀기로만 전달을 판단합니다. 관측 종료는 입력 성공을 보장하지 않습니다.</p>'
        f'<p id="verdict" class="notice">{verdict} 아이폰 수신 여부는 미확인입니다. 실제 지도 이동을 화면에서 확인하세요.</p></div>')


def _ab_summary(r, fmt):
    """Compare the two final snapshots without inferring delivery to the phone."""
    legacy = fmt == "CP26"
    hover_label = ("누르기 전 이동 시도 / 확인",) if legacy else ()
    labels = ("상태", "시작 / 종료", *hover_label, "누름·이동 시도 / 해제 수락", "API 수락",
              "Qt 누름 / 이동 / 해제 / 취소", "DiPO 접촉 / 전달 호출", "DiPO 반환 0 / 그 외", "관측 결과")

    def method(p):
        status, sent, up = (r[p + k] for k in ("status", "sent", "up"))
        down, move, release, cancel = (r[p + k] for k in ("down_n", "move_n", "release_n", "cancel_n"))
        if not sent:
            evidence = "누름 시도 없음"
        elif not down:
            evidence = "Qt 누름 미관측"
        elif cancel or not release:
            evidence = "취소 또는 해제 확인 필요"
        elif not move:
            evidence = "Qt 이동 미관측"
        elif not r[p + "forwarded"]:
            evidence = "Qt 이동 관측 · DiPO 호출 없음"
        else:
            evidence = "Qt 이동과 DiPO 호출 관측"
        times = " / ".join(_seconds(r[p + k]) if r[p + k] else _DASH for k in ("start_ms", "end_ms"))
        hover = (f'{r[p + "hover_sent"]} / {r[p + "hover_seen"]}',) if legacy else ()
        return (f"{status} · {AB_STATUS[status]}", times, *hover,
                f"{sent} / {up}", f'{r[p + "accepted"]}건', f"{down} / {move} / {release} / {cancel}",
                f'{r[p + "contacts"]} / {r[p + "forwarded"]}', f'{r[p + "zero_n"]} / {r[p + "nonzero_n"]}', evidence)

    note = ("누르기 전 이동과 해제까지 포함해 Qt 이벤트 전달 함수가 true를 반환한 횟수 또는 Windows CE가 입력을 "
            "수락한 횟수입니다. B는 누르기 전 이동 두 건을 모두 확인해야 누름을 시도합니다." if legacy else
            "해제를 포함해 Qt 이벤트 전달 함수가 true를 반환한 횟수 또는 Windows CE가 수락한 입력 수입니다. "
            "B는 사전 이동 없이 누름부터 시도합니다. B의 누름·이동 시도가 1 이상이면 누름을 요청했습니다.")
    body = "".join(f'<tr><th scope="row">{label}</th><td>{qt}</td><td>{ce}</td></tr>'
                   for label, qt, ce in zip(labels, *(method(p) for p in AB_METHODS)))
    return (
        '<div id="ab" class="transfer"><div class="scroll"><table aria-label="Qt와 SendInput 방식별 입력 관측">'
        '<thead><tr><th>확인 항목</th><th>A · Qt · 2초 왼쪽</th><th>B · SendInput · 6초 오른쪽</th></tr></thead>'
        f'<tbody>{body}</tbody></table></div>'
        '<p class="foot">열 제목의 시각과 방향은 예정된 동작입니다. Qt 이벤트는 발생 시각, DiPO는 접촉 시작 시각이 '
        '6초 전이면 A, 이후면 B에 집계합니다. 다른 접촉이나 늦게 도착한 이벤트가 섞일 수 있습니다.</p>'
        '<p class="foot">누름과 이동은 거절된 시도도 포함합니다. 해제 수락은 1이면 확인, 0이면 미확인입니다. '
        f'API 수락은 {note}</p>'
        '<p id="verdict" class="notice">실제 지도 이동을 화면에서 확인하세요. 전송 종료, Qt 이벤트와 DiPO 호출이 '
        '모두 기록돼도 아이폰 수신 여부는 미확인입니다. 두 방향에서 관찰한 반응을 각각 대조하세요.</p></div>')


def _probe_summary(rows, incomplete, fmt):
    """Use the last valid snapshot. Repeated counters are not per-window samples."""
    ab, visit = fmt in AB_FORMATS, fmt == "CP25"
    ab_heading = "10초 A/B 시험 · " + {"CP29": "Qt + Local", "CP28": "Qt와 DiPO"}.get(fmt, "Qt와 SendInput")
    cp23 = "live_mask" in FORMATS[fmt]
    title = '<section id="probe"><h2>10초 터치 시험'
    if fmt in NAVER_FORMATS:
        ab_heading = "10초 NAVER drag · 네이버 지도"
        if not rows:
            return (f'<section id="probe"><h2>{ab_heading}</h2>'
                    '<p class="notice">유효한 표본이 없어 드래그 요청과 관측값을 확인할 수 없습니다.</p></section>')
    if not rows:
        if ab:
            return (f'<section id="probe"><h2>{ab_heading}</h2>'
                    '<p class="notice">유효한 표본이 없어 두 방식의 입력 기록을 비교할 수 없습니다.</p></section>')
        if visit:
            return ('<section id="probe"><h2>24초 통합 진단 · One visit</h2>'
                    '<p class="notice">유효한 표본이 없어 단계별 입력과 화면 반응을 판단할 수 없습니다.</p></section>')
        if cp23:
            return ('<section id="probe"><h2>10초 시험</h2>'
                    '<p class="notice">유효한 기록이 없어 화면 정보와 입력 여부를 판단할 수 없습니다.</p></section>')
        return title + '</h2><p class="notice">유효한 터치 기록이 없어 입력과 화면 반응을 판정할 수 없습니다.</p></section>'
    r = rows[-1]
    cp24 = "coord_flags" in r
    auto = r["probe_mode"] == 2
    screen = r["probe_mode"] == 3
    mode = "자동 드래그" if auto else "수동 기준"
    state, reason, caps = r["probe_state"], r["probe_reason"], r["probe_caps"]
    heading = "10초 화면 진단 · Screen check" if screen else "10초 터치 시험 · " + mode
    if visit:
        heading = "24초 통합 진단 · One visit"
    if ab:
        heading = ab_heading
    title = f'<section id="probe"><h2>{heading}</h2>'
    sent = "" if ab else _probe_input(r)
    if auto:
        release = "수락" if r["probe_up"] else "미확인" if r["probe_sent"] else "해당 없음"
        sent += f' · 입력 수락 {r["probe_sent"]}/{r["probe_expected"]}건 · 해제 {release}'
    start, end = r["probe_start_ms"], r["probe_end_ms"]
    timing = "" if screen or ab else f' · 드래그 시작 {_seconds(start) if start else _DASH} · 종료 {_seconds(end) if end else _DASH}'
    if visit:
        timing = f' · 첫 누름 {_seconds(start) if start else _DASH} · 마지막 해제 또는 취소 {_seconds(end) if end else _DASH}'
    confirmed = [label for bit, label in enumerate(PROBE_CAPS) if caps & (1 << bit)]
    unknown = [label for bit, label in enumerate(PROBE_CAPS) if not caps & (1 << bit)]
    if "probe_apis" in r:
        conditions = f'<p>CarPlay 화면 준비 및 소유 · {"확인" if caps & 64 else "미확인"}</p>'
    else:
        conditions = (f'<p>확인된 조건 · {", ".join(confirmed) or _DASH}</p>'
                      f'<p>미확인 조건 · {", ".join(unknown) or _DASH}</p>')
    warnings = []
    if incomplete or state < 4:
        warnings.append("기록이 일부만 남았거나 최종 상태가 확인되지 않았습니다.")
    if state >= 5 or reason:
        explanation = PROBE_REASONS[reason]
        if fmt in NAVER_FORMATS and reason == 1:
            explanation = "mouse_event 함수 없음"
        if ab and reason == 10:
            explanation = "입력 해제 실패"
        if r.get("probe_checks", 0) & 256 and reason == 15:
            explanation = "CE와 Qt 스레드 식별 결과 충돌"
        warnings.append(f'사유 {reason} · {explanation}.')
    if auto and r["probe_sent"] and (not r["probe_up"] or r["probe_sent"] != r["probe_expected"]):
        warnings.append("자동 입력의 전체 동작과 해제 기록을 확인하세요.")
    if r["probe_active"] or r["probe_cancel_n"]:
        source = "QML" if fmt == "CP31" else "Qt"
        warnings.append(f"{source}에서 접촉이 남아 있거나 취소가 관측됐습니다.")
    if screen and not cp24:
        warnings.append("화면 진단에서는 자동 드래그를 실행하지 않습니다. 진단이 끝나도 자동 입력 가능 여부는 별도 확인이 필요합니다.")
    elif not cp24 and not r["probe_move_n"]:
        if r["probe_forwarded"]:
            warnings.append("DiPO 전달 호출은 있으나 Qt 이동을 확인하지 못했습니다.")
        elif not auto or r["probe_sent"]:
            warnings.append("Qt 이동을 확인하지 못했습니다. DiPO 전달 호출이 없습니다.")
    elif not cp24 and not r["probe_forwarded"]:
        warnings.append("Qt 이동은 관측됐지만 DiPO 전달 호출이 없습니다.")
    if auto and r["probe_sent"] and not r["probe_down_n"]:
        warnings.append("운영체제에서 입력을 수락했으나 Qt 눌림이 관측되지 않았습니다.")
    if not screen and not cp24:
        warnings.append("실제 지도 이동을 화면에서 확인하세요. QR만으로 아이폰의 입력 수신이나 지도 반응을 확정할 수 없습니다.")
    warning = f'<p class="notice">{" ".join(warnings)}</p>' if warnings else ""
    if fmt in NAVER_FORMATS:
        diagnosis = _naver_summary(r)
        totals = '<h3>시험 전체 관측값</h3>'
    elif fmt == "CP29":
        diagnosis = _local_summary(r)
        totals = '<h3>시험 전체 관측값 · 로컬 위젯 제외</h3>'
    elif ab:
        diagnosis = _panel_summary(r) if fmt == "CP28" else _ab_summary(r, fmt)
        totals = '<h3>시험 전체 관측값</h3>'
    else:
        diagnosis = (_visit_summary(rows) if visit else "") + (_coordinate_verdict(rows) if cp24 else "")
        totals = f'<p><b>운영체제</b> · {sent}</p>'
    if fmt == "CP31":
        counts = (f'<p><b>QML</b> · 눌림 {r["probe_down_n"]:,}회 · 해제 {r["probe_release_n"]:,}회 · '
                  f'취소 {r["probe_cancel_n"]:,}회 · 마지막 접촉 {"유지" if r["probe_active"] else "없음"}</p>'
                  f'<p><b>Qt</b> · 누름 중 이동 {r["probe_move_n"]:,}회</p>')
    else:
        counts = (f'<p><b>Qt</b> · 눌림 {r["probe_down_n"]:,}회 · 이동 {r["probe_move_n"]:,}회 · '
                  f'해제 {r["probe_release_n"]:,}회 · 취소 {r["probe_cancel_n"]:,}회 · '
                  f'마지막 접촉 {"유지" if r["probe_active"] else "없음"}</p>')
    return (
        f'{title}<p><b>{PROBE_STATES[state]}</b> · 마지막 유효 시점 {_seconds(r["end_ms"])}{timing}</p>'
        f'{diagnosis}<div class="transfer">{totals}{counts}'
        f'<p><b>DiPO</b> · 새 접촉 {r["probe_contacts"]:,}건 · 전달 호출 {r["probe_forwarded"]:,}회</p></div>'
        f'{warning}'
        f'{_coordinate_summary(rows) if cp24 else ""}'
        f'{_display_summary(rows) if cp23 else ""}'
        f'{_probe_dependencies(rows, fmt)}'
        f'<div class="transfer">{conditions}</div>'
        '<p class="foot">횟수는 시험 시작 후 마지막 유효 구간까지의 누적값입니다. 시각은 시험 시작 기준이며 '
        '— 는 관측하지 못한 값입니다. 전달 호출은 차량에서 시도한 횟수입니다. '
        '측정 종료와 이동 이벤트에 따른 갱신 요청 수는 터치 재생의 성공 판정에 사용할 수 없습니다.</p></section>')


def _profile_summary(rows):
    """Compare runs at a consistent workload, with the active condition visible."""
    def total(key):
        return sum(r[key] for r in rows)

    profile = rows[0]["profile"]
    movement = "Move off" if profile & 1 else "Move on"
    retry = 40 if profile & 2 else 16
    installed = sum(bool(r["qt_flags"] & 1) for r in rows)
    threads = [label for bit, label in ((2, "GUI와 같은 스레드"), (4, "GUI와 다른 스레드"))
               if any(r["qt_flags"] & bit for r in rows)]
    if not installed:
        status = '<p class="notice">이동 필터 설치가 확인되지 않아 이동 요청을 켜고 끈 효과를 비교할 수 없습니다.</p>'
    elif installed != len(rows):
        status = '<p class="notice">일부 구간에서만 이동 필터가 확인됐습니다. 시험 조건을 확인하세요.</p>'
    elif profile & 1:
        status = '<p class="foot">이동 이벤트를 관측하되 이 경로에서 갱신을 요청하지 않는 조건입니다.</p>'
    else:
        status = ""
    route_rows = []
    for key, label in zip(SOURCES, SOURCE_LABELS):
        n = total(key + "_wait_n")
        route_rows.append(
            f'<tr><th scope="row">{label}</th><td>{total("first_" + key):,}회</td>'
            f'<td>{total("retry_" + key):,}회</td><td>{n:,}장</td>'
            f'<td>{_per_frame(total(key + "_wait_ms"), n)}</td></tr>')
    # Require positive denominators for both classifications. Windows with sparse
    # input, mixed touch or no observations still contribute to the full results.
    touch = [r for r in rows if r["in"] >= 50 and r["touch_queue_n"] == r["signals"] > 0
             and r["touch_wait_n"] == r["waits"] > 0]
    duration = _duration(touch)
    if duration:
        fps = sum(r["swaps"] for r in touch) * 1000 / duration
        gaps = sum(r["swap_long"] for r in touch)
        comparison = (f'연속 터치 {_seconds(duration)} · 평균 입력 {_mean(touch, "in")}장/초 · '
                      f'<b>{fps:.2f} FPS</b> · 100ms 초과 {gaps}회 (초당 {1000 * gaps / duration:.3f}회)')
    else:
        comparison = "입력량과 터치 조건을 모두 만족한 구간이 없습니다."
    saved, writes = total("hud_saved"), total("hud_writes")
    skips = sum(total("skip_" + key) for key in ("newer", "busy", "layout", "other"))
    return (
        '<section id="profile"><h2>터치 시험 조건과 갱신 경로</h2>'
        f'<p><b>조건 {profile} · {movement} · Retry {retry} ms</b></p>'
        f'<p>이동 필터 설치 {installed}/{len(rows)}구간 · 이동 이벤트 {total("move_n"):,}회 · '
        f'동기화 콜백 {" 및 ".join(threads) or ("스레드 미확인" if "probe_mode" in rows[0] and total("sync_n") else "미관측")}</p>{status}'
        f'<div class="transfer"><p>{comparison}</p></div>'
        '<p class="foot">IN 50 이상이며 Q와 WAIT가 각각 한 건 이상 있고 모두 터치로 분류된 구간만 모았습니다. '
        '같은 장면과 길이로 시험하고, 이동 요청 또는 첫 재요청 기준 중 한 가지만 바꿔 세션을 비교하세요.</p>'
        '<div class="scroll"><table aria-label="첫 요청 경로별 그리기 대기">'
        '<thead><tr><th>요청 경로</th><th>첫 요청</th><th>재요청</th><th>WAIT 표본</th>'
        '<th>평균 WAIT</th></tr></thead><tbody>' + "".join(route_rows) + '</tbody></table></div>'
        f'<p class="foot">재요청 중 40ms 미만 {total("retry_early"):,}회 · 첫 요청부터 동기화까지 '
        f'16ms 초과 {total("sync_gt16"):,}장 (그중 40ms 초과 {total("sync_gt40"):,}장) · '
        f'동기화 표본 {total("sync_n"):,}장</p>'
        '<p class="foot">경로별 WAIT는 첫 요청 경로를 확인한 새 영상의 그리기 시작 전 대기입니다. '
        '재요청 경로가 바뀌어도 첫 경로에 포함합니다. 요청과 교환은 서로 다른 구간에서 발생할 수 있습니다.</p>'
        f'<div class="transfer"><p><b>영상 전달 전 생략 {skips:,}장</b> · 최신 출력 우선 {total("skip_newer"):,}장 · '
        f'버퍼 사용 중 {total("skip_busy"):,}장 · 배치 조건 {total("skip_layout"):,}장 · 기타 {total("skip_other"):,}장</p>'
        f'<p><b>HUD 속성 쓰기</b> · 실행 {writes:,}회 · 생략 {saved:,}회 ({_percent(saved, saved + writes)})</p></div>'
        '<p class="foot">생략 장수는 유효 구간에서 센 실제 횟수입니다. HUD의 SKIP은 초당 환산값입니다. '
        '속성 쓰기 생략 횟수만으로 절감된 시간이나 FPS 증가량을 알 수 없습니다.</p></section>')


def _gap_summary(data):
    """Show a single coherent incident per window, never unrelated stage maxima."""
    events = [(i, r) for i, r in enumerate(data) if r["gap_ms"] > 0]
    total = sum(r["swap_long"] for _, r in events)
    title = f'<section id="gaps"><h2>100ms 초과 교환 공백 · {total:,}회</h2>'
    if not events:
        return title + '<p>유효 구간에 100ms를 초과한 새 영상 교환 간격이 없습니다.</p></section>'
    body = []
    for i, r in events:
        flags = r["gap_flags"]
        source = ("미확인", *SOURCE_LABELS)[r["gap_source"]] if flags & 2 else _DASH
        if flags & 8:
            source += " · 터치"
        pre = _unit(r["gap_request_ms"] - r["gap_sync_ms"], "ms") if flags & 4 else _DASH
        post = _unit(r["gap_sync_ms"] - r["gap_draw_ms"], "ms") if flags & 4 else _DASH
        beat = _unit(r["gap_beat_ms"], "ms") if flags & 16 else _DASH
        body.append(
            f'<tr><th scope="row"><button type="button" class="jump" data-gap-at="{i}" '
            f'aria-label="{_seconds(r["gap_end_ms"])} 구간 보기">{_seconds(r["gap_end_ms"])}</button></th>'
            f'<td>{r["gap_ms"]}ms</td><td>{r["gap_inputs"]}장</td><td>{r["gap_input_max_ms"]}ms</td>'
            f'<td>{source}</td><td>{pre} / {post}</td><td>{beat}</td></tr>')
    return (
        title + f'<p>구간별 가장 긴 공백 {len(events)}건의 상세 기록 · 나머지 {total - len(events)}건은 횟수만 기록</p>'
        '<div class="scroll"><table aria-label="긴 교환 공백별 기록"><thead><tr><th>종료 시각</th><th>공백</th>'
        '<th>입력</th><th>입력 최장</th><th>첫 요청</th><th>동기화 전 / 후</th><th>직전 GUI 틱 경과</th>'
        '</tr></thead><tbody>' + "".join(body) + '</tbody></table></div>'
        '<p class="foot">입력은 직전 새 영상 교환 이후 들어온 장수이며 입력 최장은 그사이 끝난 입력 간격의 최댓값입니다. '
        '완료된 간격이 없어도 0ms가 될 수 있습니다. 동기화 전후 대기는 공백을 끝낸 영상의 요청과 그리기 시각을 사용합니다. '
        '공백 시작 전의 입력이나 요청이 포함될 수 있습니다. 이 값만으로 원인을 확정할 수 없습니다.</p>'
        '<p class="foot interactive">종료 시각을 누르면 해당 구간의 처리 단계별 시각을 볼 수 있습니다.</p></section>')


def _bottleneck_summary(rows, low, high):
    """CP18 times are per-window sums. Repaints and Qt samples have independent counts."""
    def total(key):
        return sum(r[key] for r in rows)

    reuse = total("egl_reuse_n")
    attempts = reuse + total("egl_create_n")
    stages = (("EGLImage 생성", "egl_create"), ("EGLImage 해제", "egl_destroy"),
              ("glFinish", "finish"), ("터치 중 Qt Q", "touch_queue"), ("터치 중 Qt WAIT", "touch_wait"))
    return (
        '<section id="bottlenecks"><h2>EGL_DIRECT 처리 시간과 터치 중 Qt 대기</h2>'
        f'<p><b>EGLImage 재사용 {reuse:,}회 / 재사용과 생성 시도 {attempts:,}회 ({_percent(reuse, attempts)})</b> &nbsp; '
        f'마지막 유효 구간 말 보유 {rows[-1]["egl_cached"]:,}개 · 구간 말 최대 {max(r["egl_cached"] for r in rows):,}개</p>'
        f'<p>CarPlay 터치 시작 {total("touch_n"):,}회 · 측정 시작 버튼 제외</p>'
        f'{_timing_table("EGL_DIRECT와 터치 중 Qt 단계별 시간", stages, rows, low, high)}'
        '<p class="foot">각 평균은 해당 구간들의 시간 합계를 작업 횟수 합계로 나눈 값입니다. 표본이 없거나 최댓값을 기록하지 않은 칸은 — 로 표시합니다. '
        '생성·해제에는 직접 참조용 텍스처와 EGLImage 처리 시도가 포함됩니다. 보유 개수에는 사용 중인 객체도 포함됩니다. '
        'glFinish는 같은 영상을 다시 그릴 때도 호출될 수 있습니다.</p>'
        '<p class="foot">터치를 누른 동안과 뗀 뒤 150ms까지를 터치 구간으로 봅니다. Q는 이때 Qt가 받은 알림의 대기 시간입니다. '
        'WAIT는 이때 요청한 갱신 중 새 영상이 교환된 경우의 그리기 시작 전 대기 시간입니다. '
        '두 지표는 서로 다른 표본을 사용합니다. 터치부터 화면 반응까지의 시간은 측정하지 않습니다.</p></section>')


def _copy_summary(rows):
    def total(name):
        values = [r[name] for r in rows if r[name] >= 0]
        return sum(values) if values else -1

    paired = [r for r in rows if r["all_copy_ms"] >= 0 and r["all_copies"] >= 0]
    avg = _per_frame(sum(r["all_copy_ms"] for r in paired), sum(r["all_copies"] for r in paired))
    return (f'<p class="copy-summary"><b>CPU 복사</b> &nbsp; 완료 {_unit(total("all_copies"), "장")} '
            f'· 합계 {_unit(total("all_copy_ms"), "ms")} · 장당 {avg} '
            f'· 업로드와 겹친 복사 {_unit(total("overlap_copies"), "장")} '
            f'· 도중 중단 {_unit(total("aborted"), "장")}</p>')


def _trial_table(r):
    # Each value is cumulative within its trial. A repeated value in a later
    # sample describes the same work and must never be added a second time.
    methods = [
        ("행별 복사", "trial_row_n", "trial_row_cp", "trial_row_up"),
        ("직접 업로드", "trial_direct_n", None, "trial_direct_up"),
        ("블록 복사", "trial_bulk_n", "trial_bulk_cp", "trial_bulk_up"),
        ("블록 시험 A · fast", "fast_n", "fast_total_ms", None),
        ("블록 시험 B · large", "large_n", "large_total_ms", None),
    ]
    body = []
    for label, key, cp, up in methods:
        n = r[key]
        copy = r[cp] if cp else -1
        upload = r[up] if up else -1
        body.append(f'<tr><th scope="row">{label}</th><td>{_unit(n)}</td>'
                    f'<td>{_unit(copy, "ms")}</td><td>{_per_frame(copy, n)}</td>'
                    f'<td>{_unit(upload, "ms")}</td><td>{_per_frame(upload, n)}</td></tr>')
    return ('<div class="scroll"><table aria-label="전송 시험 누적 표본과 시간">'
            '<thead><tr><th>방식</th><th>표본 수</th><th>CP 합계</th><th>장당 CP</th>'
            '<th>UP 합계</th><th>장당 UP</th></tr></thead><tbody>' + "".join(body) + '</tbody></table></div>')


def _trial_history(rows):
    """Return snapshots when diagnostics change, indexed to the main timeline."""
    diagnostics = [*TRIAL_FIELDS[:3], *TRIAL_FIELDS[7:]]
    keys = [*diagnostics, "buffers", "min_buffers", "spare"]
    events = []
    prev = None
    for index, row in enumerate(rows):
        if row["fps"] < 0 or row["span_ms"] <= 0:
            continue
        if all(row[k] < 0 for k in diagnostics):
            continue
        current = tuple(row[k] for k in keys)
        if current != prev:
            events.append((index, row))
            prev = current
    return events


def _trial_section(rows):
    events = _trial_history(rows)
    if not events:
        return ""
    items = []
    for index, r in events:
        # The display time is an observation boundary, not a stop timestamp.
        moment = _seconds(r["end_ms"])
        title = _lookup(ROUNDS, r["trial_round"])
        stop = _lookup(STOPS, r["trial_stop"])
        decision = ""
        if r["trial_stop"] > 0:
            when = {0: "기록 중 중단", 1: "기록 시작 전 중단"}.get(r["trial_before"], "중단 시점 미상")
            decision = f'<span class="decision">{when}</span>'
        details = []
        if r["stop_ms"] >= 0:
            details.append(f'해당 시험 예열 시작 후 {_unit(r["stop_ms"], "ms")}에 중단')
        if r["watch_up"] >= 0:
            details.append(f'중단 판단에 사용한 평균 UP {_unit(r["watch_up"], "ms")}')
        requested = "없음" if r["requested_buffers"] == 0 else _unit(r["requested_buffers"], "개")
        setup = (f'기본 {_unit(r["default_buffers"], "개")} · 요청 {requested} · '
                 f'실제 {_unit(r["buffers"], "개")} · 최소 {_unit(r["min_buffers"], "개")} · '
                 f'설정상 여유 {_unit(r["spare"], "개")}')
        result = _lookup(BUFFER_RESULTS, r["buffer_result"])
        items.append(
            f'<article class="event" data-at="{index}"><div class="row">'
            f'<h3>{title} {decision}</h3><button class="jump" type="button">{moment}<span class="interactive"> 구간 보기</span></button></div>'
            f'<p>{stop}</p><p class="muted">{" · ".join(details)}</p>'
            f'<p class="foot"><b>출력 버퍼 · {result}</b><br>{setup}</p>{_trial_table(r)}</article>')
    return (
        '<section id="trials"><h2>전송 시험과 중단 사유</h2>'
        '<p class="muted">버퍼 설정이나 시험 수치가 바뀔 때만 표시합니다. 각 표의 표본 수와 시간은 해당 시점까지의 누적값입니다. 표끼리 더하지 마세요.</p>'
        '<p class="foot">구간 버튼은 이 상태를 처음 확인한 구간의 종료 시각입니다. 중단 시간은 해당 시험의 예열 시작부터 잰 값입니다. 측정 시작 전에 끝난 시험도 표시될 수 있습니다.</p>'
        + "".join(items) +
        '<p class="foot">시험 중단은 해당 전송 방식을 쓰지 않기로 한 결정입니다. 영상 재생은 다른 방식으로 이어질 수 있습니다. '
        '블록 시험 A와 B는 초기 복사 구현을 비교한 표본입니다. 전송 방식별 표본 수와 장면이 다를 수 있으므로 실차 FPS 변화는 같은 동작을 반복한 기록으로 비교하세요.</p></section>')


def render(meta, rows):
    """Return a standalone HTML document. Times are ms and unknown fields are -1."""
    fmt = next((code for code, version in VERSIONS.items() if version == meta.get("version")), None)
    schema = FORMATS.get(fmt, ())
    cp25, cp21 = fmt == "CP25", "probe_mode" in schema
    cp20, cp19, cp18 = "profile" in schema, "update_n" in schema, "egl_cached" in schema
    direct_mode = cp18 or fmt == "CP17"
    egl, trials, extended = "egl_shared" in schema, "trial_stop" in schema, "pitch" in schema
    # Older charts already include the CP17 columns, padded with -1.
    fields = ["end_ms", *(schema if cp18 else CP17_FIELDS)]
    data = [{key: int(row.get(key, -1)) for key in fields} for row in rows]
    valid = [r for r in data if r["fps"] >= 0 and 0 < r["span_ms"] <= 2500]
    low = [r for r in valid if r["fps"] < 20]
    high = [r for r in valid if r["fps"] >= 30]
    ms = _duration(valid)
    gap_ms = sum(r["span_ms"] for r in data if r["span_ms"] > 2500 or (r["fps"] < 0 and r["span_ms"] > 0))
    upload = [r for r in valid if r["upload"] >= 0]
    short = _duration([r for r in upload if r["upload"] < 20])
    long = _duration([r for r in upload if r["upload"] >= 30])
    intervals = max(0, int(meta.get("intervals", 0)))
    elapsed = max(0, int(meta.get("elapsed_ms", 0)))

    def percentile(key):
        value = int(meta.get(key, -1))
        if not intervals or value < 0:
            return _DASH
        return "&gt;2500" if value >= 2501 else str(value)

    notes = []
    if trials and meta.get("requested_s") == 60:
        notes.append("60초 기록의 시간축은 Start를 누른 시점부터입니다. 그 전에 끝난 전송 시험은 아래에 따로 표시됩니다.")
    if meta.get("partial"):
        notes.append("일부만 기록된 세션입니다.")
    if gap_ms:
        notes.append(f"측정 공백 {_seconds(gap_ms)}는 평균과 시간 비율에서 제외했습니다.")
    if not valid:
        notes.append("유효한 프레임 표본이 없습니다. 측정 공백은 0 FPS로 계산하지 않습니다.")
    elif any(r["swaps"] < 0 for r in valid):
        notes.append("평균 FPS에는 버퍼 교환 횟수가 기록된 구간만 사용했습니다.")

    return _PAGE.substitute(
        version=f"{fmt} · {VERSIONS[fmt]}" if egl else
                "CP14 · 0.1.14 / 0.1.15" if trials else escape(str(meta.get("version", _DASH))),
        session=escape(str(meta.get("id", _DASH))),
        requested=int(meta.get("requested_s", 0)), elapsed=_seconds(elapsed),
        hud="숨김" if meta.get("hidden") else "표시", status="일부 기록" if meta.get("partial") else "기록 완료",
        note=f'<p class="notice">{" ".join(notes)}</p>' if notes else "",
        probe_summary=_probe_summary(valid, meta.get("partial") or not data or data[-1]["fps"] < 0, fmt) if cp21 else "",
        average=_mean(valid, "fps"), duration=_seconds(ms), count=len(valid),
        low_share=_percent(_duration(low), ms), low_time=_seconds(_duration(low)),
        high_share=_percent(_duration(high), ms), high_time=_seconds(_duration(high)),
        p95=percentile("p95_ms"), p99=percentile("p99_ms"), intervals=f"{intervals:,}",
        short=_percent(short, _duration(upload)), long=_percent(long, _duration(upload)),
        comparison=_compare([("전체", valid), ("20 FPS 미만", low), ("30 FPS 이상", high),
                             ("IN 50 이상", [r for r in valid if r["in"] >= 50])]),
        hidden="" if data else "hidden", extended=json.dumps(extended), reasons=json.dumps(REASONS),
        transfer_summary=_transfer_summary(valid) if extended and valid else "",
        egl_summary=_egl_summary(valid, direct_mode, gap_ms or meta.get("partial")) if egl else "",
        profile_summary=_profile_summary(valid) + (_visit_gaps(data) if cp25 else _gap_summary(data)) if cp20 and valid else "",
        profile_charts=_PROFILE_CHARTS if cp20 else "", profile_details=_PROFILE_DETAILS if cp20 else "",
        update_summary=_update_summary(valid, low, high) if cp19 and valid else "",
        update_charts=_UPDATE_CHARTS if cp19 else "", update_details=_UPDATE_DETAILS if cp19 else "",
        bottleneck_summary=_bottleneck_summary(valid, low, high) if cp18 and valid else "",
        cp18=json.dumps(cp18), egl=json.dumps(egl), sync_finish=SYNC_FINISH if direct_mode else 0,
        egl_states=json.dumps(CP17_STATES if direct_mode else EGL_STATES),
        egl_reasons=json.dumps(CP17_REASONS if direct_mode else EGL_REASONS),
        egl_pools=json.dumps(EGL_POOLS), egl_flags=json.dumps(CP17_FLAGS if direct_mode else EGL_FLAGS),
        route_summary=_route_summary(valid, egl) if trials and valid else "",
        copy_summary=_copy_summary(valid) if trials and valid else "",
        trial_section=_trial_section(data) if trials else "", trials=json.dumps(trials),
        buffer_results=json.dumps(BUFFER_RESULTS), rounds=json.dumps(ROUNDS), stops=json.dumps(STOPS),
        # Only whitelisted integer fields are embedded. No original QR payload,
        # file path or arbitrary text from the input is evaluated as script.
        records=json.dumps(data, separators=(",", ":")), elapsed_ms=elapsed,
    )


# Inject only for supporting versions so old sessions retain byte-identical standalone reports.
_UPDATE_CHARTS = """
  for(const r of rows){
    // Both sides of beforeSynchronizing use the same paired frame sample.
    r.render_n=r.sync_n;
    r.touch_render_n=r.touch_sync_n;
    r.updateMean=r.update_n>0?r.update_ms/r.update_n:-1;
    r.updatePeak=r.update_n>0?r.update_max_ms:-1;
    r.syncMean=r.sync_n>0?r.sync_ms/r.sync_n:-1;
    r.renderMean=r.sync_n>0?r.render_ms/r.sync_n:-1;
    r.touchSyncMean=r.touch_sync_n>0?r.touch_sync_ms/r.touch_sync_n:-1;
    r.touchRenderMean=r.touch_sync_n>0?r.touch_render_ms/r.touch_sync_n:-1;
  }
  if(rows.some(r=>r.update_held>0||r.update_retry>0))
    chart("Qt 추가 갱신 요청 · 구간별 횟수","update_held","update_retry",10,"보류","재요청").classList.add("interactive");
  if(rows.some(r=>r.update_n>0))
    chart("영상 update() · 호출당 ms","updateMean","updatePeak",10,"평균","최대").classList.add("interactive");
  if(rows.some(r=>r.sync_n>0))
    chart("Qt 그리기 대기 · 평균 ms","syncMean","renderMean",10,"첫 요청 → 동기화","동기화 → 그리기").classList.add("interactive");
  if(rows.some(r=>r.touch_sync_n>0))
    chart("터치 중 Qt 그리기 대기 · 평균 ms","touchSyncMean","touchRenderMean",10,"첫 요청 → 동기화","동기화 → 그리기").classList.add("interactive");
"""

_UPDATE_DETAILS = """
      info.unshift(
        ["디코더 알림 병합",count(r.notify_merged),"기존 알림 대기 중"],
        ["갱신 보류",count(r.update_held),"그중 터치 중 "+count(r.touch_held)],
        ["재요청",count(r.update_retry),"그중 터치 중 "+count(r.touch_retry)],
        timing("영상 update() 호출","update"),timing("첫 요청 → 동기화","sync"),
        timing("동기화 → 그리기","render"),timing("터치 중 첫 요청 → 동기화","touch_sync"),
        timing("터치 중 동기화 → 그리기","touch_render")
      );
"""


_PROFILE_CHARTS = """
  if(rows.some(r=>r.move_n>0))
    chart("이동 이벤트와 갱신 · 구간별 횟수","move_n","first_move",10,"이동 이벤트","이동으로 첫 요청").classList.add("interactive");
  if(rows.some(r=>r.sync_gt16>0))
    chart("동기화 시작 지연 · 구간별 장수","sync_gt16","sync_gt40",10,"16ms 초과","40ms 초과").classList.add("interactive");
  if(rows.some(r=>r.skip_newer>0||r.skip_busy>0))
    chart("영상 전달 전 생략 · 구간별 장수","skip_newer","skip_busy",10,"최신 출력 우선","버퍼 사용 중").classList.add("interactive");
  for(const button of document.querySelectorAll("[data-gap-at]")) button.onclick=()=>{
    select(+button.dataset.gapAt);
    scrub.focus({preventScroll:true});
    byId("sample").scrollIntoView({block:"start"});
  };
"""

_PROFILE_DETAILS = """
      info.unshift(
        ["이동 필터",r.qt_flags&1?"설치 확인":"설치 미확인","이벤트 "+count(r.move_n)],
        ["영상 알림","첫 요청 "+count(r.first_signal),"재요청 "+count(r.retry_signal)],
        ["이동 이벤트","첫 요청 "+count(r.first_move),"재요청 "+count(r.retry_move)],
        ["타이머","첫 요청 "+count(r.first_timer),"재요청 "+count(r.retry_timer)],
        timing("영상 알림 WAIT","signal_wait"),timing("이동 이벤트 WAIT","move_wait"),timing("타이머 WAIT","timer_wait"),
        ["동기화 시작 지연","16ms 초과 "+unit(r.sync_gt16,"장"),"그중 40ms 초과 "+unit(r.sync_gt40,"장")],
        ["전달 전 생략 · 장","최신 출력 우선 "+r.skip_newer+" · 버퍼 사용 중 "+r.skip_busy,
          "배치 "+r.skip_layout+" · 기타 "+r.skip_other],
        ["HUD 속성 쓰기","실행 "+count(r.hud_writes),"생략 "+count(r.hud_saved)]
      );
      if(r.gap_ms>0){
        const f=r.gap_flags,age=(key,ok=true)=>ok?ms(r["gap_"+key+"_ms"]):"—";
        const source=["미확인","영상 알림","이동 이벤트","타이머"][r.gap_source];
        info.unshift(
          ["최장 공백 · "+ms(r.gap_ms),sec(r.gap_end_ms)+"에 종료","아래 시각은 종료 전 경과 시간"],
          ["입력 "+unit(r.gap_inputs,"장"),"입력 최장 간격 "+ms(r.gap_input_max_ms),"직전 GUI 틱 "+age("beat",f&16)],
          ["교환된 영상","수신 "+age("received",f&1)+" · 디코드 "+age("decoded",f&1),"버퍼 공개 "+age("buf",f&1)],
          ["첫 요청"+(f&8?" · 터치":""),source+" "+age("request",f&2),"동기화 "+age("sync",f&4)],
          ["재요청",count(r.gap_retries),"마지막 "+age("retry",r.gap_retries)],
          ["그리기와 제출","그리기 "+age("draw"),"제출 "+age("submit")]
        );
      }
"""


_PAGE = Template(r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>CarPlay 성능 기록 · $session</title>
<style>
:root{color-scheme:light;--ink:#132e40;--quiet:#536a79;--rule:#d7e1e7;--panel:#fff;--bg:#f2f6f8;--green:#007567;--blue:#235dba;--amber:#994715;--tint:#eaf5f2;--warn:#fff2df;--shade:#e4eaee}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--ink:#e3eff9;--quiet:#adbfcc;--rule:#364959;--panel:#162631;--bg:#0d1921;--green:#74e1c7;--blue:#90beff;--amber:#ffb47a;--tint:#153b38;--warn:#452e1f;--shade:#30434f}}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;font:15px/1.6 system-ui,"Malgun Gothic",sans-serif;color:var(--ink);background:var(--bg);word-break:keep-all;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
main{max-width:1120px;margin:auto;padding:clamp(12px,3.5vw,40px)}
header,.row,.legend,.controls{display:flex;align-items:center;justify-content:space-between;gap:8px 16px;flex-wrap:wrap}
header{margin:4px 0 20px}
h1,h2,h3,p{margin:0}
h1{font-size:clamp(26px,4vw,38px);letter-spacing:-.045em;line-height:1.35;margin:4px 0}
h2{font-size:20px;letter-spacing:-.03em}
h3,summary{font-size:15px;font-weight:650}
.brand{font-size:12px;color:var(--green);font-weight:750;letter-spacing:.09em}
.muted,small,footer{font-size:13px;color:var(--quiet)}
section{padding:clamp(14px,2.6vw,26px);border:1px solid var(--rule);border-radius:15px;margin-bottom:16px;background:var(--panel)}
button,select,input{color:inherit;font:inherit;accent-color:var(--green);cursor:pointer}
button,select{border-radius:8px;background:var(--panel);border:1px solid var(--rule);padding:7px 12px}
button:hover,select:hover{background:var(--tint)}
:focus-visible{outline:2px solid var(--blue);outline-offset:3px}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}
.big{font-weight:680;font-size:clamp(22px,3vw,34px);line-height:1.25;letter-spacing:-.03em;margin:6px 0 3px}
.metrics>div:first-child .big{color:var(--green)}
.metrics>div:last-child .big{font-size:clamp(20px,2.65vw,30px)}
.metrics small{display:block}
.notice{margin-top:14px;background:var(--warn);padding:9px 12px;border-radius:8px;color:var(--amber)}
.foot{margin-top:12px;font-size:13px;color:var(--quiet)}
.transfer{margin-top:12px;font-size:14px;border-top:1px solid var(--rule);padding-top:10px}
.transfer p+p{margin-top:4px}
.copy-summary{font-size:14px;margin-top:5px}
.event{margin:15px 0;padding:16px;border-radius:10px;border:1px solid var(--rule)}
.event.selected{border-color:var(--green)}
.event h3{font-size:16px}
.event p:empty{display:none}
.decision{display:inline-block;background:var(--warn);color:var(--amber);font-size:13px;padding:1px 8px;border-radius:6px}
.jump{font-size:13px;color:var(--green);font-weight:bold}
#trialLink{margin-top:12px;font-size:13px}
.extra-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,215px),1fr));gap:8px;margin-top:12px}
.extra-grid div{background:var(--bg);padding:10px 12px;border-radius:8px;font-size:13px}
.extra-grid b{display:block;margin-bottom:4px}
.chart{margin-top:16px}
.legend{justify-content:flex-start;gap:7px 15px;font-size:13px}
.legend span{display:flex;align-items:center;gap:5px}
.legend span:before{content:"";width:19px;border-top:3px solid var(--green)}
.legend .alt:before{border-top:2px dashed var(--blue)}
.legend .gap:before{border:0;background:repeating-linear-gradient(120deg,var(--shade) 0 3px,transparent 3px 5px);height:13px}
.plot{margin:12px 0 0 38px;height:115px;position:relative;cursor:crosshair;touch-action:pan-y;background:linear-gradient(to bottom,var(--rule) 1px,transparent 1px) 0 0/100% 50%;border-bottom:1px solid var(--rule)}
svg{display:block;width:100%;height:100%;overflow:visible}
.trace{stroke:var(--green);stroke-width:2.4;vector-effect:non-scaling-stroke;fill:none;stroke-linejoin:round}
.trace.alt{stroke:var(--blue);stroke-width:1.8;stroke-dasharray:6 3}
.axis{font-size:11px;color:var(--quiet);display:flex;justify-content:space-between;margin:5px 0 0 38px}
.yaxis{position:absolute;inset:-8px auto -8px -38px;width:32px;text-align:right;margin:0;flex-direction:column;line-height:16px}
.cursor{position:absolute;inset:0 auto 0 0;pointer-events:none;background:color-mix(in srgb,var(--green) 10%,transparent);border-inline:1px solid var(--green)}
.controls{margin-top:16px;gap:10px;border-top:1px solid var(--rule);padding-top:14px}
.controls input{flex:1;min-width:65px;margin:0;min-height:30px}
.controls button{padding:5px 10px}
button:disabled{opacity:.4;cursor:default}
#sample{font-weight:bold}
.focus{margin-top:8px}
.group{padding:10px 0;border-bottom:1px solid var(--rule);display:grid;grid-template-columns:135px 1fr;align-items:center;gap:6px}
.group small{display:block}
.values{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:3px;text-align:center}
.values div{background:var(--bg);border-radius:6px;padding:5px 1px}
.values div:last-child{color:var(--green);background:var(--tint)}
.values b{display:block;font-size:20px;line-height:1.28}
.values span{font-size:12px;line-height:1.2;font-weight:600}
.values .blocked{color:var(--amber);background:var(--warn)}
#extras{margin-top:10px}
.scroll{overflow:auto;margin-top:12px}
table{width:100%;border-collapse:collapse;text-align:right;font-size:14px;white-space:nowrap}
td,th{padding:9px 7px;border-bottom:1px solid var(--rule)}
th:first-child{text-align:left;position:sticky;left:0;background:var(--panel)}
thead{font-size:12px;color:var(--quiet)}
td:nth-child(8){color:var(--green);font-weight:bold;background:var(--tint)}
summary{cursor:pointer}
details p{margin-top:8px;font-size:14px}
footer{text-align:center;margin:12px}
@media(max-width:790px){.metrics{grid-template-columns:1fr 1fr}.group{grid-template-columns:1fr}.group small{display:inline;margin-left:5px}}
@media(max-width:550px){.values{grid-template-columns:repeat(3,minmax(0,1fr))}.values b{font-size:18px}.metrics{gap:14px 8px}.metrics>div{font-size:13px}.plot{height:104px}button{min-height:42px}.controls{gap:5px}.controls label{width:100%}body{font-size:14px}}
@media print{
 @page{size:A4 portrait;margin:12mm}
 :root{color-scheme:light;--ink:#102231;--quiet:#425966;--rule:#b7c9d3;--green:#00665a;--blue:#1b56a6;--panel:#fff;--bg:#fff;--tint:#edf6f6;--warn:#fff;--amber:#833400;--shade:#ccc}
 body{font-size:10pt;print-color-adjust:exact}main{padding:0}header{margin:0 0 10px}h1{font-size:21pt}h2{font-size:13pt}
 section{break-inside:avoid;padding:10px;margin:0 0 10px;border-radius:5px}
 .metrics{grid-template-columns:repeat(4,1fr);gap:6px}.big,.metrics>div:last-child .big{font-size:16pt}
 button,.controls,section:last-of-type,.cursor,.focus,.interactive{display:none}
 .plot{height:70px}.chart,.foot,.scroll,.notice,.transfer{margin-top:6px}
 .transfer,.copy-summary{font-size:9pt;padding-top:4px}
 #trials{break-before:page;break-inside:auto}.event{break-inside:avoid;padding:10px}
 .jump{display:block;background:none;border:0;font-size:9pt;padding:0}
 .scroll{overflow:visible}table{font-size:8.5pt}thead{font-size:8pt}td,th{padding:3px 2px}
 .foot,footer,.muted,small{font-size:9pt;line-height:1.4}
}
</style>
</head>
<body>
<main>
<header>
 <div>
  <div class="brand">CARPLAY FULL · $version &nbsp; / &nbsp; $session</div>
  <h1>CarPlay 성능 기록</h1>
  <p class="muted">$status · 요청 $requested초 · 경과 $elapsed · 계측 화면 $hud</p>
 </div>
 <button type="button" id="print">요약 인쇄</button>
</header>
$probe_summary<section aria-label="세션 요약">
 <div class="metrics">
  <div>평균 FPS<div class="big">$average</div><small>유효 $duration · $count개 구간</small></div>
  <div>20 FPS 미만<div class="big">$low_share</div><small>유효 시간 중 $low_time</small></div>
  <div>30 FPS 이상<div class="big">$high_share</div><small>유효 시간 중 $high_time</small></div>
  <div>교환 간격 P95 / P99<div class="big">$p95 / $p99</div><small>단위 ms · 간격 $intervals개</small></div>
 </div>
 $note
 $egl_summary
 <p class="foot">평균 FPS는 새 영상이 포함된 Qt 버퍼 교환 횟수를 유효 시간으로 나눈 값입니다. P95와 P99는 이런 교환 사이의 간격을 짧은 순으로 나열했을 때 95%, 99% 지점에 있는 근삿값입니다. 입력이 뜸한 시간도 포함됩니다. 패널의 물리적 주사율은 별도입니다.</p>
 $transfer_summary
 $route_summary
 $copy_summary
</section>
$profile_summary$update_summary$bottleneck_summary
<section id="series" $hidden>
 <noscript><p>시간 그래프와 구간별 수치를 확인하려면 자바스크립트를 지원하는 브라우저에서 열어 주세요.</p></noscript>
 <div class="row"><h2>시간에 따른 변화</h2><span class="muted interactive">그래프를 누르거나 아래 슬라이더를 움직이세요.</span></div>
 <div id="plots"></div>
 <div class="controls">
  <label for="scrub">구간 선택</label>
  <button type="button" id="prev" aria-label="이전 구간">이전</button>
  <input id="scrub" type="range" min="0" step="1" value="0">
  <button type="button" id="next" aria-label="다음 구간">다음</button>
 </div>
 <div class="focus">
  <div class="row"><output id="sample" for="scrub" aria-live="polite"></output><small>— 표시는 측정값 없음</small></div>
  <p id="gap" class="notice" hidden>이 구간은 유효한 측정값이 없습니다. 그래프에서 사선으로 표시합니다.</p>
  <div id="detail"><div id="groups"></div><p id="extras" class="muted"></p><p id="path" class="foot"></p><div id="extended" hidden></div>
   <button type="button" id="trialLink" hidden>이 구간의 시험 표본 보기</button>
  </div>
 </div>
</section>
<section>
 <h2>낮은 FPS와 높은 FPS 구간 비교</h2>
 <p class="muted">차량의 계측 화면(HUD)과 같은 FPS 값으로 구간을 나눴습니다. IN부터 FPS까지는 초당 횟수이며 Q부터 CP까지는 밀리초(ms)입니다.</p>
 <div class="scroll">
 <table aria-label="FPS 구간별 영상 처리량과 단계별 평균 시간">
  <thead><tr><th>구간</th><th>시간</th><th>IN</th><th>DEC</th><th>BUF</th><th>UI</th><th>GL</th><th>FPS</th><th>Q</th><th>WAIT</th><th>UP</th><th>DRAW</th><th>SWP</th><th>CP</th></tr></thead>
  <tbody>$comparison</tbody>
 </table>
 </div>
 <p class="foot">업로드 시간이 기록된 구간 중 UP이 20ms 미만인 시간은 $short, 30ms 이상인 시간은 $long입니다. 이 표에서 FPS 외의 평균은 값이 있는 구간의 길이로 가중했습니다. IN 50 이상 행은 출력 FPS에 관계없이 입력이 초당 50장 이상인 구간을 모은 값입니다.</p>
 <p class="foot">정지 화면에서는 새 영상이 줄어 FPS도 낮아질 수 있습니다. 같은 장면을 연속 스크롤한 구간끼리 비교하세요. 한 구간의 수치만으로 끊김의 원인을 확정할 수 없습니다.</p>
</section>
$trial_section
<section>
 <details><summary>계측 용어와 해석</summary>
  <p><b>IN · DEC · BUF</b>는 차례로 앱이 읽은 H.264 영상, 디코더가 반환한 영상, 그리기 스레드에 제공한 영상의 초당 수입니다. <b>IN!</b>은 디코더 대기열 여유가 부족해 입력을 잠시 멈춘 경우입니다. IN은 아이폰의 실제 송신률과 다를 수 있습니다.</p>
  <p><b>UI · GL · FPS</b>는 앱이 Qt에 요청한 갱신, 새 영상을 그리도록 제출한 횟수, 새 영상의 버퍼 교환 신호를 초당 횟수로 환산한 값입니다. 각 구간의 HUD는 정수로 반올림하므로 구간별 표시의 평균과 실제 횟수로 구한 전체 FPS가 다를 수 있습니다.</p>
  <p><b>Q</b>는 알림이 GUI에 도착할 때까지, <b>WAIT</b>는 첫 갱신 요청부터 그리기 시작까지의 시간입니다. <b>UP</b>은 텍스처 준비와 업로드, <b>DRAW</b>는 나머지 그리기 작업, <b>SWP</b>는 그리기 종료부터 교환 신호까지입니다. 측정이 겹치거나 서로 다른 프레임을 사용하므로 이 시간을 더하면 안 됩니다.</p>
  <p><b>AGE</b>는 디코딩 후 복사 시작 또는 직접 업로드할 영상을 가져올 때까지, <b>CP</b>는 기존 GL 경로에서 실제 출력에 사용한 복사본의 평균 복사 시간입니다. <b>Y · UV</b>는 밝기와 색상 텍스처의 업로드 시간입니다. 차량의 EGL 아래 숫자는 공유·직접 참조로 교환한 장수입니다. 이전 형식의 EXT는 미분류 장수이며 그 외에는 준비된 텍스처 쌍 수입니다.</p>
  <p><b>SKIP · REPL</b>은 복사 전 생략과 그리기 전 교체 횟수입니다. <b>BEAT</b>는 Qt 보조 타이머의 최대 간격, <b>CPU · WALL</b>은 같은 업로드 표본의 렌더 스레드 실행 시간과 실제 경과 시간입니다. GPU 사용률은 포함되지 않습니다.</p>
  <p><b>0.1.13 이후의 최대 간격</b>은 입력 또는 새 영상 교환 사이의 시간입니다. 간격이 끝나는 구간에 기록되며 구간 길이보다 길 수 있습니다. 두 그래프의 값은 같은 영상 한 장의 처리 지연을 뜻하지 않습니다. 출력 버퍼 여유는 설정 개수에서 최소 개수를 뺀 값입니다. 실제 빈 버퍼 수와 다를 수 있습니다.</p>
  <p><b>CP14 이후의 작업자 스레드 복사</b>에는 완료 뒤 다른 영상으로 교체된 복사본도 포함합니다. 도중에 중단한 복사는 별도로 셉니다. 렌더링 스레드에서 공유 표면으로 복사한 장수는 이 항목에서 제외됩니다. 업로드와 겹친 복사는 완료 건수에 포함되며 겹친 시간과 CPU 사용률을 나타내지 않습니다. 장당 시간은 복사 장수와 소요 시간이 모두 기록된 구간에서 계산합니다.</p>
  <p><b>CP16 이후의 EGL_SHARED · EGL_DIRECT</b>는 공유 표면과 디코더 버퍼 직접 참조로 각각 교환한 새 영상 장수입니다. DIR은 기존 GL 직접 업로드입니다. 여러 경로를 사용한 구간은 경로별로 따로 셉니다. 최근 문제는 전환 후에도 남을 수 있어 현재 경로와 다를 수 있습니다.</p>
  <p>0은 실제 횟수가 없거나 시간이 반올림된 결과입니다. 유효 표본이 없으면 — 로 표시합니다. 긴 공백을 가로질러 값을 보간하지 않습니다.</p>
 </details>
</section>
<footer>이 보고서는 QR로 가져온 기록을 브라우저에서만 표시합니다. 외부 전송은 없습니다.</footer>
</main>
<script>
"use strict";
const rows=$records;
const byId=id=>document.getElementById(id);
byId("print").onclick=()=>window.print();
if (rows.length) {
  const end=Math.max(1,$elapsed_ms,rows[rows.length-1].end_ms);
  const start=r=>Math.max(0,r.end_ms-r.span_ms);
  const valid=r=>r.fps>=0 && r.span_ms>0 && r.span_ms<=2500;
  const has=(r,k)=>valid(r) && r[k]>=0;
  const fmt=n=>n>=0?String(n):"—";
  const sec=ms=>Number((ms/1000).toFixed(3))+"초";
  const scrub=byId("scrub");
  scrub.max=rows.length-1;
  scrub.disabled=rows.length===1;
  const extended=$extended;
  const trials=$trials;
  const cp18=$cp18;
  const egl=$egl,eglStates=$egl_states,eglReasons=$egl_reasons,eglPools=$egl_pools,eglFlags=$egl_flags;
  const eglReason=r=>r.egl_reason===5 && (r.egl_flags & $sync_finish)
    ? "펜스 미지원 · glFinish 동기화 선택" : eglReasons[r.egl_reason];
  const events=[...document.querySelectorAll(".event")];
  const buffers=$buffer_results,rounds=$rounds,stops=$stops;
  const paths=$reasons;
  const meanings=[
    "전송 상태 수집 대기", "패딩이 있는 영상을 직접 읽을 행 간격 기능이 없음",
    "디코더 버퍼 여유 부족 또는 확인 불가", "버퍼 형식이나 배치가 직접 전송 조건과 다름",
    "앞선 직접 업로드 버퍼를 사용 중이거나 반환 대기 중", "직접 업로드가 느려 일반 복사로 복귀",
    "직접 업로드 오류로 일반 복사 재시도", "일반 복사 기준 측정 중", "시험 시간 내 표본이 부족해 일반 복사로 복귀",
    "패딩을 포함해 블록 단위로 복사", "블록 복사 시험이 느려 행별 복사로 복귀", "패딩을 포함한 처리에 필요한 버퍼 범위 조건을 충족하지 않음"
  ];
  const groups=[
    ["프레임 처리량","초당 횟수",["IN","DEC","BUF","UI","GL","FPS"],["in","dec","buf","ui","gl","fps"]],
    ["단계별 시간","ms · FPS",["Q","WAIT","UP","DRAW","SWP","FPS"],["queue","wait","upload","submit","swap","fps"]],
    ["복사와 업로드","ms · 쌍 · FPS",["AGE","CP","Y","UV","상태","FPS"],["age","copy","y","uv","pairs","fps"]],
    ["처리 부하","초당 횟수 · ms · FPS",["SKIP","REPL","BEAT","CPU","WALL","FPS"],["skip","replaced","beatmax","cpu","wall","fps"]]
  ];
  // The axis uses elapsed time. Draw horizontal segments over each actual
  // interval and only join adjacent values when both are present.
  function trace(key,top) {
    let d="",previous=-1;
    for (const r of rows) {
      if (!has(r,key)) {previous=-1;continue}
      const x=1000*start(r)/end, y=100-r[key]*100/top;
      d+=(previous===start(r)?"V":"M"+x+" ")+y+"H"+1000*r.end_ms/end;
      previous=r.end_ms;
    }
    return d;
  }
  function chart(name,a,b,minimum,firstLabel=a.toUpperCase(),secondLabel=b.toUpperCase()) {
    const top=rows.reduce((m,r)=>valid(r)?Math.max(m,r[a],r[b]):m,minimum);
    const limit=Math.ceil(top/10)*10;
    const box=document.createElement("div");
    box.className="chart";
    const bands=rows.filter(r=>!valid(r)).map(r=>'<rect x="'+1000*start(r)/end+'" width="'+1000*Math.max(0,r.span_ms)/end+'" height="100" fill="url(#stripe-'+a+')"/>').join("");
    const ticks=[0,.25,.5,.75,1].map(f=>"<span>"+sec(Math.round(end*f))+"</span>").join("");
    box.innerHTML='<div class="legend"><b>'+name+'</b><span>'+firstLabel+'</span><span class="alt">'+secondLabel+'</span>'+
      (bands?'<span class="gap">측정 공백</span>':'')+'</div>'+
      '<div class="plot"><div class="axis yaxis"><span>'+limit+'</span><span>'+limit/2+'</span><span>0</span></div>'+
      '<svg viewBox="0 0 1000 100" preserveAspectRatio="none" role="img" aria-label="'+name+' '+a+' 및 '+b+' 추이">'+
      '<defs><pattern id="stripe-'+a+'" width="10" height="10" patternUnits="userSpaceOnUse"><path d="M0 10L10 0" stroke="var(--shade)" stroke-width="4"/></pattern></defs>'+
      bands+'<path class="trace" d="'+trace(a,limit)+'"/><path class="trace alt" d="'+trace(b,limit)+'"/></svg>'+
      '<div class="cursor"></div></div><div class="axis">'+ticks+'</div>';
    byId("plots").append(box);
    const plot=box.querySelector(".plot");
    function seek(e) {
      const bounds=plot.getBoundingClientRect();
      const ms=(e.clientX-bounds.left)*end/bounds.width;
      const i=rows.findIndex(r=>r.end_ms>ms);
      select(i<0?rows.length-1:i);
    }
    plot.onpointerdown=e=>{plot.setPointerCapture(e.pointerId);seek(e)};
    plot.onpointermove=e=>{if(plot.hasPointerCapture(e.pointerId)) seek(e)};
    return box;
  }
  chart("프레임 처리량 · 초당","fps","in",60);
  if(egl)chart("EGL로 교환한 새 영상 · 구간별 장수","egl_shared","egl_direct",10,"EGL_SHARED","EGL_DIRECT");
  chart("업로드와 그리기 대기 · ms","upload","wait",30,"UP");
  if(cp18){
    // Missing samples break the trace. A measured 0 ms remains a real point.
    for(const r of rows){
      r.finishMean=r.finish_n>0?r.finish_ms/r.finish_n:-1;
      r.finishPeak=r.finish_n>0?r.finish_max_ms:-1;
      r.queuePeak=r.touch_queue_n>0?r.touch_queue_max_ms:-1;
      r.waitPeak=r.touch_wait_n>0?r.touch_wait_max_ms:-1;
    }
    if(rows.some(r=>r.finish_n>0))
      chart("glFinish · 호출당 ms","finishMean","finishPeak",10,"평균","최대").classList.add("interactive");
    if(rows.some(r=>r.egl_create_n>0||r.egl_destroy_n>0))
      chart("EGLImage 처리 · 구간 합계 ms","egl_create_ms","egl_destroy_ms",10,"생성","해제").classList.add("interactive");
    if(rows.some(r=>r.touch_queue_n>0||r.touch_wait_n>0))
      chart("터치 중 Qt 대기 · 최대 ms","queuePeak","waitPeak",10,"Q","WAIT").classList.add("interactive");
  }
${update_charts}${profile_charts}  if (extended && rows.some(r=>has(r,"max_swap_ms")||has(r,"max_in_ms"))) {
    const box=chart("최대 간격 · ms","max_swap_ms","max_in_ms",100,"새 영상 교환","입력");
    box.classList.add("interactive");
    const note=document.createElement("small");
    note.textContent="간격이 끝난 구간에 표시합니다. 정지 화면 등으로 입력이 뜸해지면 새 영상 교환도 줄어들 수 있습니다.";
    box.append(note);
  }
  function showExtended(r) {
    const block=byId("extended");
    block.hidden=false;
    block.className="extra-grid";
    const unit=(n,s)=>n>=0?n+s:"—";
    const ms=n=>unit(n,"ms");
    const count=n=>unit(n,"회");
    const support=n=>n===1?"사용 가능":n===0?"사용 불가":"—";
    const rows=r.packed>=0&&r.bulk>=0?r.packed-r.bulk:-1;
    const info=[
      ["최대 간격과 100ms 초과 횟수","입력 "+ms(r.max_in_ms)+" · "+count(r.in_long),"교환 "+ms(r.max_swap_ms)+" · "+count(r.swap_long)],
      ["디코더 출력","행 간격 "+unit(r.pitch,"B")+" · "+unit(r.slice_height,"행"),"버퍼 "+fmt(r.buffers)+" / 최소 "+fmt(r.min_buffers)+" / 여유 "+fmt(r.spare)],
      ["복사 장수와 평균 CP","블록 "+unit(r.bulk,"장")+" · "+ms(r.bulk_ms),"행별 "+unit(rows,"장")+" · "+ms(r.row_ms)],
      ["직접 업로드와 평균 UP",unit(r.direct,"장")+" · "+ms(r.direct_ms),"그중 패딩 포함 "+unit(r.wide_direct,"장")],
      ["측정 및 전송 기능","스레드 CPU 계측 "+support(r.cpu_state),"GL 행 간격 지정 "+support(r.unpack_rows)]
    ];
    if(egl){
      const flags=eglFlags.filter((_,i)=>r.egl_flags & (1<<i));
      info.unshift(
        ["EGL 교환 장수","공유 "+unit(r.egl_shared,"장"),"직접 참조 "+unit(r.egl_direct,"장")],
        ["구간 말 상태",eglStates[r.egl_state],"최근 문제 · "+eglReason(r)],
        ["직접 참조 버퍼",eglPools[r.egl_pool],"플래그 "+fmt(r.egl_flags)],
        ["EGL 기능과 처리 이력",flags.join(" · ")||"기록된 항목 없음",""]
      );
    }
    if(cp18){
      const timing=(title,key)=>{
        const n=r[key+"_n"],total=r[key+"_ms"],peak=r[key+"_max_ms"];
        const avg=n>0?(total/n).toFixed(1)+"ms":"—";
        const max=peak===undefined?"":" · 최대 "+(n>0?ms(peak):"—");
        return [title,count(n)+" · 합계 "+(n>0?ms(total):"—"),"평균 "+avg+max];
      };
      info.unshift(
        ["EGLImage 재사용",count(r.egl_reuse_n),"구간 말 보유 "+unit(r.egl_cached,"개")],
        timing("EGLImage 생성","egl_create"),timing("EGLImage 해제","egl_destroy"),
        timing("glFinish","finish"),["CarPlay 터치 시작",count(r.touch_n),"측정 시작 버튼 제외"],
        timing("터치 중 Qt Q","touch_queue"),timing("터치 중 Qt WAIT","touch_wait")
      );
${update_details}${profile_details}    }
    if(trials){
      const request=r.requested_buffers===0?"없음":unit(r.requested_buffers,"개");
      const avg=r.all_copies>0 && r.all_copy_ms>=0?(r.all_copy_ms/r.all_copies).toFixed(1)+"ms":"—";
      const pre=r.trial_before===1?"기록 시작 전 중단 · ":"";
      info.push(
        ["버퍼 설정 결과","기본 "+unit(r.default_buffers,"개")+" · 요청 "+request,buffers[r.buffer_result]||"—"],
        ["완료한 CPU 복사",unit(r.all_copies,"장")+" · 합계 "+ms(r.all_copy_ms)+" · 장당 "+avg,
         "업로드와 겹침 "+unit(r.overlap_copies,"장")+" · 도중 중단 "+unit(r.aborted,"장")],
        ["전송 시험",rounds[r.trial_round]||"—",pre+(stops[r.trial_stop]||"—")]
      );
    }
    block.innerHTML=info.map(([title,a,b])=>"<div><b>"+title+"</b>"+a+"<br>"+b+"</div>").join("");
  }
  function select(i) {
    i=Math.max(0,Math.min(rows.length-1,i));
    const r=rows[i];
    scrub.value=i;
    byId("prev").disabled=i===0;
    byId("next").disabled=i===rows.length-1;
    const time=sec(start(r))+" – "+sec(r.end_ms)+" · "+(i+1)+" / "+rows.length+" 구간";
    byId("sample").textContent=time;
    scrub.setAttribute("aria-valuetext",time+(valid(r)?" · "+r.fps+" FPS":" · 측정 공백"));
    document.querySelectorAll(".cursor").forEach(c=>{
      c.style.left=(100*start(r)/end)+"%";
      c.style.width=(100*Math.max(0,r.span_ms)/end)+"%";
    });
    byId("gap").hidden=valid(r);
    byId("detail").hidden=!valid(r);
    events.forEach((e,j)=>e.classList.toggle("selected",valid(r)&&i>=+e.dataset.at&&
      (j+1===events.length||i<+events[j+1].dataset.at)));
    const selected=document.querySelector(".event.selected");
    byId("trialLink").hidden=!selected;
    byId("trialLink").onclick=()=>selected?.scrollIntoView({block:"center"});
    if(!valid(r))return;
    const legacy=r.direct>0?"DIR":paths[r.reason]||"—";
    const residual=trials && r.direct>=0 && r.packed>=0 && r.swaps>=r.direct+r.packed
        ? r.swaps-r.direct-r.packed : -1;
    const mode=egl ? (residual>0?"EGL":r.swaps>0?legacy:"—") : residual>0?"EXT":legacy;
    byId("groups").innerHTML=groups.map(([title,unit,names,keys])=>{
      const cells=keys.map((key,j)=>{
        const blocked=key==="in"&&r.stalls>0;
        const name=blocked?"IN!":key==="pairs"?mode:names[j];
        const value=key==="pairs"&&residual>0?residual:r[key];
        return '<div class="'+(blocked?"blocked":"")+'"><span>'+name+'</span><b>'+fmt(value)+'</b></div>';
      }).join("");
      return '<div class="group"><h3>'+title+'<small>'+unit+'</small></h3><div class="values">'+cells+'</div></div>';
    }).join("");
    const extra=[
      ["알림","signals"],["최대 Q(ms)","peak"],["WAIT 표본","waits"],["새 영상 교환","swaps"],
      ["대기열 정체","stalls"],["타이머 보조","timer"],["직접 업로드","direct"],["복사본","packed"],["CPU 표본","samples"]
    ];
    const counters=extra.map(([label,key])=>label+" "+fmt(r[key]));
    if(egl) counters.push("EGL_SHARED "+fmt(r.egl_shared),"EGL_DIRECT "+fmt(r.egl_direct));
    else if(trials) counters.push("미분류 "+fmt(residual));
    byId("extras").textContent=counters.join("  ·  ");
    byId("path").textContent=egl
      ? "선택 상태 · "+eglStates[r.egl_state]+"   /   최근 문제 · "+eglReason(r)+
        (r.packed+r.direct>0?"   /   기존 GL 상태 · "+legacy:"")
      : residual>0
      ? "EXT · 미분류 "+residual+"장 · 기존 GL 상태 "+legacy+" · 텍스처 쌍 "+fmt(r.pairs)+" · 세부 경로는 QR만으로 확인할 수 없습니다."
      : legacy+" · "+(r.direct>0?"이 구간에 디코더 버퍼에서 직접 업로드한 프레임이 있습니다.":meanings[r.reason]||"전송 상태 미기록");
    if(extended)showExtended(r);
  }
  for(const e of events) e.querySelector(".jump").onclick=()=>{
    select(+e.dataset.at);
    scrub.focus({preventScroll:true});
    byId("sample").scrollIntoView({block:"center"});
  };
  scrub.oninput=()=>select(+scrub.value);
  byId("prev").onclick=()=>select(+scrub.value-1);
  byId("next").onclick=()=>select(+scrub.value+1);
  select(Math.max(0,rows.findIndex(valid)));
}
</script>
</body>
</html>""")
