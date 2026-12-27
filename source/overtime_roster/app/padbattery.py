"""How full connected controllers are, and whether they are charging. PlayStation controllers say so in their input reports,
Xbox controllers through XInput, which has four steps and does not tell charging apart from a cable. Windows only; everything
else, and any controller that does not answer, is left out or shown without a level."""
from __future__ import annotations

import ctypes
import re
import sys
import threading
import time

SONY = 0x054c
DS4 = {0x05c4: 'DualShock 4', 0x09cc: 'DualShock 4', 0x0ba0: 'DualShock 4'}
DS5 = {0x0ce6: 'DualSense', 0x0df2: 'DualSense Edge'}
ADAPTER, NOBODY = 0x0ba0, (None, 'nobody')          # Sony's USB adapter is there with no controller on it
CHARGING, FULL, BATTERY, PLUGGED, UNKNOWN = 'charging', 'full', 'battery', 'plugged', 'unknown'
ASLEEP, BLUETOOTH = 'asleep', '00001124'
LOW = 20            # percent: at this and under it the battery counts as low (the emulator's light goes by the same)
COLOURS = {'battery': '#aebac8', 'low': '#f8bf00', 'charging': '#31c778'}       # of the battery line and the light
_ID = re.compile(r'vid(?:_|&\w{4})([0-9a-f]{4})[_&]+pid[_&]([0-9a-f]{4})', re.I)


def ids(path):
    m = _ID.search(path)
    return (int(m[1], 16), int(m[2], 16)) if m else None


def parse(pid, report, wireless=False):
    """(percent or None, state) from one input report, or None when this report carries no battery.  Over Bluetooth report 1
    has buttons only, whatever its length: Windows pads it with zeros, which would read as an empty battery."""
    if not report or (report[0] == 0x01) == wireless:
        return None
    if pid in DS4:
        at = {0x01: 30, 0x11: 32}.get(report[0])
        if at is None or len(report) < 64:               # the short Bluetooth report has buttons only
            return None
        if pid == ADAPTER and report[at + 1] & 4:
            return NOBODY
        level, cable = report[at] & 15, report[at] & 16
        if not cable:
            return min(level * 10 + 5, 100), BATTERY
        if level == 11:
            return 100, FULL
        return (min(level * 10 + 5, 100), CHARGING) if level <= 10 else (None, UNKNOWN)
    if pid in DS5:
        at = {0x01: 53, 0x31: 54}.get(report[0])
        if at is None or len(report) < 64:
            return None
        level, state = min((report[at] & 15) * 10 + 5, 100), report[at] >> 4
        if state == 2:
            return 100, FULL
        return {0: (level, BATTERY), 1: (level, CHARGING), 10: (None, PLUGGED), 11: (None, PLUGGED)}.get(state, (None, UNKNOWN))
    return None


def xbox(kind, level):
    """XInput's battery answer as (percent or None, state), or None when no controller is there."""
    if kind == 0:
        return None
    if kind == 1:
        return None, PLUGGED
    return (None, UNKNOWN) if kind == 0xff or level > 3 else ((5, 35, 70, 100)[level], BATTERY)


def _hid_paths():
    from ctypes import wintypes as w

    class Guid(ctypes.Structure):
        _fields_ = [('a', w.DWORD), ('b', w.WORD), ('c', w.WORD), ('d', ctypes.c_ubyte * 8)]

    class Interface(ctypes.Structure):
        _fields_ = [('size', w.DWORD), ('guid', Guid), ('flags', w.DWORD), ('reserved', ctypes.c_size_t)]

    setup, hid = ctypes.WinDLL('setupapi', use_last_error=True), ctypes.WinDLL('hid')
    guid = Guid()
    hid.HidD_GetHidGuid(ctypes.byref(guid))
    setup.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    setup.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, w.LPCWSTR, w.HWND, w.DWORD]
    setup.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
    setup.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, w.DWORD,
                                                       ctypes.c_void_p, ctypes.c_void_p]
    setup.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    found = setup.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, 0x12)          # present, device interfaces
    if found in (None, ctypes.c_void_p(-1).value):
        return []
    out, i = [], 0
    try:
        while True:
            one = Interface()
            one.size = ctypes.sizeof(one)
            if not setup.SetupDiEnumDeviceInterfaces(found, None, ctypes.byref(guid), i, ctypes.byref(one)):
                return out
            i += 1
            need = w.DWORD()
            setup.SetupDiGetDeviceInterfaceDetailW(found, ctypes.byref(one), None, 0, ctypes.byref(need), None)
            if not 6 < need.value < 4096:
                continue
            buf = ctypes.create_string_buffer(need.value)
            ctypes.cast(buf, ctypes.POINTER(w.DWORD))[0] = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if setup.SetupDiGetDeviceInterfaceDetailW(found, ctypes.byref(one), buf, need, None, None):
                out.append(buf.raw[4:].decode('utf-16le', 'ignore').split('\0')[0])
    finally:
        setup.SetupDiDestroyDeviceInfoList(found)


