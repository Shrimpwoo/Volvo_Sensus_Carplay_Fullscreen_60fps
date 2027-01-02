"""Compare two existing Sensus FPS exports without changing their wire format."""
from html import escape
import json
from pathlib import Path
import re

from fps_schema import FORMATS, NAVER_FORMATS, VERSIONS
from record import validate_row

FORMAT = {version: code for code, version in VERSIONS.items()}
METRICS = (
    ("초당 새 영상 교환", "fps"), ("초당 입력 IN", "in"), ("초당 디코딩 DEC", "dec"),
    ("초당 전달 BUF", "buf"), ("초당 생략 SKIP", "skip"), ("초당 교체 REPL", "replaced"),
    ("터치 중 Qt 알림 대기 Q (ms)", "touch_queue"), ("터치 중 그리기 대기 WAIT (ms)", "touch_wait"),
    ("터치 중 동기화 시작까지 (ms)", "touch_sync"), ("초당 입력 큐 정체", "stalls"),
    ("초당 100ms 초과 교환 간격", "swap_long"), ("유효 시간 (초)", "seconds"),
)
GAPS = (("교환 간격 P95 (ms)", "p95_ms"), ("교환 간격 P99 (ms)", "p99_ms"))


def load_record(path):
    path = Path(path)
    if path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("분석기가 만든 record.json을 선택하세요.")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        meta, rows = data["meta"], data["rows"]
        fmt = FORMAT[meta["version"]]
        if not re.fullmatch(r"[0-9A-Fa-f]{8}", meta["id"]) or not 1 <= len(rows) <= 121:
            raise ValueError()
        if int(fmt[2:]) < 18:
            raise ValueError()
        if any(type(meta[k]) is not int for k in ("requested_s", "intervals", "p95_ms", "p99_ms")):
            raise ValueError()
        if meta["requested_s"] not in (10, 24, 30, 60, 120) or not (
                meta["intervals"] == 0 and meta["p95_ms"] == meta["p99_ms"] == -1 or
                meta["intervals"] > 0 and 0 <= meta["p95_ms"] <= meta["p99_ms"] <= 2501):
            raise ValueError()
        elapsed = 0
        for row in rows:
            elapsed += row["span_ms"]
            if row.get("end_ms") != elapsed or any(type(v) is not int for v in row.values()):
                raise ValueError()
            validate_row({key: row[key] for key in FORMATS[fmt]}, fmt)
        if elapsed != meta["elapsed_ms"]:
            raise ValueError()
        valid = [r for r in rows if r["fps"] >= 0 and 0 < r["span_ms"] <= 2500]
        if not valid or any(r["swaps"] < 0 for r in valid):
            raise ValueError()
        return meta, fmt, valid, len(rows) - len(valid)
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, RecursionError) as exc:
        raise ValueError(f"{path.name} 파일에서 CP18 이후의 유효한 FPS 기록을 읽을 수 없습니다.") from exc


def continuous(r):
    return (r["in"] >= 50 and r["touch_queue_n"] == r["signals"] > 0
            and r["touch_wait_n"] == r["waits"] > 0)


def stats(rows):
    if not rows:
        return {}
    seconds = sum(r["span_ms"] for r in rows) / 1000
    result = dict(seconds=seconds, fps=sum(r["swaps"] for r in rows) / seconds)
    # IN, DEC, BUF, SKIP and REPL are rounded rates. Counters need raw sums.
    for key in ("in", "dec", "buf", "skip", "replaced", "stalls", "swap_long"):
        if all(r[key] >= 0 for r in rows):
            result[key] = (sum(r[key] for r in rows) if key in ("stalls", "swap_long") else
                           sum(r[key] * r["span_ms"] for r in rows) / 1000) / seconds
    for key in ("touch_queue", "touch_wait", "touch_sync"):
        if key + "_n" not in rows[0]:
            continue
        n = sum(r[key + "_n"] for r in rows)
        if n and all(r[key + "_n"] >= 0 and r[key + "_ms"] >= 0 for r in rows):
            result[key] = sum(r[key + "_ms"] for r in rows) / n
    return result


def table(title, left, right, metrics):
    def display(n, delta=False, clipped=False):
        if n is None:
            return "—"
        if clipped:
            return "&gt;2500"
        return f"{n:+.2f}" if delta else f"{n:.2f}"

    body = []
    for label, key in metrics:
        a, b = left.get(key), right.get(key)
        gap = (label, key) in GAPS
        delta = b - a if None not in (a, b) and not (gap and 2501 in (a, b)) else None
        body.append(f"<tr><th>{label}</th><td>{display(a, clipped=gap and a == 2501)}</td>"
                    f"<td>{display(b, clipped=gap and b == 2501)}</td>"
                    f"<td>{display(delta, True)}</td></tr>")
    return (f"<h2>{title}</h2><table><thead><tr><th>지표</th><th>이전</th><th>이후</th>"
            f"<th>변화</th></tr></thead><tbody>{''.join(body)}</tbody></table>")


