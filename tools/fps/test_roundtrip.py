"""Run after the ARM recording scenarios. Protocol tests also run without a build."""
import base64
import csv
import hashlib
import json
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
import zlib

from fps_schema import (AB_STATUS, BASE_FIELDS, BEFORE_FIELDS, BOTTLENECK_FIELDS, COORD_FIELDS, EGL_FIELDS, EXTRA_FIELDS, FORMATS,
                        GAP_FIELDS, LIVE_FIELDS,
                        PROBE_DETAIL_FIELDS, PROBE_FIELDS, PROBE_REASONS, PROFILE_FIELDS, TRIAL_FIELDS,
                        UPDATE_FIELDS, VERSIONS)
from analyzer import Sessions
from compare import compare, continuous, stats
from record import (CHUNK, MAX_BYTES, Pages, export, read_file, scan_image,
                    validate_ab_transition, validate_row, validate_visit_transition)
from report import _path_evidence, _route_summary, _unassigned, render

ROOT = Path(os.environ.get("SENSUS_TEST_ROOT", Path(__file__).resolve().parents[2] / "build" / "test"))


def codes(scenario):
    photos = sorted((ROOT / scenario / "pages").glob("*.png"))
    if not photos:
        raise RuntimeError("Run the ARM simulation before this test")
    return [read_file(photo)[0] for photo in photos]


def altered(text):
    start, data = text.rsplit(":", 1)
    return start + ":" + ("B" if data[0] == "A" else "A") + data[1:]


def one_page(data):
    code = base64.b32encode(data).decode().rstrip("=")
    number = "001" if "update_n" in FORMATS[data[:4].decode()] else "01"
    return f"{data[:4].decode()}:{zlib.crc32(data):08X}:{number}:{number}:{code}"


# Hand-built vectors. The second mask follows all first-group deltas.
# Base values include span=1000, FPS=5, direct=1, packed=4, reason=9, swaps=5.
HEADER = struct.pack("<4s4BIhhI", b"CP13", 1, 1, 30, 1, 4, 2501, 2501, 1)
BASE = struct.pack("<I", 0x800e0041) + bytes.fromhex("d0 0f 0a 02 08 12 0a")
EXTRA = bytes.fromhex("ff bf 80 0c c0 0d 10 0a 06 02 04 12 10 98 11 80 05 08 06 02 1a")
HEAD14 = HEADER.replace(b"CP13", b"CP14")
TRIAL = bytes.fromhex("f7 3f ff 06 0a 06 46 b0 04 08 10 8e 01 10 86 01 20 80 02 e0 02 "
                      "20 c2 02 a0 03 02 c0 11 01 02 02")
SNAPSHOT = [3, 5, 3, 0, 35, 280, 4, 8, 71, 8, 67, 16, 128, 176, 0, 0, 16, 161, 208, 1, 1120, -1, 1, 1]
# CP18 starts with five direct swaps and a 13-swap snapshot before Start.
HEAD18 = HEADER.replace(b"CP13", b"CP18")
DIRECT = (struct.pack("<I", 0x80000041) + bytes.fromhex("d0 0f 0a 0a 00 00 00 00 30 01 01")
          + bytes.fromhex("be 0a 06 0a 02 fe 42 1a"))
TIMINGS = bytes.fromhex("ff ff 04 0a 02 04 08 06 20 12 02 04 06 06 02 0c 0c 08")
HEAD19 = HEADER.replace(b"CP13", b"CP19")
HEAD20 = HEADER.replace(b"CP13", b"CP20")
HEAD21 = struct.pack("<4s4BIhhI", b"CP21", 1, 1, 10, 1, 4, 100, 150, 1)
HEAD22 = HEAD21.replace(b"CP21", b"CP22")
HEAD23 = HEAD21.replace(b"CP21", b"CP23")
HEAD24 = HEAD21.replace(b"CP21", b"CP24")
# CP20 with a 150ms gap closed by a newer frame published after the first
# request. The closing frame's WAIT is 30 - 10 ms (before/after sync 17/3).
WINDOW20 = bytes.fromhex(
    "43 00 00 e0 d0 0f 70 0a 04 02 0a 00 14 ac 02 02 00 00 30 01 01 be 0a 06 0a 02 fe 42 1a "
    "ff ff 04 0a 02 04 08 06 20 12 02 04 06 06 02 28 28 08 "
    "ff ff 12 0e 02 0c 02 06 0e 0a 02 22 22 06 06 02 22 06 "
    "9e ee 43 06 08 02 02 02 02 06 04 02 c8 01 50 02 28 02 "
    "ff ff ac 02 3e 02 02 a0 02 06 26 22 1e 3c 1a 14 0e 2c 18 88 0e")
UPDATES = bytes.fromhex("ff ff 12 0e 02 0c 02 06 0e 0a 04 10 0a 06 06 02 06 06")
NEXT18 = (struct.pack("<I", 0x80000040) + bytes.fromhex("32 32") + bytes(5)
          + bytes.fromhex("02 32 ff ff 03 09 01 03 30 30 68 09 01 01 10 10 04 0c 02 04"))
# Read-only CP23. Before connection GDI is present but unsuccessful, GL
# is absent and the native window starts at (-10, 56). On the live map
# both GDI and GL report 768 x 1024 even though metrics reports 1 x 1.
SCREEN = WINDOW20 + bytes.fromhex(
    "0b 00 06 06 d6 03 1f fe 0e 3c 04 02 02 "
    "e7 ff 01 be 1d 02 02 ec ff 03 f0 80 04 80 0c 80 10 80 80 04 80 80 04 80 0c 80 10 94 80 04 f0 80 04 d8 0b b0 0d "
    "ff ff 7f fe 3f 02 02 80 0c 80 10 ec ff 03 f0 80 04 80 0c 80 10 80 80 04 80 80 04 80 0c 80 10 94 80 04 f0 80 04 "
    "d8 0b b0 0d 80 80 04 80 80 04 80 0c 80 10 7e 2a")
# Same display, but zero raw matches. All 21 raw queries return NULL.
# Converting the fixed points finds the app on every query, with 21 exact
# round trips. Start also maps from NULL to app. No real touches yet.
BLIND = SCREEN[:-2].replace(bytes.fromhex("ff ff 7f fe 3f"), bytes.fromhex("ff ff 3f fe 3f")) + b"\x3e"
COORD = bytes.fromhex("3f 10 1e fe 07 80 0c 80 10 ec ff 03 f0 80 04 2a 2a 2a 1e 02 04")
# Manual mode instead of Screen check. The second snapshot includes Qt
# press, move, release and DiPO counts and the first manual point.
MANUAL = BLIND.replace(bytes.fromhex("0b 00 06 06 d6 03"), bytes.fromhex("0b 00 02 06 d6 03")) + COORD
PRESS = bytes(19) + bytes.fromhex("c0 0d 02 08 02 02 0c") + bytes(7) + bytes.fromhex("00 00 e0 0e 0a 08")


HEAD25 = struct.pack("<4s4BIhhI", b"CP25", 1, 1, 24, 1, 4, 100, 150, 1)
VISIT = BLIND.replace(bytes.fromhex("0b 00 06 06 d6 03"), bytes.fromhex("0b 00 08 06 d6 03")) + COORD

# CP26 uses mode 5 and no manual point readings. Five 2s snapshots. The first
# drag is seen only by Qt, the second by Qt and DiPO. Bits 15 and 31 are
# separate API return counts. Each subsequent update repeats unchanged fields.
HEAD26 = HEAD21.replace(b"CP21", b"CP26")
AB = (BLIND.replace(bytes.fromhex("0b 00 06 06 d6 03"), bytes.fromhex("0b 00 0a 02 d6 03"))
      .replace(bytes.fromhex("d0 0f"), bytes.fromhex("a0 1f"), 1)
      + bytes.fromhex("3f 10 02") + COORD[3:-3])
STEP_A = (bytes(19) + bytes.fromhex("c2 01 04 02 28 02") + bytes(10)
          + bytes.fromhex("3f e0 00 00 06 2a 02 02 28 02 a0 1f c0 25 2c"))
STEP_B = (bytes(19) + bytes.fromhex("c0 0d 02 28 02 02 04") + bytes(10)
          + bytes.fromhex("00 00 bf ff 06 2a 02 02 28 02 02 04 02 02 04 04 e0 5d 80 64 30"))


# Same B drag with no hover fields on the wire and 22 accepted events.
STEP_B_DIRECT = (bytes(19) + bytes.fromhex("c0 0d 02 28 02 02 04") + bytes(10)
                 + bytes.fromhex("00 00 bf e7 06 2a 02 02 28 02 02 04 02 02 e0 5d 80 64 2c"))


