"""The graphics card: load, temperature, memory, and how much of it the game uses.

NVIDIA cards are asked through NVML (nvml.dll, part of the driver). Any other card comes from Windows' own counters, which
have no temperature. Which card: the one the game has the most memory on; until it has some, the one with the most memory
of its own.
"""
import ctypes
import os
import re
import uuid
from ctypes import wintypes as wt

P = ctypes.c_void_p
NVIDIA = 0x10DE
HOT = 0x20 | 0x40                   # NVML: software and hardware thermal slowdown
GAME_FROM = 64 << 20                # the game counts as using a card from this much memory on it
FIGURES = ('load', 'temp', 'used', 'total', 'clock', 'hot')


# ---- which cards there are (DXGI)

class _Luid(ctypes.Structure):
    _fields_ = [('low', wt.DWORD), ('high', wt.LONG)]


class _AdapterDesc(ctypes.Structure):
    _fields_ = [('name', ctypes.c_wchar * 128), ('vendor', wt.UINT), ('device', wt.UINT), ('sub', wt.UINT),
                ('revision', wt.UINT), ('memory', ctypes.c_size_t), ('system', ctypes.c_size_t), ('shared', ctypes.c_size_t),
                ('luid', _Luid), ('flags', wt.UINT)]


class Adapter:
    def __init__(self, name, vendor, device, memory, luid):
        self.name, self.vendor, self.device, self.memory, self.luid = name, vendor, device, memory, luid

    @property
    def built_in(self):
        """A chip in the processor that uses the PC's RAM: it has next to no memory of its own."""
        return self.memory < 512 << 20


def adapters():
    """The PC's graphics cards, [] when Windows does not say."""
    found = []
    try:
        dxgi = ctypes.WinDLL('dxgi')
        iid = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID('770aae78-f26f-4dba-a829-253c83d1b387').bytes_le)
        factory = P()
        if dxgi.CreateDXGIFactory1(iid, ctypes.byref(factory)):
            return []

        def method(obj, index, res, *types):
            table = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(P))[0], ctypes.POINTER(P))
            return ctypes.WINFUNCTYPE(res, P, *types)(table[index])
        for n in range(16):
            adapter, desc = P(), _AdapterDesc()
            if method(factory, 12, ctypes.c_long, wt.UINT, P)(factory, n, ctypes.byref(adapter)):       # EnumAdapters1
                break
            if not method(adapter, 10, ctypes.c_long, P)(adapter, ctypes.byref(desc)) and not desc.flags & 2:   # GetDesc1
                luid = f'0x{desc.luid.high & 0xFFFFFFFF:08X}_0x{desc.luid.low:08X}'     # as Windows' counters write it
                found.append(Adapter(desc.name, desc.vendor, desc.device, desc.memory, luid))
            method(adapter, 2, wt.ULONG)(adapter)                                                       # Release
        method(factory, 2, wt.ULONG)(factory)
    except (OSError, AttributeError, ValueError):
        pass
    return found


# ---- NVML

class _Utilization(ctypes.Structure):
    _fields_ = [('gpu', ctypes.c_uint), ('memory', ctypes.c_uint)]


class _Memory(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ('total', 'free', 'used')]


class _Memory2(ctypes.Structure):
    _fields_ = [('version', ctypes.c_uint)] + [(n, ctypes.c_ulonglong) for n in ('total', 'reserved', 'free', 'used')]


class _Pci(ctypes.Structure):
    _fields_ = [('old', ctypes.c_char * 16), ('domain', ctypes.c_uint), ('bus', ctypes.c_uint), ('slot', ctypes.c_uint),
                ('device', ctypes.c_uint), ('sub', ctypes.c_uint), ('id', ctypes.c_char * 32)]


def nvml_path():
    for base, *rest in ((os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'nvml.dll'),
                        (os.environ.get('ProgramW6432', r'C:\Program Files'), 'NVIDIA Corporation', 'NVSMI', 'nvml.dll')):
        path = os.path.join(base, *rest)
        if os.path.isfile(path):
            return path
    return None


