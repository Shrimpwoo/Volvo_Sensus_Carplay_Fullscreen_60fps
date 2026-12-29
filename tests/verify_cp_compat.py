"""Cross-check ARM slots and QR pages with two independent analyzer processes.

Run after carplay-core/tests/test_unit.py. Provide a trusted, pinned 0.1.30
tools/fps folder or its analyzer.py. Optionally supply historical record.json
files. The analyzer executables installed on the PC are never used or updated.
"""
import argparse
import base64
import csv
from functools import lru_cache
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import zlib

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "tools/fps"
sys.path.insert(0, str(HERE))
from fps_schema import FORMATS, VERSIONS  # noqa: E402
from record import CHUNK, HEADER, Pages, read_file  # noqa: E402


def require(ok, message):
    if not ok:
        raise ValueError(message)


def restored_codes(record):
    """Recreate original v1 pages from numeric values; verify the session CRC."""
    meta, rows = record["meta"], record["rows"]
    fmt = next(k for k, v in VERSIONS.items() if v == meta["version"])
    fields = FORMATS[fmt]
    wire = bytearray(HEADER.pack(fmt.encode(), 1, meta["partial"] + 2 * meta["hidden"],
                                 meta["requested_s"], len(rows), meta["intervals"],
                                 meta["p95_ms"], meta["p99_ms"], meta["sequence"]))
    previous = [0] * len(fields)
    for row in rows:
        for start, width in ((0, 32), (32, 16), (48, 24), (72, 8), (80, 16), (96, 16),
                             (112, 24), (136, 16), (152, 16), (168, 8), (176, 24), (200, 24),
                             (224, 24), (248, 32)):
            if start >= len(fields):
                break
            mask, changes = 0, bytearray()
            for index in range(start, start + width):
                value = row[fields[index]]
                delta = value - previous[index]
                previous[index] = value
                if not delta:
                    continue
                mask |= 1 << (index - start)
                number = 2 * delta if delta > 0 else -2 * delta - 1
                while number >= 128:
                    changes.append(128 | (number & 127))
                    number >>= 7
                changes.append(number)
            wire.extend(mask.to_bytes(width // 8, "little"))
            wire.extend(changes)
    key = f"{zlib.crc32(wire):08X}"
    require(key == meta["id"], "Reconstructed wire CRC does not match the original")
    total = (len(wire) + CHUNK - 1) // CHUNK
    digits = 3 if "update_n" in fields else 2
    for i in range(total):
        payload = base64.b32encode(wire[i * CHUNK:(i + 1) * CHUNK]).decode().rstrip("=")
        yield f"{fmt}:{key}:{i + 1:0{digits}}:{total:0{digits}}:{payload}"


def compare_slot(folder, fmt, meta, rows):
    slot = folder / "HDD3/Qt/0x000000DB/data" / f'fps-{meta["sequence"] % 2}.bin'
    raw = slot.read_bytes()
    fields = FORMATS[fmt]
    layout = struct.Struct(f"<{len(fields)}i")
    require(len(raw) == 32 + 121 * layout.size + 4, "Slot length changed")
    require(zlib.crc32(raw[:-4]) == struct.unpack_from("<I", raw, len(raw) - 4)[0], "Slot CRC")
    require(struct.unpack_from("<4s5I2i", raw) == (
        fmt.encode(), meta["sequence"], meta["requested_s"], meta["hidden"], len(rows),
        meta["intervals"], meta["p95_ms"], meta["p99_ms"]), "Slot header")
    for i, row in enumerate(rows):
        require(layout.unpack_from(raw, 32 + i * layout.size) == tuple(row[k] for k in fields),
                f"Slot row {i + 1} differs from QR")


def compare_diagnostics(html, last):
    require(last["cp31_marker"] == 4096 and 'id="diagnostics"' in html, "CP31 diagnostics")
    for label, keys in (("Qt 창", ("win_down_n", "win_move_n", "win_up_n", "win_cancel_n")),
                        ("QML", ("naver_down_n", "qml_move_n", "naver_release_n", "naver_cancel_n"))):
        cells = "".join(f"<td>{last[k]:,}</td>" for k in keys)
        require(f'<th scope="row">{label}</th>{cells}' in html, "CP31 event counts " + label)
    for text in (f'기존 Qt 필터의 누름 중 이동 {last["naver_move_n"]:,}회',
                 f'유효 표본 {last["cursor_samples"]}개 · 직전 표본과 다른 위치 {last["cursor_changes"]}회',
                 f'표본 {last["key_samples"]}개 · 눌림 표본 {last["key_downs"]}개',
                 f'읽기 시도 {last["read_attempts"]:,}회 · 성공 {last["read_ok"]:,}회 · 실패 {last["read_fail"]:,}회 · '
                 f'사용 중 {last["read_busy"]:,}회 · 시도 전 건너뜀 {last["read_skip"]:,}회',
                 '읽기 성공에는 접촉이 없는 응답도 포함됩니다.', '터치와 마우스 이벤트가 중복될 수 있습니다.'):
        require(text in html, "CP31 missing diagnostic " + text)
    for bit, label in ((1, "Qt 창 필터"), (2, "인터페이스 준비"), (4, "커서 조회 기능"), (8, "버튼 조회 기능"),
                       (4096, "드래그 중 읽기 성공")):
        require(f'{label} {"확인" if last["diag_flags"] & bit else "미확인"}' in html, "CP31 flag " + label)
    require('Qt 관측 · 누름' not in html, "CP31 must distinguish QML from the Qt window")


def compare_timings(html, valid, fmt):
    def total(key):
        return sum(r[key] for r in valid)

    require(f'EGLImage 재사용 {total("egl_reuse_n"):,}회' in html, "Reuse count")
    require(f'CarPlay 터치 시작 {total("touch_n"):,}회' in html, "Press count")
    stages = [("EGLImage 생성", "egl_create", "egl_create_n"), ("EGLImage 해제", "egl_destroy", "egl_destroy_n"),
              ("glFinish", "finish", "finish_n"), ("터치 중 Qt Q", "touch_queue", "touch_queue_n"),
              ("터치 중 Qt WAIT", "touch_wait", "touch_wait_n")]
    if "update_n" in valid[0]:
        require(f'디코더 알림 병합 {total("notify_merged"):,}회' in html, "Merged notifications")
        for label, key in (("갱신 보류", "held"), ("재요청", "retry")):
            require(f'{label} {total("update_" + key):,}회 (터치 중 {total("touch_" + key):,}회)' in html,
                    fmt + " count " + key)
        stages.extend([("영상 update() 호출", "update", "update_n"),
                       ("첫 요청 → 동기화", "sync", "sync_n"), ("동기화 → 그리기", "render", "sync_n"),
                       ("터치 중 첫 요청 → 동기화", "touch_sync", "touch_sync_n"),
                       ("터치 중 동기화 → 그리기", "touch_render", "touch_sync_n")])
    if "profile" in valid[0]:
        skips = sum(total(key) for key in ("skip_newer", "skip_busy", "skip_layout", "skip_other"))
        require('id="profile"' in html and '터치 시험 조건과 갱신 경로' in html, "Profile missing")
        require(f'조건 {valid[0]["profile"]} · ' in html and f'영상 전달 전 생략 {skips:,}장' in html,
                "Profile or skip totals changed")
        require(f'실행 {total("hud_writes"):,}회 · 생략 {total("hud_saved"):,}회' in html, "HUD write accounting")
        require('id="gaps"' in html and f'100ms 초과 교환 공백 · {total("swap_long"):,}회' in html,
                "Gap totals changed")
        require(html.count('data-gap-at="') == sum(row["gap_ms"] > 0 for row in valid), "Gap detail count")
    if "probe_mode" in valid[0]:
        last = valid[-1]
        require('id="probe"' in html, "Probe summary")
        require(("실제 지도 이동을 화면에서 확인하세요" in html) == (last["probe_mode"] != 3), "Probe caveat")
        require(f'새 접촉 {last["probe_contacts"]:,}건 · 전달 호출 {last["probe_forwarded"]:,}회' in html,
                "Probe counters must use the last valid snapshot")
        if last["probe_mode"] == 2:
            require(f'입력 수락 {last["probe_sent"]}/22건' in html, "Probe event count")
        elif last["probe_mode"] == 3:
            require(fmt in ("CP23", "CP24") and "10초 화면 진단" in html and "SendInput 미시도 · 호출 0회" in html and
                    not (last["probe_expected"] or last["probe_attempts"]), "Read-only display check")
        elif fmt in ("CP30", "CP31"):
            require(last["probe_mode"] == 5 and 'id="naver"' in html and "10초 NAVER drag" in html,
                    "Missing NAVER drag")
            require(all(old not in html for old in ("SendInput", "QMouseEvent", "Qt + Local", "10초 A/B 시험")),
                    "Legacy dispatch diagnostics in NAVER drag")
            if fmt == "CP31":
                compare_diagnostics(html, last)
            else:
                require(last["cp30_marker"] == 2048 and all(not last[k] for k in FORMATS[fmt][248:264]
                                                             if k != "cp30_marker"), "Incorrect CP30 marker")
                require(f'Qt 관측 · 누름 {last["naver_down_n"]:,}회 · 이동 {last["naver_move_n"]:,}회 · '
                        f'해제 {last["naver_release_n"]:,}회 · 취소 {last["naver_cancel_n"]:,}회' in html,
                        "Missing CP30 Qt observations")
            down, sent = last["naver_down_requested"], last["naver_sent"]
            require(down == int(sent > 0) and last["naver_delta_px"] == (sent-down) * 12, "Requested travel")
            for text in (f'누름 요청 {down}/1회', f'이동 요청 {sent-down}/20회', f'해제 요청 {last["naver_up"]}/1회',
                         f'오른쪽 요청 거리 {last["naver_delta_px"]}/240px',
                         'mouse_event · ' + ("있음" if last["naver_mouse_event"] else "없음"),
                         f'DiPO 관측 · 접촉 {last["naver_contacts"]:,}건 · 전달 호출 {last["naver_forwarded"]:,}회 · '
                         f'반환값 0은 {last["naver_zero_n"]:,}회, 0 이외는 {last["naver_nonzero_n"]:,}회'):
                require(text in html, "Missing NAVER request or observation " + text)
            require(("드래그 요청 · 요청 완료" in html) == (last["naver_status"] == 3), "NAVER completion verdict")
            require("네이버 지도가 움직인 거리도 QR로 알 수 없습니다." in html, "Missing NAVER caveat")
        elif fmt == "CP29":
            require(last["probe_mode"] == 5 and 'id="ab"' in html and "Qt + Local" in html, "Missing local summary")
            require("SendInput" not in html and "NotifyTouchEvent" not in html and "QQuickItem::x()" in html,
                    "Incorrect CP29 dependencies")
            ctors = last["qt_ctors"]
            if ctors:
                labels = ("QFlags · QPointF 1개", "QFlags · QPointF 2개", "QFlags · QPointF 3개",
                          "uint · QPointF 1개", "uint · QPointF 2개", "uint · QPointF 3개")
                for bit, label in enumerate(labels):
                    result = "찾음" if ctors & (1 << bit) else "찾지 못함"
                    if not last["qt_api_mask"] & 2:
                        result = "DLL 로드 실패로 조회 불가"
                    require(f"{bit + 1}번 {label}</th><td>{result}</td>" in html, "Missing lookup " + label)
                choice = (ctors >> 6) & 7
                selected = f"{choice}번 {labels[choice - 1]}" if choice else "없음"
                require("선택된 생성자 · " + selected in html and
                        "선택만으로 생성자 호출이나 아이폰 수신을 확인할 수 없습니다." in html, "Constructor evidence")
            else:
                require("초기 CP29 기록" in html and "선택된 생성자" not in html, "Prototype has no choice")
            require("B · Local drag" in html and "운영체제나 아이폰으로 입력을 보내지" in html and
                    "시험 전체 관측값 · 로컬 위젯 제외" in html, "Missing local-only scope")
            for title, key, limit, unit in (("누름·이동 요청", "sent", 21, "회"), ("해제 수락", "up", 1, "회"),
                                            ("해제 포함 수락", "accepted", 22, "회"), ("오른쪽 이동", "delta_px", 240, "px")):
                require(f'{title} {last["local_" + key]}/{limit}{unit}' in html, "Missing local count " + key)
            events = ("down_n", "move_n", "release_n", "cancel_n")
            cells = "".join("<td>" + " / ".join(str(last[p + key]) for key in events) + "</td>"
                            for p in ("qt_", "local_"))
            require(cells in html, "Qt and local event counts")
            require(("드래그를 완료했습니다" in html) == (last["local_status"] == 3), "Local completion verdict")
            require(f'<b>Qt</b> · 눌림 {last["probe_down_n"]:,}회 · 이동 {last["probe_move_n"]:,}회 · '
                    f'해제 {last["probe_release_n"]:,}회 · 취소 {last["probe_cancel_n"]:,}회' in html,
                    "Global Qt counters must exclude local events")
        elif fmt == "CP28":
            require(last["probe_mode"] == 5 and 'id="ab"' in html and "Qt와 DiPO" in html, "Missing panel summary")
            require("SendInput" not in html and "QQuickItem::x()" in html and "NotifyTouchEvent" in html,
                    "Incorrect CP28 dependencies")
            for keys in (("down_n", "move_n", "release_n", "cancel_n"), ("contacts", "forwarded"), ("zero_n", "nonzero_n")):
                cells = "".join("<td>" + " / ".join(str(last[p + key]) for key in keys) + "</td>"
                                 for p in ("qt_", "panel_"))
                require(cells in html, "Missing Qt/DiPO comparison " + keys[0])
            require(f'전달 판단에서 제외한 Qt 누름 알림 {last["panel_withheld"]}회' in html, "Missing withheld count")
        elif last["probe_mode"] == 5:
            require(fmt in ("CP26", "CP27") and 'id="ab"' in html and "10초 A/B 시험" in html, "Missing A/B summary")
            require("SendInput 미시도" not in html and "One visit" not in html and 'id="visit"' not in html,
                    "Legacy probe status leaked into the A/B comparison")
            pairs = [("sent", "up"), ("down_n", "move_n", "release_n", "cancel_n"),
                     ("contacts", "forwarded"), ("zero_n", "nonzero_n")]
            if fmt == "CP26":
                pairs.append(("hover_sent", "hover_seen"))
            else:
                require("사전 이동 없이 누름부터" in html and "누르기 전 이동" not in html,
                        "Incorrect direct SendInput explanation")
            for keys in pairs:
                cells = "".join("<td>" + " / ".join(str(last[p + key]) for key in keys) + "</td>"
                                for p in ("qt_", "ce_"))
                require(cells in html, "Missing A/B comparison " + keys[0])
            require(f'<td>{last["qt_accepted"]}건</td><td>{last["ce_accepted"]}건</td>' in html,
                    "Missing A/B API return totals")
        elif last["probe_mode"] == 4:
            require(fmt == "CP25" and 'id="visit"' in html and "24초 통합 진단 · One visit" in html,
                    "Missing One visit summary")
            require(all(label in html for label in ("왼쪽 1회", "오른쪽 1회", "위쪽 1회", "왼쪽 짧게 2회")),
                    "Missing gesture cues")
            require("SendInput 미시도 · 호출 0회" in html and not (last["probe_expected"] or last["probe_attempts"]),
                    "One visit must not request input")
            require(f'0은 {last["route_zero_n"]}회, 0 이외는 {last["route_nonzero_n"]}회' in html,
                    "DiPO return counts")
            require(f'동기화 종료 표식 확인 {total("after_sync_n"):,}장 / 시작 표식 확인 {total("sync_n"):,}장' in html,
                    "Qt timing coverage")
            if total("swap_long"):
                details = sum(min(3, row["swap_long"]) for row in valid)
                require(f'상세 기록 {details}건 · 나머지 {total("swap_long") - details}건' in html, "Ranked gap totals")
                for row in valid:
                    for rank in range(1, min(3, row["swap_long"]) + 1):
                        prefix = "gap" if rank == 1 else f"gap{rank}"
                        sync = row["gap_sync_ms"] if rank == 1 else row[prefix + "_sync_age"] - 1
                        draw = row["gap_draw_ms"] if rank == 1 else row[prefix + "_draw_age"] - 1
                        after = row[prefix + "_after_age"] - 1
                        split = f'{sync - after}ms / {after - draw}ms' if after >= 0 else "—"
                        require(f'<td>{split}</td><td>{draw}ms</td>' in html, "Ranked gap timing")
        else:
            require("수동 기준" in html, "Manual probe")
        if fmt == "CP21" and last["probe_reason"] == 2 and last["probe_mode"] == 2:
            require("SendInput 미시도" in html and "해상도와 창 소유권을 검사하지 않았습니다" in html,
                    "Legacy preflight must not imply rejection or a geometry mismatch")
        if "coord_flags" in last:
            require('id="coordinates"' in html and 'id="verdict"' in html and
                    '아이폰 수신 여부는 미확인' in html, "CP24 coordinate diagnosis")
            if last["probe_mode"] == 2:
                require("추가 좌표 진단을 실행하지 않습니다" in html, "Auto should not infer coordinate observations")
            else:
                pairs = ("null", "own", "child", "gui", "other", "unknown")
                raw, mapped = [sum(last[prefix + k] for k in pairs) for prefix in ("raw_", "mapped_")]
                require(f'원래 좌표 · {raw}/21점 조회' in html and
                        f'화면 좌표로 변환 후 · {mapped}/21점 조회' in html, "CP24 path denominators")
                if last["coord_flags"] & 256:
                    require(f'왕복 변환 {last["coord_round_trips"]}/{mapped}점 일치' in html, "Round trips")
                require(("첫 지도 누름" in html) == (last["probe_mode"] in (1, 4)), "Manual point only")
        if "live_mask" in last:
            require('id="display"' in html and "연결 전후 화면과 창 비교" in html, "Display comparison")
            if last["live_target_flags"] & 16:
                require(f'{last["live_path_matches"]}/21점 일치' in html, "Path match count")
            if last["live_mask"] & 64:
                require(f'{last["live_metrics_w"]} × {last["live_metrics_h"]}' in html, "Live metrics")
            if last["live_mask"] & 256:
                x, y = last["live_window_x_bias"] - 32768, last["live_window_y_bias"] - 32768
                require(f'{last["live_window_w"]} × {last["live_window_h"]} · ({x}, {y})' in html, "Window origin")
        if "probe_attempts" in last:
            require("자동 입력 사전 검사" in html and "GetCurrentThreadId" in html and
                    "QThread::currentThreadId" in html and "QWindow::winId" in html, "CP22 dependencies")
            if last["probe_mode"] == 2:
                attempts = last["probe_attempts"]
                if not attempts:
                    require("SendInput 미시도" in html, "Missing blocked input status")
                else:
                    require(f"전체 시도 {attempts}회" in html and
                            f'거절 {last["probe_rejected"]}회' in html, "CP22 attempt counters")
                    if last["probe_up_attempts"] == 2:
                        require("해제(UP) 재시도" in html, "Missing release retry")
    for label, prefix, field in stages:
        count, ms = total(field), total(prefix + "_ms")
        avg = f"{ms / count:.1f}ms" if count else "—"
        elapsed = f"{ms:,}ms" if count else "—"
        require(f'<th scope="row">{label}</th><td>{count:,}회</td><td>{elapsed}</td><td>{avg}</td>' in html,
                fmt + " timing " + prefix)


@lru_cache(maxsize=1)
def baseline_formats(program):
    # Earlier pinned baselines (.28 and .29) cannot decode all later formats.
    help_text = subprocess.run([sys.executable, "-X", "utf8", "-B", str(program), "--help"],
                               check=True, capture_output=True).stdout
    return {fmt for fmt in FORMATS if fmt.encode() in b"".join(help_text.split())}


def compare(baseline, *, scenario=None, historical=None):
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        if historical:
            original = json.loads(historical.read_bytes())
            if original["meta"]["version"] == "0.1.29":
                # Preserve the prototype's values when checking its older column name.
                for row in original["rows"]:
                    if "qt_reserved" in row:
                        require("qt_ctors" not in row and row["qt_reserved"] == (0 if row["fps"] >= 0 else -1),
                                "Invalid prototype constructor slot")
                        row["qt_ctors"] = row.pop("qt_reserved")
            codes = list(restored_codes(original))
            text = work / "pages.txt"
            text.write_text("\n".join(reversed(codes)), encoding="utf-8")
            files = [text]
        else:
            files = sorted((scenario / "pages").glob("*.png"), reverse=True)
            require(files, f"Run the ARM {scenario.name} scenario first")
        pages = Pages()
        for source in files:
            for code in read_file(source):
                pages.add(code)
        meta, rows = pages.unpack()  # checks wire CRC, masks and semantic ranges
        digits = 3 if "update_n" in FORMATS[pages.fmt] else 2
        require(list(restored_codes(dict(meta=meta, rows=rows))) ==
                [f"{pages.fmt}:{pages.key}:{i:0{digits}}:{pages.total:0{digits}}:" +
                 base64.b32encode(pages.parts[i]).decode().rstrip("=") for i in range(1, pages.total + 1)],
                "Page contents or ordering changed")
        if historical:
            require(original == dict(meta=meta, rows=rows), "Historical values changed")
        else:
            compare_slot(scenario, pages.fmt, meta, rows)
        if scenario and scenario.name == "recordmixed14":
            require(pages.fmt == "CP14" and len(rows) == 121 and
                    any(r["swaps"] > r["packed"] + r["direct"] > 0 for r in rows), "Missing mixed CP14")
        # CP31 is new. For any format predating the baseline, compare byte
        # for byte in addition to the ARM slot and independent encoder above.
        programs = [("candidate", HERE / "analyzer.py")]
        if pages.fmt != "CP31" and (pages.fmt not in ("CP29", "CP30") or pages.fmt in baseline_formats(baseline)):
            programs.append(("baseline", baseline))
        outputs = []
        for name, program in programs:
            dest = work / name
            subprocess.run([sys.executable, "-B", str(program), "--out", str(dest), *map(str, files)],
                           check=True, capture_output=True)
            folder = dest / ("CarPlay-" + pages.key)
            require((folder / "report.html").stat().st_size > 0, "Missing report")
            outputs.append([(folder / path).read_bytes() for path in ("record.json", "samples.csv", "report.html")])
        if len(outputs) == 2:
            require(outputs[0] == outputs[1], "CSV, JSON or HTML changed")
        if "egl_direct" in FORMATS[pages.fmt]:
            folder = work / "candidate" / ("CarPlay-" + pages.key)
            with (folder / "samples.csv").open(encoding="utf-8-sig", newline="") as csvfile:
                samples = list(csv.DictReader(csvfile))
            require(len(samples) == len(rows), "EGL CSV row count")
            for sample, row in zip(samples, rows):
                require(all(sample[key] == (str(value) if value >= 0 else "") for key, value in row.items()),
                        "EGL CSV fields")
            html = (folder / "report.html").read_text(encoding="utf-8")
            valid = [r for r in rows if r["fps"] >= 0]
            if valid:
                shared = sum(r["egl_shared"] for r in valid)
                direct = sum(r["egl_direct"] for r in valid)
                require(f'EGL_SHARED {shared:,}장 · EGL_DIRECT {direct:,}장' in html, "EGL counts")
                require(("EGL 사용 확인" in html) == bool(shared + direct), "EGL usage")
                if pages.fmt != "CP16":
                    total = sum(r["swaps"] for r in valid)
                    share = f"{100 * direct / total:.1f}%" if total else "—"
                    require(f"EGL_DIRECT {direct:,}장 / 전체 {total:,}장 ({share})" in html, "DIRECT share")
                    if scenario and scenario.name in ("recordrecover17", "recordrecover18", "recordrecover19", "recordrecover20"):
                        require("제로 카피 검증 · 통과" in html and direct == total == 2790, "DIRECT fixture")
                if "egl_cached" in FORMATS[pages.fmt]:
                    compare_timings(html, valid, pages.fmt)
            else:
                require("EGL 사용 여부를 확인할 유효 구간이 없습니다." in html, "EGL gaps")
        require(json.loads(outputs[0][0]) == dict(meta=meta, rows=rows), "Decoded values changed")
        print("PASS", scenario.name if scenario else "historical", pages.fmt,
              len(rows), "rows", pages.total, "pages, CRC, JSON, CSV and HTML")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="Trusted baseline tools/fps directory or analyzer.py")
    parser.add_argument("--record", type=Path, action="append", default=[], help="Historical numeric JSON to verify")
    parser.add_argument("--root", type=Path, default=os.environ.get("SENSUS_TEST_ROOT", ROOT / "build/test"))
    args = parser.parse_args()
    program = args.baseline / "analyzer.py" if args.baseline.is_dir() else args.baseline
    require(program.is_file() and not program.samefile(HERE / "analyzer.py"), "Provide a distinct baseline analyzer")
    for name in ("recordrecover", "recordrecover13", "recordrecover14", "recording", "recordpartial", "recordmixed14"):
        compare(program.resolve(), scenario=args.root / name)
    for name in ("recordrecover16", "recordrecover17", "recordrecover18", "recordrecover19", "recordrecover20"):
        if (args.root / name).is_dir():
            compare(program.resolve(), scenario=args.root / name)
    for route in sorted(args.root.glob("route_*/pages")):
        compare(program.resolve(), scenario=route.parent)
    backups = [args.root / f"recordrecover{v}/pages" for v in range(21, 32)]
    for probe in sorted(args.root.glob("probe_*/pages")) + backups:
        if any(probe.glob("*.png")):
            compare(program.resolve(), scenario=probe.parent)
    for record in args.record:
        compare(program.resolve(), historical=record)


if __name__ == "__main__":
    main()
