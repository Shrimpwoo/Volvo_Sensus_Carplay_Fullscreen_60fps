"""Cross-check ARM slots and QR pages with two independent analyzer processes.

Run after carplay-core/tests/test_unit.py. Provide a trusted, pinned 0.1.17
tools/fps folder or its analyzer.py. Optionally supply historical record.json
files. The analyzer executables installed on the PC are never used or updated.
"""
import argparse
import base64
import csv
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
        for start, width in ((0, 32), (32, 16), (48, 24), (72, 8), (80, 16)):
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
    for i in range(total):
        payload = base64.b32encode(wire[i * CHUNK:(i + 1) * CHUNK]).decode().rstrip("=")
        yield f"{fmt}:{key}:{i + 1:02}:{total:02}:{payload}"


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


def compare(baseline, *, scenario=None, historical=None):
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        if historical:
            original = json.loads(historical.read_bytes())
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
        require(list(restored_codes(dict(meta=meta, rows=rows))) ==
                [f"{pages.fmt}:{pages.key}:{i:02}:{pages.total:02}:" +
                 base64.b32encode(pages.parts[i]).decode().rstrip("=") for i in range(1, pages.total + 1)],
                "Page contents or ordering changed")
        if historical:
            require(original == dict(meta=meta, rows=rows), "Historical values changed")
        else:
            compare_slot(scenario, pages.fmt, meta, rows)
        if scenario and scenario.name == "recordmixed14":
            require(pages.fmt == "CP14" and len(rows) == 121 and
                    any(r["swaps"] > r["packed"] + r["direct"] > 0 for r in rows), "Missing mixed CP14")
        # The 0.1.17 analyzer covers all prior formats. Check CP18 against
        # the original ARM slot and an independent encoder instead.
        programs = [("candidate", HERE / "analyzer.py")]
        if pages.fmt != "CP18":
            programs.append(("baseline", baseline))
        outputs = []
        for name, program in programs:
            dest = work / name
            subprocess.run([sys.executable, "-B", str(program), "--out", str(dest), *map(str, files)],
                           check=True, capture_output=True)
            folder = dest / ("CarPlay-" + pages.key)
            require((folder / "report.html").stat().st_size > 0, "Missing report")
            outputs.append([(folder / path).read_bytes() for path in ("record.json", "samples.csv")])
        if pages.fmt != "CP18":
            require(outputs[0] == outputs[1], "CSV or JSON changed")
        if pages.fmt in ("CP16", "CP17", "CP18"):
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
                if pages.fmt in ("CP17", "CP18"):
                    total = sum(r["swaps"] for r in valid)
                    share = f"{100 * direct / total:.1f}%" if total else "—"
                    require(f"EGL_DIRECT {direct:,}장 / 전체 {total:,}장 ({share})" in html, "DIRECT share")
                    if scenario and scenario.name in ("recordrecover17", "recordrecover18"):
                        require("제로 카피 검증 · 통과" in html and direct == total == 2790, "DIRECT fixture")
                if pages.fmt == "CP18":
                    require(f'EGLImage 재사용 {sum(r["egl_reuse_n"] for r in valid):,}회' in html, "Reuse count")
                    require(f'CarPlay 터치 시작 {sum(r["touch_n"] for r in valid):,}회' in html, "Press count")
                    for label, prefix in (("EGLImage 생성", "egl_create"), ("EGLImage 해제", "egl_destroy"),
                                          ("glFinish", "finish"), ("터치 중 Qt Q", "touch_queue"),
                                          ("터치 중 Qt WAIT", "touch_wait")):
                        count = sum(r[prefix + "_n"] for r in valid)
                        ms = sum(r[prefix + "_ms"] for r in valid)
                        avg = f"{ms / count:.1f}ms" if count else "—"
                        elapsed = f"{ms:,}ms" if count else "—"
                        require(f"{label}</th><td>{count:,}회</td><td>{elapsed}</td><td>{avg}</td>" in html,
                                "CP18 timing " + prefix)
            else:
                require("EGL 사용 여부를 확인할 유효 구간이 없습니다." in html, "EGL gaps")
        require(json.loads(outputs[0][0]) == dict(meta=meta, rows=rows), "Decoded values changed")
        print("PASS", scenario.name if scenario else "historical", pages.fmt,
              len(rows), "rows", pages.total, "pages, CRC, JSON and CSV")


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
    for name in ("recordrecover16", "recordrecover17", "recordrecover18"):
        if (args.root / name).is_dir():
            compare(program.resolve(), scenario=args.root / name)
    for route in sorted(args.root.glob("route_*/pages")):
        compare(program.resolve(), scenario=route.parent)
    for record in args.record:
        compare(program.resolve(), historical=record)


if __name__ == "__main__":
    main()
