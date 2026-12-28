"""Run after the ARM recording scenarios. Protocol tests also run without a build."""
import base64
import csv
import json
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
import zlib

from fps_schema import BASE_FIELDS, EXTRA_FIELDS, FIELDS
from record import Pages, export, read_file, scan_image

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
    return f"{data[:4].decode()}:{zlib.crc32(data):08X}:01:01:{code}"


# Hand-built vectors. The second mask follows all first-group deltas.
# Base values include span=1000, FPS=5, direct=1, packed=4, reason=9, swaps=5.
HEADER = struct.pack("<4s4BIhhI", b"CP13", 1, 1, 30, 1, 4, 2501, 2501, 1)
BASE = struct.pack("<I", 0x800e0041) + bytes.fromhex("d0 0f 0a 02 08 12 0a")
EXTRA = bytes.fromhex("ff bf 80 0c c0 0d 10 0a 06 02 04 12 10 98 11 80 05 08 06 02 1a")


class Protocol(unittest.TestCase):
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
        self.assertIn(fmt, (b"CP12", b"CP13"))
        self.assertEqual(pages.fmt.encode(), fmt)
        fields = BASE_FIELDS if fmt == b"CP12" else FIELDS
        self.assertEqual(meta["version"], "0.1.12" if fmt == b"CP12" else "0.1.13")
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
            self.assertEqual(meta["version"], "0.1.13")
        if meta["version"] == "0.1.13":
            self.assertTrue(any([r[k] for k in EXTRA_FIELDS[:5]] == [768, 864, 6, 4, 2] for r in rows))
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
