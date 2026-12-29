"""Decode v1 diagnostic pages from fps_test.c."""
import base64
import binascii
import csv
import json
from pathlib import Path
import re
import struct
import zlib

from fps_schema import (AB_FORMATS, AB_STATUS, BEFORE_FIELDS, BOTTLENECK_FIELDS, BUFFER_RESULTS,
                        COORD_FIELDS, CP17_FLAGS, CP30_RESERVED, DISPLAY_SOURCES,
                        EGL_FLAGS, EGL_POOLS, EGL_REASONS, EGL_STATES, FORMATS, GAP_FIELDS, HIT_KINDS, LIVE_FIELDS,
                        LOCAL_RESERVED, LOCAL_STATUS, MANUAL_FIELDS, MAPPED_FIELDS, NAVER_FORMATS, NAVER_STATUS, PANEL_STATUS,
                        PROBE_CAPS, PROBE_COUNTERS, PROBE_DETAIL_FIELDS, PROBE_FIELDS,
                        PROBE_REASONS, PROBE_STATES, PROFILE_FIELDS, QT_CTOR_PRIORITY, RAW_FIELDS, REASONS, ROUNDS, SOURCES,
                        ROUTE_COUNTS, START_FIELDS, STOPS, UPDATE_FIELDS, VERSIONS, VISIT_COUNTS, VISIT_DIRS,
                        VISIT_FIELDS, VISIT_PHASE_MS, VISIT_PHASES, visit_counts)
from report import render

HEADER = struct.Struct("<4s4BIhhI")
CHUNK = 370
# CP16 onward allow four bytes for span, three for deltas in [-1000001, 1000001].
MAX_BYTES = {fmt: HEADER.size + 121 * (len(fields) // 8 + 4 +
                                      (len(fields) - 1) * (3 if "egl_shared" in fields else 4))
             for fmt, fields in FORMATS.items()}
PREFIXES = tuple(fmt + ":" for fmt in VERSIONS)
PAGE = re.compile(r"(" + "|".join(FORMATS) + r"):([A-F0-9]{8}):([0-9]{2,3}):([0-9]{2,3}):([A-Z2-7]{2,592})")


def require(condition, message="지원되지 않거나 손상된 측정 데이터입니다."):
    if not condition:
        raise ValueError(message)


