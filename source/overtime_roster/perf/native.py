"""The overlay's window and drawing: a layered, click-through, never-activated top-most window with per-pixel alpha, drawn
with GDI+ (part of Windows). Taken from Overtime's `hud/native.py` (MIT) and cut down to what the performance overlay
needs, so `perf/` depends on nothing else in the app.

New here: sizes in physical pixels on every monitor (a DPI context for this thread only), window events instead of
polling (the game's window moved, another window came to the front), and a wait that ends when the game's process does.

Everything runs on the overlay's one thread: GDI+ objects, windows, hotkeys and window events belong to the thread that
made them. Nothing here reaches into the game's process.
"""
import ctypes
import sys
from ctypes import wintypes as wt

P = ctypes.c_void_p
PIXEL_PARGB = 0xE200B           # PixelFormat32bppPARGB
WINDOWS = sys.platform == 'win32'

EVENT_FOREGROUND = 0x0003       # EVENT_SYSTEM_FOREGROUND
EVENT_MINIMIZE_START, EVENT_MINIMIZE_END = 0x0016, 0x0017
EVENT_LOCATION = 0x800B         # EVENT_OBJECT_LOCATIONCHANGE


class RectF(ctypes.Structure):
    _fields_ = [('x', ctypes.c_float), ('y', ctypes.c_float), ('w', ctypes.c_float), ('h', ctypes.c_float)]


class PointF(ctypes.Structure):
    _fields_ = [('x', ctypes.c_float), ('y', ctypes.c_float)]


class _StartupInput(ctypes.Structure):
    _fields_ = [('version', ctypes.c_uint32), ('callback', P), ('suppress_thread', ctypes.c_int),
                ('suppress_codecs', ctypes.c_int)]


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [('size', wt.DWORD), ('width', wt.LONG), ('height', wt.LONG), ('planes', wt.WORD), ('bits', wt.WORD),
                ('compression', wt.DWORD), ('image', wt.DWORD), ('xppm', wt.LONG), ('yppm', wt.LONG),
                ('used', wt.DWORD), ('important', wt.DWORD)]


class _Blend(ctypes.Structure):
    _fields_ = [('op', ctypes.c_ubyte), ('flags', ctypes.c_ubyte), ('alpha', ctypes.c_ubyte), ('format', ctypes.c_ubyte)]


class _WndClass(ctypes.Structure):
    _fields_ = [('style', wt.UINT), ('proc', P), ('cls_extra', ctypes.c_int), ('wnd_extra', ctypes.c_int),
                ('instance', wt.HINSTANCE), ('icon', wt.HANDLE), ('cursor', wt.HANDLE), ('brush', wt.HANDLE),
                ('menu', wt.LPCWSTR), ('name', wt.LPCWSTR)]


if WINDOWS:
    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    ENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    EVENTPROC = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG, wt.DWORD, wt.DWORD)

_gp = _user32 = _gdi32 = _kernel32 = None


