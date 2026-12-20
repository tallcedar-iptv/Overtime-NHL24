"""What Windows knows about the PC and one process: processor, memory, paging, and the graphics memory Windows counts for
that process. Every figure is None when Windows does not give it."""
import ctypes
import time
from ctypes import wintypes as wt

P = ctypes.c_void_p
U64 = ctypes.c_ulonglong


class _MemoryStatus(ctypes.Structure):
    _fields_ = [('length', wt.DWORD), ('load', wt.DWORD), ('total', U64), ('avail', U64), ('total_page', U64),
                ('avail_page', U64), ('total_virtual', U64), ('avail_virtual', U64), ('extended', U64)]


class _ProcessMemory(ctypes.Structure):
    _fields_ = [('size', wt.DWORD), ('faults', wt.DWORD), ('peak_ws', ctypes.c_size_t), ('ws', ctypes.c_size_t)] + [
        (n, ctypes.c_size_t) for n in ('a', 'b', 'c', 'd', 'pagefile', 'peak_pagefile', 'private')]


class _PdhValue(ctypes.Structure):
    _fields_ = [('status', wt.DWORD), ('value', ctypes.c_double)]


class _PdhItem(ctypes.Structure):
    _fields_ = [('name', wt.LPWSTR), ('value', _PdhValue)]


def _kernel32():
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.restype, k.OpenProcess.argtypes = wt.HANDLE, [wt.DWORD, wt.BOOL, wt.DWORD]
    k.CloseHandle.argtypes = [wt.HANDLE]
    k.GetProcessTimes.argtypes = [wt.HANDLE, P, P, P, P]
    k.GetSystemTimes.argtypes = [P, P, P]
    k.GlobalMemoryStatusEx.argtypes = [P]
    k.K32GetProcessMemoryInfo.argtypes = [wt.HANDLE, P, wt.DWORD]
    k.WaitForSingleObject.restype, k.WaitForSingleObject.argtypes = wt.DWORD, [wt.HANDLE, wt.DWORD]
    k.GetActiveProcessorCount.restype, k.GetActiveProcessorCount.argtypes = wt.DWORD, [wt.WORD]
    return k


def _ticks(ft):
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


class Process:
    """One running process, held by a handle that can only ask and wait: Windows cannot give its number to another
    program while this is open. Raises OSError when it is gone or may not be opened."""

    def __init__(self, pid):
        self.pid, self._k = int(pid), _kernel32()
        self.handle = self._k.OpenProcess(0x1000 | 0x100000, False, self.pid)     # QUERY_LIMITED_INFORMATION, SYNCHRONIZE
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self.processors = max(1, self._k.GetActiveProcessorCount(0xFFFF))
        self._last_game = self._last_system = None
        times = self._times()
        self.started = times[0] if times else time.time()                         # like time.time()

    def _times(self):
        made, ended, kernel, user = (wt.FILETIME() for _ in range(4))
        if not self._k.GetProcessTimes(self.handle, *(ctypes.byref(t) for t in (made, ended, kernel, user))):
            return None
        return _ticks(made) / 1e7 - 11644473600, (_ticks(kernel) + _ticks(user)) / 1e7

    def alive(self):
        return self._k.WaitForSingleObject(self.handle, 0) == 0x102               # WAIT_TIMEOUT

    def cpu(self):
        """(the whole PC's processor %, this process's % of the whole processor) since the last call; None the first time."""
        now = time.perf_counter()
        idle, kernel, user = wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
        system = game = None
        if self._k.GetSystemTimes(*(ctypes.byref(t) for t in (idle, kernel, user))):
            cur = (_ticks(idle), _ticks(kernel) + _ticks(user))                   # the kernel time includes the idle time
            if self._last_system and cur[1] > self._last_system[1]:
                share = 1 - (cur[0] - self._last_system[0]) / (cur[1] - self._last_system[1])
                system = max(0.0, min(100.0, share * 100))
            self._last_system = cur
        times = self._times()
        if times:
            if self._last_game and now > self._last_game[0]:
                used = (times[1] - self._last_game[1]) / ((now - self._last_game[0]) * self.processors)
                game = max(0.0, min(100.0, used * 100))
            self._last_game = (now, times[1])
        return system, game

    def memory(self):
        """(private bytes, bytes in RAM now) or (None, None)."""
        m = _ProcessMemory(ctypes.sizeof(_ProcessMemory))
        if not self._k.K32GetProcessMemoryInfo(self.handle, ctypes.byref(m), m.size):
            return None, None
        return m.private, m.ws

    def system_memory(self):
        """(used, total) RAM of the PC in bytes, or (None, None)."""
        m = _MemoryStatus(ctypes.sizeof(_MemoryStatus))
        if not self._k.GlobalMemoryStatusEx(ctypes.byref(m)):
            return None, None
        return m.total - m.avail, m.total

    def close(self):
        if self.handle:
            self._k.CloseHandle(self.handle)
            self.handle = None


class Counters:
    """Windows performance counters, read together. `paths`: {name: counter path in English}. A path that does not exist is
    left out; `read()` gives {name: {instance: value}}. Raises OSError when counters are off on this PC."""

    def __init__(self, paths):
        self._pdh = ctypes.WinDLL('pdh')
        for name, *args in [('PdhOpenQueryW', wt.LPCWSTR, P, P), ('PdhAddEnglishCounterW', P, wt.LPCWSTR, P, P),
                            ('PdhCollectQueryData', P), ('PdhCloseQuery', P),
                            ('PdhGetFormattedCounterArrayW', P, wt.DWORD, P, P, P)]:
            fn = getattr(self._pdh, name)
            fn.restype, fn.argtypes = wt.DWORD, args
        self._query, self._counters = P(), {}
        if self._pdh.PdhOpenQueryW(None, None, ctypes.byref(self._query)):
            raise OSError('performance counters are off')
        for name, path in paths.items():
            counter = P()
            if self._pdh.PdhAddEnglishCounterW(self._query, path, None, ctypes.byref(counter)) == 0:
                self._counters[name] = counter
        self._pdh.PdhCollectQueryData(self._query)          # rates need a first look

    def read(self):
        if not self._counters or self._pdh.PdhCollectQueryData(self._query):
            return {}
        return {name: self._values(counter) for name, counter in self._counters.items()}

    def _values(self, counter):
        size, count = wt.DWORD(0), wt.DWORD(0)
        get = self._pdh.PdhGetFormattedCounterArrayW
        form = 0x200 | 0x8000                               # DOUBLE | NOCAP100
        get(counter, form, ctypes.byref(size), ctypes.byref(count), None)
        if not size.value:
            return {}
        buf = ctypes.create_string_buffer(size.value)
        if get(counter, form, ctypes.byref(size), ctypes.byref(count), buf):
            return {}
        items = ctypes.cast(buf, ctypes.POINTER(_PdhItem))
        return {items[i].name or '': items[i].value.value for i in range(count.value) if items[i].value.status in (0, 1)}

    def close(self):
        if self._query:
            self._pdh.PdhCloseQuery(self._query)
            self._query = None
