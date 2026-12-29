"""Pack the Mac source launcher on any platform, preserving LF and executable mode."""
import hashlib
from pathlib import Path
import zipfile

root = Path(__file__).resolve().parent.parent
source = root / "tools/carplay-simulator"
archive = root / "packages/CarPlayDrag-Mac-0.1.30.zip"
files = (".gitattributes", "CarPlayDrag.command", "CarPlayDrag.m", "drag.h", "test_drag.c", "README.ko.md")
with zipfile.ZipFile(archive, "w") as output:
    for name in files:
        entry = zipfile.ZipInfo("CarPlayDrag-0.1.30/" + name, (2026, 12, 29, 0, 0, 0))
        entry.create_system = 3
        entry.external_attr = (0o100755 if name.endswith(".command") else 0o100644) << 16
        data = (source / name).read_bytes().replace(b"\r\n", b"\n")
        output.writestr(entry, data, zipfile.ZIP_DEFLATED, compresslevel=9)
with zipfile.ZipFile(archive) as check:
    assert check.testzip() is None
    assert check.getinfo("CarPlayDrag-0.1.30/CarPlayDrag.command").external_attr >> 16 == 0o100755
print(archive.name, archive.stat().st_size, hashlib.sha256(archive.read_bytes()).hexdigest())
