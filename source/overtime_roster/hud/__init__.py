"""Drawing over the game: click-through, never-activated, top-most layered windows (native.py), so the controller and the
keyboard keep going to the game. Windows only. Nothing starts one yet: the performance overlay (overtime_roster/perf) is
built on this. docs/CONTRACT.md "The overlay".

    native.py   the windows, GDI+ drawing, hotkeys, vsync. One thread owns the windows and everything drawn in them.
    anim.py     easing and the life of a line that slides in and out: pure functions of time
    cards.py    colours, fonts, text that fits
    here        where the game's window is

The game must run borderless or in a window; over exclusive full screen nothing shows.
"""
import os
import sys

from ..app.procs import GAME_EXE


def available():
    return sys.platform == 'win32'


def game_rect():
    """(left, top, right, bottom) in pixels of NHL 24's window, None when there is none."""
    if not available():
        return None
    import ctypes
    from ctypes import wintypes as wt
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.SetProcessDPIAware()
    kernel32.OpenProcess.restype = wt.HANDLE
    kernel32.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
    kernel32.QueryFullProcessImageNameW.argtypes = (wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD))
    kernel32.CloseHandle.argtypes = (wt.HANDLE,)
    names = {}

    def image(pid):
        if pid not in names:
            h = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
            name = ''
            if h:
                buf, size = ctypes.create_unicode_buffer(520), wt.DWORD(520)
                if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    name = os.path.basename(buf.value).lower()
                kernel32.CloseHandle(h)
            names[pid] = name
        return names[pid]
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            name = image(pid.value)
            if name == GAME_EXE:
                r = wt.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                area = (r.right - r.left) * (r.bottom - r.top)
                if area > 640 * 360:
                    found.append((area, (r.left, r.top, r.right, r.bottom)))
        return True
    user32.EnumWindows(each, 0)
    return max(found)[1] if found else None


def screen_rect():
    import ctypes
    user32 = ctypes.windll.user32
    user32.SetProcessDPIAware()
    return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
