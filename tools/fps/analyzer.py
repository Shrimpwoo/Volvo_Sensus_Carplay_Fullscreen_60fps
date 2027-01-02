"""Offline decoder and before/after comparison through CarPlay Full 0.1.32."""
import argparse
import os
from pathlib import Path
import queue
import sys
import threading
import webbrowser

from fps_schema import VERSIONS
from compare import compare
from record import PREFIXES, Pages, export, parse_page, read_file, scan_image

APP = "Sensus FPS Analyzer"
VERSION_RANGE = VERSIONS["CP12"] + " – 0.1.32"
FORMATS_TEXT = "·".join(reversed(VERSIONS))
FROZEN = getattr(sys, "frozen", False)
DEFAULT_DIR = (Path(sys.executable).parent if FROZEN else Path.cwd()) / "measurements"


class Sessions:
    """Accept mixed uploads, isolating a missing or conflicting set by session ID."""
    def __init__(self):
        self.groups = {}
        self.invalid = {}
        self.duplicates = {}

    def add(self, text):
        fmt, key, n, total, data = parse_page(text)
        pages = self.groups.setdefault(key, Pages())
        duplicate = n in pages.parts
        try:
            pages.add_page(fmt, key, n, total, data)
            if duplicate:
                self.duplicates[key] = self.duplicates.get(key, 0) + 1
            elif len(pages.parts) == total:
                pages.unpack()  # require both CRC and semantic validation before enabling export
        except ValueError as err:
            self.invalid[key] = str(err)  # do not silently choose one version of a page
        return pages

    def problem(self, pages):
        if pages.key in self.invalid:
            return self.invalid[pages.key]
        if pages.missing:
            return "누락된 페이지 " + ", ".join(map(str, pages.missing))
        return ""