def _bind(lib, name, res, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = res, list(args)


def load():
    """Bind the Windows functions once (not at import, so the package imports on any system)."""
    global _gp, _user32, _gdi32, _kernel32
    if _gp is not None:
        return
    # private WinDLL objects: argument types set here do not change `ctypes.windll` for the rest of the app
    gp, user32, gdi32, kernel32 = (ctypes.WinDLL(n, use_last_error=True) for n in ('gdiplus', 'user32', 'gdi32', 'kernel32'))
    i, f, u = ctypes.c_int, ctypes.c_float, ctypes.c_uint32
    for name, *args in [
        ('GdiplusStartup', P, P, P), ('GdipCreateBitmapFromScan0', i, i, i, i, P, P), ('GdipGetImageGraphicsContext', P, P),
        ('GdipDisposeImage', P), ('GdipDeleteGraphics', P), ('GdipSetSmoothingMode', P, i),
        ('GdipSetTextRenderingHint', P, i), ('GdipGraphicsClear', P, u), ('GdipCreateSolidFill', u, P),
        ('GdipSetSolidFillColor', P, u), ('GdipDeleteBrush', P), ('GdipFillRectangle', P, P, f, f, f, f),
        ('GdipFillPolygon', P, P, P, i, i), ('GdipCreatePen1', u, f, i, P), ('GdipDeletePen', P),
        ('GdipDrawLines', P, P, P, i),
        ('GdipCreateFontFamilyFromName', ctypes.c_wchar_p, P, P), ('GdipDeleteFontFamily', P),
        ('GdipCreateFont', P, f, i, i, P), ('GdipDeleteFont', P),
        ('GdipStringFormatGetGenericTypographic', P), ('GdipCloneStringFormat', P, P), ('GdipDeleteStringFormat', P),
        ('GdipSetStringFormatAlign', P, i), ('GdipSetStringFormatFlags', P, i),
        ('GdipDrawString', P, ctypes.c_wchar_p, i, P, P, P, P),
        ('GdipMeasureString', P, ctypes.c_wchar_p, i, P, P, P, P, P, P),
    ]:
        _bind(gp, name, i, *args)
    H, B, D, U = wt.HWND, wt.BOOL, wt.DWORD, wt.UINT
    for name, res, *args in [
        ('RegisterClassW', wt.ATOM, P),
        ('CreateWindowExW', H, D, wt.LPCWSTR, wt.LPCWSTR, D, i, i, i, i, H, wt.HMENU, wt.HINSTANCE, P),
        ('DefWindowProcW', ctypes.c_ssize_t, H, U, wt.WPARAM, wt.LPARAM), ('DestroyWindow', B, H), ('ShowWindow', B, H, i),
        ('SetWindowPos', B, H, H, i, i, i, i, U),
        ('UpdateLayeredWindow', B, H, wt.HDC, P, P, wt.HDC, P, wt.COLORREF, P, D),
        ('GetDC', wt.HDC, H), ('ReleaseDC', i, H, wt.HDC),
        ('PeekMessageW', B, P, H, U, U, U), ('TranslateMessage', B, P), ('DispatchMessageW', ctypes.c_ssize_t, P),
        ('MsgWaitForMultipleObjectsEx', D, D, P, D, D, D), ('PostThreadMessageW', B, D, U, wt.WPARAM, wt.LPARAM),
        ('RegisterHotKey', B, H, i, U, U), ('UnregisterHotKey', B, H, i),
        ('GetForegroundWindow', H), ('GetWindowThreadProcessId', D, H, P), ('IsWindowVisible', B, H), ('IsIconic', B, H),
        ('IsWindow', B, H), ('GetClientRect', B, H, P), ('ClientToScreen', B, H, P), ('EnumWindows', B, P, wt.LPARAM),
        ('GetDpiForWindow', U, H),
        ('SetWinEventHook', wt.HANDLE, D, D, wt.HMODULE, P, D, D, D), ('UnhookWinEvent', B, wt.HANDLE),
    ]:
        _bind(user32, name, res, *args)
    if hasattr(user32, 'SetThreadDpiAwarenessContext'):
        _bind(user32, 'SetThreadDpiAwarenessContext', P, P)
    for name, res, *args in [
        ('CreateCompatibleDC', wt.HDC, wt.HDC), ('DeleteDC', B, wt.HDC),
        ('CreateDIBSection', wt.HBITMAP, wt.HDC, P, U, P, wt.HANDLE, D),
        ('SelectObject', wt.HGDIOBJ, wt.HDC, wt.HGDIOBJ), ('DeleteObject', B, wt.HGDIOBJ),
    ]:
        _bind(gdi32, name, res, *args)
    _bind(kernel32, 'GetModuleHandleW', wt.HMODULE, wt.LPCWSTR)
    _bind(kernel32, 'GetCurrentThreadId', D)
    token, startup = ctypes.c_size_t(), _StartupInput(1, None, 0, 0)
    if gp.GdiplusStartup(ctypes.byref(token), ctypes.byref(startup), None) != 0:
        raise OSError('GDI+ did not start')
    _user32, _gdi32, _kernel32, _gp = user32, gdi32, kernel32, gp


def real_pixels():
    """This thread sees every monitor in physical pixels; the rest of the app keeps its own DPI mode."""
    load()
    if hasattr(_user32, 'SetThreadDpiAwarenessContext'):
        for context in (-4, -3):                # PER_MONITOR_AWARE_V2, then PER_MONITOR_AWARE on an older Windows 10
            if _user32.SetThreadDpiAwarenessContext(context):
                return


def color(text, alpha=255):
    """'#rrggbb' as the ARGB number GDI+ wants."""
    return (alpha << 24) | int(text.lstrip('#'), 16)


class Gfx:
    """Drawing on one Surface. Colours are ARGB ints (see `color`)."""

    def __init__(self, graphics):
        self.g, self._fonts = graphics, {}
        self._brush, self._fmt = P(), P()
        base = P()
        _gp.GdipCreateSolidFill(0, ctypes.byref(self._brush))
        _gp.GdipStringFormatGetGenericTypographic(ctypes.byref(base))       # no extra space round the text
        _gp.GdipCloneStringFormat(base, ctypes.byref(self._fmt))
        _gp.GdipSetStringFormatFlags(self._fmt, 0x1000 | 0x4000 | 0x800)    # NoWrap | NoClip | MeasureTrailingSpaces
        _gp.GdipSetSmoothingMode(graphics, 4)               # anti-alias
        _gp.GdipSetTextRenderingHint(graphics, 4)           # anti-alias, not ClearType (that needs a solid background)

    def close(self):
        for family, font in self._fonts.values():
            _gp.GdipDeleteFont(font)
            _gp.GdipDeleteFontFamily(family)
        _gp.GdipDeleteBrush(self._brush)
        _gp.GdipDeleteStringFormat(self._fmt)
        _gp.GdipDeleteGraphics(self.g)

    def clear(self):
        _gp.GdipGraphicsClear(self.g, 0)

    def fill_rect(self, x, y, w, h, argb):
        _gp.GdipSetSolidFillColor(self._brush, argb)
        _gp.GdipFillRectangle(self.g, self._brush, x, y, w, h)

    def fill_polygon(self, points, argb):
        arr = (PointF * len(points))(*points)
        _gp.GdipSetSolidFillColor(self._brush, argb)
        _gp.GdipFillPolygon(self.g, self._brush, arr, len(points), 0)

    def lines(self, points, width, argb):
        """One line through all the points."""
        if len(points) < 2:
            return
        pen, arr = P(), (PointF * len(points))(*points)
        _gp.GdipCreatePen1(argb, width, 2, ctypes.byref(pen))
        _gp.GdipDrawLines(self.g, pen, arr, len(points))
        _gp.GdipDeletePen(pen)

    def font(self, name, px, bold=False):
        key = (name, round(px, 1), bold)
        if key not in self._fonts:
            family, font = P(), P()
            if _gp.GdipCreateFontFamilyFromName(name, None, ctypes.byref(family)) != 0:
                _gp.GdipCreateFontFamilyFromName('Segoe UI', None, ctypes.byref(family))
            _gp.GdipCreateFont(family, float(px), 1 if bold else 0, 2, ctypes.byref(font))
            self._fonts[key] = (family, font)
        return self._fonts[key][1]

    def text(self, s, x, y, font, argb, w=4000, align=0):
        """Draw `s` with its top at y; align 0 left, 1 centre, 2 right inside a box `w` wide."""
        _gp.GdipSetStringFormatAlign(self._fmt, align)
        box = RectF(x, y, w, 1000)
        _gp.GdipSetSolidFillColor(self._brush, argb)
        _gp.GdipDrawString(self.g, s, -1, font, ctypes.byref(box), self._fmt, self._brush)

    def width(self, s, font):
        _gp.GdipSetStringFormatAlign(self._fmt, 0)
        box, out = RectF(0, 0, 8000, 1000), RectF()
        _gp.GdipMeasureString(self.g, s, -1, font, ctypes.byref(box), self._fmt, ctypes.byref(out), None, None)
        return out.w


def _wndproc(hwnd, msg, wparam, lparam):
    if msg == 0x84:                 # WM_NCHITTEST: HTTRANSPARENT, the click goes to the window below
        return -1
    if msg == 0x21:                 # WM_MOUSEACTIVATE: MA_NOACTIVATE
        return 3
    return _user32.DefWindowProcW(hwnd, msg, wparam, lparam)


CLASS_NAME = 'OvertimePerfOverlay'
_proc = None                        # kept: Windows calls it for as long as the app runs


def _register():
    global _proc
    if _proc is not None:
        return
    proc = WNDPROC(_wndproc)
    wc = _WndClass()
    wc.proc = ctypes.cast(proc, P).value
    wc.instance = _kernel32.GetModuleHandleW(None)
    wc.name = CLASS_NAME
    if not _user32.RegisterClassW(ctypes.byref(wc)):
        raise ctypes.WinError(ctypes.get_last_error())
    _proc = proc


class Surface:
    """One overlay window and its pixels. Paint on `gfx`, then `present(x, y)`; `move` shows the same pixels elsewhere."""
    STYLE = 0x80000 | 0x20 | 0x08000000 | 0x8 | 0x80       # LAYERED | TRANSPARENT | NOACTIVATE | TOPMOST | TOOLWINDOW

    def __init__(self, width, height):
        load()
        _register()
        self.w, self.h = max(1, int(width)), max(1, int(height))
        self.visible = False
        self.hwnd = _user32.CreateWindowExW(self.STYLE, CLASS_NAME, 'Overtime performance', 0x80000000, 0, 0, self.w,
                                            self.h, None, None, _kernel32.GetModuleHandleW(None), None)     # WS_POPUP
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        screen = _user32.GetDC(None)
        self.dc = _gdi32.CreateCompatibleDC(screen)
        info = _BitmapInfoHeader(ctypes.sizeof(_BitmapInfoHeader), self.w, -self.h, 1, 32, 0, 0, 0, 0, 0, 0)
        self.bits = P()
        self.dib = _gdi32.CreateDIBSection(self.dc, ctypes.byref(info), 0, ctypes.byref(self.bits), None, 0)
        _user32.ReleaseDC(None, screen)
        if not self.dib:
            _gdi32.DeleteDC(self.dc)
            _user32.DestroyWindow(self.hwnd)
            raise OSError('no memory for the overlay')
        self._old = _gdi32.SelectObject(self.dc, self.dib)
        self.bitmap, graphics = P(), P()
        _gp.GdipCreateBitmapFromScan0(self.w, self.h, self.w * 4, PIXEL_PARGB, self.bits, ctypes.byref(self.bitmap))
        _gp.GdipGetImageGraphicsContext(self.bitmap, ctypes.byref(graphics))
        self.gfx = Gfx(graphics)

    def present(self, x, y):
        pos, size, src = wt.POINT(int(x), int(y)), wt.SIZE(self.w, self.h), wt.POINT(0, 0)
        blend = _Blend(0, 0, 255, 1)                                    # AC_SRC_OVER, AC_SRC_ALPHA
        _user32.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(pos), ctypes.byref(size), self.dc, ctypes.byref(src), 0,
                                    ctypes.byref(blend), 2)             # ULW_ALPHA
        self.move(x, y)

    def move(self, x, y):
        """Top-most again each time: a game that goes borderless can put itself above."""
        flags = 0x0001 | 0x0010 | (0 if self.visible else 0x0040)       # NOSIZE | NOACTIVATE | SHOWWINDOW
        _user32.SetWindowPos(self.hwnd, wt.HWND(-1), int(x), int(y), 0, 0, flags)
        self.visible = True

    def hide(self):
        if self.visible:
            _user32.ShowWindow(self.hwnd, 0)
            self.visible = False

    def pixels(self):
        """(width, height, BGRA bytes, premultiplied), for the tests."""
        return self.w, self.h, ctypes.string_at(self.bits, self.w * self.h * 4)

    def close(self):
        self.gfx.close()
        _gp.GdipDisposeImage(self.bitmap)
        _gdi32.SelectObject(self.dc, self._old)
        _gdi32.DeleteObject(self.dib)
        _gdi32.DeleteDC(self.dc)
        _user32.DestroyWindow(self.hwnd)


