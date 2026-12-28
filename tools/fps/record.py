"""CP12 and CP13 v1. Decode only the numeric measurements published by fps_test.c."""
import base64
import binascii
import csv
import json
from pathlib import Path
import re
import struct
import zlib

from fps_schema import BASE_FIELDS, FIELDS, REASONS, VERSIONS
from report import render

HEADER = struct.Struct("<4s4BIhhI")
CHUNK = 370
MAX_BYTES = {fmt: HEADER.size + 121 * (len(fields) // 8 + len(fields) * 4)
             for fmt, fields in (("CP12", BASE_FIELDS), ("CP13", FIELDS))}
PREFIXES = tuple(fmt + ":" for fmt in VERSIONS)
PAGE = re.compile(r"(CP1[23]):([A-F0-9]{8}):([0-9]{2}):([0-9]{2}):([A-Z2-7]{2,592})")


def require(condition, message="지원되지 않거나 손상된 측정 데이터입니다."):
    if not condition:
        raise ValueError(message)


def parse_page(text):
    m = PAGE.fullmatch(text.strip())
    require(m, "CarPlay Full의 CP12 또는 CP13 QR 코드를 선택하세요.")
    fmt, key, number, total, code = m.groups()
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


class Pages:
    def __init__(self):
        self.fmt, self.key, self.total, self.parts = "", "", 0, {}

    @property
    def missing(self):
        return [k for k in range(1, self.total + 1) if k not in self.parts]

    def add(self, text):
        fmt, key, n, total, data = parse_page(text)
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
        require(seconds in (30, 60, 120) and 1 <= n <= 121)
        require((intervals == 0 and p95 == p99 == -1) or (intervals > 0 and 0 <= p95 <= p99 <= 2501))

        extended = self.fmt == "CP13"
        fields = FIELDS if extended else BASE_FIELDS
        pos, end, last, rows = HEADER.size, 0, [0] * len(fields), []
        for _ in range(n):
            pos = read_group(data, pos, last, 0, 4)
            if extended:
                pos = read_group(data, pos, last, 32, 2)
            require(1 <= last[0] <= 3600000 and all(-1 <= v <= 1000000 for v in last[1:]))
            require(end < seconds * 1000)
            if last[0] > 2500:
                require(all(v == -1 for v in last[1:]))
            else:
                require(0 <= last[6] and 0 <= last[31] <= 1000 and 0 <= last[19] < (len(REASONS) if extended else 9))
                if extended:
                    require(last[45] <= 1 and last[46] <= 1)
                    require(last[37] <= last[17] and last[38] <= last[18])
            end += last[0]
            rows.append(dict(end_ms=end, **dict(zip(fields, last))))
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
        columns = ["end_ms", *(FIELDS if pages.fmt == "CP13" else BASE_FIELDS)]
        writer.writerow([*columns, "path_label"])
        for row in rows:
            reason = "DIR" if row["direct"] > 0 else REASONS[row["reason"]] if row["reason"] >= 0 else ""
            writer.writerow(["" if row[k] < 0 else row[k] for k in columns] + [reason])
    (folder / "record.json").write_text(json.dumps(dict(meta=meta, rows=rows), ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "report.html").write_text(report, encoding="utf-8")
    return folder / "report.html"
