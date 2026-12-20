"""Windows processes: is NHL 24 running, and the environment a program started from this app gets.

`game_running()` guards every write to a save, a setting or a build. It must not guess: when Windows does not answer,
it raises, and the caller refuses to write.
"""
import ctypes
import os
import sys

GAME_EXE = 'nhl24.exe'      # both builds use this name


class _Entry(ctypes.Structure):
    _fields_ = [('dwSize', ctypes.c_uint32), ('cntUsage', ctypes.c_uint32), ('pid', ctypes.c_uint32),
                ('heap', ctypes.c_size_t), ('module', ctypes.c_uint32), ('threads', ctypes.c_uint32),
                ('parent', ctypes.c_uint32), ('priority', ctypes.c_long), ('flags', ctypes.c_uint32),
                ('name', ctypes.c_wchar * 260)]


def processes():
    """[(pid, exe name)] of every process on this PC. OSError when Windows does not give the list."""
    if os.name != 'nt':
        return []
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k32.CreateToolhelp32Snapshot.argtypes = (ctypes.c_uint32, ctypes.c_uint32)
    for call in (k32.Process32FirstW, k32.Process32NextW):
        call.argtypes = (ctypes.c_void_p, ctypes.POINTER(_Entry))
    k32.CloseHandle.argtypes = (ctypes.c_void_p,)
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)         # TH32CS_SNAPPROCESS
    if snap in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    out = []
    try:
        entry = _Entry(dwSize=ctypes.sizeof(_Entry))
        more = k32.Process32FirstW(snap, ctypes.byref(entry))
        if not more:
            raise ctypes.WinError(ctypes.get_last_error())
        while more:
            out.append((entry.pid, entry.name))
            more = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return out


def game_pids():
    """The process ids of every running nhl24.exe, whichever build it is."""
    return [pid for pid, name in processes() if name.lower() == GAME_EXE]


def game_running():
    return bool(game_pids())


def clean_environment():
    """The environment for a program started from the packed exe: without this one's unpacked folder on PATH, or the
    game loads our copies of its DLLs. From source: the environment as it is."""
    env = dict(os.environ)
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    base = getattr(sys, '_MEIPASS', None)
    if base and env.get('PATH'):
        env['PATH'] = os.pathsep.join(p for p in env['PATH'].split(os.pathsep)
                                      if not os.path.normcase(p).startswith(os.path.normcase(base)))
    return env