def compare(before, after, target):
    a, b = load_record(before), load_record(after)
    if a[0]["id"].upper() == b[0]["id"].upper():
        raise ValueError("같은 세션입니다. 다른 시험을 선택하세요.")
    def mode(fmt):
        if fmt in ("CP18", "CP19", "CP20"):
            return "FPS"
        return "NAVER drag" if fmt in NAVER_FORMATS else fmt
    if mode(a[1]) != mode(b[1]):
        raise ValueError("시험 종류가 다릅니다. 같은 종류의 기록을 선택하세요.")

    warnings = []
    if a[0]["requested_s"] != b[0]["requested_s"]:
        warnings.append("설정한 시험 길이가 다릅니다.")
    if any(x[0].get("partial") or x[3] for x in (a, b)):
        warnings.append("중단되거나 유효하지 않은 구간이 있습니다. 유효한 구간만 집계했습니다.")
    if a[0].get("hidden") != b[0].get("hidden") or (
            {r.get("profile") for r in a[2]} != {r.get("profile") for r in b[2]}):
        warnings.append("HUD 또는 갱신 설정이 다르거나 설정 기록이 없습니다.")
    if mode(a[1]) == "NAVER drag":
        warnings.append("드래그 요청과 지도 이동은 구분해야 합니다. 이 표는 영상 처리만 비교합니다.")
    def full(item):
        meta, _, rows, _ = item
        result = stats(rows)
        for _, key in GAPS:
            if meta[key] >= 0:
                result[key] = meta[key]
        return result
    whole = [full(x) for x in (a, b)]
    if all("in" in x for x in whole) and abs(whole[1]["in"] - whole[0]["in"]) > 5:
        warnings.append("평균 입력이 초당 5장 넘게 다릅니다. 장면과 입력량을 맞춰 보세요.")
    touch = [stats([r for r in x[2] if continuous(r)]) for x in (a, b)]
    if not all(touch):
        warnings.append("고입력 터치 구간을 양쪽에서 확보하지 못했습니다. 빈 수치는 비교에서 제외합니다.")
    def caption(item):
        meta, fmt, _, _ = item
        return f'{fmt} · {meta["id"]} · {meta["requested_s"]}초'
    html = f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CarPlay Full · FPS 전후 비교</title>
<style>
body{{margin:32px auto;max-width:840px;padding:0 16px 32px;background:#0c141c;color:#e8f3f9;font:16px/1.6 'Malgun Gothic',sans-serif}}
h1{{margin:2px 0 10px}}h2{{margin:32px 0 10px;font-size:19px}}b,td:last-child{{color:#72e5c5}}
p{{color:#bfd2e2}}aside{{color:#ffd398}}table{{background:#142331;border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}
th,td{{border-bottom:1px solid #2b4052;padding:7px 10px;text-align:right}}th:first-child{{text-align:left}}tbody th{{font-weight:400}}thead{{background:#203748}}
</style><b>CARPLAY FULL　/　{mode(a[1])}</b><h1>FPS 전후 비교</h1>
<p>이전　{caption(a)}<br>이후　{caption(b)}</p>
<aside>{'<br>'.join(escape(s) for s in warnings)}</aside>
{table('전체 기록', *whole, METRICS + GAPS)}
{table('초당 50장 이상 입력된 터치 구간', *touch, METRICS)}
<p>입력이 초당 50장 이상이고 Qt 알림과 그리기 대기 표본이 모두 터치로 분류된 구간만 골랐습니다.
터치에는 해제 후 150ms가 포함됩니다. 연속된 한 동작인지 구분할 수 없습니다.</p>
<p>변화는 이후에서 이전을 뺀 값입니다. 새 영상 교환은 실제 교환 횟수를 유효 시간으로 나눕니다.
입력·디코딩·전달·생략·교체는 시간 가중 근삿값입니다. 대기 시간은 항목별 표본 수로 계산합니다.
— 표시는 표본이 없거나 측정할 수 없다는 뜻입니다. CP 번호는 기록 형식이며 설치 버전은 별도로 확인하세요.</p></html>"""
    path = Path(target) / f'FPS-{a[0]["id"]}-{b[0]["id"]}.html'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    return path
