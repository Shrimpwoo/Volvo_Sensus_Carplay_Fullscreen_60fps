"""CP12 v1. Decode only the numeric measurements published by fps_test.c."""
import base64
import binascii
import csv
import json
from pathlib import Path
import re
import struct
import zlib

from report import render

FIELDS = ("span_ms in dec buf ui gl fps queue wait upload submit swap age copy y uv "
          "pairs direct packed reason skip replaced beatmax cpu wall samples stalls "
          "timer peak signals waits swaps").split()
CHUNK = 370
MAX_BYTES = 20 + 121 * (4 + len(FIELDS) * 4)
MAX_PAGES = (MAX_BYTES + CHUNK - 1) // CHUNK
PAGE = re.compile(r"CP12:([A-F0-9]{8}):([0-9]{2}):([0-9]{2}):([A-Z2-7]{2,592})")
REASONS = ("PAIR", "ROW", "BUF", "FMT", "BUSY", "PERF", "ERR", "WARM", "TIME")


def require(condition, message="지원되지 않거나 손상된 측정 데이터입니다."):
    if not condition:
        raise ValueError(message)


def parse_page(text):
    m = PAGE.fullmatch(text.strip())
    require(m, "0.1.12의 CP12 QR 코드가 아닙니다.")
    key, number, total, code = m.groups()
    number, total = int(number), int(total)
    require(1 <= number <= total <= MAX_PAGES)
    try:
        data = base64.b32decode(code + "=" * (-len(code) % 8))
    except binascii.Error as exc:
        raise ValueError("QR 문자가 손상되었습니다.") from exc
    require(base64.b32encode(data).decode().rstrip("=") == code)
    require(0 < len(data) <= CHUNK and (number == total or len(data) == CHUNK))
    return key, number, total, data


class Pages:
    def __init__(self):
        self.key, self.total, self.parts = "", 0, {}

    @property
    def missing(self):
        return [k for k in range(1, self.total + 1) if k not in self.parts]

    def add(self, text):
        key, n, total, data = parse_page(text)
        require(not self.key or (self.key, self.total) == (key, total),
                "다른 테스트의 QR입니다. 한 번에 한 세션만 선택하세요.")
        require(self.parts.get(n, data) == data, f"{n}번 페이지가 서로 다릅니다. 초기화하고 다시 읽으세요.")
        self.key, self.total = key, total
        self.parts[n] = data

    def unpack(self):
        require(self.total, "읽은 QR이 없습니다.")
        require(not self.missing, "누락된 페이지 " + ", ".join(map(str, self.missing)))
        data = b"".join(self.parts[i] for i in range(1, self.total + 1))
        require(20 <= len(data) <= MAX_BYTES)
        require(f"{zlib.crc32(data):08X}" == self.key, "검사값이 일치하지 않습니다. 초기화 후 다시 읽으세요.")
        signature, version, flags, seconds, n, intervals, p95, p99, seq = struct.unpack_from("<4s4BIhhI", data)
        require(signature == b"CP12" and version == 1 and not flags & ~3)
        require(seconds in (30, 60, 120) and 1 <= n <= 121)
        require((intervals == 0 and p95 == p99 == -1) or (intervals > 0 and 0 <= p95 <= p99 <= 2501))

        pos, end, last, rows = 20, 0, [0] * len(FIELDS), []
        for _ in range(n):
            require(pos + 4 <= len(data))
            mask = int.from_bytes(data[pos:pos+4], "little")
            pos += 4
            for idx in range(len(last)):
                if not (mask >> idx) & 1:
                    continue
                value = 0
                for shift in range(0, 28, 7):
                    require(pos < len(data))
                    byte = data[pos]
                    pos += 1
                    value |= (byte & 127) << shift
                    if not byte & 128:
                        break
                else:
                    raise ValueError("기록값이 올바른 범위를 벗어났습니다.")
                last[idx] += (value >> 1) ^ -(value & 1)
            require(1 <= last[0] <= 3600000 and all(-1 <= v <= 1000000 for v in last[1:]))
            require(end < seconds * 1000)
            if last[0] > 2500:
                require(all(v == -1 for v in last[1:]))
            else:
                require(0 <= last[6] and 0 <= last[31] <= 1000 and 0 <= last[19] < len(REASONS))
            end += last[0]
            rows.append(dict(end_ms=end, **dict(zip(FIELDS, last))))
        require(pos == len(data) and bool(flags & 1) == (end < seconds * 1000))
        meta = dict(version="0.1.12", id=self.key, sequence=seq, requested_s=seconds, elapsed_ms=end,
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
        found = [r.text for r in hits if r.valid and r.text.startswith("CP12:")]
        if found:
            return found
    raise ValueError("QR을 찾지 못했습니다. 흰 여백까지 포함해 선명하게 촬영하세요.")


def read_file(name):
    path = Path(name)
    if path.suffix.lower() == ".txt":
        require(path.stat().st_size <= 65536, "텍스트 파일이 너무 큽니다.")
        return path.read_text(encoding="utf-8-sig").split()
    from PIL import Image
    if path.suffix.lower() in (".heic", ".heif"):
        from pillow_heif import register_heif_opener
        register_heif_opener()
    with Image.open(path) as im:
        return scan_image(im)


def export(pages, target):
    meta, rows = pages.unpack()
    report = render(meta, rows)
    folder = Path(target) / ("CarPlay-" + meta["id"])
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "samples.csv").open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.writer(fp)
        writer.writerow(["end_ms", *FIELDS, "path_label"])
        for row in rows:
            reason = "DIR" if row["direct"] > 0 else REASONS[row["reason"]] if row["reason"] >= 0 else ""
            writer.writerow(["" if row[k] < 0 else row[k] for k in ("end_ms", *FIELDS)] + [reason])
    (folder / "record.json").write_text(json.dumps(dict(meta=meta, rows=rows), ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "report.html").write_text(report, encoding="utf-8")
    return folder / "report.html"
