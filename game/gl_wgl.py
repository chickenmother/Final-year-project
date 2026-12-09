"""Pure-Python Win32 WGL OpenGL 3.3 Core offscreen renderer via ``ctypes``.

Uses only signed built-in Windows system libraries (``user32.dll``,
``gdi32.dll``, ``opengl32.dll``) so Hybrid 2A+2B GPU rendering works cleanly on
machines where Windows Application Control blocks unsigned third-party ``.pyd``
binaries such as ``moderngl``'s native extension.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
from typing import Any, Callable

# Win32 / WGL constants
_PFD_DRAW_TO_WINDOW = 0x00000004
_PFD_SUPPORT_OPENGL = 0x00000020
_PFD_DOUBLEBUFFER = 0x00000001
_PFD_TYPE_RGBA = 0
_PFD_MAIN_PLANE = 0

_WGL_CONTEXT_MAJOR_VERSION_ARB = 0x2091
_WGL_CONTEXT_MINOR_VERSION_ARB = 0x2092
_WGL_CONTEXT_PROFILE_MASK_ARB = 0x9126
_WGL_CONTEXT_CORE_PROFILE_BIT_ARB = 0x00000001

# OpenGL constants
_GL_VENDOR = 0x1F00
_GL_RENDERER = 0x1F01
_GL_VERSION = 0x1F02
_GL_TRIANGLES = 0x0004
_GL_UNSIGNED_BYTE = 0x1401
_GL_FLOAT = 0x1406
_GL_RGBA = 0x1908
_GL_RGBA8 = 0x8058
_GL_TEXTURE_2D = 0x0DE1
_GL_TEXTURE_MIN_FILTER = 0x2801
_GL_TEXTURE_MAG_FILTER = 0x2800
_GL_LINEAR = 0x2601
_GL_PACK_ALIGNMENT = 0x0D05
_GL_ARRAY_BUFFER = 0x8892
_GL_STATIC_DRAW = 0x88E4
_GL_FRAGMENT_SHADER = 0x8B30
_GL_VERTEX_SHADER = 0x8B31
_GL_COMPILE_STATUS = 0x8B81
_GL_LINK_STATUS = 0x8B82
_GL_FRAMEBUFFER = 0x8D40
_GL_COLOR_ATTACHMENT0 = 0x8CE0
_GL_FRAMEBUFFER_COMPLETE = 0x8CD5


class _PixelFormatDescriptor(ctypes.Structure):
    _fields_ = [
        ("nSize", wintypes.WORD),
        ("nVersion", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("iPixelType", ctypes.c_ubyte),
        ("cColorBits", ctypes.c_ubyte),
        ("cRedBits", ctypes.c_ubyte),
        ("cRedShift", ctypes.c_ubyte),
        ("cGreenBits", ctypes.c_ubyte),
        ("cGreenShift", ctypes.c_ubyte),
        ("cBlueBits", ctypes.c_ubyte),
        ("cBlueShift", ctypes.c_ubyte),
        ("cAlphaBits", ctypes.c_ubyte),
        ("cAlphaShift", ctypes.c_ubyte),
        ("cAccumBits", ctypes.c_ubyte),
        ("cAccumRedBits", ctypes.c_ubyte),
        ("cAccumGreenBits", ctypes.c_ubyte),
        ("cAccumBlueBits", ctypes.c_ubyte),
        ("cAccumAlphaBits", ctypes.c_ubyte),
        ("cDepthBits", ctypes.c_ubyte),
        ("cStencilBits", ctypes.c_ubyte),
        ("cAuxBuffers", ctypes.c_ubyte),
        ("iLayerType", ctypes.c_ubyte),
        ("bReserved", ctypes.c_ubyte),
        ("dwLayerMask", wintypes.DWORD),
        ("dwVisibleMask", wintypes.DWORD),
        ("dwDamageMask", wintypes.DWORD),
    ]


def _load_win32_libs():
    if sys.platform != "win32":
        raise RuntimeError("ctypes WGL backend is only supported on Windows")

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    opengl32 = ctypes.WinDLL("opengl32", use_last_error=True)

    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL

    gdi32.ChoosePixelFormat.argtypes = [wintypes.HDC, ctypes.POINTER(_PixelFormatDescriptor)]
    gdi32.ChoosePixelFormat.restype = ctypes.c_int
    gdi32.SetPixelFormat.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.POINTER(_PixelFormatDescriptor)]
    gdi32.SetPixelFormat.restype = wintypes.BOOL

    opengl32.wglCreateContext.argtypes = [wintypes.HDC]
    opengl32.wglCreateContext.restype = wintypes.HANDLE
    opengl32.wglDeleteContext.argtypes = [wintypes.HANDLE]
    opengl32.wglDeleteContext.restype = wintypes.BOOL
    opengl32.wglMakeCurrent.argtypes = [wintypes.HDC, wintypes.HANDLE]
    opengl32.wglMakeCurrent.restype = wintypes.BOOL
    opengl32.wglGetProcAddress.argtypes = [ctypes.c_char_p]
    opengl32.wglGetProcAddress.restype = ctypes.c_void_p

    # Core GL 1.1 exports directly from opengl32.dll
    opengl32.glGetString.argtypes = [ctypes.c_uint]
    opengl32.glGetString.restype = ctypes.c_char_p
    opengl32.glViewport.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    opengl32.glDrawArrays.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int]
    opengl32.glPixelStorei.argtypes = [ctypes.c_uint, ctypes.c_int]
    opengl32.glReadPixels.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p,
    ]
    opengl32.glGenTextures.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
    opengl32.glBindTexture.argtypes = [ctypes.c_uint, ctypes.c_uint]
    opengl32.glTexImage2D.argtypes = [
        ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p,
    ]
    opengl32.glTexParameteri.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_int]
    opengl32.glDeleteTextures.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
    opengl32.glGetError.argtypes = []
    opengl32.glGetError.restype = ctypes.c_uint

    return user32, gdi32, opengl32


def _gl_proc(opengl32, name: bytes, restype, *argtypes):
    addr = opengl32.wglGetProcAddress(name)
    if not addr:
        raise RuntimeError(f"OpenGL 3.3 entry point missing: {name.decode('ascii', 'replace')}")
    proto = ctypes.WINFUNCTYPE(restype, *argtypes)
    return proto(addr)


class _GlApi:
    """Loaded OpenGL 1.1–3.3 function table bound to the active WGL context."""

    def __init__(self, opengl32):
        self.core = opengl32
        u32 = ctypes.c_uint
        i32 = ctypes.c_int
        f32 = ctypes.c_float
        vp = ctypes.c_void_p
        u32p = ctypes.POINTER(u32)
        i32p = ctypes.POINTER(i32)
        f32p = ctypes.POINTER(f32)
        c_str = ctypes.c_char_p

        self.glCreateShader = _gl_proc(opengl32, b"glCreateShader", u32, u32)
        self.glShaderSource = _gl_proc(opengl32, b"glShaderSource", None, u32, i32, ctypes.POINTER(c_str), i32p)
        self.glCompileShader = _gl_proc(opengl32, b"glCompileShader", None, u32)
        self.glGetShaderiv = _gl_proc(opengl32, b"glGetShaderiv", None, u32, u32, i32p)
        self.glGetShaderInfoLog = _gl_proc(opengl32, b"glGetShaderInfoLog", None, u32, i32, i32p, c_str)
        self.glDeleteShader = _gl_proc(opengl32, b"glDeleteShader", None, u32)

        self.glCreateProgram = _gl_proc(opengl32, b"glCreateProgram", u32)
        self.glAttachShader = _gl_proc(opengl32, b"glAttachShader", None, u32, u32)
        self.glLinkProgram = _gl_proc(opengl32, b"glLinkProgram", None, u32)
        self.glGetProgramiv = _gl_proc(opengl32, b"glGetProgramiv", None, u32, u32, i32p)
        self.glGetProgramInfoLog = _gl_proc(opengl32, b"glGetProgramInfoLog", None, u32, i32, i32p, c_str)
        self.glUseProgram = _gl_proc(opengl32, b"glUseProgram", None, u32)
        self.glDeleteProgram = _gl_proc(opengl32, b"glDeleteProgram", None, u32)

        self.glGenVertexArrays = _gl_proc(opengl32, b"glGenVertexArrays", None, i32, u32p)
        self.glBindVertexArray = _gl_proc(opengl32, b"glBindVertexArray", None, u32)
        self.glDeleteVertexArrays = _gl_proc(opengl32, b"glDeleteVertexArrays", None, i32, u32p)

        self.glGenBuffers = _gl_proc(opengl32, b"glGenBuffers", None, i32, u32p)
        self.glBindBuffer = _gl_proc(opengl32, b"glBindBuffer", None, u32, u32)
        self.glBufferData = _gl_proc(opengl32, b"glBufferData", None, u32, ctypes.c_ssize_t, vp, u32)
        self.glDeleteBuffers = _gl_proc(opengl32, b"glDeleteBuffers", None, i32, u32p)

        self.glGetAttribLocation = _gl_proc(opengl32, b"glGetAttribLocation", i32, u32, c_str)
        self.glEnableVertexAttribArray = _gl_proc(opengl32, b"glEnableVertexAttribArray", None, u32)
        self.glVertexAttribPointer = _gl_proc(opengl32, b"glVertexAttribPointer", None, u32, i32, u32, ctypes.c_ubyte, i32, vp)

        self.glGenFramebuffers = _gl_proc(opengl32, b"glGenFramebuffers", None, i32, u32p)
        self.glBindFramebuffer = _gl_proc(opengl32, b"glBindFramebuffer", None, u32, u32)
        self.glFramebufferTexture2D = _gl_proc(opengl32, b"glFramebufferTexture2D", None, u32, u32, u32, u32, i32)
        self.glCheckFramebufferStatus = _gl_proc(opengl32, b"glCheckFramebufferStatus", u32, u32)
        self.glDeleteFramebuffers = _gl_proc(opengl32, b"glDeleteFramebuffers", None, i32, u32p)

        self.glGetUniformLocation = _gl_proc(opengl32, b"glGetUniformLocation", i32, u32, c_str)
        self.glUniform1i = _gl_proc(opengl32, b"glUniform1i", None, i32, i32)
        self.glUniform1f = _gl_proc(opengl32, b"glUniform1f", None, i32, f32)
        self.glUniform2f = _gl_proc(opengl32, b"glUniform2f", None, i32, f32, f32)
        self.glUniform4f = _gl_proc(opengl32, b"glUniform4f", None, i32, f32, f32, f32, f32)
        self.glUniform4fv = _gl_proc(opengl32, b"glUniform4fv", None, i32, i32, f32p)


class WglRenderer:
    """Offscreen OpenGL 3.3 renderer backed purely by Windows WGL + ``ctypes``."""

    def __init__(
        self,
        vert_src: str,
        frag_src: str,
        params_fn: Callable[..., dict[str, Any]],
        pack_fn: Callable[..., dict[str, Any]],
    ) -> None:
        self._params_fn = params_fn
        self._pack_fn = pack_fn
        self.user32, self.gdi32, self.opengl32 = _load_win32_libs()
        self.hwnd: Any = None
        self.hdc: Any = None
        self.hglrc: Any = None
        self.gl: _GlApi | None = None
        self.prog = 0
        self.vao = 0
        self.vbo = 0
        self.fbos: dict[tuple[int, int], tuple[int, int]] = {}
        self._read_bufs: dict[tuple[int, int], ctypes.Array] = {}
        self._vec4_bufs: dict[tuple[str, int], ctypes.Array] = {}
        self.locs: dict[str, int] = {}

        try:
            self.hwnd = self.user32.CreateWindowExW(
                0, "STATIC", "fyp_wgl", 0, 0, 0, 1, 1, None, None, None, None
            )
            if not self.hwnd:
                raise RuntimeError("CreateWindowExW failed for hidden WGL window")
            self.hdc = self.user32.GetDC(self.hwnd)
            if not self.hdc:
                raise RuntimeError("GetDC failed for hidden WGL window")

            pfd = _PixelFormatDescriptor()
            pfd.nSize = ctypes.sizeof(_PixelFormatDescriptor)
            pfd.nVersion = 1
            pfd.dwFlags = _PFD_DRAW_TO_WINDOW | _PFD_SUPPORT_OPENGL | _PFD_DOUBLEBUFFER
            pfd.iPixelType = _PFD_TYPE_RGBA
            pfd.cColorBits = 32
            pfd.cAlphaBits = 8
            pfd.iLayerType = _PFD_MAIN_PLANE

            fmt = self.gdi32.ChoosePixelFormat(self.hdc, ctypes.byref(pfd))
            if not fmt or not self.gdi32.SetPixelFormat(self.hdc, fmt, ctypes.byref(pfd)):
                raise RuntimeError("SetPixelFormat failed for WGL context")

            base_ctx = self.opengl32.wglCreateContext(self.hdc)
            if not base_ctx:
                raise RuntimeError("wglCreateContext failed")
            if not self.opengl32.wglMakeCurrent(self.hdc, base_ctx):
                self.opengl32.wglDeleteContext(base_ctx)
                raise RuntimeError("wglMakeCurrent failed on base WGL context")
            self.hglrc = base_ctx

            # Upgrade to explicit OpenGL 3.3 Core context when supported
            arb_addr = self.opengl32.wglGetProcAddress(b"wglCreateContextAttribsARB")
            if arb_addr:
                create_attribs = ctypes.WINFUNCTYPE(
                    wintypes.HANDLE, wintypes.HDC, wintypes.HANDLE, ctypes.POINTER(ctypes.c_int)
                )(arb_addr)
                attribs = (ctypes.c_int * 7)(
                    _WGL_CONTEXT_MAJOR_VERSION_ARB, 3,
                    _WGL_CONTEXT_MINOR_VERSION_ARB, 3,
                    _WGL_CONTEXT_PROFILE_MASK_ARB, _WGL_CONTEXT_CORE_PROFILE_BIT_ARB,
                    0,
                )
                core_ctx = create_attribs(self.hdc, None, attribs)
                if core_ctx:
                    self.opengl32.wglMakeCurrent(self.hdc, core_ctx)
                    self.opengl32.wglDeleteContext(base_ctx)
                    self.hglrc = core_ctx

            self.gl = _GlApi(self.opengl32)
            self.prog = self._build_program(vert_src, frag_src)
            self._build_quad()
            self._cache_uniforms()
        except Exception:
            self.close()
            raise

    def _compile_shader(self, shader_type: int, src: str) -> int:
        gl = self.gl
        assert gl is not None
        sh = gl.glCreateShader(shader_type)
        raw = src.encode("utf-8")
        src_ptr = ctypes.c_char_p(raw)
        length = ctypes.c_int(len(raw))
        gl.glShaderSource(sh, 1, ctypes.byref(src_ptr), ctypes.byref(length))
        gl.glCompileShader(sh)
        status = ctypes.c_int(0)
        gl.glGetShaderiv(sh, _GL_COMPILE_STATUS, ctypes.byref(status))
        if not status.value:
            buf = ctypes.create_string_buffer(2048)
            gl.glGetShaderInfoLog(sh, len(buf), None, buf)
            gl.glDeleteShader(sh)
            raise RuntimeError(f"GLSL compile error: {buf.value.decode('utf-8', 'replace')}")
        return sh

    def _build_program(self, vert_src: str, frag_src: str) -> int:
        gl = self.gl
        assert gl is not None
        vs = self._compile_shader(_GL_VERTEX_SHADER, vert_src)
        try:
            fs = self._compile_shader(_GL_FRAGMENT_SHADER, frag_src)
        except Exception:
            gl.glDeleteShader(vs)
            raise
        prog = gl.glCreateProgram()
        gl.glAttachShader(prog, vs)
        gl.glAttachShader(prog, fs)
        gl.glLinkProgram(prog)
        gl.glDeleteShader(vs)
        gl.glDeleteShader(fs)

        status = ctypes.c_int(0)
        gl.glGetProgramiv(prog, _GL_LINK_STATUS, ctypes.byref(status))
        if not status.value:
            buf = ctypes.create_string_buffer(2048)
            gl.glGetProgramInfoLog(prog, len(buf), None, buf)
            gl.glDeleteProgram(prog)
            raise RuntimeError(f"GLSL link error: {buf.value.decode('utf-8', 'replace')}")
        return prog

    def _build_quad(self) -> None:
        gl = self.gl
        assert gl is not None
        verts = (ctypes.c_float * 12)(
            -1.0, -1.0,
             1.0, -1.0,
            -1.0,  1.0,
            -1.0,  1.0,
             1.0, -1.0,
             1.0,  1.0,
        )
        vao = ctypes.c_uint(0)
        vbo = ctypes.c_uint(0)
        gl.glGenVertexArrays(1, ctypes.byref(vao))
        gl.glBindVertexArray(vao.value)
        gl.glGenBuffers(1, ctypes.byref(vbo))
        gl.glBindBuffer(_GL_ARRAY_BUFFER, vbo.value)
        gl.glBufferData(_GL_ARRAY_BUFFER, ctypes.sizeof(verts), verts, _GL_STATIC_DRAW)

        loc = gl.glGetAttribLocation(self.prog, b"in_pos")
        if loc < 0:
            loc = 0
        gl.glEnableVertexAttribArray(loc)
        gl.glVertexAttribPointer(loc, 2, _GL_FLOAT, 0, 8, None)
        gl.glBindVertexArray(0)
        self.vao = vao.value
        self.vbo = vbo.value

    def _cache_uniforms(self) -> None:
        gl = self.gl
        assert gl is not None
        names = (
            "u_res", "u_time", "u_steps", "u_octaves", "u_shadows",
            "u_max_lights", "u_vol_steps", "u_game_over", "u_player",
            "u_rocks", "u_bots", "u_bullets", "u_particles",
            "u_rock_count", "u_bot_count", "u_bullet_count", "u_particle_count",
        )
        for name in names:
            self.locs[name] = gl.glGetUniformLocation(self.prog, name.encode("ascii"))

    def _get_fbo(self, w: int, h: int) -> tuple[int, int]:
        key = (w, h)
        cached = self.fbos.get(key)
        if cached is not None:
            return cached
        gl = self.gl
        assert gl is not None
        tex = ctypes.c_uint(0)
        fbo = ctypes.c_uint(0)
        gl.core.glGenTextures(1, ctypes.byref(tex))
        gl.core.glBindTexture(_GL_TEXTURE_2D, tex.value)
        gl.core.glTexParameteri(_GL_TEXTURE_2D, _GL_TEXTURE_MIN_FILTER, _GL_LINEAR)
        gl.core.glTexParameteri(_GL_TEXTURE_2D, _GL_TEXTURE_MAG_FILTER, _GL_LINEAR)
        gl.core.glTexImage2D(_GL_TEXTURE_2D, 0, _GL_RGBA8, w, h, 0, _GL_RGBA, _GL_UNSIGNED_BYTE, None)

        gl.glGenFramebuffers(1, ctypes.byref(fbo))
        gl.glBindFramebuffer(_GL_FRAMEBUFFER, fbo.value)
        gl.glFramebufferTexture2D(_GL_FRAMEBUFFER, _GL_COLOR_ATTACHMENT0, _GL_TEXTURE_2D, tex.value, 0)
        status = gl.glCheckFramebufferStatus(_GL_FRAMEBUFFER)
        if status != _GL_FRAMEBUFFER_COMPLETE:
            gl.glDeleteFramebuffers(1, ctypes.byref(fbo))
            gl.core.glDeleteTextures(1, ctypes.byref(tex))
            raise RuntimeError(f"WGL framebuffer incomplete: 0x{status:x}")
        pair = (fbo.value, tex.value)
        self.fbos[key] = pair
        return pair

    def render_rgbx(self, game, size: tuple[int, int], overdraw: int = 1, quality: str | None = None) -> bytes:
        gl = self.gl
        assert gl is not None
        w = max(1, int(size[0]))
        h = max(1, int(size[1]))
        self.opengl32.wglMakeCurrent(self.hdc, self.hglrc)
        fbo, _tex = self._get_fbo(w, h)
        params = self._params_fn(quality=quality, overdraw=overdraw)
        u = self._pack_fn(game, (w, h))

        gl.glBindFramebuffer(_GL_FRAMEBUFFER, fbo)
        gl.core.glViewport(0, 0, w, h)
        gl.glUseProgram(self.prog)
        gl.glBindVertexArray(self.vao)

        loc = self.locs
        gl.glUniform2f(loc["u_res"], float(w), float(h))
        gl.glUniform1f(loc["u_time"], float(u["time_s"]))
        gl.glUniform1i(loc["u_steps"], int(params["steps"]))
        gl.glUniform1i(loc["u_octaves"], int(params["octaves"]))
        gl.glUniform1i(loc["u_shadows"], int(params["shadows"]))
        gl.glUniform1i(loc["u_max_lights"], int(params["max_lights"]))
        gl.glUniform1i(loc["u_vol_steps"], int(params["vol_steps"]))
        gl.glUniform1f(loc["u_game_over"], float(u["game_over"]))
        px, py, pz, pw = u["player"]
        gl.glUniform4f(loc["u_player"], float(px), float(py), float(pz), float(pw))

        gl.glUniform1i(loc["u_rock_count"], int(u["rock_count"]))
        gl.glUniform1i(loc["u_bot_count"], int(u["bot_count"]))
        gl.glUniform1i(loc["u_bullet_count"], int(u["bullet_count"]))
        gl.glUniform1i(loc["u_particle_count"], int(u["particle_count"]))

        for uname, key in (
            ("u_rocks", "rocks"),
            ("u_bots", "bots"),
            ("u_bullets", "bullets"),
            ("u_particles", "particles"),
        ):
            items = u[key]
            n_items = len(items)
            buf_key = (uname, n_items)
            arr = self._vec4_bufs.get(buf_key)
            if arr is None:
                arr = (ctypes.c_float * (n_items * 4))()
                self._vec4_bufs[buf_key] = arr
            idx = 0
            for x, y, z, wv in items:
                arr[idx] = float(x)
                arr[idx + 1] = float(y)
                arr[idx + 2] = float(z)
                arr[idx + 3] = float(wv)
                idx += 4
            gl.glUniform4fv(loc[uname], n_items, arr)

        gl.core.glDrawArrays(_GL_TRIANGLES, 0, 6)
        out = self._read_bufs.get((w, h))
        if out is None:
            out = (ctypes.c_ubyte * (w * h * 4))()
            self._read_bufs[(w, h)] = out
        gl.core.glPixelStorei(_GL_PACK_ALIGNMENT, 4)
        gl.core.glReadPixels(0, 0, w, h, _GL_RGBA, _GL_UNSIGNED_BYTE, out)
        return ctypes.string_at(out, w * h * 4)

    def info(self) -> dict[str, str]:
        self.opengl32.wglMakeCurrent(self.hdc, self.hglrc)
        def _s(const: int) -> str:
            raw = self.opengl32.glGetString(const)
            return raw.decode("utf-8", "replace") if raw else ""

        return {
            "vendor": _s(_GL_VENDOR),
            "renderer": _s(_GL_RENDERER),
            "version": _s(_GL_VERSION),
            "backend": "wgl",
        }

    def close(self) -> None:
        gl = self.gl
        try:
            if gl is not None and self.hdc and self.hglrc:
                self.opengl32.wglMakeCurrent(self.hdc, self.hglrc)
                for fbo, tex in self.fbos.values():
                    fbo_c = ctypes.c_uint(fbo)
                    tex_c = ctypes.c_uint(tex)
                    gl.glDeleteFramebuffers(1, ctypes.byref(fbo_c))
                    gl.core.glDeleteTextures(1, ctypes.byref(tex_c))
                self.fbos.clear()
                self._read_bufs.clear()
                self._vec4_bufs.clear()
                if self.vao:
                    v = ctypes.c_uint(self.vao)
                    gl.glDeleteVertexArrays(1, ctypes.byref(v))
                    self.vao = 0
                if self.vbo:
                    b = ctypes.c_uint(self.vbo)
                    gl.glDeleteBuffers(1, ctypes.byref(b))
                    self.vbo = 0
                if self.prog:
                    gl.glDeleteProgram(self.prog)
                    self.prog = 0
        except Exception:
            pass
        self.fbos.clear()
        try:
            if self.hglrc:
                self.opengl32.wglMakeCurrent(None, None)
                self.opengl32.wglDeleteContext(self.hglrc)
                self.hglrc = None
        except Exception:
            pass
        try:
            if self.hwnd and self.hdc:
                self.user32.ReleaseDC(self.hwnd, self.hdc)
                self.hdc = None
        except Exception:
            pass
        try:
            if self.hwnd:
                self.user32.DestroyWindow(self.hwnd)
                self.hwnd = None
        except Exception:
            pass
