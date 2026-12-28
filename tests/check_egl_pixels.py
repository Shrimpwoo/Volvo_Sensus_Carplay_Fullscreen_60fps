"""Optional PC test. Run with Python + NumPy and a local ANGLE directory argument.
Renders source GLSL into a 748x856 EGL pbuffer. Uses synthetic RGBA bytes to
stand in for the native pixmap. It does not test OMX, EGLImage or IHU drivers.
"""
import ast
import ctypes as C
from pathlib import Path
import re
import sys

import numpy as np

WIDTH, HEIGHT, PITCH = 748, 856, 768
CORE = Path(__file__).resolve().parents[1] / "carplay-core" / "core"
P, I, S = C.c_void_p, C.c_int, C.c_char_p


def shader(filename, name, order=None):
    """Join the string literals and named shader macros from the actual source."""
    src = (CORE / filename).read_text(encoding="utf-8").replace("\\\n", "")
    macros = dict(re.findall(r"^#define (\w+)(?:\(order\))?[ \t]+(.+)$", src, re.M))
    if order:
        macros["order"] = '"' + order + '"'
        expr = macros[name]
    else:
        expr = re.search(r"static const char " + name + r"\[\]\s*=\s*(.*?);\s*\n", src, re.S)[1]

    def expand(code):
        return "".join(ast.literal_eval(t) if t.startswith('"') else expand(macros[t])
                       for t in re.findall(r'"(?:[^"\\]|\\.)*"|\w+', code))
    return expand(expr).encode()


def api(module, name, ret, *args):
    f = getattr(module, name)
    f.restype, f.argtypes = ret, args
    return f


def attrs(*values):
    return (I * (len(values) + 1))(*values, 0x3038)


def main(folder):
    gl = C.WinDLL(str(folder / "libGLESv2.dll"))
    egl = C.WinDLL(str(folder / "libEGL.dll"))
    display = api(egl, "eglGetDisplay", P, P)(None)
    assert display and api(egl, "eglInitialize", I, P, P, P)(display, None, None), "EGL display"
    config, count = P(), I()
    attrs8 = attrs(0x3033, 1, 0x3040, 4, 0x3024, 8, 0x3023, 8, 0x3022, 8, 0x3021, 8)
    assert api(egl, "eglChooseConfig", I, P, P, P, I, P)(display, attrs8, C.byref(config), 1, C.byref(count)) and count.value
    context = api(egl, "eglCreateContext", P, P, P, P, P)(display, config, None, attrs(0x3098, 2))
    surface = api(egl, "eglCreatePbufferSurface", P, P, P, P)(display, config, attrs(0x3057, WIDTH, 0x3056, HEIGHT))
    current = api(egl, "eglMakeCurrent", I, P, P, P, P)
    assert context and surface and current(display, surface, surface, context)
    try:
        print(api(gl, "glGetString", S, I)(0x1F01).decode())
        print(api(gl, "glGetString", S, I)(0x1F02).decode())
        verify(gl)
    finally:
        current(display, None, None, None)
        api(egl, "eglDestroySurface", I, P, P)(display, surface)
        api(egl, "eglDestroyContext", I, P, P)(display, context)
        api(egl, "eglTerminate", I, P)(display)


def program(gl, vert, frag):
    result = gl.glCreateProgram()
    for kind, code in [(0x8B31, vert), (0x8B30, frag)]:
        s = gl.glCreateShader(kind)
        api(gl, "glShaderSource", None, I, I, P, P)(s, 1, C.byref(S(code)), None)
        gl.glCompileShader(s)
        ok = I()
        gl.glGetShaderiv(s, 0x8B81, C.byref(ok))
        log = C.create_string_buffer(4096)
        gl.glGetShaderInfoLog(s, len(log), None, log)
        assert ok.value, log.value
        gl.glAttachShader(result, s)
        gl.glDeleteShader(s)
    api(gl, "glBindAttribLocation", None, I, I, S)(result, 0, b"p")
    gl.glLinkProgram(result)
    gl.glGetProgramiv(result, 0x8B82, C.byref(ok))
    gl.glGetProgramInfoLog(result, len(log), None, log)
    assert ok.value, log.value
    return result


