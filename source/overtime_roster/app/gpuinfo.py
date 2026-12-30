"""The graphics card and the screen: can this PC run DLSS (hilals' build) and frame generation?

The display adapters' names come from the registry (the names Device Manager shows), no driver call. An NVIDIA RTX
card's generation is the number after "RTX" cut to its first digit times ten (RTX 4090 -> 40; "RTX A4000" and other
workstation names: 20, the oldest that runs DLSS). Standard library only.
"""
import re
import sys

CLASS_KEY = r'SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
_RTX = re.compile(r'\bRTX\s*(\d{4})\b', re.I)
DLSS_FROM = 20
FRAME_GEN_FROM = 40        # NVIDIA frame generation: RTX 40 and 50
DESKTOPVERTRES = 117        # GetDeviceCaps: the screen's height in real pixels, whatever the Windows scaling


def rtx_generation(name):
    """20, 30, 40, 50... for an NVIDIA RTX card's name, 0 for any other."""
    if not name or 'nvidia' not in name.lower() and 'geforce' not in name.lower() and 'rtx' not in name.lower():
        return 0
    m = _RTX.search(name)
    if m:
        return int(m.group(1)[0]) * 10
    return DLSS_FROM if re.search(r'\bRTX\b', name, re.I) else 0


def adapter_names(winreg=None):
    """The display adapters' names on Windows ([] elsewhere, or when the registry does not read)."""
    if sys.platform != 'win32' and winreg is None:
        return []
    if winreg is None:
        import winreg
    names = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CLASS_KEY)
    except OSError:
        return []
    with root:
        for i in range(64):
            try:
                sub = winreg.EnumKey(root, i)
            except OSError:
                break
            if not sub.isdigit():
                continue
            try:
                with winreg.OpenKey(root, sub) as key:
                    name, _kind = winreg.QueryValueEx(key, 'DriverDesc')
            except OSError:
                continue
            if isinstance(name, str) and name.strip() and name.strip() not in names:
                names.append(name.strip())
    return names


def adapter_memory(winreg=None):
    """[(card, bytes of its own memory)] from the display drivers' registry keys; 0 where the driver does not say."""
    if sys.platform != 'win32' and winreg is None:
        return []
    if winreg is None:
        import winreg
    out = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CLASS_KEY)
    except OSError:
        return []
    with root:
        for i in range(64):
            try:
                sub = winreg.EnumKey(root, i)
            except OSError:
                break
            if not sub.isdigit():
                continue
            try:
                with winreg.OpenKey(root, sub) as key:
                    name = winreg.QueryValueEx(key, 'DriverDesc')[0]
                    try:
                        size = winreg.QueryValueEx(key, 'HardwareInformation.qwMemorySize')[0]
                    except OSError:
                        size = 0
            except OSError:
                continue
            if isinstance(size, (bytes, bytearray)):
                size = int.from_bytes(size[:8], 'little')
            if isinstance(name, str) and name.strip():
                out.append((name.strip(), size if isinstance(size, int) and size > 0 else 0))
    return out


def game_vram(cards=None):
    """Whole GB of memory on the card the game uses, 0 when it is not known. Of several cards: the newest RTX one, then one
    that is not Intel's (those sit in the processor), then the one with the most memory."""
    cards = adapter_memory() if cards is None else cards
    if not cards:
        return 0
    name, size = max(cards, key=lambda c: (rtx_generation(c[0]), 'intel' not in c[0].lower(), c[1]))
    return round(size / (1 << 30))


def screen_height():
    """The primary screen's height in pixels on Windows (GetDeviceCaps DESKTOPVERTRES: real pixels, also at 125 % or
    150 % scaling); None on other systems or when it does not read."""
    if sys.platform != 'win32':
        return None
    try:
        import ctypes
        user32, gdi32 = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32')     # own handles: no global prototypes
        user32.GetDC.restype, user32.GetDC.argtypes = ctypes.c_void_p, (ctypes.c_void_p,)
        user32.ReleaseDC.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
        gdi32.GetDeviceCaps.argtypes = (ctypes.c_void_p, ctypes.c_int)
        hdc = user32.GetDC(None)
        if not hdc:
            return None
        try:
            height = gdi32.GetDeviceCaps(hdc, DESKTOPVERTRES)
        finally:
            user32.ReleaseDC(None, hdc)
    except (OSError, AttributeError, ValueError):
        return None
    return height if isinstance(height, int) and height > 0 else None


def can_frame_gen(gpu):
    """True for an RTX 40 or 50 card (rtx 40 or higher): NVIDIA frame generation needs one."""
    return bool(gpu) and gpu.get('rtx', 0) >= FRAME_GEN_FROM


def info(names=None):
    """{'name': the card ('' when unknown), 'rtx': its RTX generation (0: none), 'dlss': bool}. Of several cards, the
    newest RTX one."""
    names = adapter_names() if names is None else names
    best = max(names, key=rtx_generation, default='')
    rtx = rtx_generation(best)
    return {'name': best, 'rtx': rtx, 'dlss': rtx >= DLSS_FROM}
