"""Exercise the real gesture, video gate and receiver ring on emulated Thumb-2."""
from pathlib import Path
import struct
import subprocess
import sys

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UcError
from unicorn.arm_const import UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = REPO / "build/drag-arm"
sys.path.insert(0, str(REPO / "carplay-core/ihu"))
import toolchain

tc = toolchain.Ihu(str(REPO / "carplay-core/ihu/openihu"), str(OUT))
subprocess.check_call(tc.cxx + tc.cflags + tc.cxxflags + [
    "-DTEST_ARM", "-c", str(HERE / "gesture.cpp"), "-o", str(OUT / "case.obj")])
toolchain.run_rsp(toolchain.zig("lld-link"), [
    "/machine:arm", "/subsystem:windows", "/entry:check_arm", "/nodefaultlib",
    "/base:0x10000", "/out:case.exe", "case.obj"], str(OUT))
b = (OUT / "case.exe").read_bytes()
pe, = struct.unpack_from("<I", b, 60)
assert b[pe:pe+4] == b"PE\0\0"
sects, = struct.unpack_from("<H", b, pe+6)
size, = struct.unpack_from("<H", b, pe+20)
entry, base, length = struct.unpack_from("<I8xI24xI", b, pe+24+16)
uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
uc.reg_write(UC_ARM_REG_C1_C0_2, 0xf << 20)
uc.reg_write(UC_ARM_REG_FPEXC, 1 << 30)
uc.mem_map(base, length)
for i in range(sects):
    rva, n, offset = struct.unpack_from("<III", b, pe+24+size+i*40+12)
    if n:
        uc.mem_write(base+rva, b[offset:offset+n])
end = 0x7000000
uc.mem_map(end-0x10000, 0x11000)
uc.reg_write(UC_ARM_REG_SP, end)
uc.reg_write(UC_ARM_REG_LR, end | 1)
try:
    uc.emu_start((base+entry) | 1, end, timeout=12_000_000)
except UcError as error:
    line, = struct.unpack("<I", uc.mem_read(end, 4))
    if line:
        raise AssertionError(f"gesture.cpp:{line}") from error
    raise
assert uc.reg_read(UC_ARM_REG_PC) == end and uc.reg_read(UC_ARM_REG_R0) == 0x30600d
print("PASS: ARM Thumb-2 gesture.cpp checks on an isolated receiver area")
