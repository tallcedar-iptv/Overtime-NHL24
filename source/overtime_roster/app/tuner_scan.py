"""Read the game's own tuning settings out of the player's eboot.bin. Reads only; no game data is kept in this repository.

Every setting is a record that start-up code fills in. For each one that code stores, relative to the record:
  +0x08  its category, +0x10  its name in the code, +0x18  its description (or the name again)
  +0x20  its kind (1 yes/no, 2 whole number, 4 number, 12 number kept elsewhere)
  +0x38  value, then smallest     +0x40  largest          (kind 12: +0x40 where the value is, +0x48 smallest and largest)
The values are read from the instructions that fill the record, so they are the ones the game starts with.
"""
from __future__ import annotations

import bisect
import dataclasses
import hashlib
import math
import re
import struct
import xml.etree.ElementTree as ET

BOOL, INT, FLOAT, REF = 1, 2, 4, 12
KINDS = {BOOL: 'bool', INT: 'int', FLOAT: 'float', REF: 'ref'}
BASE = 0x400000        # a patch line counts addresses from here
PAGE = 0x4000
WINDOW = 330           # the code of one record is shorter than this
AROUND = (-40, 300)    # the other two texts are stored this close: up to 40 bytes after, 300 before
NAME_NEAR = (7, 300)   # the description (or the name again) is stored this close before the kind
NAME_FIRST = (7, 60)   # as far as 0.1.40 looked
F32_MAX = 3.4028234663852886e38


class TunerError(ValueError):
    """The eboot cannot be used; the text is for the player."""


@dataclasses.dataclass(frozen=True)
class Setting:
    key: str           # the name; '#2', '#3'... is added when the game uses a name more than once
    name: str
    kind: str
    value: float       # what the game starts with
    lo: float
    hi: float
    at: int            # where a change is written: the load instruction (float) or the value itself
    old: bytes         # the bytes there now
    code: str = ''     # its name in the game's code, when `name` is a description
    path: str = ''     # the game's own category: 'AI/Pickups/AcquireTuning'


@dataclasses.dataclass(frozen=True)
class Catalog:
    sha256: str
    settings: tuple
    cave: int          # unused bytes at the end of the code's last page, for changed numbers
    cave_size: int

    def by_key(self):
        return {s.key: s for s in self.settings}


class Image:
    """The parts of an eboot as they lie in memory. Takes a plain ELF or a decrypted SELF."""

    def __init__(self, data):
        self.data = data
        try:
            self.parts = self._parts()
        except (struct.error, IndexError):
            self.parts = []
        code = [p for p in self.parts if p[3] & 1]
        if not code:
            raise TunerError('This eboot.bin could not be read.')
        self.code = code[0]
        self._starts = [p[0] for p in self.parts]

    def _parts(self):
        d = self.data
        elf, places = 0, None
        if d[:4] == b'\x4f\x15\x3d\x1d':
            count = struct.unpack_from('<H', d, 24)[0]
            entries = [struct.unpack_from('<QQQQ', d, 32 + 32 * i) for i in range(count)]
            elf = 32 + 32 * count
            places = {(flags >> 20) & 0xfff: (off, size) for flags, off, size, _mem in entries if flags & 0x800}
        if d[elf:elf + 4] != b'\x7fELF':
            return []
        head, count = struct.unpack_from('<Q', d, elf + 32)[0], struct.unpack_from('<H', d, elf + 56)[0]
        out = []
        for i in range(count):
            kind, flags, off, vaddr, _p, filesz, _m, _a = struct.unpack_from('<IIQQQQQQ', d, elf + head + 56 * i)
            if kind not in (1, 0x61000010) or not filesz:
                continue
            if places is not None:
                if i not in places:
                    continue
                off, filesz = places[i][0], min(filesz, places[i][1])
            if off + filesz <= len(d):
                out.append((vaddr, off, filesz, flags))
        return sorted(out)

    def read(self, addr, size):
        i = bisect.bisect_right(self._starts, addr) - 1
        if i >= 0:
            start, off, length, _flags = self.parts[i]
            if addr + size <= start + length:
                return self.data[off + addr - start:off + addr - start + size]
        return None

    def text(self, addr):
        raw = b''
        for start, off, length, _flags in self.parts:
            if start <= addr < start + length:
                raw = self.data[off + addr - start:off + min(addr - start + 120, length)].split(b'\0')[0]
        return raw.decode('ascii') if 4 < len(raw) < 110 and all(32 <= c < 127 for c in raw) else None