# ---- the game's window

def window_pid(hwnd):
    pid = wt.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def foreground_pid():
    hwnd = _user32.GetForegroundWindow()
    return window_pid(hwnd) if hwnd else 0


def client_rect(hwnd):
    """(left, top, width, height) of what the window draws in, without its title bar, in pixels; None when it is
    minimized, hidden or gone."""
    if not hwnd or not _user32.IsWindow(hwnd) or not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd):
        return None
    r, p = wt.RECT(), wt.POINT(0, 0)
    if not _user32.GetClientRect(hwnd, ctypes.byref(r)) or not _user32.ClientToScreen(hwnd, ctypes.byref(p)):
        return None
    return (p.x, p.y, r.right, r.bottom) if r.right >= 160 and r.bottom >= 90 else None


def main_window(pid):
    """The largest visible window of the process, 0 when it has none yet."""
    best = [0, 0]

    @ENUMPROC
    def each(hwnd, _):
        if window_pid(hwnd) == pid:
            rect = client_rect(hwnd)
            if rect and rect[2] * rect[3] > best[0]:
                best[:] = rect[2] * rect[3], hwnd
        return True
    _user32.EnumWindows(each, 0)
    return best[1]


def window_dpi(hwnd):
    return _user32.GetDpiForWindow(hwnd) or 96