def _ask(path, pid, switch=False, wait=0.4):
    """One controller's answer. Opened shared, so the game keeps using it. `switch`: see look()."""
    wireless = BLUETOOTH in path
    from ctypes import wintypes as w

    class Overlapped(ctypes.Structure):
        _fields_ = [('a', ctypes.c_size_t), ('b', ctypes.c_size_t), ('c', w.DWORD), ('d', w.DWORD), ('event', w.HANDLE)]

    k, hid = ctypes.WinDLL('kernel32', use_last_error=True), ctypes.WinDLL('hid')
    k.CreateFileW.restype = k.CreateEventW.restype = w.HANDLE
    k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    k.CreateEventW.argtypes = [ctypes.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR]
    k.ReadFile.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, ctypes.c_void_p]
    k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    k.GetOverlappedResult.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, w.BOOL]
    k.CancelIoEx.argtypes = [w.HANDLE, ctypes.c_void_p]
    k.CloseHandle.argtypes = [w.HANDLE]
    hid.HidD_GetFeature.argtypes = [w.HANDLE, ctypes.c_void_p, w.ULONG]
    h = k.CreateFileW(path, 0xC0000000, 3, None, 3, 0x40000000, None)
    if h in (None, ctypes.c_void_p(-1).value):
        return None
    event = k.CreateEventW(None, True, False, None)
    try:
        def read(until):
            while time.monotonic() < until:
                buf, over, got = ctypes.create_string_buffer(547), Overlapped(), w.DWORD()
                over.event = event
                if not k.ReadFile(h, buf, len(buf), None, ctypes.byref(over)) and ctypes.get_last_error() != 997:
                    return None
                if k.WaitForSingleObject(event, 200):
                    k.CancelIoEx(h, ctypes.byref(over))
                    k.GetOverlappedResult(h, ctypes.byref(over), ctypes.byref(got), True)
                    continue
                if not k.GetOverlappedResult(h, ctypes.byref(over), ctypes.byref(got), False):
                    return None
                answer = parse(pid, buf.raw[:got.value], wireless)
                if answer:
                    return answer
            return None
        answer = read(time.monotonic() + wait)
        if answer is None and wireless and switch:
            for number, size in ((5, 41), (2, 37)) if pid in DS4 else ((5, 41),):     # its calibration; 5 is Bluetooth's
                ask = ctypes.create_string_buffer(bytes([number]) + bytes(size - 1), size)
                hid.HidD_GetFeature(h, ask, size)
            answer = read(time.monotonic() + 2)         # the first full report takes a moment
        return answer
    finally:
        k.CloseHandle(event)
        k.CloseHandle(h)


def _xinput():
    class Battery(ctypes.Structure):
        _fields_ = [('kind', ctypes.c_ubyte), ('level', ctypes.c_ubyte)]

    try:
        dll = ctypes.WinDLL('xinput1_4.dll')
    except OSError:
        return
    for i in range(4):
        b = Battery()
        if dll.XInputGetBatteryInformation(i, 0, ctypes.byref(b)) == 0:
            yield xbox(b.kind, b.level)


_one = threading.Lock()
_last = []


def look(switch=False):
    """[{name, wireless, percent, state}] for every controller connected now. One look at a time: another gets the last answer.

    A PlayStation controller on Bluetooth sends buttons only until a program asks it for more, which NHL 24 does. It is
    'asleep' here until then. `switch` asks it (the player pressed the button): it then sends full reports until it is
    turned off, and a few old games that read it in the basic way may not understand those."""
    global _last
    if sys.platform != 'win32':
        return []
    if not _one.acquire(timeout=3 if switch else 0):
        return _last
    try:
        out = []
        for path in _hid_paths():
            who = ids(path)
            if not who or who[0] != SONY or who[1] not in {**DS4, **DS5} or re.search(r'&mi_(?!03)', path, re.I):
                continue
            wireless = BLUETOOTH in path
            answer = _ask(path, who[1], switch)
            if answer == NOBODY:
                continue
            percent, state = answer or (None, ASLEEP if wireless and not switch else UNKNOWN)
            out.append({'name': {**DS4, **DS5}[who[1]], 'wireless': wireless, 'percent': percent, 'state': state})
        for answer in _xinput():
            if answer:
                out.append({'name': 'Xbox controller', 'wireless': answer[1] == BATTERY, 'percent': answer[0], 'state': answer[1]})
        _last = out
        return out
    finally:
        _one.release()