def _target(code, at, size):
    """Where a rip-relative instruction of `size` bytes points; `at` is its first byte."""
    return at + size + struct.unpack_from('<i', code, at + size - 4)[0]


_KIND = re.compile(rb'\xc7\x05....[\x01\x02\x04\x0c]\0\0\0', re.S)
_STORE = re.compile(rb'\xc5[\xf8\xfb\x78\x7b][\x13\x11][\x05\x0d\x15\x1d\x25\x2d\x35\x3d]', re.S)
_LOAD = re.compile(rb'\xc5[\xfa\xfb\x7a\x7b]\x10[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]', re.S)
_DSTORE = re.compile(rb'\xc5[\x78\x79\x7a\x7b\xf8\xf9\xfa\xfb]\xd6[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]', re.S)
_DLOAD = re.compile(rb'\xc5[\x78\x79\x7a\x7b\xf8\xf9\xfa\xfb]\x6e[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]', re.S)


def _pointer(image, code, at, where, near):
    """The text whose address the code around `at` stores at `where`. near: how far from `at` the store may be, before and after."""
    for j in range(at - near[0], max(at - near[1], -1), -1):
        if code[j] in (0x48, 0x4c) and code[j + 1] == 0x89 and code[j + 2] & 0xc7 == 5 and _target(code, j, 7) == where:
            reg = (code[j + 2] >> 3 & 7) | (code[j] >> 2 & 1) << 3
            for k in range(j - 1, max(j - 400, -1), -1):
                if code[k] in (0x48, 0x4c) and code[k + 1] == 0x8d and code[k + 2] & 0xc7 == 5 \
                        and ((code[k + 2] >> 3 & 7) | (code[k] >> 2 & 1) << 3) == reg:
                    return image.text(_target(code, k, 7))
            return None
    return None


def _name(image, code, at, record, near=NAME_NEAR):
    return _pointer(image, code, at, record + 0x18, near)


def _register(code, at):
    return (code[at + 3] >> 3 & 7) | (0 if code[at + 1] & 0x80 else 8)


def _loaded(image, code, begin, end, where):
    """(address of the load, its 8 bytes of data) of the number stored at `where`."""
    for m in _STORE.finditer(code, begin, end):
        i = m.start()
        if _target(code, i, 8) != where:
            continue
        loads = [k.start() for k in _LOAD.finditer(code, begin, i) if _register(code, k.start()) == _register(code, i)]
        if not loads:
            return None
        at = loads[-1]
        wide = code[at + 1] & 3 == 3                     # vmovsd takes 8 bytes, vmovss 4 and clears the rest
        raw = image.read(_target(code, at, 8), 8 if wide else 4)
        return (at, raw.ljust(8, b'\0')) if raw else None
    return None


def _float_dword(image, code, begin, end, where):
    """A number loaded one word at a time: vmovd xmm, [place] then vmovq [where], xmm; the smallest is zero."""
    for m in _DSTORE.finditer(code, begin, end):
        i = m.start()
        if _target(code, i, 8) != where:
            continue
        loads = [k.start() for k in _DLOAD.finditer(code, begin, i) if _register(code, k.start()) == _register(code, i)]
        if not loads:
            return None
        at = loads[-1]
        raw = image.read(_target(code, at, 8), 4)
        return (at, raw + b'\0' * 4) if raw else None
    return None


def _movabs_int(code, begin, end, where):
    """A whole number whose value and smallest are one 64-bit movabs into a register, then stored at `where`."""
    for j in range(begin, end - 6):
        if code[j] in (0x48, 0x4c) and code[j + 1] == 0x89 and code[j + 2] & 0xc7 == 5 and _target(code, j, 7) == where:
            reg = (code[j + 2] >> 3 & 7) | (code[j] >> 2 & 1) << 3
            k = code.rfind(bytes([0x48 | (reg >> 3), 0xb8 + (reg & 7)]), begin, j)
            if k >= 0:
                return k + 2, code[k + 2:k + 10]
            return None
    return None


def _imm(code, begin, end, where, op, size):
    """(address of the constant, the constant) of a `mov [where], constant`."""
    at = code.find(op, begin, end)
    while at >= 0:
        first = len(op) + 4
        if at + first + size + struct.unpack_from('<i', code, at + len(op))[0] == where:
            return at + first, code[at + first:at + first + size]
        at = code.find(op, at + 1, end)
    return None