# ---- keys, events, waiting

def register_hotkey(ident, vk):
    """A system-wide key for this thread (it arrives through `pump`); False when another program holds it. While it is
    registered, no window gets the key press."""
    return bool(_user32.RegisterHotKey(None, ident, 0x4000, vk))            # MOD_NOREPEAT


def unregister_hotkey(ident):
    _user32.UnregisterHotKey(None, ident)


class WindowEvents:
    """Calls `on_event(event, hwnd)` on this thread when another window comes to the front, and when a window of `pid` moves,
    is minimized or restored. Windows delivers them as messages (out of context): nothing is loaded into any process."""

    def __init__(self, pid, on_event):
        def got(_hook, event, hwnd, obj, child, _thread, _time):
            if obj == 0 and child == 0:                                     # the window itself, not a part of it
                on_event(event, hwnd)
        self._proc = EVENTPROC(got)
        self._hooks = [_user32.SetWinEventHook(low, high, None, self._proc, owner, 0, 0)
                       for low, high, owner in ((EVENT_FOREGROUND, EVENT_FOREGROUND, 0),
                                                (EVENT_MINIMIZE_START, EVENT_MINIMIZE_END, pid),
                                                (EVENT_LOCATION, EVENT_LOCATION, pid))]

    def close(self):
        for hook in self._hooks:
            if hook:
                _user32.UnhookWinEvent(hook)
        self._hooks = []


def pump():
    """Dispatch this thread's window messages and events; returns the ids of the hotkeys pressed."""
    msg, pressed = wt.MSG(), []
    while _user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
        if msg.message == 0x312:                    # WM_HOTKEY
            pressed.append(int(msg.wParam))
            continue
        _user32.TranslateMessage(ctypes.byref(msg))
        _user32.DispatchMessageW(ctypes.byref(msg))
    return pressed


def wait(handle, seconds):
    """Sleep until a message arrives, `seconds` pass, or the process behind `handle` ends (then True)."""
    handles = (wt.HANDLE * 1)(handle)
    ms = max(0, int(seconds * 1000 + .5))
    return _user32.MsgWaitForMultipleObjectsEx(1, handles, ms, 0x1CFF, 0x4) == 0     # QS_ALLINPUT, MWMO_INPUTAVAILABLE


def thread_id():
    load()
    return _kernel32.GetCurrentThreadId()


def wake(thread):
    """End another thread's `wait` (a plain WM_NULL)."""
    load()
    _user32.PostThreadMessageW(thread, 0, 0, 0)
