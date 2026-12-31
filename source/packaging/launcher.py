"""Entry point of OvertimeNHL24.exe (windowed: no console): the window, or --selftest / --selftest-window."""
import os
import sys

from overtime_roster.window import startup

startup.mark('python')                              # the bootloader has unpacked the exe and started Python
from overtime_roster.window import main as window  # noqa: E402

startup.mark('imports')
if '--bridge' in sys.argv[1:] and (sys.stdin is None or sys.stdout is None):
    # A windowed exe gets no sys.stdin/stdout even when the agent that started it passed pipes: open the pipes
    # Windows handed over (tried on a built exe: initialize, app_status, find_settings and setting answered).
    import ctypes
    import msvcrt

    def _std(which, mode):
        handle = ctypes.windll.kernel32.GetStdHandle(which)
        if handle in (0, -1, None):
            return None
        return open(msvcrt.open_osfhandle(handle, os.O_RDONLY if 'r' in mode else os.O_WRONLY), mode,
                    encoding='utf-8', errors='replace', newline='\n', buffering=1 if 'w' in mode else -1)
    sys.stdin = sys.stdin or _std(-10, 'r')         # STD_INPUT_HANDLE
    sys.stdout = sys.stdout or _std(-11, 'w')       # STD_OUTPUT_HANDLE
if sys.stdout is None or sys.stderr is None:        # a windowed exe has nowhere to print
    window.HEADLESS = True
    sys.stdout = sys.stdout or open(os.devnull, 'w', encoding='utf-8')
    sys.stderr = sys.stderr or open(os.devnull, 'w', encoding='utf-8')

window.leave(window.entry())
