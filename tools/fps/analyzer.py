"""Offline decoder for CarPlay Full 0.1.12 through 0.1.24 diagnostic QR pages."""
import argparse
import os
from pathlib import Path
import queue
import sys
import threading
import webbrowser

from fps_schema import VERSIONS
from record import PREFIXES, Pages, export, read_file, scan_image

APP = "Sensus FPS Analyzer"
VERSION_RANGE = VERSIONS["CP12"] + " – " + VERSIONS["CP24"]
FORMATS_TEXT = "·".join(reversed(VERSIONS))
FROZEN = getattr(sys, "frozen", False)
DEFAULT_DIR = (Path(sys.executable).parent if FROZEN else Path.cwd()) / "measurements"


def select(files, pages):
    for name in files:
        for text in read_file(name):
            pages.add(text)


def gui(target):
    import tkinter as tk
    from tkinter import filedialog, messagebox
    root = tk.Tk()
    root.title(APP + "   ·   CarPlay Full " + VERSION_RANGE)
    root.geometry("780x580")
    root.minsize(720, 565)
    root.configure(bg="#0c141c")
    root.option_add("*Font", "{Malgun Gothic} 11")
    inbox = queue.Queue()
    pages = Pages()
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
        ready = bool(pages.parts) and not pages.missing
        for w in controls:
            w["state"] = "disabled" if busy else "normal"
        analyze["state"] = "normal" if ready and not busy else "disabled"
        meter["text"] = f"{len(pages.parts)} / {pages.total or '–'}"
        version = "0.1.14 / 0.1.15" if pages.fmt == "CP14" else VERSIONS.get(pages.fmt)
        session["text"] = f"세션  {pages.key}   ·   {version}" if pages.key else "세션 대기 중"
        progress.delete("all")
        count = pages.total or 1
        width = max(10, progress.winfo_width()) / count
        for i in range(count):
            progress.create_rectangle(i*width, 0, (i+1)*width-2, 7, outline="",
                                      fill="#63e4bf" if i+1 in pages.parts else "#314354")
        details["text"] = ("10초 진단을 읽었습니다. 보고서에서 좌표 변환과 창 조회, 터치 전달 결과를 확인하세요." if ready and pages.fmt == "CP24" else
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
                           "필요한 페이지   " + ", ".join(map(str, pages.missing)) if pages.parts else
                           "한 테스트의 QR 사진을 순서와 관계없이 추가하세요.")
        if status:
            note["text"] = status

    def ingest(action):
        nonlocal busy
        if busy: return
        busy = True
        update_view("사진에서 측정 코드를 확인하고 있습니다…")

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

    def collect():
        nonlocal busy
        try:
            found, errors = inbox.get_nowait()
        except queue.Empty:
            root.after(80, collect)
            return
        busy = False
        for s in found:
            try:
                pages.add(s)
            except ValueError as err:
                errors.append(str(err))
        update_view("일부 항목을 건너뛰었습니다." if errors else "검사값 확인과 분석을 진행할 수 있습니다." if pages.total and not pages.missing else "나머지 사진을 추가하세요.")
        if errors:
            messagebox.showwarning(APP, "\n".join(errors[:6]), parent=root)

    def browse():
        files = filedialog.askopenfilenames(parent=root, title="한 테스트의 QR 사진 선택",
                    filetypes=(("QR 사진 또는 텍스트", "*.png *.jpg *.jpeg *.heic *.heif *.webp *.bmp *.txt"), ("모든 파일", "*.*")))
        if files:
            ingest([(Path(f).name, lambda f=f: read_file(f)) for f in files])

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
                ingest([(Path(f).name, lambda f=f: read_file(f)) for f in image])
            elif image:
                ingest([("클립보드", lambda: scan_image(image))])
            else:
                note["text"] = f"QR 이미지 또는 {FORMATS_TEXT} 중 하나로 시작하는 텍스트를 먼저 복사하세요."
        except Exception as err:
            messagebox.showerror(APP, str(err), parent=root)

    def reset():
        nonlocal pages, current_report
        pages, current_report = Pages(), None
        update_view("이전 분석 파일은 저장 폴더에 그대로 남아 있습니다.")

    def generate():
        nonlocal current_report
        try:
            current_report = export(pages, target)
            note["text"] = "분석 완료   ·   " + str(current_report.parent)
            webbrowser.open(current_report.resolve().as_uri())
        except Exception as err:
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
    label(body, "차량에서 FPS test → Show QR code를 열고 각 페이지를 한 장씩 촬영하세요.", 11, "#b5c9d6").pack(anchor="w")
    box = panel(body, "#172633", padx=20, pady=16)
    box.pack(fill="x", pady=17)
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
    button(actions, "QR 사진 추가", browse, True).pack(side="left")
    button(actions, "붙여넣기  Ctrl+V", paste).pack(side="left", padx=9)
    button(actions, "초기화", reset).pack(side="right")
    label(body, "결과 저장 폴더", 10, "#91a9ba", True).pack(anchor="w")
    location = label(body, str(target), 10, wraplength=655, justify="left")
    location.pack(fill="x", pady=(3, 10))
    footer = panel(body)
    footer.pack(fill="x")
    button(footer, "저장 위치 변경", directory).pack(side="left")
    button(footer, "폴더 열기", open_folder).pack(side="left", padx=9)
    analyze = button(footer, "분석 보고서 만들기", generate, True)
    analyze.pack(side="right")
    note = label(body, "사진은 이 PC에서만 읽습니다. HTML, CSV, JSON을 세션별로 저장합니다.", 10,
                 "#a1bcce", wraplength=670, justify="left")
    note.pack(fill="x", pady=(14, 0))
    root.bind("<Control-v>", paste)
    progress.bind("<Configure>", lambda e: update_view())
    update_view()
    root.mainloop()


def main():
    parser = argparse.ArgumentParser(description=APP + " · CarPlay Full " + VERSION_RANGE)
    parser.add_argument("photos", nargs="*", help=f"QR 사진 또는 {FORMATS_TEXT} 텍스트 파일")
    parser.add_argument("--out", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args()
    if not args.photos:
        gui(args.out)
        return 0
    try:
        pages = Pages()
        select(args.photos, pages)
        result = export(pages, args.out)
        if sys.stdout: print(result)
        return 0
    except Exception as err:
        if sys.stderr:
            print(err, file=sys.stderr)
        else:
            from tkinter import messagebox
            messagebox.showerror(APP, str(err))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