class Nvml:
    """NVIDIA's own readings. Raises OSError when there is no NVIDIA driver."""

    def __init__(self):
        path = nvml_path()
        if not path:
            raise OSError('nvml.dll is not on this PC')
        self._dll = ctypes.CDLL(path)
        if self._call('nvmlInit_v2'):
            raise OSError('NVML did not start')
        self._handles = {}

    def _call(self, name, *args):
        try:
            return getattr(self._dll, name)(*args)
        except AttributeError:
            return 13                                       # NVML_ERROR_FUNCTION_NOT_FOUND

    def card(self, device_id=None):
        """The card with this DXGI device id, or the first one; None when there is none."""
        if device_id in self._handles:
            return self._handles[device_id]
        count, first, match = ctypes.c_uint(0), None, None
        self._call('nvmlDeviceGetCount_v2', ctypes.byref(count))
        for i in range(count.value):
            handle, pci = P(), _Pci()
            if self._call('nvmlDeviceGetHandleByIndex_v2', i, ctypes.byref(handle)):
                continue
            first = first or handle
            if not self._call('nvmlDeviceGetPciInfo_v3', handle, ctypes.byref(pci)) and pci.device >> 16 == device_id:
                match = match or handle
        self._handles[device_id] = match or first
        return self._handles[device_id]

    def read(self, card):
        """The FIGURES of a card; one the driver does not give is None."""
        out = dict.fromkeys(FIGURES)
        if not card:
            return out
        load, number, reasons = _Utilization(), ctypes.c_uint(), ctypes.c_ulonglong()
        if not self._call('nvmlDeviceGetUtilizationRates', card, ctypes.byref(load)):
            out['load'] = float(load.gpu)
        if not self._call('nvmlDeviceGetTemperature', card, 0, ctypes.byref(number)):
            out['temp'] = float(number.value)
        memory = _Memory2(ctypes.sizeof(_Memory2) | 2 << 24)
        if self._call('nvmlDeviceGetMemoryInfo_v2', card, ctypes.byref(memory)):
            memory = _Memory()                              # an old driver; its "used" includes what the driver keeps
            if self._call('nvmlDeviceGetMemoryInfo', card, ctypes.byref(memory)):
                memory = None
        if memory is not None and memory.total:
            out['used'], out['total'] = memory.used, memory.total
        if not self._call('nvmlDeviceGetClockInfo', card, 0, ctypes.byref(number)):
            out['clock'] = float(number.value)
        if not self._call('nvmlDeviceGetCurrentClocksThrottleReasons', card, ctypes.byref(reasons)):
            out['hot'] = bool(reasons.value & HOT)
        return out

    def close(self):
        self._call('nvmlShutdown')


# ---- both together

_LUID = re.compile(r'luid_0x([0-9A-Fa-f]{8})_0x([0-9A-Fa-f]{8})')


def _card_id(instance):
    m = _LUID.search(instance)
    return f'0x{m.group(1).upper()}_0x{m.group(2).upper()}' if m else ''


def by_card(values):
    """{card id: sum} of counter values by instance name."""
    out = {}
    for instance, value in values.items():
        key = _card_id(instance)
        if key:
            out[key] = out.get(key, 0) + value
    return out


def busiest_engine(values, luid):
    """A card's load the way Task Manager shows it: each engine's use summed over all programs, then the busiest engine."""
    engines = {}
    for instance, value in values.items():
        if _card_id(instance) == luid:
            engine = instance.split('_phys_', 1)[-1]
            engines[engine] = engines.get(engine, 0) + value
    return min(100.0, max(engines.values())) if engines else None


class Gpu:
    """The card the game draws on. `read(counters)` takes the `Counters.read()` of `paths(pid)`."""

    def __init__(self, nvml=None, cards=None):
        self.cards = adapters() if cards is None else cards
        self.nvml, self.why = nvml, ''
        if nvml is None:
            try:
                self.nvml = Nvml()
            except OSError as e:
                self.why = str(e)
        self.card = max(self.cards, key=lambda c: c.memory, default=None)

    def uses_nvml(self):
        return bool(self.nvml) and (self.card is None or self.card.vendor == NVIDIA)

    def paths(self, pid):
        """The counters this card needs. The two that list every program are only read when NVML cannot answer."""
        paths = {'game_vram': f'\\GPU Process Memory(pid_{pid}_*)\\Dedicated Usage',
                 'game_shared': f'\\GPU Process Memory(pid_{pid}_*)\\Shared Usage'}
        if not self.uses_nvml():
            paths['engines'] = '\\GPU Engine(*)\\Utilization Percentage'
            paths['card_vram'] = '\\GPU Adapter Memory(*)\\Dedicated Usage'
        return paths

    def _pick(self, vram, shared):
        """Move to the card the game uses most; True when the card changed. A laptop's screen can hang on the built-in chip,
        so a little of the game's memory is always there: the other card must have more than twice as much."""
        use = {c: vram.get(c.luid, 0) + shared.get(c.luid, 0) for c in self.cards}
        best = max(use, key=use.get, default=None)
        if best is None or best is self.card or use[best] < GAME_FROM or use[best] <= 2 * use[self.card]:
            return False
        self.card = best
        return True

    def read(self, counters):
        vram, shared = by_card(counters.get('game_vram', {})), by_card(counters.get('game_shared', {}))
        moved = self._pick(vram, shared)
        card = self.card
        luid = card.luid if card else next(iter(vram), None)
        got = dict.fromkeys(FIGURES)
        if self.uses_nvml():
            got = self.nvml.read(self.nvml.card(card.device if card else None))
        elif card:
            got['load'] = busiest_engine(counters.get('engines', {}), card.luid)
            if not card.built_in:
                got['used'] = by_card(counters.get('card_vram', {})).get(card.luid)
                got['total'] = card.memory
        return {'gpu_name': card.name if card else None, 'gpu_built_in': bool(card and card.built_in), 'moved': moved,
                'gpu': got['load'], 'gpu_temp': got['temp'], 'gpu_clock': got['clock'], 'gpu_hot': got['hot'],
                'vram_used': got['used'], 'vram_total': got['total'],
                'game_vram': vram.get(luid), 'game_shared': shared.get(luid)}

    def close(self):
        if self.nvml:
            self.nvml.close()
