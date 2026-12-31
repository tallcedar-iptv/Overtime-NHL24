"""What this PC has free, for the notes in Settings and before NHL 24 starts: memory, which programs use the most, the screen.
It only looks: nothing is ever closed. Windows only (elsewhere everything is unknown)."""
import ctypes
import os
import sys

from . import procs

GB = 1 << 30
# The builds take the PS4's whole memory from Windows at their start (src/core/address_space.cpp, BackingSize: 7936 + 512 MB)
GAME_TAKES = (7936 + 512) << 20
LOW = 5 * GB            # less than this free: ask before the start
OWN = ('memory compression', 'system', 'registry', 'secure system', '[system process]', 'vmmem')


class _Memory(ctypes.Structure):
    _fields_ = [('size', ctypes.c_uint32), ('load', ctypes.c_uint32), ('total', ctypes.c_uint64), ('free', ctypes.c_uint64),
                ('commit_limit', ctypes.c_uint64), ('commit_free', ctypes.c_uint64), ('virtual', ctypes.c_uint64),
                ('virtual_free', ctypes.c_uint64), ('extended', ctypes.c_uint64)]


class _Counters(ctypes.Structure):      # PROCESS_MEMORY_COUNTERS_EX2
    _fields_ = [('size', ctypes.c_uint32), ('faults', ctypes.c_uint32), ('peak', ctypes.c_size_t),
                ('working_set', ctypes.c_size_t), ('rest', ctypes.c_size_t * 6), ('private', ctypes.c_size_t),
                ('private_working_set', ctypes.c_size_t), ('shared_commit', ctypes.c_uint64)]


def memory():
    """{total, free, commit_free} in bytes, or None. commit_free: what Windows can still promise (RAM and page file)."""
    if sys.platform != 'win32':
        return None
    m = _Memory(size=ctypes.sizeof(_Memory))
    if not ctypes.WinDLL('kernel32').GlobalMemoryStatusEx(ctypes.byref(m)):
        return None
    return {'total': m.total, 'free': m.free, 'commit_free': m.commit_free}


def _used(k32, pid):
    handle = k32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return 0
    try:
        c = _Counters(size=ctypes.sizeof(_Counters))
        if k32.K32GetProcessMemoryInfo(handle, ctypes.byref(c), ctypes.sizeof(c)):
            return c.private_working_set or c.working_set
        c = _Counters()                                 # before Windows 10 22H2 there is no private working set
        c.size = _Counters.private_working_set.offset
        return c.working_set if k32.K32GetProcessMemoryInfo(handle, ctypes.byref(c), c.size) else 0
    finally:
        k32.CloseHandle(handle)


def top_memory(count=3):
    """[(program name, bytes)]: what uses the most RAM now, all processes of one program together, this app left out."""
    if sys.platform != 'win32':
        return []
    k32 = ctypes.WinDLL('kernel32')
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
    k32.CloseHandle.argtypes = (ctypes.c_void_p,)
    k32.K32GetProcessMemoryInfo.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
    sums, names = {}, {}
    try:
        running = procs.processes()
    except OSError:
        return []
    for pid, name in running:
        key = name.lower()
        if pid in (0, 4, os.getpid()) or key in OWN or key == procs.GAME_EXE:
            continue
        used = _used(k32, pid)
        if used:
            sums[key] = sums.get(key, 0) + used
            names.setdefault(key, name[:-4] if key.endswith('.exe') else name)
    return [(names[k], v) for k, v in sorted(sums.items(), key=lambda kv: -kv[1])[:count]]


# Programs that draw over other programs or record them: {process name: what the player calls it}
OVERLAYS = {'rtss.exe': 'RivaTuner Statistics Server', 'msiafterburner.exe': 'MSI Afterburner', 'obs64.exe': 'OBS', 'obs32.exe': 'OBS',
            'overwolf.exe': 'Overwolf', 'fraps.exe': 'Fraps', 'bdcam.exe': 'Bandicam'}


def overlays():
    """The known overlay and recording programs that run now, each once."""
    try:
        running = procs.processes()
    except OSError:
        return []
    return sorted({OVERLAYS[name.lower()] for _pid, name in running if name.lower() in OVERLAYS})


def gb(n):
    return f'{n / GB:.1f} GB'


def screen():
    """The main screen: {w, h, work_w, work_h} in real pixels, or None. work: without the taskbar and a window's title."""
    if sys.platform != 'win32':
        return None
    try:
        user32, gdi32 = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32')
        user32.GetDC.restype, user32.GetDC.argtypes = ctypes.c_void_p, (ctypes.c_void_p,)
        user32.ReleaseDC.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
        gdi32.GetDeviceCaps.argtypes = (ctypes.c_void_p, ctypes.c_int)
        hdc = user32.GetDC(None)
        if not hdc:
            return None
        try:
            # HORZRES / VERTRES are scaled for a program that does not know about the screen's scaling; DESKTOP* never are
            seen_w, seen_h, h, w = (gdi32.GetDeviceCaps(hdc, n) for n in (8, 10, 117, 118))
        finally:
            user32.ReleaseDC(None, hdc)
        rect = (ctypes.c_long * 4)()
        if min(seen_w, seen_h, w, h) <= 0 or not user32.SystemParametersInfoW(48, 0, rect, 0):      # SPI_GETWORKAREA
            return None
        title = user32.GetSystemMetrics(4) + 2 * user32.GetSystemMetrics(33)        # the caption and the frame
        return {'w': w, 'h': h, 'work_w': round((rect[2] - rect[0]) * w / seen_w),
                'work_h': round((rect[3] - rect[1] - title) * h / seen_h)}
    except (OSError, AttributeError, ValueError):
        return None