def gui(target, hz=4):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    root = tk.Tk()
    root.title(APP + "   ·   CarPlay Full " + VERSION_RANGE)
    root.geometry("780x645")
    root.minsize(720, 630)
    root.configure(bg="#0c141c")
    root.option_add("*Font", "{Malgun Gothic} 11")
    inbox = queue.Queue()
    batch, pages = Sessions(), Pages()
    current_report = None
    controls = []
    busy = False

    def panel(parent, bg="#0c141c", **kw):
        return tk.Frame(parent, bg=bg, **kw)

    def label(parent, value, size=11, color="#ddedf7", bold=False, **kw):
        return tk.Label(parent, text=value, bg=parent["bg"], fg=color, anchor="w",
                        font=("Malgun Gothic", size, "bold" if bold else "normal"), **kw)

    def button(parent, value, action, accent=False):
        widget = tk.Button(parent, text=value, command=action, bd=0, relief="flat", cursor="hand2",
                           font=("Malgun Gothic", 11, "bold"), bg="#63e4bf" if accent else "#2a4052",
                           fg="#08251f" if accent else "#eef8ff", activebackground="#b9f8e5",
                           activeforeground="#09251f", disabledforeground="#758895", padx=17, pady=10)
        controls.append(widget)
        return widget

    def update_view(status=""):
        issue = batch.problem(pages)
        ready = bool(pages.parts) and not issue
        picker["state"] = "readonly" if not busy and batch.groups else "disabled"
        for w in controls:
            w["state"] = "disabled" if busy else "normal"
        analyze["state"] = "normal" if ready and not busy else "disabled"
        meter["text"] = f"{len(pages.parts)} / {pages.total or '–'}"
        version = pages.fmt + " 형식" if pages.fmt else ""
        session["text"] = (f"{pages.key}   ·   {version}   ·   중복 {batch.duplicates.get(pages.key, 0)}건"
                           if pages.key else "세션 대기 중")
        progress.delete("all")
        count = pages.total or 1
        width = max(10, progress.winfo_width()) / count
        for i in range(count):
            progress.create_rectangle(i*width, 0, (i+1)*width-2, 7, outline="",
                                      fill="#63e4bf" if i+1 in pages.parts else "#314354")
        details["text"] = ("NAVER drag 요청과 커서·버튼, Qt 창, QML, DiPO 읽기 기록을 대조하세요." if ready and pages.fmt == "CP31" else
                           "NAVER drag 요청과 Qt·DiPO 관측값을 실제 지도 반응과 대조하세요." if ready and pages.fmt == "CP30" else
                           "Qt 생성자별 조회·선택 결과와 앱 내부 슬라이더의 이동 거리를 확인하세요." if ready and pages.fmt == "CP29" else
                           "Qt 함수별 조회 결과와 DiPO의 패널 접촉·전달 기록을 확인하세요." if ready and pages.fmt == "CP28" else
                           "10초 A/B 시험을 읽었습니다. Qt와 SendInput의 입력과 전달 결과를 비교하세요." if ready and pages.fmt in ("CP26", "CP27") else
                           "24초 통합 진단을 읽었습니다. 단계별 입력과 Qt 동기화 구간을 확인하세요." if ready and pages.fmt == "CP25" else
                           "10초 진단을 읽었습니다. 보고서에서 좌표 변환과 창 조회, 터치 전달 결과를 확인하세요." if ready and pages.fmt == "CP24" else
                           "연결 전후의 화면 크기와 창 검사 결과를 보고서에서 비교하세요." if ready and pages.fmt == "CP23" else
                           "10초 터치 시험을 읽었습니다. 사전 검사와 입력 시도 내역을 확인하세요." if ready and pages.fmt == "CP22" else
                           "10초 터치 시험을 읽었습니다. 보고서의 입력 기록과 실제 지도 이동을 대조하세요." if ready and pages.fmt == "CP21" else
                           "모든 페이지를 읽었습니다. 터치 시험 조건, 갱신 경로와 긴 공백을 확인하세요." if ready and pages.fmt == "CP20" else
                           "모든 페이지를 읽었습니다. 갱신 요청과 터치 중 Qt 동기화 전후의 대기를 확인하세요." if ready and pages.fmt == "CP19" else
                           "모든 페이지를 읽었습니다. EGLImage 재사용, glFinish와 터치 중 Qt 대기를 확인하세요." if ready and pages.fmt == "CP18" else
                           "모든 페이지를 읽었습니다. 보고서에서 EGL_DIRECT 비율과 제로 카피 판정을 확인하세요." if ready and pages.fmt == "CP17" else
                           "모든 페이지를 읽었습니다. 보고서에서 EGL 사용 여부와 경로별 교환 장수를 확인하세요." if ready and pages.fmt == "CP16" else
                           "모든 페이지를 읽었습니다. 전송 시험과 복사 부하를 함께 분석할 수 있습니다." if ready and pages.fmt == "CP14" else
                           "모든 페이지를 읽었습니다." if ready else
                           (issue[:100] + "…" if len(issue) > 100 else issue) if pages.parts else
                           "여러 시험의 QR을 함께 추가하면 세션별로 분류합니다.")
        if status:
            note["text"] = status

    def ingest(action):
        nonlocal busy
        if busy: return
        busy = True
        update_view("QR을 확인하고 있습니다. 영상은 시간이 걸릴 수 있습니다…")

        def background():
            errors = []
            found = []
            for caption, read in action:
                try:
                    found.extend(read())
                except Exception as err:
                    errors.append(caption + "   " + str(err))
            inbox.put((found, errors))

        threading.Thread(target=background, daemon=True).start()
        root.after(80, collect)

    def choose(event):
        nonlocal pages, current_report
        pages = list(batch.groups.values())[picker.current()]
        current_report = None
        update_view("선택한 세션의 페이지 상태를 확인하세요.")

    def collect():
        nonlocal busy, pages, current_report
        try:
            found, errors = inbox.get_nowait()
        except queue.Empty:
            root.after(80, collect)
            return
        busy = False
        selected = None
        for s in found:
            try:
                added = batch.add(s)
                selected = selected or added
            except ValueError as err:
                errors.append(str(err))
        if selected:
            pages, current_report = selected, None
            picker["values"] = [f'{item.key}   ·   {item.fmt}   ·   {len(item.parts)}/{item.total}   ·   '
                                + ("충돌 또는 오류" if item.key in batch.invalid else "누락" if item.missing else "복원 완료")
                                for item in batch.groups.values()]
            picker.current(list(batch.groups).index(pages.key))
        update_view(f"세션 {len(batch.groups)}건 · 분석할 세션을 위에서 선택하세요." if len(batch.groups) > 1 else
                    "나머지 페이지를 추가하세요." if pages.missing else
                    "일부 항목을 건너뛰었습니다." if errors else
                    "초기화 후 해당 세션의 원본을 다시 선택하세요." if pages.key in batch.invalid else
                    "검사값과 측정 기록을 확인했습니다." if pages.key else "QR을 찾지 못했습니다.")
        if errors:
            messagebox.showwarning(APP, "\n".join(errors[:6]), parent=root)

    def browse():
        files = filedialog.askopenfilenames(parent=root, title="QR 사진, 동영상 또는 텍스트 선택",
                    filetypes=(("QR 사진 · 동영상 · 텍스트", "*.png *.jpg *.jpeg *.heic *.heif *.webp *.bmp *.mp4 *.mov *.m4v *.txt"), ("모든 파일", "*.*")))
        if files:
            ingest([(Path(f).name, lambda f=f: read_file(f, hz)) for f in files])

    def paste(event=None):
        if busy: return
        try:
            data = root.clipboard_get().strip()
        except tk.TclError:
            data = ""
        if data.startswith(PREFIXES):
            ingest([("클립보드", lambda: data.split())])
            return
        from PIL import ImageGrab
        try:
            image = ImageGrab.grabclipboard()
            if isinstance(image, list):
                ingest([(Path(f).name, lambda f=f: read_file(f, hz)) for f in image])
            elif image:
                ingest([("클립보드", lambda: scan_image(image))])
            else:
                note["text"] = f"QR 이미지 또는 {FORMATS_TEXT} 중 하나로 시작하는 텍스트를 먼저 복사하세요."
        except Exception as err:
            messagebox.showerror(APP, str(err), parent=root)

    def reset():
        nonlocal batch, pages, current_report
        batch, pages, current_report = Sessions(), Pages(), None
        picker.set("")
        picker["values"] = ()
        update_view("이전 분석 파일은 저장 폴더에 그대로 남아 있습니다.")

    def generate():
        nonlocal current_report
        try:
            current_report = export(pages, target)
            note["text"] = "분석 완료   ·   " + str(current_report.parent)
            webbrowser.open(current_report.resolve().as_uri())
        except Exception as err:
            messagebox.showerror(APP, str(err), parent=root)

    def compare_files():
        nonlocal current_report
        paths = []
        for step in ("이전", "이후"):
            selected = filedialog.askopenfilename(
                parent=root, title=f"{step} 시험의 record.json 선택",
                initialdir=str(target if target.exists() else target.parent),
                filetypes=[("FPS 분석 기록", "record.json"), ("JSON", "*.json")])
            if not selected:
                return
            paths.append(selected)
        try:
            current_report = compare(*paths, target)
            note["text"] = "전후 비교 완료   ·   " + current_report.name
            webbrowser.open(current_report.resolve().as_uri())
        except (ValueError, OSError) as err:
            messagebox.showerror(APP, str(err), parent=root)

    def directory():
        nonlocal target
        p = filedialog.askdirectory(title="분석 결과를 저장할 폴더", parent=root, initialdir=str(target if target.exists() else target.parent))
        if p:
            target = Path(p)
            location["text"] = str(target)

    def open_folder():
        try:
            folder = current_report.parent if current_report else target
            folder.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(folder)
            else:
                webbrowser.open(folder.resolve().as_uri())
        except OSError as err:
            messagebox.showerror(APP, str(err), parent=root)

    body = panel(root)
    body.pack(fill="both", expand=True, padx=30, pady=22)
    label(body, f"CARPLAY FULL   /   {VERSION_RANGE}                 OFFLINE", 10, "#63e4bf", True).pack(anchor="w")
    label(body, "Sensus  프레임 분석", 23, bold=True).pack(anchor="w", pady=(4, 6))
    label(body, "QR 사진이나 동영상을 추가하세요. 누락된 페이지만 따로 보충할 수 있습니다.", 11, "#b5c9d6").pack(anchor="w")
    box = panel(body, "#172633", padx=20, pady=16)
    box.pack(fill="x", pady=17)
    picker = ttk.Combobox(box, state="disabled", font=("Malgun Gothic", 11))
    picker.pack(fill="x", pady=(0, 6))
    picker.bind("<<ComboboxSelected>>", choose)
    top = panel(box, box["bg"])
    top.pack(fill="x")
    session = label(top, "", 11, "#b6cbd8", True)
    session.pack(side="left")
    meter = label(top, "", 18, "#63e4bf", True)
    meter.pack(side="right")
    progress = tk.Canvas(box, height=7, highlightthickness=0, bg=box["bg"])
    progress.pack(fill="x", pady=10)
    details = label(box, "", 11, wraplength=615, justify="left")
    details.pack(fill="x")
    actions = panel(box, box["bg"])
    actions.pack(fill="x", pady=(14, 0))
    button(actions, "사진·영상 추가", browse, True).pack(side="left")
    button(actions, "붙여넣기  Ctrl+V", paste).pack(side="left", padx=9)
    button(actions, "초기화", reset).pack(side="right")
    label(body, "결과 저장 폴더", 10, "#91a9ba", True).pack(anchor="w")
    location = label(body, str(target), 10, wraplength=655, justify="left")
    location.pack(fill="x", pady=(3, 10))
    footer = panel(body)
    footer.pack(fill="x")
    button(footer, "저장 위치 변경", directory).pack(side="left")
    button(footer, "폴더 열기", open_folder).pack(side="left", padx=9)
    button(footer, "전후 비교", compare_files).pack(side="left")
    analyze = button(footer, "분석 보고서 만들기", generate, True)
    analyze.pack(side="right")
    note = label(body, "파일은 이 PC에서만 읽습니다. HTML, CSV, JSON을 세션별로 저장합니다.", 10,
                 "#a1bcce", wraplength=670, justify="left")
    note.pack(fill="x", pady=(14, 0))
    root.bind("<Control-v>", paste)
    progress.bind("<Configure>", lambda e: update_view())
    update_view()
    root.mainloop()