class Protocol(unittest.TestCase):
    def test_before_after_weighting(self):
        rows = [dict(span_ms=ms, swaps=count, **{"in": rate}, dec=rate, buf=rate, skip=0, replaced=0,
                     stalls=1, swap_long=2, signals=n, waits=n, touch_queue_n=n, touch_wait_n=n,
                     touch_queue_ms=n, touch_wait_ms=duration)
                for ms, count, rate, n, duration in [(500, 25, 58, 2, 8), (1500, 45, 30, 6, 48)]]
        total = stats(rows)
        self.assertEqual((total["fps"], total["in"], total["stalls"], total["swap_long"]), (35, 37, 1, 2))
        self.assertEqual(total["touch_wait"], 7)
        self.assertEqual(stats(list(filter(continuous, rows)))["fps"], 50)
        self.assertNotIn("touch_sync", total)
        self.assertFalse(continuous(dict(rows[0], signals=3)))
        self.assertEqual(stats([]), {})

    def test_before_after_exports(self):
        with TemporaryDirectory() as tmp:
            a, b = Pages(), Pages()
            a.add(one_page(HEAD20 + WINDOW20))
            b.add(one_page(HEAD20[:-4] + struct.pack("<I", 2) + WINDOW20))
            first, second = [export(p, tmp).with_name("record.json") for p in (a, b)]
            previous = first.read_bytes()
            result = compare(first, second, tmp).read_text(encoding="utf8")
            self.assertIn("5.00</td><td>5.00</td><td>+0.00", result)
            self.assertIn("&gt;2500</td><td>&gt;2500</td><td>—", result)
            self.assertEqual(first.read_bytes(), previous)
            with self.assertRaisesRegex(ValueError, "같은 세션"):
                compare(first, first, tmp)
            d = json.loads(second.read_bytes())
            d["rows"][0]["swaps"] = -5
            second.write_text(json.dumps(d), encoding="utf8")
            with self.assertRaises(ValueError):
                compare(first, second, tmp)

    def test_cp31_diagnostics(self):
        # Same five time windows as CP30. The three different move counts
        # (43 window, 16 QML, 20 held Qt) must survive independently.
        header = struct.pack("<4s4BIhhI", b"CP31", 1, 0, 10, 5, 24, 100, 150, 1)
        start = AB + bytes.fromhex("00 0c 00 10 1a 80 40 02")
        moves = (bytes(19) + bytes.fromhex("c2 00 02 02 28") + bytes(10)
                 + bytes.fromhex("f3 f7 1b a8 04 56 20 3a 34 02 04 06 a4 52 2a 26 2a 28 04 2a 02 28 e0 03 f0 2e 02"))
        release = (bytes(19) + bytes.fromhex("02 0d 02 02 02 04") + bytes(10)
                   + bytes.fromhex("ec 77 a5 47 04 02 10 0c 02 02 02 c0 28 04 02 04 02 02 02 02 04 02 02 a4 3f"))
        wire = header + start + moves + release + bytes(54) + bytes.fromhex("02 00 02") + bytes(14)
        batch = Sessions()
        for i in (2, 1, 1):
            part = base64.b32encode(wire[CHUNK*(i-1):CHUNK*i]).decode().rstrip("=")
            pages = batch.add(f"CP31:{zlib.crc32(wire):08X}:{i:03}:002:{part}")
        self.assertFalse(batch.problem(pages))
        meta, rows = pages.unpack()
        self.assertEqual((meta["version"], meta["elapsed_ms"]), ("0.1.31", 10000))
        self.assertEqual(FORMATS["CP31"][:248], FORMATS["CP24"])
        self.assertEqual(FORMATS["CP31"][264:], FORMATS["CP30"][264:])
        self.assertEqual(len(set(FORMATS["CP31"])), 280)
        self.assertEqual([r["diag_flags"] for r in rows], [13, 5279, 7871, 7871, 7871])
        last = rows[-1]
        self.assertEqual([last[k] for k in FORMATS["CP31"][248:]],
                         [2, 43, 2, 1, 16, 37, 32, 2, 3, 4, 7871, 4096, 23, 20, 23, 20,
                          3, 21, 1, 1, 20, 1, 0, 1, 2, 1, 1, 240, 1, 3000, 4050, 1])
        with TemporaryDirectory() as tmp:
            path = export(pages, tmp)
            html = path.read_text(encoding="utf-8")
            with path.with_name("samples.csv").open(encoding="utf-8-sig", newline="") as fp:
                sample = list(csv.DictReader(fp))[-1]
            self.assertTrue(all(sample[k] == str(last[k]) for k in FORMATS["CP31"][248:]))
            self.assertFalse(any(k.startswith("cp30_") for k in sample))
            self.assertEqual(json.loads(path.with_name("record.json").read_bytes()), dict(meta=meta, rows=rows))
        for text in ("CP31 · 0.1.31", "10초 NAVER drag", "드래그 요청 · 요청 완료", "오른쪽 요청 거리 240/240px",
                     "Qt 창</th><td>2</td><td>43</td><td>2</td><td>1</td>",
                     "QML</th><td>1</td><td>16</td><td>1</td><td>0</td>", "기존 Qt 필터의 누름 중 이동 20회",
                     "유효 표본 23개 · 직전 표본과 다른 위치 20회", "전후 위치 다름", "눌림 표본 20개",
                     "누르기 전 눌리지 않음 · 드래그 중 눌림 확인 · 해제 후 눌리지 않음",
                     "인터페이스 준비 확인 · 드래그 중 읽기 성공 확인",
                     "읽기 시도 37회 · 성공 32회 · 실패 2회 · 사용 중 3회 · 시도 전 건너뜀 4회",
                     "읽기 성공에는 접촉이 없는 응답도 포함됩니다.", "아이폰 수신 여부는 미확인", "커서 좌표는 저장하지 않습니다"):
            self.assertIn(text, html)
        self.assertIn("유효한 표본이 없어 드래그 요청", render(meta, []))
        self.assertNotIn("Qt 관측 · 누름", html)
        self.assertIn("읽기 시도 37회", render(meta, [last, dict(last, fps=-1)]))

    def test_cp31_diagnostic_limits(self):
        pages = Pages()
        pages.add(one_page(b"CP31" + HEAD26[4:] + AB + bytes.fromhex("00 08 00 10 80 40 02")))
        meta, (row,) = pages.unpack()
        self.assertIn("전후 위치 비교 불가", render(meta, [row]))
        self.assertIn("누르기 전 표본 없음 · 드래그 중 눌림 미확인 · 해제 후 표본 없음", render(meta, [row]))
        full = dict(row, diag_flags=8191, win_down_n=1, read_attempts=1, read_ok=1, cursor_samples=23,
                    cursor_changes=22, key_samples=23, key_downs=23)
        validate_row(full, "CP31")
        self.assertIn("누르기 전 눌림 · 드래그 중 눌림 확인 · 해제 후 눌림", render(meta, [full]))
        for change in (dict(read_skip=9), dict(qml_move_n=50), dict(diag_flags=4, cursor_samples=1),
                       dict(diag_flags=8|128, key_samples=1, key_downs=1), dict(diag_flags=4|16|32, cursor_samples=2),
                       dict(diag_flags=2|4096, read_attempts=1, read_ok=1)):
            validate_row({**row, **change}, "CP31")
        for change in (dict(cp31_marker=2048), dict(diag_flags=8192), dict(read_skip=-1), dict(qml_move_n=1000001),
                       *({k: 1} for k in FORMATS["CP31"][248:252]), dict(diag_flags=4096),
                       dict(read_attempts=1, read_ok=1), dict(diag_flags=2, read_attempts=1), dict(read_fail=1),
                       dict(diag_flags=4, cursor_samples=24), dict(cursor_samples=1), dict(cursor_changes=1),
                       dict(diag_flags=4|16), dict(diag_flags=4|32), dict(diag_flags=4|16|32|512, cursor_samples=2),
                       dict(diag_flags=4|512, cursor_samples=2, cursor_changes=1), dict(diag_flags=8, key_samples=24),
                       dict(diag_flags=8, key_samples=1, key_downs=1), dict(diag_flags=8|128, key_samples=1, key_downs=2),
                       dict(key_samples=1), dict(diag_flags=8|1024), dict(diag_flags=8|2048), dict(diag_flags=128),
                       dict(diag_flags=8|64, key_samples=1, key_downs=1), dict(diag_flags=8|256, key_samples=1, key_downs=1),
                       dict(naver_down_requested=1), dict(naver_sent=22), dict(naver_delta_px=12)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_row({**row, **change}, "CP31")
        for bit in (1, 2, 4, 8, 16, 32, 1024, 2048):
            with self.subTest(bit=bit), self.assertRaises(ValueError):
                validate_row(dict(full, diag_flags=8191 ^ bit), "CP31")
        for old, new in ((dict(diag_flags=2), dict(diag_flags=16)), (dict(read_skip=5), dict(read_skip=4)),
                         (dict(qml_move_n=1), {}), ({}, dict(diag_flags=1)), ({}, dict(diag_flags=4)),
                         ({}, dict(diag_flags=8)), ({}, dict(naver_mouse_event=0))):
            with self.assertRaises(ValueError):
                validate_ab_transition({**row, **old}, {**row, **new}, "CP31")
        for fmt, tail in ((b"CP31", "00 08 00 10 80 20 02"), (b"CP30", "00 08 00 10 80 40 02")):
            pages = Pages()
            pages.add(one_page(fmt + HEAD26[4:] + AB + bytes.fromhex(tail)))
            with self.assertRaises(ValueError):
                pages.unpack()

    def test_cp30_naver_drag(self):
        # Five 2s snapshots. Bit 11 of the first slot carries 2048, the
        # second slot records 21 positions by 4s, then an UP at 4050ms.
        header = struct.pack("<4s4BIhhI", b"CP30", 1, 0, 10, 5, 24, 100, 150, 1)
        start = AB + bytes.fromhex("00 08 00 10 80 20 02")
        moves = (bytes(19) + bytes.fromhex("c2 00 02 02 28") + bytes(10)
                 + bytes.fromhex("00 00 1b a8 04 2a 02 28 e0 03 f0 2e 02"))
        release = (bytes(19) + bytes.fromhex("02 0d 02 02 02 04") + bytes(10)
                   + bytes.fromhex("00 00 a5 47 02 02 02 02 04 02 02 a4 3f"))
        wire = header + start + moves + release + bytes(35) + bytes(19) + bytes.fromhex("02 00 02") + bytes(14)
        batch = Sessions()
        for i in (2, 1, 2):
            part = base64.b32encode(wire[CHUNK*(i-1):CHUNK*i]).decode().rstrip("=")
            pages = batch.add(f"CP30:{zlib.crc32(wire):08X}:{i:03}:002:{part}")
        self.assertFalse(batch.problem(pages))
        meta, rows = pages.unpack()
        self.assertEqual((meta["version"], meta["elapsed_ms"]), ("0.1.30", 10000))
        self.assertEqual(FORMATS["CP30"][:248], FORMATS["CP24"])
        self.assertEqual(len(set(FORMATS["CP30"])), 280)
        self.assertEqual([r["naver_status"] for r in rows], [0, 2, 3, 3, 3])
        last = rows[-1]
        self.assertEqual([last[k] for k in FORMATS["CP30"][248:]], [0]*11 + [2048] + [0]*4 +
                         [3, 21, 1, 1, 20, 1, 0, 1, 2, 1, 1, 240, 1, 3000, 4050, 1])
        with TemporaryDirectory() as tmp:
            path = export(pages, tmp)
            html = path.read_text(encoding="utf-8")
            with path.with_name("samples.csv").open(encoding="utf-8-sig", newline="") as fp:
                sample = list(csv.DictReader(fp))[-1]
            self.assertTrue(all(sample[k] == str(last[k]) for k in FORMATS["CP30"][248:]))
            self.assertFalse(any(k.startswith(("local_", "panel_", "ce_")) or k == "qt_ctors" for k in sample))
            self.assertEqual(json.loads(path.with_name("record.json").read_bytes()), dict(meta=meta, rows=rows))
        for text in ("CP30 · 0.1.30", "10초 NAVER drag", "드래그 요청 · 요청 완료",
                     "mouse_event · 있음 · 시작 3초 · 종료 4.05초", "누름 요청 1/1회 · 이동 요청 20/20회 · 해제 요청 1/1회",
                     "오른쪽 요청 거리 240/240px", "Qt 관측 · 누름 1회 · 이동 20회 · 해제 1회 · 취소 0회",
                     "DiPO 관측 · 접촉 1건 · 전달 호출 2회 · 반환값 0은 1회, 0 이외는 1회",
                     "아이폰 수신 여부는 미확인", "실제 지도 이동을 화면에서 확인하세요"):
            self.assertIn(text, html)
        for text in ("SendInput", "QMouseEvent", "Qt + Local", "10초 A/B 시험", "입력 수락", "로컬 위젯"):
            self.assertNotIn(text, html)
        self.assertIn("유효한 표본이 없어 드래그 요청", render(meta, []))
        self.assertIn("요청 완료", render(meta, [last, dict(last, fps=-1)]))

    def test_cp30_observations_and_stops(self):
        pages = Pages()
        pages.add(one_page(b"CP30" + HEAD26[4:] + AB + bytes.fromhex("00 08 00 10 80 20 02")))
        meta, (wait,) = pages.unpack()
        active = dict(wait, naver_status=2, naver_sent=5, naver_down_requested=1,
                      naver_delta_px=48, naver_start_ms=3000)
        complete = dict(active, naver_status=3, naver_sent=21, naver_up=1, naver_delta_px=240, naver_end_ms=4050)
        stopped = dict(active, naver_status=8, naver_up=1, naver_end_ms=3240)
        missing = dict(wait, naver_status=4, naver_mouse_event=0, probe_state=6, probe_reason=1)
        for r in (active, complete, stopped, missing, dict(wait, naver_status=5), dict(stopped, naver_status=5),
                  dict(wait, naver_status=8, naver_mouse_event=0)):
            validate_row(r, "CP30")
        self.assertIn("mouse_event 함수 없음", render(meta, [missing]))
        self.assertNotIn("SendInput", render(meta, [missing]))
        self.assertIn("오른쪽 요청 거리 48/240px", render(meta, [stopped]))
        self.assertNotIn("요청 완료", render(meta, [stopped]))
        for move, forwarded, text in ((0, 0, "모두 확인되지 않았습니다"), (1, 0, "DiPO 전달 호출은 없습니다"),
                                      (0, 1, "Qt 이동은 확인되지 않았습니다"), (2, 1, "모두 관측됐습니다")):
            observed = dict(complete, naver_move_n=move, naver_forwarded=forwarded, naver_nonzero_n=forwarded)
            validate_row(observed, "CP30")
            validate_ab_transition(complete, observed, "CP30")
            self.assertIn(text, render(meta, [observed]))
        for field in FORMATS["CP30"][248:264]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_row({**wait, field: 1}, "CP30")
        for change in (dict(naver_status=1), dict(naver_status=6), dict(naver_status=7), dict(naver_status=9),
                       dict(naver_sent=22), dict(naver_sent=20, naver_delta_px=228), dict(naver_delta_px=239),
                       dict(naver_up=0), dict(naver_down_requested=0), dict(naver_mouse_event=0),
                       dict(naver_mouse_event=2), dict(naver_forwarded=1), dict(naver_start_ms=2999),
                       dict(naver_start_ms=3151), dict(naver_end_ms=2999), dict(probe_mode=4), dict(probe_sent=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_row({**complete, **change}, "CP30")
        for invalid in (dict(stopped, naver_up=0), dict(stopped, naver_end_ms=2999), dict(active, naver_up=1),
                        dict(wait, naver_mouse_event=0), dict(wait, naver_start_ms=3000), dict(wait, naver_status=4)):
            with self.assertRaises(ValueError):
                validate_row(invalid, "CP30")
        for prev, current in ((wait, missing), (complete, active), (active, dict(active, naver_sent=4, naver_delta_px=36)),
                              (complete, dict(complete, naver_end_ms=4049)), (stopped, complete)):
            with self.assertRaises(ValueError):
                validate_ab_transition(prev, current, "CP30")
        for fmt, tail in ((b"CP30", "00 08 00 00 fe 1f"), (b"CP29", "00 08 00 10 80 20 02")):
            pages = Pages()
            pages.add(one_page(fmt + HEAD26[4:] + AB + bytes.fromhex(tail)))
            with self.assertRaises(ValueError):
                pages.unpack()

    def local_sample(self):
        # CP29 uses two format bits and nine lookup bits. B is still waiting.
        pages = Pages()
        pages.add(one_page(b"CP29" + HEAD26[4:] + AB + bytes.fromhex("00 08 00 00 fe 1f")))
        meta, (row,) = pages.unpack()
        self.assertEqual(row["qt_api_mask"], 2047)
        return meta, row

    def test_cp29_local_only(self):
        # Two pages, five samples. B receives all moves by 6s, then releases.
        start = AB + bytes.fromhex("00 18 00 00 fe 1f fe 0a")  # 2047, 703 (all six, choice 2)
        moves = bytes(31) + bytes.fromhex("00 00 1b a8 04 2a 02 28 e0 03 90 4e 2a")
        release = bytes(31) + bytes.fromhex("00 00 25 c0 02 02 02 c4 5e 02")
        header = struct.pack("<4s4BIhhI", b"CP29", 1, 0, 10, 5, 24, 100, 150, 1)
        wire = header + start + STEP_A + moves + release + bytes(19) + bytes.fromhex("02 00 02") + bytes(14)
        batch = Sessions()
        for i in (2, 1, 1):
            part = base64.b32encode(wire[CHUNK*(i-1):CHUNK*i]).decode().rstrip("=")
            pages = batch.add(f"CP29:{zlib.crc32(wire):08X}:{i:03}:002:{part}")
        self.assertFalse(batch.problem(pages))
        meta, rows = pages.unpack()
        self.assertEqual((meta["version"], meta["elapsed_ms"]), ("0.1.29", 10000))
        self.assertEqual(FORMATS["CP29"][:260], FORMATS["CP28"][:260])
        self.assertEqual(FORMATS["CP29"][260:264], ["qt_ctors", "qt_start_ms", "qt_end_ms", "qt_accepted"])
        self.assertEqual(FORMATS["CP28"][260], "qt_reserved")
        self.assertEqual(len(set(FORMATS["CP29"])), 280)
        self.assertEqual([r["local_status"] for r in rows], [0, 0, 2, 3, 3])
        last = rows[-1]
        self.assertEqual(last["qt_ctors"], 703)
        self.assertEqual([last[k] for k in FORMATS["CP29"][264:]],
                         [3, 21, 1, 1, 20, 1, 0, 0, 0, 0, 0, 240, 0, 5000, 6050, 22])
        self.assertEqual((last["probe_move_n"], last["qt_move_n"], last["probe_attempts"]), (20, 20, 0))
        with TemporaryDirectory() as tmp:
            path = export(pages, tmp)
            html = path.read_text(encoding="utf-8")
            with path.with_name("samples.csv").open(encoding="utf-8-sig", newline="") as fp:
                sample = list(csv.DictReader(fp))[-1]
            self.assertEqual(json.loads(path.with_name("record.json").read_bytes()), dict(meta=meta, rows=rows))
            self.assertTrue(all(sample[k] == str(last[k]) for k in FORMATS["CP29"][248:]))
            self.assertNotIn("qt_reserved", sample)
            self.assertFalse(any(k.startswith(("panel_", "ce_")) for k in sample))
        for label in ("CP29 · 0.1.29", "Qt + Local", "B · Local drag", "QMouseEvent 생성자",
                      "QMouseEvent 생성자 6종", "선택된 생성자 · 2번 QFlags · QPointF 2개",
                      "선택만으로 생성자 호출이나 아이폰 수신을 확인할 수 없습니다.",
                      "5초 / 6.05초", "오른쪽 이동 240/240px", "해제 포함 수락 22/22회", "드래그를 완료했습니다",
                      "운영체제나 아이폰으로 입력을 보내지", "시험 전체 관측값 · 로컬 위젯 제외",
                      "<b>Qt</b> · 눌림 1회 · 이동 20회 · 해제 1회 · 취소 0회", "새 접촉 0건 · 전달 호출 0회"):
            self.assertIn(label, html)
        for old in ("SendInput", "NotifyTouchEvent", "직접 밀기", "패널 접촉", "panel_", "ce_hover_sent"):
            self.assertNotIn(old, html)
        self.assertIn("유효한 표본이 없어", render(meta, []))

    def test_cp29_ctor_selection(self):
        meta, row = self.local_sample()
        self.assertEqual(row["qt_ctors"], 0)
        self.assertIn("초기 CP29 기록", render(meta, [row]))
        self.assertNotIn("선택된 생성자", render(meta, [row]))
        # Missing destructor: discovery and selection still occur, with no dispatch.
        labels = ("QFlags · QPointF 1개", "QFlags · QPointF 2개", "QFlags · QPointF 3개",
                  "uint · QPointF 1개", "uint · QPointF 2개", "uint · QPointF 3개")
        for found in range(64):
            choice = next((i for i in (2, 3, 5, 6, 1, 4) if found & (1 << (i - 1))), 0)
            mask = 2047 & ~64 if found else 2047 & ~96
            packed = 512 | found | (choice << 6)
            sample = dict(row, qt_status=4, qt_api_mask=mask, qt_ctors=packed)
            with self.subTest(found=found):
                validate_row(sample, "CP29")
                html = render(meta, [sample])
                self.assertIn("QMouseEvent 소멸자", html)
                self.assertIn("누름·이동 요청 0회", html)
                selected = f"{choice}번 {labels[choice - 1]}" if choice else "없음"
                self.assertIn("선택된 생성자 · " + selected, html)
                for bit, label in enumerate(labels):
                    result = "찾음" if found & (1 << bit) else "찾지 못함"
                    self.assertIn(f'{bit + 1}번 {label}</th><td>{result}</td>', html)
                for other in set(range(8)) - {choice}:
                    with self.assertRaises(ValueError):
                        validate_row(dict(sample, qt_ctors=512 | found | (other << 6)), "CP29")
        missing = dict(row, qt_api_mask=1536, qt_ctors=512)
        validate_row(missing, "CP29")
        self.assertIn("6번 uint · QPointF 3개</th><td>DLL 로드 실패로 조회 불가", render(meta, [missing]))
        for mask, packed in ((2047, 511), (2047, 1024), (2047, 512), (2015, 703), (2045, 703)):
            with self.subTest(mask=mask, packed=packed), self.assertRaises(ValueError):
                validate_row(dict(row, qt_api_mask=mask, qt_ctors=packed), "CP29")

    def test_cp29_stop_and_limits(self):
        meta, row = self.local_sample()
        stopped = dict(row, qt_api_mask=2015, qt_status=4, local_status=8, local_sent=5, local_down_n=1,
                       local_move_n=4, local_cancel_n=1, local_delta_px=48, local_accepted=5,
                       local_start_ms=5000, local_end_ms=5240)
        validate_row(stopped, "CP29")
        html = render(meta, [stopped])
        for label in ("필수 항목 · QMouseEvent 생성자", "로컬 드래그 중단", "오른쪽 이동 48/240px",
                      "0 / 0 / 0 / 0</td><td>1 / 4 / 0 / 1", "눌림 0회 · 이동 0회 · 해제 0회 · 취소 0회"):
            self.assertIn(label, html)
        self.assertNotIn("드래그를 완료했습니다", html)
        for status in (0, 2, 5, 7, 8):
            validate_row(dict(row, local_status=status, qt_api_mask=1536), "CP29")
        for key in ("local_reserved_7", "local_reserved_8", "local_reserved_9", "local_reserved_10",
                    "local_reserved_12", "qt_ctors"):
            with self.subTest(field=key), self.assertRaises(ValueError):
                validate_row({**row, key: 1}, "CP29")
        for change in (dict(qt_api_mask=1023), dict(qt_api_mask=1535), dict(qt_api_mask=2048),
                       dict(local_status=3), dict(local_status=1), dict(local_status=6), dict(local_status=9),
                       dict(local_accepted=4), dict(local_up=1), dict(local_release_n=1, local_up=1, local_accepted=6),
                       dict(local_down_n=0), dict(local_move_n=21), dict(local_sent=22), dict(local_sent=4),
                       dict(local_delta_px=49), dict(local_cancel_n=2), dict(local_end_ms=4999)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_row({**stopped, **change}, "CP29")

    def test_cp29_cross_format_and_transitions(self):
        head = b"CP29" + HEAD26[4:]
        first = AB + bytes.fromhex("00 08 01 00 80 18 10")  # STOP and minimal Qt marker
        two = head[:7] + bytes([2]) + head[8:] + first + bytes(31)
        for wire in (head + AB + bytes.fromhex("00 08 00 00 fe 0f"), b"CP28" + head[4:] + first,
                     two + bytes.fromhex("00 08 00 00 02"),  # mask changed
                     two + bytes.fromhex("00 10 00 00 80 08"),  # prototype to detailed lookup
                     two + bytes.fromhex("00 00 01 00 0b")):  # resumed after stop
            with self.subTest(tail=wire[-8:]), self.assertRaises(ValueError):
                pages = Pages()
                pages.add(one_page(wire))
                pages.unpack()

    def panel_sample(self):
        # Only the CP28 marker and lookup bits are set (missing ctor, x() double).
        pages = Pages()
        pages.add(one_page(b"CP28" + HEAD26[4:] + AB + bytes.fromhex("00 08 00 00 9e 0f")))
        meta, (row,) = pages.unpack()
        self.assertEqual(row["qt_api_mask"], 975)
        return meta, row

    def test_cp28_lookup_and_swipe(self):
        meta, row = self.panel_sample()
        self.assertEqual(meta["version"], "0.1.28")
        self.assertEqual(len(set(FORMATS["CP28"])), 280)
        self.assertEqual(FORMATS["CP28"][:248], FORMATS["CP24"])
        self.assertNotIn("ce_sent", row)
        sample = dict(row, qt_status=4, panel_status=3, panel_flags=255, panel_down_n=1,
                      panel_withheld=1, panel_contacts=1, panel_forwarded=1, panel_zero_n=1)
        validate_row(sample, "CP28")
        html = render(meta, [sample])
        for label in ("CP28 · 0.1.28", "Qt와 DiPO", "필수 항목 · QMouseEvent 생성자", "QMouseEvent 소멸자",
                      "QQuickItem::x() · double", "QCoreApplication::sendEvent", "QCoreApplication::notifyInternal",
                      "오른쪽 이동 확인", "B에서 DiPO 전달 호출을 관측했습니다", "전달 판단에서 제외한 Qt 누름 알림 1회"):
            self.assertIn(label, html)
        self.assertNotIn("SendInput", html)
        self.assertIn("유효한 표본이 없어", render(meta, []))

    def test_cp28_optional_symbols_and_limits(self):
        meta, row = self.panel_sample()
        for x, dispatch in ((8, 128), (16, 256)):
            sample = dict(row, qt_api_mask=512 | 7 | 32 | 64 | x | dispatch)
            self.assertIn("필요한 함수 조합을 찾았습니다", render(meta, [sample]))
        for change in (dict(qt_api_mask=511), dict(qt_api_mask=1024), dict(qt_reserved=1),
                       dict(panel_flags=256), dict(panel_flags=128), dict(panel_withheld=1),
                       dict(panel_down_n=1), dict(panel_sent=1), dict(panel_accepted=1),
                       dict(panel_status=7), dict(panel_up=1), dict(panel_zero_n=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_row({**row, **change}, "CP28")

    def test_cp26_ab(self):
        self.check_ab("CP26", STEP_B, 24)

    def test_cp27_ab(self):
        self.check_ab("CP27", STEP_B_DIRECT, 22)

    def check_ab(self, fmt, step_b, accepted):
        header = struct.pack("<4s4BIhhI", fmt.encode(), 1, 0, 10, 5, 24, 100, 150, 1)
        wire = (header + AB + bytes(4) + STEP_A + bytes(35) + step_b +
                bytes(19) + bytes.fromhex("02 00 02") + bytes(14))
        key = f"{zlib.crc32(wire):08X}"
        self.assertLess(CHUNK, len(wire))
        batch = Sessions()
        for i in (2, 1, 2):
            part = base64.b32encode(wire[CHUNK*(i-1):CHUNK*i]).decode().rstrip("=")
            pages = batch.add(f"{fmt}:{key}:{i:03}:002:{part}")
        self.assertFalse(batch.problem(pages))
        meta, rows = pages.unpack()
        self.assertEqual((meta["version"], len(FORMATS[fmt]), meta["elapsed_ms"]), ("0.1." + fmt[2:], 280, 10000))
        self.assertEqual(FORMATS[fmt][:248], FORMATS["CP24"])
        self.assertEqual(len(set(FORMATS[fmt])), 280)
        self.assertEqual([r["qt_status"] for r in rows], [0, 3, 3, 3, 3])
        self.assertEqual([r["ce_status"] for r in rows], [0, 0, 0, 3, 3])
        last = rows[-1]
        self.assertEqual((last["probe_mode"], last["probe_state"], last["probe_attempts"]), (5, 4, 0))
        self.assertEqual((last["qt_accepted"], last["ce_accepted"]), (22, accepted))
        if fmt == "CP27":
            self.assertEqual((last["ce_sent"], last["ce_up"], last["ce_hover_sent"], last["ce_hover_seen"]),
                             (21, 1, 0, 0))
            with self.assertRaises(ValueError):
                validate_row(last, "CP26")
        else:
            with self.assertRaises(ValueError):
                validate_row(last, "CP27")
        self.assertEqual((last["qt_start_ms"], last["qt_end_ms"], last["ce_start_ms"], last["ce_end_ms"]),
                         (2000, 2400, 6000, 6400))
        with TemporaryDirectory() as tmp:
            path = export(pages, tmp)
            html = path.read_text(encoding="utf-8")
            with path.with_name("samples.csv").open(encoding="utf-8-sig", newline="") as fp:
                samples = list(csv.DictReader(fp))
            self.assertEqual(json.loads(path.with_name("record.json").read_bytes()), dict(meta=meta, rows=rows))
            self.assertTrue(all(samples[-1][k] == str(last[k]) for k in FORMATS[fmt][248:]))
            self.assertNotIn("visit_counts_0", samples[-1])
        if fmt == "CP27":
            self.assertIn("사전 이동 없이 누름부터", html)
            self.assertNotIn("누르기 전 이동", html)
        else:
            self.assertIn("누르기 전 이동 시도 / 확인", html)
        for label in (f"{fmt} · {meta['version']}", "10초 A/B 시험", "A · Qt · 2초 왼쪽", "B · SendInput · 6초 오른쪽",
                      "Qt 이동 관측 · DiPO 호출 없음", "Qt 이동과 DiPO 호출 관측", "아이폰 수신 여부는 미확인",
                      f"22건</td><td>{accepted}건", "1 / 20 / 1 / 0", "0 / 0</td><td>1 / 2", "6초 / 6.4초",
                      "새 접촉 1건 · 전달 호출 2회", 'id="coordinates"', 'id="display"', 'id="ab"'):
            self.assertIn(label, html)
        for label in ("SendInput 미시도", "One visit", "수동 기준", "첫 지도 누름", "visit_counts_0"):
            self.assertNotIn(label, html)
        for status, label in enumerate(AB_STATUS):
            if fmt == "CP27" and status in (1, 6):
                continue
            self.assertIn(f"{status} · {label}", render(meta, [dict(last, qt_status=status)]))
        self.assertIn("유효한 표본이 없어 두 방식", render(meta, []))

    def test_cp27_direct_down_without_feedback(self):
        pages = Pages()
        pages.add(one_page(b"CP27" + HEAD26[4:] + AB + bytes(4)))
        _, (row,) = pages.unpack()
        # A first SendInput request may be rejected, or accepted with no Qt event.
        for status, accepted in ((7, 0), (2, 1)):
            validate_row(dict(row, ce_status=status, ce_sent=1, ce_accepted=accepted), "CP27")
        for change in (dict(ce_hover_sent=1), dict(ce_hover_seen=1), dict(qt_hover_sent=1),
                       dict(ce_status=1), dict(ce_status=6), dict(qt_status=1), dict(qt_status=6),
                       dict(ce_status=3, ce_sent=21, ce_up=1, ce_accepted=23)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_row({**row, **change}, "CP27")

    def test_cp26_reject_cross_format_and_bad_snapshots(self):
        pages = Pages()
        pages.add(one_page(HEAD26 + AB + bytes(4)))
        meta, (row,) = pages.unpack()
        self.assertIn("일부 기록", render(meta, [row]))
        for change in (dict(probe_mode=4), dict(probe_state=0), dict(probe_start_ms=1), dict(probe_expected=22),
                       dict(probe_attempts=1, probe_rejected=1), dict(qt_status=11), dict(qt_status=3),
                       dict(ce_status=10), dict(qt_hover_sent=1), dict(ce_hover_seen=1), dict(ce_hover_sent=3),
                       dict(qt_sent=22), dict(ce_up=2), dict(ce_sent=1, ce_hover_sent=2, ce_hover_seen=1),
                       dict(qt_up=1), dict(ce_accepted=1), dict(qt_down_n=-1),
                       dict(qt_forwarded=1), dict(ce_nonzero_n=1), dict(ce_start_ms=6200, ce_end_ms=6100)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_row({**row, **change}, "CP26")
        two = HEAD26[:7] + bytes([2]) + HEAD26[8:]
        first = two + AB + bytes.fromhex("03 00 00 00 04 02")  # in progress, 1 DOWN
        for wire in (HEAD26 + AB + bytes(3), HEAD26 + VISIT + bytes(4), HEAD24 + AB,
                     HEAD25 + AB + bytes(4), HEAD26[:6] + bytes([24]) + HEAD26[7:] + AB + bytes(4),
                     first + bytes(31) + bytes.fromhex("02 00 00 00 01"),  # count decreases
                     first + bytes(31) + bytes.fromhex("01 00 00 00 03")):  # state rolls back
            with self.subTest(wire=wire[-10:]), self.assertRaises(ValueError):
                pages = Pages()
                pages.add(one_page(wire))
                pages.unpack()

    def test_cp25_one_visit(self):
        # Hand-encoded CP25. Three gaps in one sample, the last two have
        # no sync callbacks. An encoded age of one means zero milliseconds.
        three = VISIT.replace(bytes.fromhex("ac 02 02 00 00"), bytes.fromhex("ac 02 06 00 00"))
        detail = bytes.fromhex(
            "00 c0 7f 9e 02 02 02 04 04 1a "  # n=1, before/after 1ms, after/draw 2ms
            "84 02 d8 09 04 02 "        # gap2=130ms, end=620ms
            "dc 01 90 03 02 02")       # gap3=110ms, end=200ms
        pages = Pages()
        pages.add(one_page(HEAD25 + three + detail))
        meta, rows = pages.unpack()
        self.assertEqual((meta["version"], len(FORMATS["CP25"])), ("0.1.25", 280))
        self.assertEqual(FORMATS["CP25"][:248], FORMATS["CP24"])
        row, = rows
        self.assertEqual((row["probe_mode"], row["gap_after_age"], row["gap3_draw_age"]), (4, 13, 1))
        with TemporaryDirectory() as tmp:
            html = export(pages, tmp).read_text(encoding="utf-8")
            for label in ("24초 통합 진단 · One visit", 'id="visit"', "일부 기록", "기록 없음",
                          "왼쪽 짧게 2회", "SendInput 미시도 · 호출 0회", "새 접촉 0건 · 전달 호출 0회",
                          "동기화 종료 표식 확인 1장 / 시작 표식 확인 1장", "상세 기록 3건 · 나머지 0건",
                          "1ms / 2ms</td><td>10ms", "130ms", "110ms", "—</td><td>0ms"):
                self.assertIn(label, html)
            self.assertNotIn("Drag left once", html)
        for change in (dict(probe_mode=1), dict(probe_state=1), dict(probe_attempts=1, probe_rejected=1),
                       dict(probe_sent=1), dict(probe_expected=22), dict(after_sync_n=2), dict(sync_body_ms=3),
                       dict(post_sync_max_ms=5), dict(gap_after_age=15), dict(gap_after_age=10),
                       dict(gap2_ms=151), dict(gap2_end_ms=129), dict(gap2_ms=109), dict(gap3_ms=100),
                       dict(gap3_ms=0), dict(gap2_sync_age=1, gap2_draw_age=2), dict(gap2_after_age=1),
                       dict(gap3_draw_age=0), dict(swap_long=2), dict(visit_counts_0=65536),
                       dict(visit_dirs_0=1), dict(visit_dirs_0=32), dict(route_zero_n=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_row({**row, **change}, "CP25")
        for wire in (HEAD25 + MANUAL + bytes(4), HEAD24 + VISIT, HEAD25 + VISIT + bytes(3),
                     HEAD25[:6] + bytes([10]) + HEAD25[7:] + VISIT + bytes(4)):
            with self.assertRaises(ValueError):
                bad = Pages()
                bad.add(one_page(wire))
                bad.unpack()

    def test_cp25_phases_and_counters(self):
        pages = Pages()
        # New contact in phase 0. Six routing calls, split between 0 and nonzero returns.
        extra = bytes.fromhex("41 30 00 00 a2 84 03 02 02 0a")
        two = HEAD25[:7] + bytes([2]) + HEAD25[8:]
        pages.add(one_page(two + VISIT + bytes(4) + PRESS + extra))
        meta, rows = pages.unpack()
        sample = rows[-1]
        self.assertEqual((sample["visit_counts_0"], sample["visit_dirs_0"]), (0x6111, 1))
        html = render(meta, rows)
        self.assertIn("0은 1회, 0 이외는 5회", html)
        self.assertIn("동기화 종료 표식과 연결된 영상이 없어", html)
        self.assertIn("첫 지도 누름", html)
        self.assertNotIn("10초 터치 시험", html)
        # One press in 4–8s releases in 8–12s. Counts stay in separate bins.
        crossing = dict(sample, end_ms=8300, visit_counts_0=0, visit_dirs_0=0,
                        visit_counts_1=0x6101, visit_dirs_1=17, visit_counts_2=16)
        validate_row(crossing, "CP25")
        html = render(meta, [crossing])
        self.assertIn("경계·해제 확인", html)
        self.assertIn("왼쪽 · 짧음·불명확", html)
        self.assertIn("전체가 이 단계에 속하는 유효 표본 없음", html)
        saturated = dict(sample, end_ms=4000, visit_counts_0=0x611f, probe_down_n=17)
        validate_row(saturated, "CP25")
        self.assertIn("15+ / 1", render(meta, [saturated]))
        with self.assertRaises(ValueError):
            validate_row(dict(saturated, probe_down_n=14), "CP25")
        for change in (dict(visit_dirs_0=2), dict(visit_counts_0=0x6201), dict(route_nonzero_n=4)):
            with self.assertRaises(ValueError):
                validate_visit_transition(sample, {**sample, **change})

    def test_mixed_session_intake(self):
        batch = Sessions()
        visit = one_page(HEAD25 + VISIT + bytes(4))
        manual = one_page(HEAD24 + MANUAL)
        complete = batch.add(visit)
        other = batch.add(manual)
        batch.add(visit)
        self.assertEqual(batch.duplicates[complete.key], 1)
        self.assertEqual(len(batch.groups), 2)
        self.assertFalse(batch.problem(complete))
        batch.add(altered(visit))
        self.assertIn("서로 다릅니다", batch.problem(complete))
        self.assertFalse(batch.problem(other))
        damaged = Sessions()
        self.assertIn("검사값", damaged.problem(damaged.add(altered(visit))))
        # Missing input can be completed without clearing a different session.
        partial = batch.add("CP25:11223344:001:002:" + base64.b32encode(bytes(CHUNK)).decode())
        self.assertEqual(batch.problem(partial), "누락된 페이지 2")
        self.assertFalse(batch.problem(other))

    def test_cp24_frozen_and_unavailable_lookups(self):
        head = struct.pack("<4s4BIhhI", b"CP24", 1, 1, 10, 1, 14, 100, 150, 1)
        pages = Pages()
        pages.add(one_page(head + BLIND + COORD))
        _, (first,) = pages.unpack()
        repeated = dict(first, end_ms=2000)
        html = _path_evidence([first, repeated])
        self.assertIn("원래 좌표 0/21건 · 변환 후 21/21건", html)
        self.assertIn("21점 모두 왕복 일치 1/1회", html)
        unavailable = dict(first, live_ms=3000, coord_flags=0, live_target_flags=0,
                           mapped_own=0, raw_null=0, coord_round_trips=0)
        self.assertIn("원래 좌표 조회 없음 · 변환 후 조회 없음", _path_evidence([unavailable]))
        self.assertIn("21점 모두 왕복 일치 1/2회", _path_evidence([first, repeated, unavailable]))

    def test_cp24_coordinates_and_export(self):
        head = struct.pack("<4s4BIhhI", b"CP24", 1, 1, 10, 3, 14, 100, 150, 1)
        # One conversion failed in the middle snapshot, 17 of the remaining
        # 20 round-tripped correctly. Return to the initial snapshot at 2s.
        changed = bytes(27) + bytes.fromhex("80 d0 0f a1 ff 03 ff 01 27 04 06 08 16 02 25 06 08 0a 0a 07")
        end = bytes(19) + bytes.fromhex("02 00 02") + bytes(6) + bytes.fromhex(
            "80 d0 0f a1 ff 03 80 02 28 03 05 07 15 01 26 05 07 09 09 08")
        pages = Pages()
        pages.add(one_page(head + BLIND + COORD + changed + end))
        meta, rows = pages.unpack()
        self.assertEqual((meta["version"], len(FORMATS["CP24"])), ("0.1.24", 248))
        self.assertEqual(FORMATS["CP24"][:224], FORMATS["CP23"])
        self.assertEqual([r["live_ms"] for r in rows], [0, 1000, 2000])
        self.assertEqual([rows[1][k] for k in COORD_FIELDS],
                         [383, 768, 1024, 32758, 32824, 1, 0, 2, 3, 4, 11, 1, 2, 3, 4, 5, 5, 17, 15, 1, 2, 0, 0, 0])
        with TemporaryDirectory() as tmp:
            report = export(pages, tmp)
            html = report.read_text(encoding="utf-8")
            for label in ("CP24 · 0.1.24", "10초 화면 진단", "SendInput 미시도 · 호출 0회",
                          "원래 좌표 0/63건 · 변환 후 44/62건", "21점 모두 왕복 일치 2/3회", "자동 시험 보류",
                          "자동 입력 차단 조건", "GetSystemMetrics 1 × 1", "원래 경로에서 앱 창 0/21점",
                          "연결 전후 화면과 창 비교", "좌표 변환과 WindowFromPoint", "화면에서의 원점 (-10, 56)",
                          "왕복 변환 21/21점 일치", "왕복 변환 17/20점 일치", "좌표 진단 변경 2회",
                          '창 없음(NULL)</th><td>21</td><td>0</td>', '앱 창</th><td>0</td><td>21</td>',
                          '시작 버튼</th><td>창 없음(NULL)</td><td>성공</td><td>앱 창</td><td>일치</td>',
                          "아이폰 수신 여부는 미확인", "Manual reference"):
                self.assertIn(label, html)
            self.assertNotIn("첫 지도 누름", html)
            samples = list(csv.DictReader(report.with_name("samples.csv").read_text(encoding="utf-8-sig").splitlines()))
            self.assertEqual(len(samples), 3)
            self.assertTrue(all(int(s[k]) == r[k] for s, r in zip(samples, rows) for k in COORD_FIELDS))
            self.assertEqual(json.loads(report.with_name("record.json").read_bytes()), dict(meta=meta, rows=rows))
        self.assertIn("변환 후 20/21점만 조회", render(meta, rows[:2]))

    def test_cp24_manual_and_auto(self):
        head = struct.pack("<4s4BIhhI", b"CP24", 1, 1, 10, 3, 14, 100, 150, 1)
        pages = Pages()
        pages.add(one_page(head + MANUAL + PRESS + bytes(31)))
        meta, rows = pages.unpack()
        self.assertEqual([r["manual_flags"] for r in rows], [0, 7, 7])
        html = render(meta, rows)
        for label in ("10초 터치 시험 · 수동 기준", "Qt에서 눌림·이동·해제를 관측",
                      "새 접촉 1건 · 전달 호출 6회", "아이폰 수신 여부는 미확인", "실제 지도 이동을 화면에서 확인하세요",
                      "첫 지도 누름</th><td>다른 스레드의 창</td><td>성공</td><td>같은 GUI 스레드의 다른 창</td><td>불일치"):
            self.assertIn(label, html)
        self.assertIn("관측되지 않음", render(meta, rows[:1]))
        self.assertIn("DiPO 전달 호출은 없습니다", render(meta, [dict(rows[-1], probe_forwarded=0)]))
        pages = Pages()
        auto = WINDOW20 + bytes.fromhex("03 80 04 0a 2c 00") + bytes(9)
        pages.add(one_page(HEAD24 + auto))
        meta, rows = pages.unpack()
        html = render(meta, rows)
        self.assertIn("자동 입력이 차단됐습니다", html)
        self.assertIn("추가 좌표 진단을 실행하지 않습니다", html)
        self.assertNotIn("좌표 · 0/21점 조회", html)
        with self.assertRaises(ValueError):
            validate_row(dict(rows[0], coord_flags=1), "CP24")

    def test_cp24_missing_apis_and_null(self):
        pages = Pages()
        pages.add(one_page(HEAD24 + BLIND + COORD))
        meta, rows = pages.unpack()
        base = dict(rows[0], **dict.fromkeys(COORD_FIELDS, 0))
        row = dict(base, live_target_flags=0, start_flags=1, probe_apis=0)
        validate_row(row, "CP24")
        html = render(meta, [row])
        self.assertIn("원래 경로를 조회하지 못했습니다", html)
        self.assertIn("시작 버튼</th><td>조회 안 됨</td><td>함수 없음", html)
        self.assertNotIn("원래 경로에서 앱 창 0/21점", html)
        # A successful point round trip is independent of WindowFromPoint.
        validate_row(dict(row, coord_flags=6, start_flags=15), "CP24")
        raw_only = dict(base, coord_flags=64, raw_null=21)
        validate_row(raw_only, "CP24")
        self.assertIn("변환 후 조회된 지점이 없습니다", render(meta, [raw_only]))
        nulls = dict(rows[0], mapped_own=0, mapped_null=21)
        validate_row(nulls, "CP24")
        self.assertIn("두 경로 모두 21곳에서 창을 찾지 못했습니다", render(meta, [nulls]))

    def test_cp24_invalid_snapshots(self):
        pages = Pages()
        pages.add(one_page(HEAD24 + BLIND + COORD))
        row = pages.unpack()[1][0]
        for change in (dict(coord_flags=512), dict(client_w=0), dict(client_h=65536), dict(coord_origin_x_bias=-1),
                       dict(coord_origin_y_bias=65536), dict(raw_null=20), dict(raw_null=22), dict(raw_null=20, raw_own=1),
                       dict(mapped_own=22), dict(mapped_own=20), dict(coord_round_trips=22), dict(probe_apis=0),
                       dict(start_flags=2), dict(start_flags=5), dict(start_flags=11), dict(start_flags=16),
                       dict(start_raw=7), dict(start_mapped=7), dict(start_raw=0), dict(start_mapped=0),
                       dict(start_flags=1), dict(manual_flags=1), dict(probe_mode=1, manual_flags=1),
                       dict(manual_raw=1), dict(manual_mapped=1), dict(start_raw=3, coord_flags=503),
                       dict(raw_null=20, raw_gui=1, coord_flags=503), dict(mapped_own=20, mapped_other=1, probe_apis=8),
                       dict(live_target_flags=15), *(dict(coord_flags=511 ^ bit) for bit in (1, 2, 4, 16, 32, 64, 128, 256))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_row({**row, **change}, "CP24")
        two = struct.pack("<4s4BIhhI", b"CP24", 1, 1, 10, 2, 9, 100, 150, 1)
        three = struct.pack("<4s4BIhhI", b"CP24", 1, 1, 10, 3, 9, 100, 150, 1)
        for data in (HEAD24 + BLIND + COORD[:-1], HEAD24 + BLIND + COORD + b"\x00",
                     two + BLIND + COORD + bytes(28) + bytes.fromhex("00 00 10 01"),
                     two + MANUAL + bytes(28) + bytes.fromhex("02 00 00 02"),
                     three + MANUAL + PRESS + bytes(28) + bytes.fromhex("00 00 e0 0d 09 07")):
            with self.assertRaises(ValueError):
                bad = Pages()
                bad.add(one_page(data))
                bad.unpack()

    def test_cp23_screen_and_export(self):
        head = struct.pack("<4s4BIhhI", b"CP23", 1, 1, 10, 3, 14, 100, 150, 1)
        # A temporary change to 768 x 1024 and 0/21, then back. Test
        # negative deltas and ensure the intermediate change is reported.
        changed = bytes(25) + bytes.fromhex("06 00 e0 fe 0b fe 0f 3f 29 d0 0f")
        end = bytes(19) + bytes.fromhex("02 00 02 00 00 00 00 06 00 e0 fd 0b fd 0f 40 2a d0 0f")
        pages = Pages()
        pages.add(one_page(head + SCREEN + changed + end))
        meta, rows = pages.unpack()
        self.assertEqual((meta["version"], len(FORMATS["CP23"])), ("0.1.23", 224))
        self.assertEqual(FORMATS["CP23"][:176], FORMATS["CP22"])
        self.assertEqual([r["live_metrics_w"] for r in rows], [1, 768, 1])
        self.assertEqual([r["live_path_matches"] for r in rows], [21, 0, 21])
        self.assertEqual([r["live_ms"] for r in rows], [0, 1000, 2000])
        self.assertEqual(rows[-1]["before_window_x_bias"], 32758)
        self.assertEqual(rows[-1]["probe_state"], 4)
        for flags, verdict in ((51, "미실행"), (55, "불일치"), (63, "일치")):
            sample = {**rows[0], "live_target_flags": flags}
            validate_row(sample, "CP23")
            self.assertIn(f'앱 창 소유 스레드와 GUI</th><td>—</td><td>{verdict}</td>', render(meta, [sample]))
        with TemporaryDirectory() as temp:
            report = export(pages, temp)
            html = report.read_text(encoding="utf-8")
            for label in ("CP23 · 0.1.23", "10초 화면 진단", "읽기 전용", "SendInput 미시도 · 호출 0회",
                          "연결 전후 화면과 창 비교", "GetSystemMetrics가 1 × 1", "GetDeviceCaps의 결과가 서로 다른", "측정값 없음",
                          "768 × 1024 · (-10, 56)", "748 × 856 · (10, 56)", "GL 뷰포트", "표본 없음",
                          "21/21점 일치", "1초 · GetSystemMetrics · 1 × 1 → 768 × 1024",
                          "2초 · 앱 창의 경로 일치 · 0/21점 일치 → 21/21점 일치", "실제 터치 좌표 범위"):
                self.assertIn(label, html)
            for label in ("실제 지도 이동을 화면에서 확인하세요", "Qt 이동을 확인하지 못했습니다", "수동 기준"):
                self.assertNotIn(label, html)
            samples = list(csv.DictReader(report.with_name("samples.csv").read_text(encoding="utf-8-sig").splitlines()))
            self.assertTrue(all(int(sample[k]) == r[k] for sample, r in zip(samples, rows)
                                for k in BEFORE_FIELDS + LIVE_FIELDS))

    def test_cp23_other_modes(self):
        for tail, label in (("03 00 02 08 00", "수동 기준"), ("03 80 04 08 2c 00", "자동 드래그")):
            pages = Pages()
            pages.add(one_page(HEAD23 + WINDOW20 + bytes.fromhex(tail) + bytes(6)))
            meta, rows = pages.unpack()
            html = render(meta, rows)
            self.assertIn("10초 터치 시험 · " + label, html)
            self.assertIn("연결 전후 화면과 창 비교", html)
            self.assertIn("실제 지도 이동을 화면에서 확인하세요", html)
            self.assertNotIn("연결 중 변경", html)

    def test_cp23_invalid_snapshots(self):
        pages = Pages()
        pages.add(one_page(HEAD23 + SCREEN))
        row = pages.unpack()[1][0]
        for key, value in (("probe_mode", 4), ("probe_attempts", 1), ("probe_sent", 1), ("probe_expected", 22),
                           ("probe_state", 1), ("probe_state", 2), ("probe_state", 5), ("probe_state", 7),
                           ("before_mask", 4096), ("before_mask", 1886), ("before_gl_w", 1), ("before_qt_w", 0),
                           ("before_target_flags", 1), ("before_path_matches", 3), ("before_ms", 1),
                           ("live_gdi_w", 65536), ("live_window_y_bias", -1), ("live_path_matches", 22),
                           ("live_target_flags", 64), ("live_target_flags", 62), ("live_target_flags", 59),
                           ("live_target_flags", 47), ("live_target_flags", 31), ("live_path_matches", 20),
                           ("live_ms", -1)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                validate_row({**row, key: value}, "CP23")
        two = struct.pack("<4s4BIhhI", b"CP23", 1, 1, 10, 2, 9, 100, 150, 1)
        three = struct.pack("<4s4BIhhI", b"CP23", 1, 1, 10, 3, 9, 100, 150, 1)
        for data in (HEAD23 + SCREEN[:-1], HEAD23 + SCREEN + bytes(1), HEAD22 + WINDOW20 + bytes.fromhex("03 00 06 08 00"),
                     HEAD23[:6] + bytes([60]) + HEAD23[7:] + SCREEN,
                     two + SCREEN + bytes(22) + bytes.fromhex("02 00 00 02 00 00 00"),
                     three + SCREEN + bytes(27) + bytes.fromhex("80 04") + bytes(27) + bytes.fromhex("80 01")):
            with self.assertRaises(ValueError):
                bad = Pages()
                bad.add(one_page(data))
                bad.unpack()

    def test_cp22_snapshot_and_export(self):
        # Independent 10-second wire vector. The first UP failed and its one retry succeeded.
        head = struct.pack("<4s4BIhhI", b"CP22", 1, 0, 10, 10, 49, 100, 150, 1)
        start = DIRECT + TIMINGS + bytes(7) + bytes.fromhex(
            "0b 80 04 02 fe 03 2c 1f fe 0f fe 0b 02 80 0c 80 10")
        drag = bytes(19) + bytes.fromhex("f2 3d 04 2c 02 02 28 02 02 02 a0 1f c0 25 e0 2e 04 02")
        end = bytes(19) + bytes.fromhex("02 00 02 00")
        pages = Pages()
        pages.add(one_page(head + start + bytes(22) + drag + bytes(22) * 6 + end))
        meta, rows = pages.unpack()
        self.assertEqual((meta["version"], meta["requested_s"], meta["partial"]), ("0.1.22", 10, False))
        self.assertEqual(len(FORMATS["CP22"]), 176)
        self.assertEqual(FORMATS["CP22"][:168], FORMATS["CP21"])
        self.assertEqual([row["probe_attempts"] for row in rows], [0, 0] + [23] * 8)
        self.assertEqual([rows[-1][k] for k in PROBE_DETAIL_FIELDS], [1023, 767, 1, 768, 1024, 23, 2, 1])
        with TemporaryDirectory() as tmp:
            report = export(pages, tmp)
            html = report.read_text(encoding="utf8")
            for label in ("CP22 · 0.1.22", "전체 입력 수락", "전체 시도 23회", "해제(UP) 재시도 수락",
                          "입력 수락 22/22건", "거절 1회", "창 확인 경로 CE GUI 스레드", "768 × 1024 · 통과",
                          "드래그 경로 검사 통과", "실제 지도 이동을 화면에서 확인하세요."):
                self.assertIn(label, html)
            self.assertEqual(json.loads(report.with_name("record.json").read_bytes()), dict(meta=meta, rows=rows))
            with report.with_name("samples.csv").open(encoding="utf-8-sig", newline="") as f:
                samples = list(csv.DictReader(f))
            self.assertEqual(len(samples), len(rows))
            for row, sample in zip(rows, samples):
                self.assertTrue(all(int(sample[k]) == row[k] for k in PROBE_DETAIL_FIELDS))

    def test_cp22_probe_diagnosis(self):
        pages = Pages()
        pages.add(one_page(HEAD22 + WINDOW20 + bytes.fromhex("03 80 04 08 2c 00")))
        meta, rows = pages.unpack()

        def report(**values):
            row = {**rows[0], **{"probe_" + k: v for k, v in values.items()}}
            validate_row(row, "CP22")
            return render(meta, [row])

        html = report(state=5, reason=2, apis=575, caps=227)
        for label in ("SendInput 미시도", "화면 크기 미실행", "전면 창 조회 미실행", "창 확인 경로 선택 안 됨",
                      "사용 불가 · GetCurrentThreadId, QThread::currentThreadId, QWindow::winId"):
            self.assertIn(label, html)
        self.assertNotIn("첫 누름(DOWN) 거절", html)
        html = report(state=5, reason=3, apis=1023, checks=23, route=2, width=800, height=480)
        self.assertIn("800 × 480 · 실패", html)
        self.assertIn("창 확인 경로 Qt GUI 스레드", html)
        self.assertIn("전면 창 조회 미실행", html)
        html = report(state=6, reason=4, apis=959, checks=564, route=3, width=768, height=1024, caps=239)
        for label in ("창 확인 경로 Qt 창의 소유 스레드", "전면 창 조회 통과", "창 소유권 검사 실패",
                      "드래그 경로 검사 미실행", "CE GUI 스레드 조회 미실행", "Qt GUI 스레드 조회 실패"):
            self.assertIn(label, html)
        self.assertIn("드래그 경로 검사 실패", report(state=6, reason=4, checks=624))
        self.assertIn("전면 창 조회 실패", report(state=6, reason=4, checks=528))
        self.assertIn("스레드 식별 결과 충돌", report(state=6, reason=15, checks=259))
        html = report(state=7, reason=9, attempts=1, rejected=1)
        self.assertIn("첫 누름(DOWN) 거절", html)
        self.assertNotIn("SendInput 미시도", html)
        self.assertIn("이동(MOVE) 거절", report(state=7, reason=9, sent=6, attempts=7, rejected=1,
                                            up=1, up_attempts=1))
        self.assertIn("해제(UP) 재시도 거절", report(state=7, reason=10, sent=21, attempts=23, rejected=2,
                                                 up_attempts=2))
        self.assertIn("드래그 미완료", report(state=6, reason=6, sent=6, attempts=6, up=1, up_attempts=1))
        html = report(sent=22, attempts=22, up=1, up_attempts=1)
        self.assertIn("Qt 눌림이 관측되지 않았습니다", html)
        self.assertNotIn("해제(UP) 재시도", html)
        self.assertIn("Qt 이동은 관측됐지만 DiPO 전달 호출이 없습니다.",
                      report(sent=22, attempts=22, up=1, up_attempts=1, down_n=1, move_n=17, release_n=1))
        self.assertIn("수동 기준", report(mode=1, expected=0))

    def test_cp22_malformed_snapshots(self):
        first = WINDOW20 + bytes.fromhex("03 80 04 08 2c 00")
        pages = Pages()
        pages.add(one_page(HEAD22 + first))
        row = pages.unpack()[1][0]
        for field, limit in zip(PROBE_DETAIL_FIELDS, (1023, 1023, 3, 65535, 65535, 23, 2, 3)):
            for value in (-1, limit + 1):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    validate_row({**row, field: value}, "CP22")
        for invalid in (dict(attempts=1), dict(up=1), dict(attempts=1, up_attempts=1, rejected=1),
                        dict(sent=2, attempts=2, up_attempts=1), dict(sent=22, attempts=22),
                        dict(sent=3, attempts=5, rejected=2), dict(mode=1, expected=0, attempts=1, rejected=1)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_row({**row, **{"probe_" + k: v for k, v in invalid.items()}}, "CP22")
        two = struct.pack("<4s4BIhhI", b"CP22", 1, 1, 10, 2, 9, 100, 150, 1)
        rejected = first[:-1] + bytes.fromhex("a0 02 02")
        for data in (HEAD22 + first[:-1], HEAD22 + first + bytes(1), HEAD21 + first,
                     HEAD22[:6] + bytes([30]) + HEAD22[7:] + first,
                     two + rejected + bytes(21) + bytes.fromhex("a0 01 01")):
            with self.subTest(data=data), self.assertRaises(ValueError):
                pages = Pages()
                pages.add(one_page(data))
                pages.unpack()

    def test_cp21_preflight_block(self):
        # Match the legacy preflight signal, without embedding a captured session.
        pages = Pages()
        pages.add(one_page(HEAD21 + WINDOW20 + bytes.fromhex("0f 80 04 0a 04 c6 03 2c")))
        meta, rows = pages.unpack()
        html = render(meta, [{**rows[0], "qt_flags": 1}])
        for label in ("SendInput 미시도", "해상도와 창 소유권을 검사하지 않았습니다", "GUI 스레드 ID",
                      "스레드 비교 결과가 없어", "정확한 원인은 알 수 없습니다"):
            self.assertIn(label, html)
        self.assertNotIn("첫 누름(DOWN) 거절", html)
        self.assertNotIn("스레드 비교 결과가 없어", render(meta, rows))

    def test_cp21_snapshot_and_export(self):
        # 10 one-second windows. Countdown, one 400 ms gesture, observation, finish.
        head = struct.pack("<4s4BIhhI", b"CP21", 1, 0, 10, 10, 49, 100, 150, 1)
        start = DIRECT + TIMINGS + bytes(7) + bytes.fromhex("0b 80 04 02 fe 03 2c")
        drag = bytes(19) + bytes.fromhex("f2 3d 04 2c 02 02 28 02 02 02 a0 1f c0 25")
        end = bytes(19) + bytes.fromhex("02 00 02")
        pages = Pages()
        pages.add(one_page(head + start + bytes(21) + drag + bytes(21) * 6 + end))
        meta, rows = pages.unpack()
        self.assertEqual((meta["version"], meta["requested_s"], meta["partial"]), ("0.1.21", 10, False))
        self.assertEqual(len(FORMATS["CP21"]), 168)
        self.assertEqual(FORMATS["CP21"][:152], FORMATS["CP20"])
        self.assertEqual([r["probe_state"] for r in rows], [1, 1] + [3] * 7 + [4])
        self.assertEqual([rows[-1][k] for k in PROBE_FIELDS],
                         [2, 4, 0, 255, 22, 1, 1, 20, 1, 0, 1, 1, 2000, 2400, 0, 22])
        with TemporaryDirectory() as tmp:
            report = export(pages, tmp)
            html = report.read_text(encoding="utf8")
            for label in ("CP21 · 0.1.21", "10초 터치 시험 · 자동 드래그", "시작 2초 · 종료 2.4초",
                          "운영체제", "입력 수락 22/22건 · 해제 수락", "눌림 1회 · 이동 20회 · 해제 1회",
                          "새 접촉 1건 · 전달 호출 1회", "GetAsyncKeyState", "실제 지도 이동을 화면에서 확인하세요."):
                self.assertIn(label, html)
            self.assertNotIn("최종 상태가 확인되지 않았습니다", html)
            self.assertEqual(json.loads(report.with_name("record.json").read_bytes()), dict(meta=meta, rows=rows))
            with report.with_name("samples.csv").open(encoding="utf-8-sig", newline="") as f:
                samples = list(csv.DictReader(f))
            self.assertTrue(all(int(sample[k]) == r[k] for sample, r in zip(samples, rows) for k in PROBE_FIELDS))

    def test_cp21_input_paths_and_failures(self):
        manual = bytes.fromhex("03 00 02 08")
        auto = bytes.fromhex("03 80 04 08 2c")
        for tail, label in ((manual, "수동 기준"), (auto, "자동 드래그"),
                            (bytes.fromhex("83 80 04 08 28 2c"), "DiPO 전달 호출이 없습니다."),
                            (bytes.fromhex("03 88 04 08 02 2c"), "Qt 이동을 확인하지 못했습니다."),
                            (bytes.fromhex("07 80 04 0a 02 2c"), "지원 조건 미충족"),
                            (bytes.fromhex("07 80 04 0c 0c 2c"), "사용자가 중지함"),
                            (bytes.fromhex("17 80 04 0e 14 2a 2c"), "운영체제가 해제 거절")):
            with self.subTest(tail=tail):
                pages = Pages()
                pages.add(one_page(HEAD21 + WINDOW20 + tail))
                html = render(*pages.unpack())
                self.assertIn(label, html)
                self.assertIn("실제 지도 이동을 화면에서 확인하세요.", html)
                self.assertIn("최종 상태가 확인되지 않았습니다", html)
        meta, rows = pages.unpack()
        for reason, label in enumerate(PROBE_REASONS[1:], 1):
            self.assertIn(label, render(meta, [{**rows[0], "probe_reason": reason}]))

    def test_probe_full_gap(self):
        gap = b"\xff" * 4 + b"\xf0\x2e" + b"\x01" * 31
        for width in (2, 3, 1, 2, 2, 3, 2, 2):
            gap += b"\xff" * width + b"\x01" * (width * 8)
        detail = b"\xff" + b"\x01" * 8
        group = b"\xff" * 3 + b"\x01" * 24
        for head, tail in ((HEAD21, b""), (HEAD22, detail), (HEAD23, detail + group * 2), (HEAD24, detail + group * 3)):
            with self.subTest(head=head):
                pages = Pages()
                pages.add(one_page(head + gap + tail))
                meta, rows = pages.unpack()
                self.assertTrue(all(v == -1 for k, v in rows[0].items() if k.startswith("probe_")))
                self.assertIn("유효한 기록이 없어" if head in (HEAD23, HEAD24) else "유효한 터치 기록이 없어",
                              render(meta, rows))

    def test_cp21_malformed_snapshots(self):
        auto = bytes.fromhex("13 80 04 06 2c 2c")
        manual = bytes.fromhex("03 00 02 08")
        first = WINDOW20 + auto
        pages = Pages()
        pages.add(one_page(HEAD21 + first))
        row = pages.unpack()[1][0]
        for key, value in (("mode", 0), ("mode", 3), ("state", 0), ("state", 8), ("reason", 16),
                           ("caps", 256), ("sent", 33), ("up", 2), ("expected", 0), ("active", 2),
                           ("release_n", -1), ("move_n", 1000001)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_row({**row, "probe_" + key: value}, "CP21")
        two = struct.pack("<4s4BIhhI", b"CP21", 1, 1, 10, 2, 9, 100, 150, 1)
        for data in (HEAD21 + first[:-1], HEAD21 + first + bytes(1), HEAD21 + WINDOW20,
                     HEAD21 + WINDOW20 + bytes.fromhex("13 00 02 08 02"),
                     HEAD21[:6] + bytes([60]) + HEAD21[7:] + first,
                     HEAD21.replace(b"CP21", b"CP20") + WINDOW20,
                     two + first + bytes(19) + bytes.fromhex("10 00 01"),
                     two + WINDOW20 + manual + bytes(19) + bytes.fromhex("01 80 02 2c")):
            with self.subTest(data=data), self.assertRaises(ValueError):
                pages = Pages()
                pages.add(one_page(data))
                pages.unpack()

    def test_probe_transport_limit(self):
        for fmt, size, total in (("CP21", 63666, 173), ("CP22", 66691, 181), ("CP23", 84841, 230), ("CP24", 93916, 254),
                                 ("CP25", 106016, 287), ("CP26", 106016, 287), ("CP27", 106016, 287),
                                 ("CP28", 106016, 287), ("CP29", 106016, 287), ("CP30", 106016, 287),
                                 ("CP31", 106016, 287)):
            with self.subTest(fmt=fmt):
                self.check_probe_transport(fmt, size, total)

    def check_probe_transport(self, fmt, size, total):
        self.assertEqual(MAX_BYTES[fmt], size)
        last = MAX_BYTES[fmt] - (total - 1) * CHUNK

        def page(i, n):
            return f"{fmt}:11223344:{i:03}:{total}:" + base64.b32encode(bytes(n)).decode().rstrip("=")

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "pages.txt"
            path.write_bytes(("\r\n".join(page(i, last if i == total else CHUNK) for i in range(total, 0, -1))
                              + "\r\n").encode("utf-8-sig"))
            pages = Pages()
            for text in read_file(path):
                pages.add(text)
            self.assertFalse(pages.missing)
            self.assertEqual(len(pages.parts), total)
            path.write_bytes(bytes(180 * 1024 + 1))
            with self.assertRaises(ValueError):
                read_file(path)
        for text in (page(total, last + 1), page(1, CHUNK).replace(f":{total}:", f":{total + 1}:"),
                     f"{fmt}:11223344:01:01:AA"):
            with self.assertRaises(ValueError):
                Pages().add(text)

    def test_cp20_profile_and_event(self):
        pages = Pages()
        pages.add(one_page(HEAD20 + WINDOW20))
        meta, rows = pages.unpack()
        self.assertEqual((meta["version"], len(FORMATS["CP20"])), ("0.1.20", 152))
        self.assertEqual(FORMATS["CP20"][:112], FORMATS["CP19"])
        self.assertEqual([rows[0][k] for k in PROFILE_FIELDS],
                         [0, 3, 4, 1, 1, 0, 0, 1, 0, 1, 3, 2, 0, 1, 100, 40, 1, 20, 0, 0, 0, 0, 1, 0])
        self.assertEqual([rows[0][k] for k in GAP_FIELDS],
                         [150, 31, 1, 1, 144, 3, 19, 17, 15, 30, 13, 10, 7, 22, 12, 900])
        with TemporaryDirectory() as tmp:
            report = export(pages, tmp)
            html = report.read_text(encoding="utf8")
            for label in ("CP20 · 0.1.20", "Move on · Retry 16 ms", "이동 필터 설치 1/1구간", "연속 터치 1초",
                          "5.00 FPS", "영상 전달 전 생략 6장", "생략 100회 (71.4%)", "영상 알림 · 터치",
                          "0.9초", "17ms / 3ms", "22ms", 'data-gap-at="0"', "20.0ms"):
                self.assertIn(label, html)
            self.assertEqual(json.loads(report.with_name("record.json").read_bytes()), dict(meta=meta, rows=rows))
            with report.with_name("samples.csv").open(encoding="utf-8-sig", newline="") as f:
                sample, = csv.DictReader(f)
            self.assertTrue(all(sample[k] == str(rows[0][k]) for k in PROFILE_FIELDS + GAP_FIELDS))

    def test_cp20_optional_stages_and_profiles(self):
        for profile in range(4):
            with self.subTest(profile=profile):
                pages = Pages()
                mask = bytes([1, 0, 0, profile * 2]) if profile else bytes(3)
                pages.add(one_page(HEAD20 + DIRECT + TIMINGS + bytes(2) + mask + bytes(2)))
                html = render(*pages.unpack())
                self.assertIn("Move off" if profile & 1 else "Move on", html)
                self.assertIn("Retry 40 ms" if profile & 2 else "Retry 16 ms", html)
                self.assertIn("이동 필터 설치가 확인되지 않아", html)
                self.assertIn("100ms 초과 교환 공백 · 0회", html)
                self.assertIn("입력량과 터치 조건을 모두 만족한 구간이 없습니다.", html)
        gap = b"\xff" * 4 + b"\xf0\x2e" + b"\x01" * 31
        for width in (2, 3, 1, 2, 2, 3, 2):
            gap += b"\xff" * width + b"\x01" * (width * 8)
        pages = Pages()
        pages.add(one_page(HEAD20 + gap))
        meta, rows = pages.unpack()
        self.assertTrue(all(rows[0][k] == -1 for k in PROFILE_FIELDS + GAP_FIELDS))
        self.assertNotIn('id="profile"', render(meta, rows))

    def test_cp20_malformed_profiles_and_gaps(self):
        pages = Pages()
        pages.add(one_page(HEAD20 + WINDOW20))
        row = pages.unpack()[1][0]
        for key, value in (("profile", 4), ("qt_flags", 8), ("first_timer", 1), ("retry_signal", 1),
                           ("retry_early", 2), ("skip_newer", -1), ("hud_writes", -1), ("sync_gt40", 2),
                           ("sync_gt16", 2), ("signal_wait_ms", 1000), ("move_wait_ms", 1), ("move_wait_n", 1),
                           ("gap_ms", 100), ("gap_flags", 32), ("gap_flags", 30), ("gap_flags", 29),
                           ("gap_flags", 27), ("gap_flags", 15), ("gap_source", 4), ("gap_retries", 0),
                           ("gap_received_ms", 16), ("gap_buf_ms", 9), ("gap_request_ms", 12),
                           ("gap_submit_ms", 11), ("gap_retry_ms", 31), ("gap_retry_ms", 9),
                           ("gap_sync_ms", 9), ("swap_long", 0), ("swap_long", 6), ("max_swap_ms", 149)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                validate_row({**row, key: value}, "CP20")
        # The second row must use the same profile even when all other counters are unchanged.
        head = struct.pack("<4s4BIhhI", b"CP20", 1, 1, 30, 2, 9, 100, 150, 1)
        for wire in (HEAD20 + WINDOW20[:-1], HEAD20 + WINDOW20[:-21], HEAD20 + WINDOW20 + b"\0",
                     head + WINDOW20 + bytes(14) + bytes.fromhex("01 00 00 02 00 00")):
            with self.assertRaises(ValueError):
                pages = Pages()
                pages.add(one_page(wire))
                pages.unpack()

    def test_cp20_transport_limit(self):
        self.assertEqual(MAX_BYTES["CP20"], 57616)
        last = MAX_BYTES["CP20"] - 155 * CHUNK

        def page(i, n):
            return f"CP20:11223344:{i:03}:156:" + base64.b32encode(bytes(n)).decode().rstrip("=")

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "pages.txt"
            path.write_bytes(("\r\n".join(page(i, last if i == 156 else CHUNK) for i in range(156, 0, -1))
                              + "\r\n").encode("utf-8-sig"))
            pages = Pages()
            for text in read_file(path):
                pages.add(text)
            self.assertFalse(pages.missing)
            self.assertEqual(len(pages.parts), 156)
        for text in (page(156, last + 1), page(1, CHUNK).replace(":156:", ":157:"),
                     "CP20:11223344:01:01:AA", "CP20:11223344:001:01:AA"):
            with self.assertRaises(ValueError):
                Pages().add(text)

    def test_cp19_paired_timings_and_exports(self):
        # Two complete groups of deltas. update_n is independent of the rounded UI rate,
        # and the two sides of beforeSynchronizing use a subset of fresh swaps.
        head = struct.pack("<4s4BIhhI", b"CP19", 1, 1, 30, 2, 34, 200, 200, 1)
        changes = bytes.fromhex("ff ef 11 0b 01 09 01 30 30 05 10 1a 01 18 04 08 04")
        pages = Pages()
        pages.add(one_page(head + DIRECT + TIMINGS + UPDATES + NEXT18 + changes))
        meta, rows = pages.unpack()
        self.assertEqual((meta["version"], len(FORMATS["CP19"])), ("0.1.19", 112))
        self.assertEqual(FORMATS["CP19"][:96], FORMATS["CP18"])
        self.assertEqual([rows[0][k] for k in UPDATE_FIELDS], [9, 7, 1, 6, 1, 3, 7, 5, 2, 8, 5, 3, 3, 1, 3, 3])
        self.assertEqual([rows[1][k] for k in UPDATE_FIELDS], [0, 1, 0, 1, 0, 27, 31, 2, 10, 21, 4, 15, 3, 3, 7, 5])
        with TemporaryDirectory() as tmp:
            report = export(pages, tmp)
            html = report.read_text(encoding="utf-8")
            self.assertIn("CP19 · 0.1.19", html)
            self.assertIn("EGL_DIRECT 35장 / 전체 35장 (100.0%)", html)
            self.assertIn("터치 중 Qt WAIT</th><td>4회</td><td>18ms</td><td>4.5ms", html)
            self.assertIn("디코더 알림 병합 9회 · 갱신 보류 8회 (터치 중 7회) · 재요청 1회 (터치 중 1회)", html)
            self.assertIn("WAIT 구간 분리 12장 / 새 영상 교환 35장 (34.3%)", html)
            self.assertIn("영상 update() 호출</th><td>30회</td><td>38ms</td><td>1.3ms</td><td>5ms</td>"
                          "<td>2.3ms</td><td>1.1ms", html)
            self.assertIn("첫 요청 → 동기화</th><td>12회</td><td>29ms</td><td>2.4ms</td><td>5ms", html)
            self.assertIn("동기화 → 그리기</th><td>12회</td><td>18ms</td><td>1.5ms</td><td>3ms", html)
            self.assertIn("터치 중 첫 요청 → 동기화</th><td>4회</td><td>10ms</td><td>2.5ms</td><td>—", html)
            self.assertIn("터치 중 동기화 → 그리기</th><td>4회</td><td>8ms</td><td>2.0ms</td><td>—", html)
            self.assertEqual(json.loads(report.with_name("record.json").read_bytes()), dict(meta=meta, rows=rows))
            with report.with_name("samples.csv").open(encoding="utf-8-sig", newline="") as f:
                samples = list(csv.DictReader(f))
            self.assertEqual(len(samples), 2)
            for sample, row in zip(samples, rows):
                self.assertTrue(all(sample[k] == str(row[k]) for k in UPDATE_FIELDS))

    def test_cp19_missing_zero_and_gap(self):
        for tail, expected in (("00 00", "0회</td><td>—</td><td>—</td><td>—"),
                               ("20 01 02 02", "1회</td><td>0ms</td><td>0.0ms</td><td>0ms")):
            pages = Pages()
            pages.add(one_page(HEAD19 + DIRECT + TIMINGS + bytes.fromhex(tail)))
            html = render(*pages.unpack())
            for label in ("영상 update() 호출", "첫 요청 → 동기화", "동기화 → 그리기"):
                self.assertIn(label + "</th><td>" + expected, html)
        gap = b"\xff" * 4 + b"\xf0\x2e" + b"\x01" * 31
        for width in (2, 3, 1, 2, 2):
            gap += b"\xff" * width + b"\x01" * (width * 8)
        pages = Pages()
        pages.add(one_page(HEAD19 + gap))
        meta, rows = pages.unpack()
        self.assertTrue(all(rows[0][key] == -1 for key in UPDATE_FIELDS))
        self.assertNotIn('id="updates"', render(meta, rows))
        pages = Pages()
        pages.add(one_page(HEAD19 + gap[:-1] + b"\x02"))
        with self.assertRaises(ValueError):
            pages.unpack()

    def test_cp19_reject_bad_masks_and_timings(self):
        for tail in ("", "00", "00 00 00", "01 00 80 00", "00 80 01", "01 00 82 89 7a",
                     "08 00 02", "10 00 02", "04 00 02", "40 00 02", "e0 00 04 06 02",
                     "00 01 0c", "00 20 02", "00 07 02 02 04", "00 19 02 04 02",
                     "00 67 04 06 04 02 06", "00 b9 04 06 04 02 06", "00 80 02"):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                pages = Pages()
                pages.add(one_page(HEAD19 + DIRECT + TIMINGS + bytes.fromhex(tail)))
                pages.unpack()
        # Keep checking inherited CP18 restrictions, even if the new group is valid.
        pages = Pages()
        pages.add(one_page(HEAD19 + DIRECT + bytes.fromhex("00 80 42") + UPDATES))
        with self.assertRaises(ValueError):
            pages.unpack()

    def test_cp19_transport_limit_and_prefix(self):
        self.assertEqual(MAX_BYTES["CP19"], 42491)
        last = MAX_BYTES["CP19"] - 114 * CHUNK

        def page(i, n):
            return f"CP19:11223344:{i:03}:115:" + base64.b32encode(bytes(n)).decode().rstrip("=")

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "pages.txt"
            path.write_text("\n".join(page(i, last if i == 115 else CHUNK) for i in range(115, 0, -1)),
                            encoding="utf-8-sig")
            pages = Pages()
            for text in read_file(path):
                pages.add(text)
            self.assertFalse(pages.missing)
            self.assertEqual(len(pages.parts), 115)
        for text in (page(115, last + 1), page(1, CHUNK).replace(":115:", ":116:"),
                     "CP19:11223344:01:01:AA", "CP19:11223344:01:001:AA",
                     "CP19:11223344:001:01:AA", "CP18:11223344:001:001:AA"):
            with self.subTest(prefix=text[:22]), self.assertRaises(ValueError):
                Pages().add(text)

    def test_cp18_all_fields_and_weighted_costs(self):
        # A second window with 30 swaps. The press was in the preceding window.
        head = struct.pack("<4s4BIhhI", b"CP18", 1, 1, 30, 2, 34, 200, 200, 1)
        pages = Pages()
        pages.add(one_page(head + DIRECT + TIMINGS + NEXT18))
        meta, rows = pages.unpack()
        self.assertEqual((meta["version"], len(FORMATS["CP18"])), ("0.1.18", 96))
        self.assertEqual(FORMATS["CP18"][:80], FORMATS["CP17"])
        self.assertEqual([rows[0][k] for k in BOTTLENECK_FIELDS], [2, 5, 1, 2, 4, 3, 16, 9, 1, 2, 3, 3, 1, 6, 6, 4])
        self.assertEqual([rows[1][k] for k in BOTTLENECK_FIELDS], [0, 0, 0, 0, 28, 27, 68, 4, 0, 1, 11, 11, 3, 12, 7, 6])
        with TemporaryDirectory() as tmp:
            report = export(pages, tmp)
            html = report.read_text(encoding="utf-8")
            self.assertIn("CP18 · 0.1.18", html)
            self.assertNotIn("notify_merged", html)
            self.assertIn("EGL_DIRECT 35장 / 전체 35장 (100.0%)", html)
            self.assertIn("판정 보류 · 일부 기록", html)
            self.assertIn("최근 문제 · 펜스 미지원 · glFinish 동기화 선택", html)
            self.assertIn("EGLImage 재사용 32회 / 재사용과 생성 시도 34회 (94.1%)", html)
            self.assertIn("마지막 유효 구간 말 보유 6개 · 구간 말 최대 6개", html)
            self.assertIn("CarPlay 터치 시작 1회", html)
            self.assertIn("EGLImage 생성</th><td>2회</td><td>5ms</td><td>2.5ms</td><td>—", html)
            self.assertIn("EGLImage 해제</th><td>1회</td><td>2ms</td><td>2.0ms</td><td>—", html)
            self.assertIn("glFinish</th><td>30회</td><td>84ms</td><td>2.8ms</td><td>9ms</td><td>5.3ms</td><td>2.5ms", html)
            self.assertIn("터치 중 Qt Q</th><td>3회</td><td>14ms</td><td>4.7ms</td><td>11ms", html)
            self.assertIn("터치 중 Qt WAIT</th><td>4회</td><td>18ms</td><td>4.5ms</td><td>7ms", html)
            self.assertEqual(json.loads(report.with_name("record.json").read_bytes()), dict(meta=meta, rows=rows))
            with report.with_name("samples.csv").open(encoding="utf-8-sig", newline="") as f:
                samples = list(csv.DictReader(f))
                for sample, row in zip(samples, rows):
                    self.assertEqual(sample["path_label"], "EGL_DIRECT")
                    self.assertTrue(all(sample[k] == str(row[k]) for k in BOTTLENECK_FIELDS))

    def test_cp18_missing_zero_and_gap(self):
        for tail, expected in (("00 00", "0회</td><td>—</td><td>—</td><td>—"),
                               ("20 00 02", "1회</td><td>0ms</td><td>0.0ms</td><td>0ms")):
            pages = Pages()
            pages.add(one_page(HEAD18 + DIRECT + bytes.fromhex(tail)))
            self.assertIn("glFinish</th><td>" + expected, render(*pages.unpack()))
        # A 3000 ms gap carries -1 in every field except span.
        gap = b"\xff" * 4 + b"\xf0\x2e" + b"\x01" * 31
        for width in (2, 3, 1, 2):
            gap += b"\xff" * width + b"\x01" * (width * 8)
        pages = Pages()
        pages.add(one_page(HEAD18 + gap))
        meta, rows = pages.unpack()
        self.assertTrue(all(rows[0][key] == -1 for key in BOTTLENECK_FIELDS))
        self.assertNotIn('id="bottlenecks"', render(meta, rows))
        for broken in (gap[:-1], gap[:-1] + b"\x02"):
            with self.assertRaises(ValueError):
                pages = Pages()
                pages.add(one_page(HEAD18 + broken))
                pages.unpack()

    def test_cp18_reject_bad_timings_and_masks(self):
        for tail in ("", "00", "00 00 00", "00 80", "00 80 42", "10 00 01", "02 00 02", "08 00 02",
                     "20 00 80 00", "20 00 82 89 7a", "e0 00 02 02 04", "e0 00 04 06 02",
                     "00 0e 02 02 04", "00 70 02 06 04", "00 40 02"):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                pages = Pages()
                pages.add(one_page(HEAD18 + DIRECT + bytes.fromhex(tail)))
                pages.unpack()
        head = struct.pack("<4s4BIhhI", b"CP18", 1, 1, 30, 2, 9, 34, 50, 1)
        pages = Pages()
        pages.add(one_page(head + DIRECT + TIMINGS + bytes(9) + bytes.fromhex("80 02 00 00")))
        with self.assertRaisesRegex(ValueError, "누적값"):
            pages.unpack()

    def test_cp18_transport_limit(self):
        self.assertEqual(MAX_BYTES["CP18"], 36441)
        size = MAX_BYTES["CP18"] - 98 * CHUNK
        for n in (size, size + 1):
            page = "CP18:11223344:99:99:" + base64.b32encode(bytes(n)).decode().rstrip("=")
            if n == size:
                pages = Pages()
                pages.add(page)
                self.assertEqual(len(pages.missing), 98)
            else:
                with self.assertRaises(ValueError):
                    Pages().add(page)

    def test_cp17_direct_sync_and_failures(self):
        # 30 complete 1000 ms windows with five swaps each, no CPU copies.
        # A successful offscreen probe and 13 swaps before Start do not count.
        head = struct.pack("<4s4BIhhI", b"CP17", 1, 0, 30, 30, 149, 200, 200, 1)
        base = struct.pack("<I", 0x80000041) + bytes.fromhex("d0 0f 0a 0a")
        trial = bytes.fromhex("00 00 00 00 30 01 01")
        egl = bytes.fromhex("be 0a 06 0a 02 fe 42 1a")
        pages = Pages()
        pages.add(one_page(head + base + trial + egl + bytes(29 * 10)))
        meta, rows = pages.unpack()
        self.assertEqual((meta["version"], len(FORMATS["CP17"]), MAX_BYTES["CP17"]), ("0.1.17", 80, 30391))
        self.assertEqual([rows[-1][k] for k in EGL_FIELDS], [0, 5, 3, 5, 1, 4287, 0, 13])
        html = render(meta, rows)
        self.assertNotIn('id="bottlenecks"', html)
        self.assertIn("EGL_DIRECT 150장 / 전체 150장 (100.0%)", html)
        self.assertIn("제로 카피 검증 · 통과", html)
        self.assertIn("최근 문제 · 펜스 미지원 · glFinish 동기화 선택", html)
        self.assertIn("EGL_KHR_fence_sync 확장 미확인", html)
        self.assertIn("eglCreateSyncKHR 미확인", html)
        cleared = dict(rows[-1], egl_flags=4099, egl_state=0, egl_pool=0, egl_reason=0)
        html = render(dict(meta, partial=True), [*rows[:-1], cleared])
        self.assertIn("EGL_DIRECT 150장 / 전체 150장 (100.0%)", html)
        self.assertIn("최근 문제 · 펜스 미지원 · glFinish 동기화 선택", html)
        self.assertIn("마지막 상태 · EGL_DIRECT 선택", html)
        for change, expected in (
                (dict(egl_state=4), "직접 참조 중단 기록"),
                (dict(egl_flags=4287 | 64), "직접 참조 중단 기록"),
                (dict(egl_direct=4, egl_shared=1), "EGL_DIRECT 149장 / 전체 150장 (99.3%)"),
                (dict(egl_direct=0, direct=5), "기존 GL 경로 사용"),
                (dict(egl_direct=0, packed=5), "기존 GL 경로 사용"),
                (dict(egl_flags=191), "전용 설정 미확인"),
                (dict(aborted=1), "CPU 복사 작업 기록"),
                (dict(all_copies=1), "CPU 복사 작업 기록"),
                (dict(all_copies=-1), "CPU 복사 계측 누락")):
            with self.subTest(change=change):
                html = render(meta, [dict(rows[0], **change), *rows[1:]])
                self.assertNotIn("제로 카피 검증 · 통과", html)
                self.assertIn(expected, html)
        html = render(meta, [dict(r, swaps=0, egl_direct=0, fps=0) for r in rows])
        self.assertIn("판정 보류 · 새 영상 교환 없음", html)
        self.assertIn("판정 보류", render(dict(meta, partial=True), rows))
        self.assertIn("판정 보류", render(meta, [dict(rows[0], fps=-1, span_ms=3000), *rows[1:]]))

    def test_cp17_flag_range(self):
        data = HEAD14.replace(b"CP14", b"CP17") + BASE + EXTRA + TRIAL
        pages = Pages()
        pages.add(one_page(data + bytes.fromhex("20 fe 7f")))
        self.assertEqual(pages.unpack()[1][0]["egl_flags"], 8191)
        for tail in ("20 80 80 01", "20 01", "01 02", "02 02", "04 0a", "08 1e", "10 0c"):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                pages = Pages()
                pages.add(one_page(data + bytes.fromhex(tail)))
                pages.unpack()

    def test_cp16_mixed_egl_and_snapshot(self):
        head = struct.pack("<4s4BIhhI", b"CP16", 1, 1, 60, 2, 19, 34, 50, 1)
        # 10 fresh swaps per window. 5 GL + 2 shared + 3 direct. All eight
        # bits are set, and the before-Start snapshots stay fixed for row 2.
        base = BASE[:-1] + b"\x14"
        egl = bytes.fromhex("ff 04 06 06 1c 02 fe 03 80 01 1a")
        pages = Pages()
        pages.add(one_page(head + base + EXTRA + TRIAL + egl + bytes(10)))
        self.assertEqual(MAX_BYTES["CP16"], 30391)
        meta, rows = pages.unpack()
        self.assertEqual(meta["version"], "0.1.16")
        self.assertEqual([rows[1][k] for k in EGL_FIELDS], [2, 3, 3, 14, 1, 255, 64, 13])
        with TemporaryDirectory() as tmp:
            report = export(pages, tmp)
            html = report.read_text(encoding="utf-8")
            self.assertIn("EGL 사용 확인", html)
            self.assertIn("EGL_SHARED 4장 · EGL_DIRECT 6장", html)
            self.assertIn("측정 시작 전 공유 64장 · 직접 참조 13장", html)
            self.assertIn("측정 중 EGL 10장 / 전체 20장 (50.0%)", html)
            self.assertIn("최근 문제 · GL 상태", html)
            self.assertEqual(json.loads(report.with_name("record.json").read_bytes()), dict(meta=meta, rows=rows))
            with report.with_name("samples.csv").open(encoding="utf-8-sig", newline="") as f:
                sample = next(csv.DictReader(f))
                self.assertEqual(sample["egl_flags"], "255")
                self.assertEqual(sample["path_label"], "EGL_SHARED+EGL_DIRECT+DIR+COPY")

    def test_cp16_no_egl_after_start(self):
        data = HEAD14.replace(b"CP14", b"CP16") + BASE + EXTRA + TRIAL
        pages = Pages()
        pages.add(one_page(data + bytes.fromhex("fc 08 0a 06 80 02 40 10")))
        html = render(*pages.unpack())
        self.assertIn("EGL 사용 기록 없음", html)
        self.assertIn("측정 시작 전 공유 32장 · 직접 참조 8장", html)
        self.assertIn("마지막 상태 · 기존 GL 복귀", html)
        self.assertIn("최근 문제 · 필수 확장 미지원", html)

    def test_cp16_reject_invalid_or_inconsistent_egl(self):
        data = HEAD14.replace(b"CP14", b"CP16") + BASE + EXTRA + TRIAL
        for tail in ("", "ff", "01 02", "02 01", "04 0a", "08 1e", "10 0c", "20 80 04", "40 01", "80 01"):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                pages = Pages()
                pages.add(one_page(data + bytes.fromhex(tail)))
                pages.unpack()
        head = struct.pack("<4s4BIhhI", b"CP16", 1, 1, 60, 2, 9, 34, 50, 1)
        pages = Pages()
        pages.add(one_page(head + BASE + EXTRA + TRIAL + bytes(10) + bytes.fromhex("40 02")))
        with self.assertRaisesRegex(ValueError, "누적값"):
            pages.unpack()

    def test_cp14_transport_boundary(self):
        # Four bytes per field is a conservative transport bound. It is
        # impossible for all 72 fields to change by four bytes in a valid
        # recording. Test packet/CRC boundaries separately from row validity.
        limit = MAX_BYTES["CP14"]
        self.assertEqual((limit, CHUNK), (35957, 370))
        data = HEAD14 + bytes(i % 251 for i in range(limit - len(HEAD14)))
        digest = f"{zlib.crc32(data):08X}"
        pieces = [data[i:i + CHUNK] for i in range(0, limit, CHUNK)]
        self.assertEqual((len(pieces), len(pieces[-1])), (98, 67))

        def page(i, payload):
            return f"CP14:{digest}:{i:02d}:98:" + base64.b32encode(payload).decode().rstrip("=")

        pages = Pages()
        for i, part in reversed(list(enumerate(pieces, 1))):
            pages.add(page(i, part))
        self.assertFalse(pages.missing)
        raw = b"".join(pages.parts[i] for i in range(1, pages.total + 1))
        self.assertEqual(raw, data)
        self.assertEqual(f"{zlib.crc32(raw):08X}", pages.key)
        with self.assertRaises(ValueError):
            pages.unpack()  # correct envelope, intentionally invalid fields
        with self.assertRaises(ValueError):
            Pages().add(page(98, pieces[-1] + b"x"))
        with self.assertRaises(ValueError):
            Pages().add(page(98, pieces[-1]).replace(":98:98:", ":98:99:"))

    def test_cp14_mixed_costs(self):
        rows = [dict(swaps=30, direct=4, packed=6, upload=12),
                dict(swaps=60, direct=0, packed=0, upload=-1),
                dict(swaps=20, direct=20, packed=0, upload=9),
                dict(swaps=0, direct=0, packed=0, upload=-1),
                dict(swaps=2, direct=2, packed=0, upload=-1),
                dict(swaps=3, direct=-1, packed=2, upload=40),
                dict(swaps=3, direct=2, packed=2, upload=40)]
        self.assertEqual([_unassigned(r) for r in rows], [20, 60, 0, 0, 0, -1, -1])
        html = _route_summary(rows)
        self.assertIn("새 영상 교환 112장", html)
        self.assertIn("미분류 80장", html)
        self.assertIn("표본 30장 · 장당 UP 10.0ms", html)
        self.assertIn("2개 구간", html)
        self.assertIn("표본 0장 · 장당 UP —", _route_summary(rows[1:2]))
        self.assertNotIn("장당 UP", _route_summary(rows[-2:]))

    def test_cp14_zero_and_gap(self):
        rows = [
            dict(end_ms=1000, span_ms=1000, fps=0, swaps=0, direct=0, packed=0),
            dict(end_ms=3600, span_ms=2600, fps=-1, swaps=-1),
            dict(end_ms=4600, span_ms=1000, fps=56, swaps=56, direct=0, packed=0, **{"in": 60}),
        ]
        html = render(dict(version="0.1.14", elapsed_ms=4600), rows)
        self.assertIn('평균 FPS<div class="big">28.0</div>', html)
        self.assertIn("측정 공백 2.6초", html)
        self.assertIn("미분류 56장 (100.0%)", html)
        self.assertIn("표본 0장 · 장당 UP —", html)
        self.assertIn('<th scope="row">IN 50 이상</th><td>1초</td>', html)

    def test_cp14_snapshots_and_counts(self):
        # Identical consecutive rows. Four window counters must contribute
        # twice, while the decision and all cumulative trial totals appear once.
        head = struct.pack("<4s4BIhhI", b"CP14", 1, 1, 30, 2, 9, 34, 50, 1)
        pages = Pages()
        pages.add(one_page(head + BASE + EXTRA + TRIAL + bytes(9)))
        meta, rows = pages.unpack()
        self.assertEqual(meta["version"], "0.1.14")
        self.assertEqual([r["end_ms"] for r in rows], [1000, 2000])
        for row in rows:
            self.assertEqual([row[k] for k in TRIAL_FIELDS], SNAPSHOT)
        html = render(meta, rows)
        self.assertEqual(html.count('<article class="event"'), 1)
        self.assertIn('<span class="decision">기록 시작 전 중단</span>', html)
        self.assertIn("예열 시작 후 1,120ms", html)
        self.assertIn("완료 70장 · 합계 560ms · 장당 8.0ms", html)
        self.assertIn("업로드와 겹친 복사 8장", html)
        self.assertIn("<td>16</td><td>128ms</td><td>8.0ms</td>", html)

    def test_cp14_retest(self):
        # Negative deltas clear a prior pre-recording decision and watch_up
        # is set for a sustained slowdown in round 2.
        head = struct.pack("<4s4BIhhI", b"CP14", 1, 1, 30, 2, 9, 34, 50, 1)
        changes = bytes(6) + bytes.fromhex("00 00 f8 04 8f 09 32 02 01")
        pages = Pages()
        pages.add(one_page(head + BASE + EXTRA + TRIAL + changes))
        meta, rows = pages.unpack()
        self.assertEqual([rows[1][k] for k in TRIAL_FIELDS[-5:]], [3, 536, 24, 2, 0])
        html = render(meta, rows)
        self.assertEqual(html.count('<article class="event"'), 2)
        self.assertIn("중단 판단에 사용한 평균 UP 24ms", html)
        self.assertIn("기록 중 중단", html)

    def test_cp14_invalid_masks_and_codes(self):
        self.assertEqual(MAX_BYTES["CP14"], 20 + 121 * (9 + 72 * 4))
        self.assertEqual((MAX_BYTES["CP14"] + 369) // 370, 98)
        base = HEAD14 + BASE + EXTRA
        for tail in (TRIAL[:2], TRIAL[:-1], TRIAL + b"\x00", TRIAL[:-1] + b"\x04",
                     TRIAL[:-2] + b"\x06\x02", TRIAL[:-6] + b"\x14" + TRIAL[-5:],
                     TRIAL[:5] + b"\x0c" + TRIAL[6:], TRIAL[:9] + b"\x48" + TRIAL[10:],
                     TRIAL[:-3] + b"\x02" + TRIAL[-2:]):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                pages = Pages()
                pages.add(one_page(base + tail))
                pages.unpack()
        with self.assertRaises(ValueError):
            Pages().add("CP14:11223344:99:99:AA")

    def test_cp14_all_missing(self):
        # Missing values cannot become zero-cost trials or fake decisions.
        pages = Pages()
        pages.add(one_page(HEAD14 + BASE + EXTRA + b"\xff\xff\xff" + b"\x01" * 24))
        meta, rows = pages.unpack()
        self.assertTrue(all(rows[0][k] == -1 for k in TRIAL_FIELDS))
        self.assertNotIn("장당 0.0ms", render(meta, rows))

    def test_cp13_fields_and_export(self):
        # Explicit zero values are unchanged from the zero-initialized prior row.
        pages = Pages()
        code = one_page(HEADER + BASE + EXTRA)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "pages.txt"
            path.write_text(code + "\n" + code, encoding="utf-8-sig")
            for text in read_file(path):
                pages.add(text)
            self.assertEqual(len(pages.parts), 1)
            meta, rows = pages.unpack()
            self.assertEqual(meta["version"], "0.1.13")
            self.assertEqual([rows[0][k] for k in EXTRA_FIELDS],
                             [768, 864, 8, 5, 3, 1, 2, 9, 8, 1100, 320, 4, 3, 1, 0, 13])
            report = export(pages, tmp)
            self.assertIn("&gt;2500", report.read_text(encoding="utf-8"))
            self.assertTrue(report.with_name("samples.csv").read_text(encoding="utf-8-sig").strip().endswith(",DIR"))

    def test_cp12_text_and_prefix(self):
        head = HEADER.replace(b"CP13", b"CP12")
        code = one_page(head + BASE.replace(b"\x12", b"\x02"))
        pages = Pages()
        pages.add(code)
        meta, rows = pages.unpack()
        self.assertEqual(meta["version"], "0.1.12")
        self.assertEqual(list(rows[0]), ["end_ms", *BASE_FIELDS])
        with self.assertRaises(ValueError):
            pages.add(code.replace("CP12:", "CP13:"))
        wrong = Pages()
        wrong.add(code.replace("CP12:", "CP13:"))
        with self.assertRaises(ValueError):
            wrong.unpack()

    def test_changed_and_unchanged_groups(self):
        head = struct.pack("<4s4BIhhI", b"CP13", 1, 1, 30, 4, 19, 64, 527, 2)
        # Second row changes counts and clears direct_ms, then only reason changes.
        copied = struct.pack("<I", 0x60000) + b"\x01\x02" + struct.pack("<H", 0x8060) + b"\x01\x02\x1b"
        next_reason = struct.pack("<IBH", 0x80000, 2, 0)
        pages = Pages()
        pages.add(one_page(head + BASE + EXTRA + copied + next_reason * 2))
        with TemporaryDirectory() as tmp:
            path = export(pages, tmp)
            with path.with_name("samples.csv").open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual([r["path_label"] for r in rows], ["DIR", "PAD", "LIMIT", "BOUND"])
        self.assertEqual([r["direct_ms"] for r in rows], ["13", "", "", ""])
        self.assertEqual([r["bulk"] for r in rows], ["2", "3", "3", "3"])

    def test_invalid_cp13(self):
        for data in (HEADER + BASE, HEADER + BASE + EXTRA[:-1], HEADER + BASE + EXTRA + b"\0",
                     HEADER + BASE + EXTRA[:-1] + b"\x80" * 4, HEADER + BASE + EXTRA[:-2] + b"\x04\x1a"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                pages = Pages()
                pages.add(one_page(data))
                pages.unpack()


class RoundTrip(unittest.TestCase):
    def check_record(self, scenario):
        pages = Pages()
        for code in reversed(codes(scenario)):
            pages.add(code)
            pages.add(code)
        meta, rows = pages.unpack()
        path = ROOT / scenario / "HDD3/Qt/0x000000DB/data" / f'fps-{meta["sequence"] % 2}.bin'
        raw = path.read_bytes()
        fmt = raw[:4]
        self.assertIn(fmt.decode(), FORMATS)
        self.assertEqual(pages.fmt.encode(), fmt)
        fields = FORMATS[pages.fmt]
        self.assertEqual(meta["version"], VERSIONS[pages.fmt])
        record = struct.Struct(f"<{len(fields)}i")
        self.assertEqual(len(raw), 32 + 121 * record.size + 4)
        self.assertEqual(zlib.crc32(raw[:-4]), struct.unpack_from("<I", raw, len(raw)-4)[0])
        self.assertEqual(struct.unpack_from("<4s5I2i", raw), (
            fmt, meta["sequence"], meta["requested_s"], meta["hidden"], len(rows),
            meta["intervals"], meta["p95_ms"], meta["p99_ms"]))
        elapsed = 0
        for i, row in enumerate(rows):
            self.assertEqual(tuple(row[k] for k in fields), record.unpack_from(raw, 32 + i * record.size))
            elapsed += row["span_ms"]
            self.assertEqual(row["end_ms"], elapsed)
        self.assertEqual(elapsed, meta["elapsed_ms"])
        with TemporaryDirectory() as tmp:
            report = export(pages, tmp)
            self.assertIn(meta["id"], report.read_text(encoding="utf-8"))
            data = json.loads(report.with_name("record.json").read_text(encoding="utf-8"))
            self.assertEqual(data, dict(meta=meta, rows=rows))
            if scenario == "recordrecover17":
                # Captured from the 0.1.17 analyzer, with only line endings normalized.
                self.assertEqual(meta["id"], "3EB6C72E")
                for name, digest in (
                        ("record.json", "77ed9da8f744e9e908c58cc6d1b0802ef2701f78342788a7e5a119ca7c007de9"),
                        ("samples.csv", "d78b3283759e51198b665ba467f6c6e35294e12d344fdca68a3d828dab95d109")):
                    raw = report.with_name(name).read_bytes().replace(b"\r\n", b"\n")
                    self.assertEqual(hashlib.sha256(raw).hexdigest(), digest, name)
            with report.with_name("samples.csv").open(encoding="utf-8-sig", newline="") as f:
                samples = list(csv.DictReader(f))
            self.assertEqual(len(samples), len(rows))
            for sample, row in zip(samples, rows):
                for k, v in row.items():
                    self.assertEqual(sample[k], "" if v < 0 else str(v))
        return meta, rows

    def test_complete(self):
        meta, rows = self.check_record("recording")
        self.assertTrue(meta["hidden"])
        self.assertFalse(meta["partial"])
        self.assertEqual(len(rows), 30)
        if "SENSUS_TEST_ROOT" not in os.environ:
            self.assertEqual(meta["version"], "0.1.20")
        if meta["version"] != "0.1.12":
            direct_only = any(r.get("egl_flags", 0) & 4096 for r in rows)
            layout = [768, 864, 6, 3, 3] if direct_only else [768, 864, 6, 4, 2]
            self.assertTrue(any([r[k] for k in EXTRA_FIELDS[:5]] == layout for r in rows))
            if direct_only:
                self.assertIn("제로 카피 검증 · 통과", render(meta, rows))
            else:
                self.assertTrue(any(r["wide_direct"] == r["direct"] == r["swaps"] > 0 for r in rows))
            self.assertTrue(any(r["in_long"] == 0 < r["swap_long"] and
                                0 < r["max_in_ms"] < 100 < r["max_swap_ms"] for r in rows))

    def test_unplug_with_gap(self):
        meta, rows = self.check_record("recordpartial")
        self.assertTrue(meta["partial"])
        self.assertTrue(any(r["fps"] == -1 and r["span_ms"] > 2500 for r in rows))

    def test_backup(self):
        meta, _ = self.check_record("recordrecover")
        self.assertEqual(meta["version"], "0.1.12")

    def test_newer_backup(self):
        if "SENSUS_TEST_ROOT" in os.environ and not (ROOT / "recordrecover13").is_dir():
            self.skipTest("CP12 build has no CP13 backup scenario")
        meta, rows = self.check_record("recordrecover13")
        self.assertEqual((meta["version"], meta["sequence"], meta["p99_ms"]), ("0.1.13", 2, 43))
        self.assertEqual(rows[0]["row_ms"], 8)

    def test_cp14_backup(self):
        if "SENSUS_TEST_ROOT" in os.environ and not (ROOT / "recordrecover14").is_dir():
            self.skipTest("Earlier build has no CP14 backup scenario")
        meta, rows = self.check_record("recordrecover14")
        self.assertEqual((meta["version"], meta["sequence"], meta["p99_ms"]), ("0.1.14", 3, 45))
        self.assertEqual([rows[0][k] for k in TRIAL_FIELDS], SNAPSHOT)

    def test_cp14_mixed_121_rows(self):
        if "SENSUS_TEST_ROOT" in os.environ and not (ROOT / "recordmixed14").is_dir():
            self.skipTest("Earlier build has no mixed CP14 scenario")
        meta, rows = self.check_record("recordmixed14")
        self.assertEqual((meta["version"], meta["elapsed_ms"], len(rows)), ("0.1.14", 120000, 121))
        self.assertEqual([_unassigned(r) for r in rows[:4]], [22, 46, 0, 0])
        self.assertEqual(sum(r["swaps"] for r in rows), 2790)
        html = render(meta, rows)
        self.assertIn("DIR 573장 · 복사본 155장 · 미분류 2,062장", html)
        self.assertIn("표본 728장 · 장당 UP 8.8ms", html)
        self.assertIn("같은 구간의 차량 로그가 필요합니다", html)

    def test_cp16_backup(self):
        if "SENSUS_TEST_ROOT" in os.environ and not (ROOT / "recordrecover16").is_dir():
            self.skipTest("Earlier build has no CP16 backup scenario")
        meta, rows = self.check_record("recordrecover16")
        self.assertEqual((meta["version"], meta["elapsed_ms"], len(rows)), ("0.1.16", 120000, 121))
        self.assertEqual([sum(r[k] for r in rows) for k in ("egl_shared", "egl_direct", "swaps")], [10, 2772, 2790])
        html = render(meta, rows)
        self.assertIn("EGL_SHARED 10장 · EGL_DIRECT 2,772장", html)
        self.assertIn("측정 시작 전 공유 64장 · 직접 참조 13장", html)

    def test_cp17_backup(self):
        if "SENSUS_TEST_ROOT" in os.environ and not (ROOT / "recordrecover17").is_dir():
            self.skipTest("Earlier build has no CP17 backup scenario")
        meta, rows = self.check_record("recordrecover17")
        self.assertEqual((meta["version"], meta["elapsed_ms"], len(rows)), ("0.1.17", 120000, 121))
        self.assertTrue(all(r["egl_flags"] == 7999 for r in rows))
        html = render(meta, rows)
        self.assertIn("제로 카피 검증 · 통과", html)
        self.assertIn("EGL_DIRECT 2,790장 / 전체 2,790장 (100.0%)", html)
        self.assertIn("측정 시작 전 공유 0장 · 직접 참조 13장", html)
        for feature in ("EGL_KHR_fence_sync 확장", "eglCreateSyncKHR", "eglClientWaitSyncKHR", "eglDestroySyncKHR"):
            self.assertIn(feature + " 확인", html)

    def test_cp18_backup(self):
        if "SENSUS_TEST_ROOT" in os.environ and not (ROOT / "recordrecover18").is_dir():
            self.skipTest("Earlier build has no CP18 backup scenario")
        meta, rows = self.check_record("recordrecover18")
        self.assertEqual((meta["version"], meta["elapsed_ms"], len(rows)), ("0.1.18", 120000, 121))
        self.assertEqual([rows[0][k] for k in BOTTLENECK_FIELDS], [6, 21, 6, 15, 24, 30, 92, 5, 7, 7, 54, 17, 7, 25, 7, 6])
        self.assertEqual(sum(r["egl_reuse_n"] for r in rows), 2784)
        html = render(meta, rows)
        self.assertIn("제로 카피 검증 · 통과", html)
        self.assertIn("EGL_DIRECT 2,790장 / 전체 2,790장 (100.0%)", html)
        self.assertIn("EGLImage 재사용 2,784회 / 재사용과 생성 시도 2,790회 (99.8%)", html)
        self.assertIn("glFinish</th><td>2,790회</td><td>5,612ms</td><td>2.0ms</td><td>5ms", html)
        self.assertIn("터치 중 Qt Q</th><td>7회</td><td>54ms</td><td>7.7ms</td><td>17ms", html)
        self.assertIn("터치 중 Qt WAIT</th><td>7회</td><td>25ms</td><td>3.6ms</td><td>7ms", html)

    def test_cp19_backup(self):
        if "SENSUS_TEST_ROOT" in os.environ and not (ROOT / "recordrecover19").is_dir():
            self.skipTest("Earlier build has no CP19 backup scenario")
        meta, rows = self.check_record("recordrecover19")
        self.assertEqual((meta["version"], meta["elapsed_ms"], len(rows)), ("0.1.19", 120000, 121))
        self.assertEqual([rows[0][k] for k in UPDATE_FIELDS], [11, 13, 3, 4, 1, 33, 45, 5, 30, 62, 8, 38, 3, 7, 15, 10])
        html = render(meta, rows)
        self.assertIn("제로 카피 검증 · 통과", html)
        self.assertIn("WAIT 구간 분리 2,790장 / 새 영상 교환 2,790장 (100.0%)", html)
        self.assertIn("영상 update() 호출</th><td>2,793회</td><td>2,805ms</td><td>1.0ms</td><td>5ms", html)
        self.assertIn("터치 중 첫 요청 → 동기화</th><td>7회</td><td>15ms</td><td>2.1ms", html)
        self.assertIn("터치 중 동기화 → 그리기</th><td>7회</td><td>10ms</td><td>1.4ms", html)

    def test_mix_photo_and_clip(self):
        self.check_mix_photo_and_clip("recording")
        if (ROOT / "probe_ab_success/pages").is_dir():
            self.check_mix_photo_and_clip("probe_ab_success")

    def check_mix_photo_and_clip(self, scenario):
        import av
        from PIL import Image
        shots = sorted((ROOT / scenario / "pages").glob("*.png"))
        self.assertGreater(len(shots), 1)
        with TemporaryDirectory() as tmp:
            video = Path(tmp) / "pages.mov"
            with Image.open(shots[0]) as image, av.open(str(video), "w") as movie:
                stream = movie.add_stream("mpeg4", rate=8)
                stream.width, stream.height = image.size
                stream.pix_fmt = "yuv420p"
                for _ in range(4):
                    for packet in stream.encode(av.VideoFrame.from_image(image)):
                        movie.mux(packet)
                for packet in stream.encode():
                    movie.mux(packet)
            batch = Sessions()
            for path in [*shots[1:], video]:
                for code in read_file(path):
                    pages = batch.add(code)
            self.assertFalse(batch.problem(pages))
            self.assertGreaterEqual(batch.duplicates[pages.key], 1)
            self.assertEqual(pages.unpack(), self.check_record(scenario))

    def test_probe_recordings(self):
        scenarios = sorted(ROOT.glob("probe_*/pages")) + [ROOT / f"recordrecover{v}/pages" for v in range(21, 32)]
        # Safety checks that prevented arming or recording intentionally have no QR pages.
        recordings = [p.parent.name for p in scenarios if any(p.glob("*.png"))]
        if not recordings and "SENSUS_TEST_ROOT" in os.environ:
            self.skipTest("Earlier build has no touch probe recordings")
        self.assertTrue(recordings, "Run the ARM touch probe scenarios before this test")
        for name in recordings:
            with self.subTest(scenario=name):
                meta, rows = self.check_record(name)
                visit = name.startswith("probe_visit_") or name == "recordrecover25"
                ab = name.startswith("probe_ab_") or name in ("recordrecover26", "recordrecover27", "recordrecover28",
                                                             "recordrecover29", "recordrecover30", "recordrecover31")
                self.assertEqual(meta["requested_s"], 24 if visit else 10)
                if ab:
                    if name.startswith("recordrecover"):
                        self.assertEqual(meta["version"], "0.1." + name[-2:])
                    elif name == "probe_ab_recover29":
                        self.assertEqual(meta["version"], "0.1.29")
                    elif "SENSUS_TEST_ROOT" in os.environ:
                        self.assertIn(meta["version"], ("0.1.26", "0.1.27", "0.1.28", "0.1.29", "0.1.30", "0.1.31"))
                    else:
                        self.assertEqual(meta["version"], "0.1.31")
                elif visit:
                    self.assertEqual(meta["version"], "0.1.25")
                elif name.startswith("recordrecover"):
                    self.assertEqual(meta["version"], "0.1." + name[-2:])
                elif "SENSUS_TEST_ROOT" in os.environ:
                    self.assertIn(meta["version"], ("0.1.21", "0.1.22", "0.1.23", "0.1.24"))
                else:
                    self.assertEqual(meta["version"], "0.1.23" if name == "probe_restore" else "0.1.24")
                html = render(meta, rows)
                self.assertIn('id="probe"', html)
                valid = [r for r in rows if r["fps"] >= 0]
                if valid:
                    last = valid[-1]
                    self.assertIn(f'전달 호출 {last["probe_forwarded"]:,}회', html)
                    if last["probe_mode"] == 3:
                        self.assertIn("10초 화면 진단", html)
                        self.assertIn("SendInput 미시도 · 호출 0회", html)
                    else:
                        self.assertIn("실제 지도 이동을 화면에서 확인하세요", html)
                    if ab:
                        self.assertEqual((last["probe_mode"], last["probe_attempts"]), (5, 0))
                        naver = meta["version"] in ("0.1.30", "0.1.31")
                        self.assertIn("10초 NAVER drag" if naver else "10초 A/B 시험", html)
                        self.assertNotIn("SendInput 미시도", html)
                        if naver:
                            if meta["version"] == "0.1.31":
                                self.assertEqual(last["cp31_marker"], 4096)
                                self.assertIn('id="diagnostics"', html)
                                self.assertIn(f'읽기 시도 {last["read_attempts"]:,}회', html)
                                self.assertIn(f'유효 표본 {last["cursor_samples"]}개', html)
                                self.assertIn(f'눌림 표본 {last["key_downs"]}개', html)
                                self.assertIn(f'QML</th><td>{last["naver_down_n"]}</td><td>{last["qml_move_n"]}</td>', html)
                                if name == "probe_ab_window":
                                    self.assertEqual((last["win_move_n"], last["qml_move_n"]), (20, 0))
                                elif name == "probe_ab_touch":
                                    self.assertEqual((last["win_move_n"], last["qml_move_n"]), (40, 10))
                                elif name in ("probe_ab_cursor_missing", "probe_ab_cursor_fail"):
                                    self.assertIn("전후 위치 비교 불가", html)
                                elif name == "probe_ab_key_after":
                                    self.assertIn("해제 후 눌림", html)
                                elif name == "probe_ab_skip":
                                    self.assertEqual(last["read_attempts"], 0)
                                    self.assertGreater(last["read_skip"], 0)
                            else:
                                self.assertEqual(last["cp30_marker"], 2048)
                                self.assertNotIn('id="diagnostics"', html)
                            self.assertIn(f'오른쪽 요청 거리 {last["naver_delta_px"]}/240px', html)
                            self.assertNotIn("SendInput", html)
                            self.assertNotIn("QMouseEvent", html)
                            self.assertNotIn("Qt + Local", html)
                            if name in ("probe_ab_success", "probe_ab_no_feedback", "probe_ab_qt_only"):
                                self.assertEqual((last["naver_status"], last["naver_sent"], last["naver_up"],
                                                  last["naver_delta_px"]), (3, 21, 1, 240))
                            if name == "probe_ab_success":
                                self.assertEqual([last["naver_" + key] for key in
                                                  ("down_n", "move_n", "release_n", "contacts", "forwarded")],
                                                 [1, 20, 1, 1, 1])
                            if name == "probe_ab_no_feedback" and meta["version"] == "0.1.30":
                                self.assertIn("Qt 이동과 DiPO 전달 호출이 모두 확인되지 않았습니다", html)
                            if name == "probe_ab_qt_only":
                                self.assertIn("DiPO 전달 호출은 없습니다", html)
                            if name == "probe_ab_missing":
                                self.assertEqual((last["naver_status"], last["naver_mouse_event"]), (4, 0))
                            if name == "probe_ab_stop":
                                self.assertEqual(last["naver_status"], 8)
                        elif meta["version"] == "0.1.29":
                            self.assertIn("Qt + Local", html)
                            self.assertIn("QMouseEvent 생성자", html)
                            self.assertIn(f'오른쪽 이동 {last["local_delta_px"]}/240px', html)
                            self.assertNotIn("SendInput", html)
                            self.assertNotIn("NotifyTouchEvent", html)
                            self.assertEqual(last["qt_api_mask"] & 1536, 1536)
                            if last["qt_ctors"]:
                                self.assertIn("QMouseEvent 생성자 6종", html)
                                self.assertIn("선택된 생성자", html)
                            else:
                                self.assertIn("초기 CP29 기록", html)
                            if name == "probe_ab_ctor_727":
                                self.assertEqual((last["qt_api_mask"], last["qt_ctors"]), (1783, 765))
                                self.assertIn("선택된 생성자 · 3번 QFlags · QPointF 3개", html)
                            elif name == "probe_ab_ctor_none":
                                self.assertEqual((last["qt_api_mask"], last["qt_ctors"]), (1751, 512))
                                self.assertIn("선택된 생성자 · 없음", html)
                            elif name == "probe_ab_recover29":
                                self.assertEqual(last["qt_ctors"], 703)
                                self.assertIn("선택된 생성자 · 2번 QFlags · QPointF 2개", html)
                            if name in ("probe_ab_success", "probe_ab_missing_qt"):
                                self.assertEqual((last["local_status"], last["local_delta_px"], last["local_accepted"]),
                                                 (3, 240, 22))
                                for key in ("down_n", "move_n", "release_n", "cancel_n", "contacts", "forwarded"):
                                    self.assertEqual(last["probe_" + key], last["qt_" + key])
                            if name == "probe_ab_missing_qt":
                                self.assertEqual((last["qt_status"], last["qt_api_mask"] & 32), (4, 0))
                            if name in ("probe_ab_stop_local", "recordrecover29"):
                                self.assertEqual((last["local_status"], last["local_cancel_n"]), (8, 1))
                        elif meta["version"] == "0.1.28":
                            self.assertIn("QMouseEvent 생성자", html)
                            self.assertIn("NotifyTouchEvent", html)
                            self.assertIn(f'전달 판단에서 제외한 Qt 누름 알림 {last["panel_withheld"]}회', html)
                            self.assertNotIn("SendInput", html)
                            self.assertTrue(last["qt_api_mask"] & 512)
                            self.assertEqual((last["panel_sent"], last["panel_up"], last["panel_accepted"]), (0, 0, 0))
                            if name in ("probe_ab_success", "probe_ab_missing_qt", "probe_ab_panel_only"):
                                self.assertGreater(last["panel_contacts"], 0)
                                self.assertGreater(last["panel_forwarded"], 0)
                                self.assertTrue(last["panel_flags"] & 64)
                            if name == "probe_ab_missing_qt":
                                self.assertEqual((last["qt_status"], last["qt_api_mask"] & 32), (4, 0))
                            if name == "probe_ab_panel_only":
                                self.assertEqual((last["panel_down_n"], last["panel_withheld"]), (0, 0))
                            if name in ("probe_ab_qt_only", "probe_ab_tap"):
                                self.assertEqual(last["panel_forwarded"], 0)
                        else:
                            for p in ("qt_", "ce_"):
                                self.assertIn(AB_STATUS[last[p + "status"]], html)
                            if meta["version"] == "0.1.27":
                                self.assertEqual((last["ce_hover_sent"], last["ce_hover_seen"]), (0, 0))
                                self.assertIn("사전 이동 없이 누름부터", html)
                            if name == "probe_ab_success":
                                self.assertEqual((last["qt_status"], last["ce_status"]), (3, 3))
                                self.assertEqual(last["qt_forwarded"], 0)
                                self.assertGreater(last["ce_forwarded"], 0)
                                self.assertIn("Qt 이동 관측 · DiPO 호출 없음", html)
                                self.assertIn("Qt 이동과 DiPO 호출 관측", html)
                            elif name == "probe_ab_ce_no_press":
                                accepted = 22 if meta["version"] == "0.1.27" else 24
                                self.assertEqual((last["ce_accepted"], last["ce_down_n"]), (accepted, 0))
                                self.assertIn("Qt 누름 미관측", html)
                            elif meta["version"] == "0.1.26" and name in (
                                    "probe_ab_unconfirmed", "probe_ab_wrong_hover", "probe_ab_late_hover"):
                                self.assertEqual((last["ce_status"], last["ce_sent"], last["ce_up"]), (6, 0, 0))
                                self.assertIn("누름 시도 없음", html)
                            elif name == "probe_ab_reject_up":
                                self.assertEqual((last["ce_status"], last["ce_up"]), (9, 0))
                                self.assertIn("해제 실패", html)
                    if visit:
                        self.assertEqual((last["probe_mode"], last["probe_attempts"]), (4, 0))
                        self.assertIn("24초 통합 진단", html)
                        self.assertIn("SendInput 미시도 · 호출 0회", html)
                        self.assertIn("왼쪽 짧게 2회", html)
                    if "live_mask" in last:
                        self.assertIn("연결 전후 화면과 창 비교", html)
                    if "coord_flags" in last:
                        self.assertIn('id="coordinates"', html)
                        self.assertIn("아이폰 수신 여부는 미확인", html)
                        if name == "probe_screen_1x1":
                            self.assertIn("두 경로 모두 21곳에서 창을 찾지 못했습니다", html)
                            self.assertIn("시작 버튼에서는 앱 창이 확인됐습니다", html)
                        elif name == "probe_screen_partial":
                            self.assertIn("변환 후 20/21점만 조회", html)
                            self.assertIn("왕복 변환 18/20점 일치", html)
                        elif name == "probe_manual_1x1":
                            self.assertIn("자동 입력 차단 조건", html)
                            self.assertIn("SendInput 미시도 · 호출 0회", html)
                            self.assertIn("DiPO 전달 호출이 있습니다", html)
                            self.assertIn("첫 지도 누름</th><td>창 없음(NULL)</td><td>성공</td><td>자식 창", html)

    def test_cp20_backup(self):
        if "SENSUS_TEST_ROOT" in os.environ and not (ROOT / "recordrecover20").is_dir():
            self.skipTest("Earlier build has no CP20 backup scenario")
        meta, rows = self.check_record("recordrecover20")
        self.assertEqual((meta["version"], meta["elapsed_ms"], len(rows)), ("0.1.20", 120000, 121))
        self.assertEqual([rows[0][k] for k in PROFILE_FIELDS],
                         [0, 3, 14, 24, 5, 1, 1, 1, 1, 1, 3, 2, 1, 1, 27, 6, 24, 72, 5, 50, 1, 3, 1, 0])
        self.assertEqual([rows[0][k] for k in GAP_FIELDS],
                         [166, 31, 2, 1, 17, 10, 20, 14, 9, 29, 7, 4, 1, 12, 10, 870])
        html = render(meta, rows)
        self.assertIn("이동 이벤트 · 터치", html)
        self.assertIn("22ms / 3ms", html)
        self.assertIn("영상 전달 전 생략 7장", html)

    def test_two_codes_in_one_image(self):
        from PIL import Image
        photos = sorted((ROOT / "recording/pages").glob("*.png"))
        with Image.open(photos[0]) as first, Image.open(photos[1]) as second:
            both = Image.new("L", (first.width + second.width, first.height), "white")
            both.paste(first)
            both.paste(second, (first.width, 0))
            self.assertEqual(set(scan_image(both)), set(codes("recording")[:2]))

    def test_bad_input(self):
        first, *others = codes("recording")
        self.assertTrue(others)
        p = Pages()
        with self.assertRaises(ValueError):
            p.add("not a test")
        p.add(first)
        self.assertIn(2, p.missing)
        with self.assertRaises(ValueError):
            p.unpack()
        with self.assertRaises(ValueError):
            p.add(codes("recordpartial")[0])
        with self.assertRaises(ValueError):
            p.add(altered(first))
        bad = Pages()
        bad.add(altered(first))
        for code in others:
            bad.add(code)
        with self.assertRaisesRegex(ValueError, "검사값"):
            bad.unpack()


if __name__ == "__main__":
    unittest.main()
