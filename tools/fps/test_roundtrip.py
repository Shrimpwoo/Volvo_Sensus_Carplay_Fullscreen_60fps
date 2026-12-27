"""Run after carplay-core/tests/test_unit.py has exercised the packaged ARM app."""
import csv
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
import zlib

from record import FIELDS, Pages, export, read_file

ROOT = Path(__file__).resolve().parents[2] / "build" / "test"


def codes(scenario):
    photos = sorted((ROOT / scenario / "pages").glob("*.png"))
    if not photos:
        raise RuntimeError("Run the ARM simulation before this test")
    return [read_file(photo)[0] for photo in photos]


def altered(text):
    start, data = text.rsplit(":", 1)
    return start + ":" + ("B" if data[0] == "A" else "A") + data[1:]


class RoundTrip(unittest.TestCase):
    def check_record(self, scenario):
        pages = Pages()
        for code in reversed(codes(scenario)):
            pages.add(code)
            pages.add(code)
        meta, rows = pages.unpack()
        path = ROOT / scenario / "HDD3/Qt/0x000000DB/data" / f'fps-{meta["sequence"] % 2}.bin'
        raw = path.read_bytes()
        self.assertEqual(len(raw), 15524)
        self.assertEqual(zlib.crc32(raw[:-4]), struct.unpack_from("<I", raw, len(raw)-4)[0])
        self.assertEqual(struct.unpack_from("<4s5I2i", raw), (
            b"CP12", meta["sequence"], meta["requested_s"], meta["hidden"], len(rows),
            meta["intervals"], meta["p95_ms"], meta["p99_ms"]))
        elapsed = 0
        for i, row in enumerate(rows):
            self.assertEqual(tuple(row[k] for k in FIELDS), struct.unpack_from("<32i", raw, 32+i*128))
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

    def test_unplug_with_gap(self):
        meta, rows = self.check_record("recordpartial")
        self.assertTrue(meta["partial"])
        self.assertTrue(any(r["fps"] == -1 and r["span_ms"] > 2500 for r in rows))

    def test_backup(self):
        self.check_record("recordrecover")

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