def main():
    parser = argparse.ArgumentParser(description=APP + " · CarPlay Full " + VERSION_RANGE)
    parser.add_argument("photos", nargs="*", help=f"QR 사진·동영상 또는 {FORMATS_TEXT} 텍스트 파일")
    parser.add_argument("--out", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("BEFORE", "AFTER"),
                        help="이전과 이후 시험의 record.json을 순서대로 비교")
    parser.add_argument("--hz", type=int, choices=range(1, 31), default=4, metavar="1~30",
                        help="동영상 QR 검사 빈도, 기본 초당 4장")
    args = parser.parse_args()
    if args.compare:
        if args.photos:
            parser.error("--compare에는 record.json 파일 두 개만 지정하세요.")
        try:
            path = compare(*args.compare, args.out)
            if sys.stdout:
                print(path)
            return 0
        except (ValueError, OSError) as err:
            if sys.stderr:
                print(err, file=sys.stderr)
            else:
                from tkinter import messagebox
                messagebox.showerror(APP, str(err))
            return 1
    if not args.photos:
        gui(args.out, args.hz)
        return 0
    batch, errors, warnings = Sessions(), [], []
    for name in args.photos:
        try:
            for text in read_file(name, args.hz):
                try:
                    batch.add(text)
                except ValueError as err:
                    errors.append(f"{Path(name).name} · {err}")
        except Exception as err:
            warnings.append(f"{Path(name).name} · {err}")
    if not batch.groups:
        errors.append("읽을 수 있는 QR 세션이 없습니다.")
    for key, pages in batch.groups.items():
        if batch.problem(pages):
            errors.append(f"{key} · {batch.problem(pages)}")
            continue
        try:
            result = export(pages, args.out)
            if sys.stdout:
                print(result)
        except Exception as err:
            errors.append(f"{key} · {err}")
    if warnings or errors:
        message = "\n".join(errors + warnings)
        if sys.stderr:
            print(message, file=sys.stderr)
        else:
            from tkinter import messagebox
            show = messagebox.showerror if errors else messagebox.showwarning
            show(APP, message)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