def render(gl, prog, y, uv, rows, order, poison):
    tex = (I * 2)()
    gl.glGenTextures(2, tex)
    gl.glUseProgram(prog)
    loc = api(gl, "glGetUniformLocation", I, I, S)
    set2 = api(gl, "glUniform2f", None, I, C.c_float, C.c_float)
    set2(loc(prog, b"part"), 1, 1)
    gl.glUniform1i(loc(prog, b"y"), 0)
    if order:
        buf = np.full((rows * 3 // 2, PITCH), poison, dtype=np.uint8)
        buf[:HEIGHT, :WIDTH] = y
        buf[rows:rows + HEIGHT // 2, :WIDTH] = uv
        if order == "bgra":
            buf[:, 0::4], buf[:, 2::4] = buf[:, 2::4].copy(), buf[:, 0::4].copy()
        planes = [(0x1908, PITCH // 4, buf)]
        set2(loc(prog, b"size"), WIDTH, HEIGHT)
        set2(loc(prog, b"rows"), rows, len(buf))
    else:
        planes = [(0x1909, WIDTH, y), (0x190A, WIDTH // 2, uv)]
        gl.glUniform1i(loc(prog, b"c"), 1)
    for i, (fmt, width, data) in enumerate(planes):
        gl.glActiveTexture(0x84C0 + i)
        gl.glBindTexture(0x0DE1, tex[i])
        for k in (0x2800, 0x2801): gl.glTexParameteri(0x0DE1, k, 0x2600 if order else 0x2601)
        for k in (0x2802, 0x2803): gl.glTexParameteri(0x0DE1, k, 0x812F)
        gl.glTexImage2D(0x0DE1, 0, fmt, width, len(data), 0, fmt, 0x1401, P(data.ctypes.data))
    corners = (C.c_float * 8)(-1, -1, 1, -1, -1, 1, 1, 1)
    gl.glViewport(0, 0, WIDTH, HEIGHT)
    gl.glEnableVertexAttribArray(0)
    gl.glVertexAttribPointer(0, 2, 0x1406, 0, 0, corners)
    gl.glDrawArrays(5, 0, 4)
    rgba = np.empty((HEIGHT, WIDTH, 4), dtype=np.uint8)
    gl.glReadPixels(0, 0, WIDTH, HEIGHT, 0x1908, 0x1401, P(rgba.ctypes.data))
    gl.glDeleteTextures(2, tex)
    assert gl.glGetError() == 0
    assert (rgba[:, :, 3] == 255).all()
    return rgba[::-1, :, :3].astype(np.int16)


def reference(y, uv):
    # NV12 centered chroma with half-texel interpolation and clamp-to-edge.
    d = uv.reshape(HEIGHT // 2, WIDTH // 2, 2).astype(float)
    for axis in (0, 1):
        i = np.arange(d.shape[axis] * 2)
        j = np.clip(i // 2 + 2 * (i % 2) - 1, 0, len(i) // 2 - 1)
        d = .75 * d.take(i // 2, axis=axis) + .25 * d.take(j, axis=axis)
    u, v = np.moveaxis(d - .502 * 255, -1, 0)
    l = (y.astype(float) - .0627 * 255) * 1.1644
    return np.rint(np.clip(np.stack([l + 1.596*v, l - .3918*u - .813*v, l + 2.0172*u], -1), 0, 255)).astype(np.int16)


def verify(gl):
    legacy = program(gl, shader("screen.c", "vertex_text"), shader("screen.c", "fragment_text"))
    packed = {o: program(gl, shader("egl_path.c", "vertex_code"), shader("egl_path.c", "SHADER", o))
              for o in ("bgra", "rgba")}
    prev = None
    for scene in range(2):
        rng = np.random.default_rng(90 + scene)
        y = rng.integers(16, 236, size=(HEIGHT, WIDTH), dtype=np.uint8)
        uv = rng.integers(16, 241, size=(HEIGHT // 2, WIDTH), dtype=np.uint8)
        cpu = reference(y, uv)
        old = render(gl, legacy, y, uv, None, None, None)
        print("scene", scene, "legacy max vs CPU", abs(old - cpu).max())
        for order, prog in packed.items():
            for rows in (864, 896):
                out, alt = [render(gl, prog, y, uv, rows, order, p) for p in (0, 255)]
                delta = abs(out - old)
                print(order, rows, "padding pixel differences", (out != alt).any(axis=-1).sum(),
                      "CPU max", abs(out - cpu).max(), "legacy max", delta.max(), "legacy mean", round(float(delta.mean()), 5))
                assert np.array_equal(out, alt)
                assert abs(out - cpu).max() <= 3 and delta.max() <= 3
                if prev is not None: assert np.array_equal(out, prev)
                prev = out
        if scene: assert not np.array_equal(before, prev)
        before, prev = prev, None
    for p in [legacy, *packed.values()]: gl.glDeleteProgram(p)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