def _read(image, code, at, record, kind):
    begin, end = at + 10, min(at + WINDOW, len(code))
    if kind == FLOAT:
        top = _imm(code, begin, end, record + 0x40, b'\xc7\x05', 4)
        got = _loaded(image, code, begin, end, record + 0x38)
        if not got:
            got = _float_dword(image, code, begin, end, record + 0x38)
        if got and top:
            value, lo = struct.unpack('<ff', got[1])
            return value, lo, struct.unpack('<f', top[1])[0], got[0], code[got[0]:got[0] + 8]
    elif kind == INT:
        top = _imm(code, begin, end, record + 0x40, b'\xc7\x05', 4)
        got = _imm(code, begin, end, record + 0x38, b'\x48\xc7\x05', 4)
        if got and top:                                  # one constant holds the value; the smallest is 0
            value, hi = struct.unpack('<i', got[1])[0], struct.unpack('<i', top[1])[0]
            if value >= 0:
                return value, 0, hi, got[0], got[1]
        if not got:
            got = _movabs_int(code, begin, end, record + 0x38)
            if got and top:
                value, lo = struct.unpack('<ii', got[1])
                hi = struct.unpack('<i', top[1])[0]
                return value, lo, hi, got[0], got[1][:4]
    elif kind == BOOL:
        got = _imm(code, begin, end, record + 0x38, b'\xc6\x05', 1)
        if got and got[1][0] in (0, 1):
            return got[1][0], 0, 1, got[0], got[1]
    elif kind == REF:
        limits = _loaded(image, code, begin, end, record + 0x48)
        for op in (b'\x48\x89\x05', b'\x48\x89\x0d', b'\x48\x89\x15', b'\x4c\x89\x05'):
            j = code.find(op, begin, end)
            while j >= 0 and _target(code, j, 7) != record + 0x40:
                j = code.find(op, j + 1, end)
            if j < 0 or not limits:
                continue
            reg = (code[j + 2] >> 3 & 7) | (code[j] >> 2 & 1) << 3
            for k in range(j - 1, begin - 1, -1):
                if code[k] in (0x48, 0x4c) and code[k + 1] == 0x8d and code[k + 2] & 0xc7 == 5 \
                        and ((code[k + 2] >> 3 & 7) | (code[k] >> 2 & 1) << 3) == reg:
                    place = _target(code, k, 7)
                    raw = image.read(place, 4)
                    if raw:
                        return (struct.unpack('<f', raw)[0], *struct.unpack('<ff', limits[1]), place, raw)
                    break
    return None


def _read_first(image, code, at, record, kind):
    """Whether 0.1.40 could read this setting too: its name close by, its value in one of the first forms."""
    if not _name(image, code, at, record, NAME_FIRST):
        return False
    begin, end = at + 10, min(at + WINDOW, len(code))
    if kind == FLOAT:
        return _loaded(image, code, begin, end, record + 0x38) is not None
    return kind != INT or _imm(code, begin, end, record + 0x38, b'\x48\xc7\x05', 4) is not None


def scan(data, progress=None):
    """Every setting whose value, range and place are certain. The others are left out, not guessed."""
    image = Image(data)
    start, off, size, _flags = image.code
    if start:
        raise TunerError('This eboot.bin has a layout Overtime does not know.')
    code = data[off:off + size]
    found, first, seen = [], [], set()
    for m in _KIND.finditer(code):
        at = m.start()
        record = _target(code, at, 6) + 4 - 0x20
        if record in seen:
            continue
        inner = _pointer(image, code, at, record + 0x10, AROUND)
        name = _name(image, code, at, record) or inner
        if not name:
            continue
        seen.add(record)
        kind = code[at + 6]
        row = _read(image, code, at, record, kind)
        if row is None:
            continue
        value, lo, hi, place, old = row
        if not all(math.isfinite(x) for x in (value, lo, hi)) or not lo <= value <= hi or lo == hi:
            continue
        path = _pointer(image, code, at, record + 0x08, AROUND)
        first.append(_read_first(image, code, at, record, kind))
        found.append(Setting(name, name, KINDS[kind], value, lo, hi, place, bytes(old), '' if inner in (None, name) else inner, path or ''))
        if progress and not len(found) % 2000:
            progress(at / size)
    # Saved changes and tuning files hold the key, so settings read since 0.1.41 are numbered after the ones read before.
    used = {}
    for i in sorted(range(len(found)), key=lambda i: not first[i]):
        s = found[i]
        used[s.name] = used.get(s.name, 0) + 1
        if used[s.name] > 1:
            found[i] = dataclasses.replace(s, key=f'{s.name} #{used[s.name]}')
    places = {}
    for s in found:
        places[s.at] = places.get(s.at, 0) + 1
    found = [s for s in found if places[s.at] == 1]
    cave = (size + 15) & ~15
    return Catalog(hashlib.sha256(data).hexdigest(), tuple(found), cave, max(0, ((size + PAGE - 1) & ~(PAGE - 1)) - cave))


