"""Build a standalone IHU 3.2 viewer. No receiver binary or DiPO code is linked."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
IHU = REPO / "carplay-core/ihu"
SDK = IHU / "openihu"
OUT = REPO / "build/drag"
VENDOR = HERE / "vendor"
sys.path.insert(0, str(IHU))
import manifest
import toolchain


def build(conf):
    tc = toolchain.Ihu(str(SDK), str(OUT))
    tc.imports("coredll", [str(SDK / "spec/coredll.spec")])
    tc.cxx_imports("qt", str(VENDOR / "host/qt.imports"))
    obj = str(OUT / "main.o")
    subprocess.check_call(tc.cxx + tc.cflags + tc.cxxflags + [
        "-I", str(VENDOR / "host"), "-I", str(VENDOR / "src"),
        "-c", str(HERE / "main.cpp"), "-o", obj])
    return Path(tc.link(conf["ViewProcess"], [obj], ["coredll", "qt"]))


def icon(size):
    from PySide6.QtCore import Qt, QPointF, QByteArray, QBuffer, QIODevice
    from PySide6.QtGui import QColor, QImage, QPainter, QPen
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 100, size / 100)
    p.setBrush(QColor("#16202b"))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(1, 1, 98, 98, 23, 23)
    p.setPen(QPen(QColor("#70e1db"), 7, Qt.SolidLine, Qt.RoundCap))
    for end in [(79, 50), (62, 33), (62, 67)]:
        p.drawLine(QPointF(22 if end[1] == 50 else 79, 50), QPointF(*end))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#f4f8fc"))
    p.drawEllipse(12, 40, 20, 20)
    p.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise RuntimeError("cannot encode icon")
    return bytes(data)


def package(conf, exe):
    ident = conf["PackageID"]
    version = conf["VersionName"]
    path = REPO / "spappstore.json"
    catalog = json.loads(path.read_text(encoding="utf8"))
    app = next((a for a in catalog["apps"] if a["id"] == ident), None)
    if app is not None and (app["name"], app["version"]) != (conf["ApplicationName"], version):
        raise RuntimeError("existing package ID or release would be overwritten")
    ini = OUT / "ManifestFile.ini"
    manifest.write_manifest(conf, str(ini))
    files = {exe.name: exe.read_bytes(), ini.name: ini.read_bytes()}
    for name in ("main.qml", "DragPanel.qml"):
        files["qml/" + name] = (HERE / "qml" / name).read_bytes()
    for name, source in {
        "NOTICE.txt": HERE / "NOTICE.txt", "LICENSE.txt": VENDOR / "LICENSE",
        "upstream-NOTICE.txt": VENDOR / "NOTICE.txt",
        "LICENSE-host.txt": VENDOR / "LICENSE-host.txt",
        "LICENSE-sdk.txt": VENDOR / "LICENSE-sdk.txt",
    }.items():
        files["licenses/" + name] = source.read_bytes()
    for name, size in (("app_pane", 84), ("icon", 84), ("mini", 80), ("tile_icon", 176)):
        files[name + ".png"] = icon(size)
    url = f"packages/{ident}-{version}.zip"
    archive = REPO / url
    with zipfile.ZipFile(archive, "w") as z:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, (2026, 12, 29, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, data, zipfile.ZIP_DEFLATED, compresslevel=9)
    store_icon = f"images/{ident}.png"
    (REPO / store_icon).write_bytes(files["tile_icon.png"])
    if app is None:
        app = {}
        catalog["apps"].append(app)
    app.update(id=ident, name=conf["ApplicationName"], version=version, versionCode=int(conf["Version"]),
               summary="IHU 3.2. Needs a live SensusCarPlay 1.0.11-beta receiver. Parked only. One 240 px map drag after hold and release.",
               author="Shrimpwoo + contributors", url=url, size=archive.stat().st_size,
               sha256=hashlib.sha256(archive.read_bytes()).hexdigest(), ihu=["3.2"], icon=store_icon)
    path.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf8", newline="\n")
    print(url, app["size"], app["sha256"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", action="store_true", help="also build the ZIP and update the local catalog")
    args = parser.parse_args()
    cfg = manifest.read_conf(HERE / "app.conf")
    binary = build(cfg)
    if args.package:
        package(cfg, binary)