def parse_page(text):
    m = PAGE.fullmatch(text.strip())
    require(m, "CarPlay Full의 " + ", ".join(FORMATS) + " QR 코드를 선택하세요.")
    fmt, key, number, total, code = m.groups()
    require(len(number) == len(total) == (3 if "update_n" in FORMATS[fmt] else 2))
    number, total = int(number), int(total)
    require(1 <= number <= total <= (MAX_BYTES[fmt] + CHUNK - 1) // CHUNK)
    try:
        data = base64.b32decode(code + "=" * (-len(code) % 8))
    except binascii.Error as exc:
        raise ValueError("QR 문자가 손상되었습니다.") from exc
    require(base64.b32encode(data).decode().rstrip("=") == code)
    require(0 < len(data) <= CHUNK and (number == total or len(data) == CHUNK))
    require((number - 1) * CHUNK + len(data) <= MAX_BYTES[fmt])
    return fmt, key, number, total, data


def read_group(data, pos, last, first, width):
    """A mask is immediately followed by its deltas, before the next mask."""
    require(pos + width <= len(data))
    mask = int.from_bytes(data[pos:pos+width], "little")
    pos += width
    for bit in range(width * 8):
        if not mask & (1 << bit):
            continue
        value = 0
        for shift in range(0, 28, 7):
            require(pos < len(data))
            byte = data[pos]
            pos += 1
            value |= (byte & 127) << shift
            if not byte & 128:
                require(byte != 0)  # no unchanged fields or overlong encodings
                break
        else:
            raise ValueError("기록값이 올바른 범위를 벗어났습니다.")
        last[first + bit] += (value >> 1) ^ -(value & 1)
    return pos


def validate_profile(row):
    """Check CP20 identities without equating request and presentation windows."""
    require(all(row[k] >= 0 for k in PROFILE_FIELDS + GAP_FIELDS))
    require(row["profile"] <= 3 and row["qt_flags"] <= 7)
    require(sum(row["retry_" + key] for key in SOURCES) == row["update_retry"])
    require(sum(row["first_" + key] for key in SOURCES) + row["update_retry"] == row["update_n"])
    require(row["retry_early"] <= row["update_retry"])
    require(row["sync_gt40"] <= row["sync_gt16"] <= row["sync_n"])
    require(sum(row[key + "_wait_n"] for key in SOURCES) <= row["waits"])
    for key in SOURCES:
        require(row[key + "_wait_ms"] <= 999 * row[key + "_wait_n"])

    require(0 <= row["swap_long"] <= row["swaps"])
    if not row["swap_long"]:
        require(all(row[k] == 0 for k in GAP_FIELDS))
        return
    flags = row["gap_flags"]
    require(row["gap_ms"] == row["max_swap_ms"] > 100 and flags <= 31 and row["gap_source"] <= 3)
    # Event times are ages measured backwards from the closing swap.
    draw, request = row["gap_draw_ms"], row["gap_request_ms"]
    require(draw >= row["gap_submit_ms"])
    if flags & 1:
        require(row["gap_received_ms"] >= row["gap_decoded_ms"] >= row["gap_buf_ms"] >= draw)
    else:
        require(not (row["gap_received_ms"] or row["gap_decoded_ms"] or row["gap_buf_ms"]))
    if flags & 2:
        require(request >= draw)
    else:
        require(not (flags & 12 or row["gap_source"] or row["gap_request_ms"] or row["gap_retries"]))
    require(request >= row["gap_sync_ms"] >= draw if flags & 4 else not row["gap_sync_ms"])
    require(flags & 16 or not row["gap_beat_ms"])
    require(request >= row["gap_retry_ms"] >= draw if row["gap_retries"] else not row["gap_retry_ms"])


def validate_display(row, fields):
    """CP23 reports availability and valid measurements separately."""
    values = [row[k] for k in fields]
    mask = values[0]
    flags, matches, elapsed = values[21:]
    require(0 <= mask < 4096 and all(0 <= v <= 65535 for v in values[1:21]))
    pos = 1
    for i, source in enumerate(DISPLAY_SOURCES):
        end = pos + (2 if source in ("metrics", "gdi") else 4)
        if mask & (64 << i):
            require(mask & (1 << i) and min(values[end-2:end]) > 0)
        else:
            require(not any(values[pos:end]))
        pos = end
    if fields == BEFORE_FIELDS:
        require(not (flags or matches or elapsed))
    require(0 <= flags < 64 and 0 <= matches <= 21 and elapsed >= 0)
    require(not flags & 2 or flags & 1)
    require(not flags & 8 or flags & 4)
    require(not matches or flags & 16)
    require(bool(flags & 32) == (matches == 21))


def validate_coordinates(row):
    """Validate CP24 path histograms and the two one-time observations."""
    if row["probe_mode"] == 2:
        # Auto retains CP23's live lookup but never runs the extended diagnostic.
        require(not any(row[k] for k in COORD_FIELDS))
        return
    require(all(row[k] >= 0 for k in COORD_FIELDS))
    flags = row["coord_flags"]
    require(flags <= 511)
    w, h = row["client_w"], row["client_h"]
    x, y = row["coord_origin_x_bias"], row["coord_origin_y_bias"]
    require((flags & 1 and 1 <= w <= 65535 and 1 <= h <= 65535) if flags & 16 else not (w or h))
    require((flags & 2 and max(x, y) <= 65535) if flags & 32 else not (x or y))

    raw = sum(row[k] for k in RAW_FIELDS)
    mapped = sum(row[k] for k in MAPPED_FIELDS)
    require(bool(flags & 64) == bool(row["live_target_flags"] & 16))
    require(raw == (21 if flags & 64 else 0) and row["raw_own"] == row["live_path_matches"])
    require(mapped <= raw and (not mapped or flags & 2))
    require(bool(flags & 128) == (mapped == 21))
    require(bool(flags & 256) == bool(mapped and flags & 4))
    require(row["coord_round_trips"] <= (mapped if flags & 256 else 0))

    def check_kind(kind):
        require(0 <= kind <= len(HIT_KINDS))
        require(not kind or row["probe_apis"] & 8)
        require(kind not in (3, 4) or flags & 8)
        require(kind not in (4, 5) or row["probe_apis"] & 16)

    for fields in (RAW_FIELDS, MAPPED_FIELDS):
        for kind, key in enumerate(fields, 1):
            if row[key]:
                check_kind(kind)
    for fields in (START_FIELDS, MANUAL_FIELDS):
        point, original, converted = (row[k] for k in fields)
        check_kind(original)
        check_kind(converted)
        require(point in (0, 1, 3, 7, 15))
        require(not point & 2 or flags & 2)
        require(not point & 4 or flags & 4)
        require(not original or point & 1)
        require(bool(converted) == bool(original and point & 2))
    require(not row["manual_flags"] or (row["probe_mode"] in (1, 4) and row["probe_down_n"]))


def validate_visit(row):
    """Check CP25 event-time bins and the order of markers from the same swap."""
    require(all(row[k] >= 0 for k in VISIT_FIELDS))
    require(all(row[k] <= 65535 for k in VISIT_COUNTS))
    require(all(row[k] <= 31 for k in VISIT_DIRS))
    counts = [visit_counts(row[key]) for key in VISIT_COUNTS]
    for i, key in enumerate(("probe_down_n", "probe_release_n", "probe_contacts", "probe_forwarded")):
        bins = [stage[i] for stage in counts]
        require(sum(bins) <= row[key] and (15 in bins or sum(bins) == row[key]))
    for stage, key in zip(counts, VISIT_DIRS):
        require(not row[key] or stage[0] > 0)
    require(sum(row[k] for k in ROUTE_COUNTS) == row["probe_forwarded"])

    n = row["after_sync_n"]
    require(n <= row["sync_n"])
    for prefix in ("sync_body", "post_sync"):
        total, peak = row[prefix + "_ms"], row[prefix + "_max_ms"]
        require(peak <= total <= n * peak and peak <= row["render_max_ms"])
    require(row["sync_body_ms"] + row["post_sync_ms"] <= row["render_ms"])

    # Legacy ages have presence flags. CP25 stores age + 1 (0 means missing).
    if row["gap_after_age"]:
        require(row["gap_flags"] & 4 and row["gap_draw_ms"] <= row["gap_after_age"] - 1 <= row["gap_sync_ms"])
    longest = row["gap_ms"]
    for rank in (2, 3):
        length, end, inputs, sync, after, draw = (
            row[f"gap{rank}_{name}"] for name in ("ms", "end_ms", "inputs", "sync_age", "after_age", "draw_age"))
        if row["swap_long"] < rank:
            require(not (length or end or inputs or sync or after or draw))
            continue
        require(100 < length <= longest and end >= length and draw > 0)
        require(not sync or sync >= draw)
        require(not after or sync >= after >= draw)
        longest = length


def validate_visit_transition(prev, row):
    # Packed integers can increase while an individual counter decreases.
    for key in VISIT_COUNTS:
        require(all(a <= b for a, b in zip(visit_counts(prev[key]), visit_counts(row[key]))))
    require(all(prev[k] & row[k] == prev[k] for k in VISIT_DIRS))
    require(all(prev[k] <= row[k] for k in ROUTE_COUNTS))


def validate_qt_ctors(row):
    """Selection follows discovery even if another required function is absent."""
    packed = row["qt_ctors"]
    if not packed:  # Prototype CP29 only recorded the aggregate bit.
        return
    require(512 <= packed < 1024)
    found = packed & 63
    choice = (packed >> 6) & 7
    require(bool(found) == bool(row["qt_api_mask"] & 32))
    require(not found or row["qt_api_mask"] & 2)  # Qt5Gui.dll
    require(choice == next((i for i in QT_CTOR_PRIORITY if found & (1 << (i - 1))), 0))


def validate_local(row):
    """CP29 widget receipts are independent of the map and global Qt counters."""
    status, sent, up = row["local_status"], row["local_sent"], row["local_up"]
    down, move, release, cancel = (row[f"local_{k}_n"] for k in ("down", "move", "release", "cancel"))
    require(status in LOCAL_STATUS and not any(row[k] for k in LOCAL_RESERVED))
    require(sent <= 21 and release == up and release + cancel <= down <= 1)
    require(move <= 20 * down and row["local_delta_px"] == 12 * move)
    require(down + move <= sent and row["local_accepted"] == down + move + release)
    if status == 3:
        require((sent, down, move, release, cancel) == (21, 1, 20, 1, 0))


def validate_diagnostics(row):
    """CP31 counters are cumulative and independent of mouse_event requests."""
    flags = row["diag_flags"]
    require(row["cp31_marker"] == 4096 and flags <= 8191)
    require(flags & 1 or not (row["win_down_n"] or row["win_move_n"] or row["win_up_n"] or row["win_cancel_n"]))
    require(row["read_attempts"] == row["read_ok"] + row["read_fail"] + row["read_busy"])
    require(not row["read_attempts"] or flags & 2)
    require(not flags & 4096 or row["read_ok"])
    samples, changes = row["cursor_samples"], row["cursor_changes"]
    require(samples <= 23 and changes <= max(0, samples - 1))
    require(not samples or flags & 4)
    require(not flags & (16 | 32) or samples)
    require(not flags & 512 or (flags & 48 == 48 and changes))
    samples, downs = row["key_samples"], row["key_downs"]
    require(downs <= samples <= 23)
    require(not samples or flags & 8)
    require(not flags & (1024 | 2048) or samples)
    require(not flags & 64 or flags & 1024)
    require(not flags & 256 or flags & 2048)
    require(bool(flags & (64 | 128 | 256)) == bool(downs))


def validate_naver(row, fmt):
    """CP30 and CP31 have a common request record with no acknowledgement."""
    if fmt == "CP31":
        validate_diagnostics(row)
    else:
        require(all(row[k] == (2048 if k == "cp30_marker" else 0) for k in CP30_RESERVED))
    status, sent, up = row["naver_status"], row["naver_sent"], row["naver_up"]
    available, down = row["naver_mouse_event"], row["naver_down_requested"]
    start, end = row["naver_start_ms"], row["naver_end_ms"]
    require(status in NAVER_STATUS and available <= 1 and sent <= 21)
    require(down == int(sent > 0) and up <= down <= available)
    require(row["naver_delta_px"] == max(0, sent - 1) * 12)
    require(row["naver_zero_n"] + row["naver_nonzero_n"] == row["naver_forwarded"])
    require(3000 <= start <= 3150 if sent else start == 0)
    require(not end or end >= start)
    if status == 0:
        require(available and not (sent or end))
    elif status == 2:
        require(sent and not (up or end))
    elif status == 3:
        require(sent == 21 and up)
    elif status == 4:
        require(not available)
    else:
        require(up == down)


def validate_ab(row, fmt):
    """Distinguish dispatch counts from local observations and forwarding calls."""
    require(not any(row[k] for k in START_FIELDS + MANUAL_FIELDS + ["probe_start_ms", "probe_end_ms"]))
    require(all(row[k] >= 0 for k in FORMATS[fmt][248:]))
    if fmt in NAVER_FORMATS:
        validate_naver(row, fmt)
        return
    for p in AB_FORMATS[fmt]:
        sent, up, accepted = row[p + "sent"], row[p + "up"], row[p + "accepted"]
        start, end = row[p + "start_ms"], row[p + "end_ms"]
        status = row[p + "status"]
        require(not end or start <= end)
        if p == "local_":
            validate_local(row)
            continue
        require(row[p + "zero_n"] + row[p + "nonzero_n"] == row[p + "forwarded"])
        if p == "panel_":
            require(status in PANEL_STATUS and not (sent or up or accepted))
            flags = row["panel_flags"]
            require(flags <= 255 and (not flags & 128 or flags & 64))
            require(row["panel_withheld"] == row["panel_down_n"])
            continue
        if fmt in ("CP28", "CP29"):
            marker = 1536 if fmt == "CP29" else 512
            require(marker <= row["qt_api_mask"] < marker + 512)
            if fmt == "CP29":
                validate_qt_ctors(row)
            else:
                require(not row["qt_reserved"])
            hover = 0
        else:
            hover, seen = row[p + "hover_sent"], row[p + "hover_seen"]
            require(seen <= hover <= (0 if p == "qt_" else 2))
            require(p == "qt_" or fmt != "CP26" or not sent or seen == 2)
        if fmt != "CP26":
            require(hover == 0 and status not in (1, 6))
        require(status < len(AB_STATUS) and (p == "qt_" or status != 10))
        require(sent <= 21 and up <= 1 and (not up or sent))
        require(status != 3 or (sent == 21 and up == 1))
        require(accepted <= sent + up + hover)


def validate_ab_transition(prev, row, fmt):
    # A failed release can supersede the reason the drag stopped.
    if fmt == "CP31":
        require(row["diag_flags"] & prev["diag_flags"] == prev["diag_flags"])
        require(not (row["diag_flags"] ^ prev["diag_flags"]) & (1 | 4 | 8))
    if fmt in NAVER_FORMATS:
        require(row["naver_mouse_event"] == prev["naver_mouse_event"])
    if fmt in ("CP28", "CP29"):
        require(row["qt_api_mask"] == prev["qt_api_mask"])
    if fmt == "CP29":
        require(row["qt_ctors"] == prev["qt_ctors"])
    if fmt == "CP28":
        require(row["panel_flags"] & prev["panel_flags"] == prev["panel_flags"])
    for p in AB_FORMATS[fmt]:
        old, new = prev[p + "status"], row[p + "status"]
        require(new >= old if old < 3 else new in (old, 9))
    fields = FORMATS[fmt][248:]
    require(all(prev[k] <= row[k] for k in fields if not k.endswith("_status")))


def validate_probe(row, fmt):
    """The probe has its own cumulative counters, independent of Qt per-window rates."""
    require(all(row[k] >= 0 for k in PROBE_FIELDS))
    if fmt in AB_FORMATS:
        require(row["probe_mode"] == 5)
        validate_ab(row, fmt)
    elif fmt == "CP25":
        require(row["probe_mode"] == 4 and row["probe_state"] in (2, 3, 4, 6))
        validate_visit(row)
    else:
        require(row["probe_mode"] in (1, 2) or
                (fmt in ("CP23", "CP24") and row["probe_mode"] == 3 and row["probe_state"] in (3, 4, 6)))
    require(1 <= row["probe_state"] < len(PROBE_STATES))
    require(row["probe_reason"] < len(PROBE_REASONS) and row["probe_caps"] < 1 << len(PROBE_CAPS))
    require(row["probe_sent"] <= 32 and row["probe_up"] <= 1 and row["probe_active"] <= 1)
    if row["probe_mode"] != 2:
        require(not (row["probe_expected"] or row["probe_sent"] or row["probe_up"]))
    else:
        require(row["probe_expected"] == 22)
    if "probe_attempts" in row:
        limits = (1023, 1023, 3, 65535, 65535, 23, 2, 3)
        require(all(0 <= row[k] <= limit for k, limit in zip(PROBE_DETAIL_FIELDS, limits)))
        attempts, ups, rejected = (row[k] for k in PROBE_DETAIL_FIELDS[5:])
        sent, up = row["probe_sent"], row["probe_up"]
        require(attempts == sent + rejected and (row["probe_mode"] == 2 or attempts == 0))
        require(up <= ups <= attempts and attempts - ups <= 21)
        require(not ups or sent > up)
        # Only UP can be retried. A failed DOWN or MOVE ends the drag.
        require(0 <= rejected - (ups - up) <= 1)
    if "live_mask" in row:
        validate_display(row, BEFORE_FIELDS)
        validate_display(row, LIVE_FIELDS)
    if "coord_flags" in row:
        validate_coordinates(row)


def validate_row(row, fmt):
    span = row["span_ms"]
    require(1 <= span <= 3600000)
    if span > 2500:
        require(all(v == -1 for k, v in row.items() if k != "span_ms"))
        return
    require(all(-1 <= v <= 1000000 for v in row.values()))
    require(row["fps"] >= 0 and 0 <= row["swaps"] <= 1000)
    require(0 <= row["reason"] < (9 if fmt == "CP12" else len(REASONS)))
    if fmt == "CP12":
        return
    require(row["cpu_state"] <= 1 and row["unpack_rows"] <= 1)
    require(row["wide_direct"] <= row["direct"] and row["bulk"] <= row["packed"])
    if fmt == "CP13":
        return
    require(row["buffer_result"] < len(BUFFER_RESULTS))
    require(row["trial_round"] < len(ROUNDS) and row["trial_stop"] < len(STOPS))
    require(row["trial_before"] <= 1)
    if "egl_shared" in row:
        counts = [row[k] for k in ("direct", "packed", "egl_shared", "egl_direct")]
        require(min(counts) >= 0 and sum(counts) == row["swaps"], "EGL 및 기존 GL의 교환 장수 합계가 맞지 않습니다.")
        require(0 <= row["egl_state"] < len(EGL_STATES) and 0 <= row["egl_reason"] < len(EGL_REASONS))
        flags = EGL_FLAGS if fmt == "CP16" else CP17_FLAGS
        require(0 <= row["egl_pool"] < len(EGL_POOLS) and 0 <= row["egl_flags"] < 1 << len(flags))
        require(min(row["egl_pre_shared"], row["egl_pre_direct"]) >= 0)
    if "egl_cached" in row:
        require(all(row[key] >= 0 for key in BOTTLENECK_FIELDS) and row["egl_cached"] <= 32)
        for key in ("egl_create", "egl_destroy", "finish", "touch_queue", "touch_wait"):
            n, total = row[key + "_n"], row[key + "_ms"]
            require(n or total == 0)
            if key + "_max_ms" in row:
                peak = row[key + "_max_ms"]
                require(peak <= total <= n * peak)
    if "update_n" in row:
        require(all(row[key] >= 0 for key in UPDATE_FIELDS))
        require(row["touch_held"] <= row["update_held"])
        require(row["touch_retry"] <= row["update_retry"] <= row["update_n"])
        require(row["touch_sync_n"] <= row["sync_n"] <= row["swaps"])
        for key in ("update", "sync", "render"):
            n = row["update_n"] if key == "update" else row["sync_n"]
            total, peak = row[key + "_ms"], row[key + "_max_ms"]
            require(peak <= total <= n * peak)
            if key != "update":
                require(row["touch_" + key + "_ms"] <= min(total, row["touch_sync_n"] * peak))
    if "profile" in row:
        validate_profile(row)
    if "probe_mode" in row:
        validate_probe(row, fmt)
    if row["trial_stop"] <= 0:
        require(row["trial_before"] != 1 and row["stop_ms"] == -1)
    if row["trial_stop"] not in (3, 5):
        require(row["watch_up"] == -1)
    if row["all_copies"] >= 0:
        require(row["overlap_copies"] <= row["all_copies"])
    for count, totals in (("all_copies", ("all_copy_ms",)), ("fast_n", ("fast_total_ms",)),
                          ("large_n", ("large_total_ms",)), ("trial_row_n", ("trial_row_cp", "trial_row_up")),
                          ("trial_direct_n", ("trial_direct_up",)), ("trial_bulk_n", ("trial_bulk_cp", "trial_bulk_up"))):
        if row[count] == 0:
            require(all(row[key] <= 0 for key in totals))


class Pages:
    def __init__(self):
        self.fmt, self.key, self.total, self.parts = "", "", 0, {}

    @property
    def missing(self):
        return [k for k in range(1, self.total + 1) if k not in self.parts]

    def add(self, text):
        self.add_page(*parse_page(text))

    def add_page(self, fmt, key, n, total, data):
        require(not self.key or (self.fmt, self.key, self.total) == (fmt, key, total),
                "다른 테스트의 QR입니다. 한 번에 한 세션만 선택하세요.")
        require(self.parts.get(n, data) == data, f"{n}번 페이지가 서로 다릅니다. 초기화하고 다시 읽으세요.")
        self.fmt, self.key, self.total = fmt, key, total
        self.parts[n] = data

    def unpack(self):
        require(self.total, "읽은 QR이 없습니다.")
        require(not self.missing, "누락된 페이지 " + ", ".join(map(str, self.missing)))
        data = b"".join(self.parts[i] for i in range(1, self.total + 1))
        require(HEADER.size <= len(data) <= MAX_BYTES[self.fmt])
        require(f"{zlib.crc32(data):08X}" == self.key, "검사값이 일치하지 않습니다. 초기화 후 다시 읽으세요.")
        signature, version, flags, seconds, n, intervals, p95, p99, seq = HEADER.unpack_from(data)
        require(signature == self.fmt.encode("ascii") and version == 1 and not flags & ~3)
        seconds_allowed = ((VISIT_PHASE_MS * len(VISIT_PHASES) // 1000,) if self.fmt == "CP25" else
                           (10,) if "probe_mode" in FORMATS[self.fmt] else (30, 60, 120))
        require(seconds in seconds_allowed and 1 <= n <= 121)
        require((intervals == 0 and p95 == p99 == -1) or (intervals > 0 and 0 <= p95 <= p99 <= 2501))

        fields = FORMATS[self.fmt]
        before_start = profile = last_probe = None
        pos, end, last, rows = HEADER.size, 0, [0] * len(fields), []
        for _ in range(n):
            for start, width in ((0, 4), (32, 2), (48, 3), (72, 1), (80, 2), (96, 2),
                                 (112, 3), (136, 2), (152, 2), (168, 1), (176, 3), (200, 3), (224, 3), (248, 4)):
                if start == len(fields):
                    break
                pos = read_group(data, pos, last, start, width)
            row = dict(zip(fields, last))
            validate_row(row, self.fmt)
            if "egl_shared" in row and row["fps"] >= 0:
                snapshot = (row["egl_pre_shared"], row["egl_pre_direct"])
                require(before_start is None or before_start == snapshot, "측정 시작 전 EGL 누적값이 바뀌었습니다.")
                before_start = snapshot
                if "profile" in row:
                    require(profile is None or profile == row["profile"], "기록 중 터치 시험 조건이 바뀌었습니다.")
                    profile = row["profile"]
                if "probe_mode" in row:
                    if last_probe is not None:
                        require(row["probe_mode"] == last_probe["probe_mode"], "기록 중 터치 시험 방식이 바뀌었습니다.")
                        require(all(row[k] >= last_probe[k] for k in PROBE_COUNTERS if k in row),
                                "터치 시험의 누적 횟수가 감소했습니다.")
                        if "live_mask" in row:
                            require(all(row[k] == last_probe[k] for k in BEFORE_FIELDS),
                                    "연결 전에 기록한 화면 정보가 바뀌었습니다.")
                            require(row["live_ms"] >= last_probe["live_ms"], "연결 후 조회 시각이 역행했습니다.")
                        if self.fmt == "CP25":
                            validate_visit_transition(last_probe, row)
                        elif self.fmt in AB_FORMATS:
                            validate_ab_transition(last_probe, row, self.fmt)
                        if "coord_flags" in row:
                            fixed = COORD_FIELDS[:21] if row["probe_mode"] in (1, 5) else START_FIELDS
                            require(all(row[k] == last_probe[k] for k in fixed),
                                    "시험 시작 시점의 좌표 진단 결과가 바뀌었습니다.")
                            if last_probe["manual_flags"]:
                                require(all(row[k] == last_probe[k] for k in MANUAL_FIELDS),
                                        "첫 지도 터치의 진단 결과가 바뀌었습니다.")
                    last_probe = row
            require(end < seconds * 1000)
            end += row["span_ms"]
            rows.append(dict(end_ms=end, **row))
        require(pos == len(data) and bool(flags & 1) == (end < seconds * 1000))
        meta = dict(version=VERSIONS[self.fmt], id=self.key, sequence=seq, requested_s=seconds, elapsed_ms=end,
                    partial=bool(flags & 1), hidden=bool(flags & 2), p95_ms=p95, p99_ms=p99, intervals=intervals)
        return meta, rows


def scan_image(image):
    """Try full images first, then an enlarged centre crop. Never send a photo anywhere."""
    from PIL import ImageOps
    import zxingcpp
    require(image.width * image.height <= 65000000, "이미지가 너무 큽니다. QR 영역만 잘라서 다시 시도하세요.")
    gray = ImageOps.exif_transpose(image).convert("L")
    for attempt in range(3):
        shot = gray
        if attempt == 1:
            gray.thumbnail((2400, 2400))
            shot = ImageOps.autocontrast(gray)
        elif attempt == 2:
            w, h = gray.size
            shot = gray.crop((w//8, h//8, w-w//8, h-h//8))
            if max(shot.size) < 1800:
                shot = shot.resize((2 * shot.width, 2 * shot.height))
        hits = zxingcpp.read_barcodes(shot, formats=zxingcpp.BarcodeFormat.QRCode)
        found = [r.text for r in hits if r.valid and r.text.startswith(PREFIXES)]
        if found:
            return found
    raise ValueError("QR을 찾지 못했습니다. 흰 여백까지 포함해 선명하게 촬영하세요.")


VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v")


def scan_clip(path, hz=4):
    """Decode only the local movie stream. Sample by presentation time, not frame index."""
    try:
        import av
    except ImportError as exc:
        raise ValueError("동영상을 읽으려면 분석기 전용 PyAV 모듈이 필요합니다.") from exc
    require(1 <= hz <= 30, "영상 검사 속도는 초당 1~30장입니다.")
    require(path.is_file(), "영상 파일을 찾지 못했습니다.")
    hits = []
    # Supply our own file handle, pin the MOV demuxer and disable external media references.
    options = {"protocol_whitelist": "file", "enable_drefs": "0", "use_absolute_path": "0"}
    with path.open("rb") as source, av.open(source, format="mov", options=options) as movie:
        require(movie.streams.video, "동영상 트랙을 찾지 못했습니다.")
        stream = movie.streams.video[0]
        rate = float(stream.average_rate or 30)
        next_time = None
        for i, frame in enumerate(movie.decode(stream)):
            t = frame.time if frame.time is not None else i / max(1, rate)
            if next_time is not None and t < next_time - 1e-6:
                continue
            next_time = t + 1 / hz
            require(frame.width * frame.height <= 65000000, "영상 해상도가 너무 큽니다.")
            scale = min(1, 2400 / max(frame.width, frame.height))
            image = frame.to_image(width=max(1, round(frame.width * scale)),
                                   height=max(1, round(frame.height * scale)))
            try:
                hits.extend(scan_image(image))
            except ValueError:
                continue
    require(hits, "영상에서 QR을 찾지 못했습니다. 페이지가 선명한 사진도 함께 선택하세요.")
    return hits


def read_file(name, hz=4):
    path = Path(name)
    if path.suffix.lower() in VIDEO_EXTENSIONS:
        return scan_clip(path, hz)
    if path.suffix.lower() == ".txt":
        # CP25 through CP31 can use 287 lines of 614 characters plus CRLF and a UTF-8 BOM.
        require(path.stat().st_size <= 180 * 1024, "텍스트 파일이 너무 큽니다.")
        return path.read_text(encoding="utf-8-sig").split()
    from PIL import Image
    if path.suffix.lower() in (".heic", ".heif"):
        from pillow_heif import register_heif_opener
        register_heif_opener()
    with Image.open(path) as im:
        return scan_image(im)


def path_label(row):
    if "egl_shared" in row:
        return "+".join(label for key, label in (("egl_shared", "EGL_SHARED"), ("egl_direct", "EGL_DIRECT"),
                                                  ("direct", "DIR"), ("packed", "COPY")) if row[key] > 0)
    return "DIR" if row["direct"] > 0 else REASONS[row["reason"]] if row["reason"] >= 0 else ""


def export(pages, target):
    meta, rows = pages.unpack()
    report = render(meta, rows)
    folder = Path(target) / ("CarPlay-" + meta["id"])
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "samples.csv").open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.writer(fp)
        columns = ["end_ms", *FORMATS[pages.fmt]]
        writer.writerow([*columns, "path_label"])
        for row in rows:
            writer.writerow(["" if row[k] < 0 else row[k] for k in columns] + [path_label(row)])
    (folder / "record.json").write_text(json.dumps(dict(meta=meta, rows=rows), ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "report.html").write_text(report, encoding="utf-8")
    return folder / "report.html"