def check(setting, value):
    """The value as the game would hold it, or a ValueError that says why not."""
    if isinstance(value, bool) and setting.kind != 'bool' or not isinstance(value, (int, float, bool)):
        raise ValueError(f'{setting.name}: type a number.')
    if not math.isfinite(value) or abs(value) > F32_MAX:
        raise ValueError(f'{setting.name}: type a number.')
    if setting.kind in ('int', 'bool'):
        if value != int(value):
            raise ValueError(f'{setting.name}: type a whole number.')
        value = int(value)
    else:
        value = struct.unpack('<f', struct.pack('<f', value))[0]
    if not setting.lo <= value <= setting.hi:
        raise ValueError(f'{setting.name}: {value:g} is outside {setting.lo:g} to {setting.hi:g}.')
    return value


def lines(catalog, values):
    """[(address, bytes there now, new bytes)] for {key: value}. Raises before anything is written."""
    known, out, slot = catalog.by_key(), [], catalog.cave
    for key in sorted(values):
        s = known.get(key)
        if s is None:
            raise ValueError(f'{key} is not in this game.')
        value = check(s, values[key])
        if value == s.value:
            continue
        if s.kind == 'float':
            if slot + 8 > catalog.cave + catalog.cave_size:
                raise ValueError(f'At most {catalog.cave_size // 8} settings of this kind can be changed at once.')
            out.append((slot, bytes(8), struct.pack('<ff', value, s.lo)))
            out.append((s.at, s.old, s.old[:4] + struct.pack('<i', slot - (s.at + 8))))
            slot += 8
        elif s.kind == 'ref':
            out.append((s.at, s.old, struct.pack('<f', value)))
        elif s.kind == 'int':
            out.append((s.at, s.old, struct.pack('<i', value)))
        else:
            out.append((s.at, s.old, bytes([value])))
    return out


def xml(catalog, values, app_ver):
    """The patch file for the emulator, or None when nothing differs from the game."""
    rows = lines(catalog, values)
    if not rows:
        return None
    if not re.fullmatch(r'\d\d\.\d\d', app_ver):
        raise ValueError('The game version is not known.')
    body = '\n'.join(f'      <Line Type="bytes" Address="0x{BASE + at:08x}" Value="{new.hex()}" Expect="{old.hex()}"/>'
                     for at, old, new in rows)
    return (f'<?xml version="1.0" encoding="utf-8"?>\n<!-- Overtime NHL 24 Tuner. Made for eboot {catalog.sha256}. '
            f'Overtime rewrites this file. -->\n<Patch>\n  <Metadata Name="Overtime Tuner" isEnabled="true" '
            f'AppVer="{app_ver}" AppElf="eboot.bin">\n    <PatchList>\n{body}\n    </PatchList>\n  </Metadata>\n</Patch>\n')


def applied(catalog, text):
    """{key: value} of a patch file that `xml` made for this very eboot. None: it is for another one, or not ours."""
    try:
        meta = ET.fromstring(text).find('Metadata')
        rows = {int(x.get('Address'), 16) - BASE: bytes.fromhex(x.get('Value')) for x in meta.iter('Line')}
        values = {}
        for s in catalog.settings:
            new = rows.get(s.at)
            if new is None:
                continue
            if s.kind == 'float':
                new = rows[s.at + 8 + struct.unpack('<i', new[4:])[0]][:4]
            values[s.key] = new[0] if s.kind == 'bool' else struct.unpack('<i' if s.kind == 'int' else '<f', new)[0]
        return values if values and xml(catalog, values, meta.get('AppVer')) == text else None
    except (ET.ParseError, AttributeError, TypeError, ValueError, KeyError, IndexError, struct.error):
        return None
