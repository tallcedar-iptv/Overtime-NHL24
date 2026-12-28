"""The tuner reads settings from code, so these tests build a small program with the same shapes."""
import struct
import xml.etree.ElementTree as ET

import pytest

from overtime_roster.app import tuner_scan as T

TEXT, DATA = 0x2000, 0x8000


class Program:
    """One code part (with its constants after it) and one data part."""

    def __init__(self):
        self.code, self.consts, self.data, self.record = bytearray(b'\x90' * 64), bytearray(), bytearray(64), 0x20000

    def const(self, raw):
        self.consts += raw + bytes(-len(raw) % 8)
        return TEXT + len(self.consts) - len(raw) - (-len(raw) % 8)

    def rip(self, op, target, tail=b''):
        self.code += op + struct.pack('<i', target - (len(self.code) + len(op) + 4 + len(tail))) + tail

    def add(self, name, kind, value, lo=0.0, hi=1.0, wide=False, about='', path=''):
        r, self.record = self.record, self.record + 0x58
        self.rip(b'\x48\x8d\x0d', self.const(name.encode() + b'\0'))
        self.rip(b'\x48\x89\x0d', r + 0x10)
        if path:
            self.rip(b'\x48\x8d\x15', self.const(path.encode() + b'\0'))
            self.rip(b'\x48\x89\x15', r + 0x08)
        if about:
            self.rip(b'\x48\x8d\x0d', self.const(about.encode() + b'\0'))
        self.rip(b'\x48\x89\x0d', r + 0x18)
        self.rip(b'\xc7\x05', r + 0x20, struct.pack('<I', kind))
        place = None
        if kind == T.FLOAT:
            self.rip(b'\xc5\xfb\x10\x05' if wide else b'\xc5\xfa\x10\x05',
                     self.const(struct.pack('<ff', value, lo) if wide else struct.pack('<f', value)))
            self.rip(b'\xc5\xf8\x13\x05', r + 0x38)
            self.rip(b'\xc7\x05', r + 0x40, struct.pack('<f', hi))
        elif kind == T.INT:
            self.rip(b'\x48\xc7\x05', r + 0x38, struct.pack('<i', value))
            self.rip(b'\xc7\x05', r + 0x40, struct.pack('<i', hi))
        elif kind == T.BOOL:
            self.rip(b'\xc6\x05', r + 0x38, bytes([value]))
        else:
            place = DATA + len(self.data)
            self.data += struct.pack('<f', value)
            self.rip(b'\xc5\xfb\x10\x05', self.const(struct.pack('<ff', lo, hi)))
            self.rip(b'\x48\x8d\x05', place)
            self.rip(b'\x48\x89\x05', r + 0x40)
            self.rip(b'\xc5\xfb\x11\x05', r + 0x48)
        self.code += b'\x90' * T.WINDOW
        return place

    def build(self):
        assert len(self.code) <= TEXT
        text = bytes(self.code).ljust(TEXT, b'\x90') + bytes(self.consts)
        head = bytearray(0x1000)
        head[:4] = b'\x7fELF'
        struct.pack_into('<Q', head, 32, 64)
        struct.pack_into('<H', head, 56, 2)
        struct.pack_into('<IIQQQQQQ', head, 64, 1, 5, 0x1000, 0, 0, len(text), len(text), 0x4000)
        struct.pack_into('<IIQQQQQQ', head, 120, 1, 6, 0x1000 + len(text), DATA, 0, len(self.data), len(self.data), 0x4000)
        return bytes(head) + text + bytes(self.data)


@pytest.fixture
def game():
    p = Program()
    p.add('gSpeedNarrow', T.FLOAT, 5.0, 0.0, 100.0)
    p.add('gSpeedWide', T.FLOAT, 15.0, -1.0, 90.0, wide=True)
    p.add('gFrames', T.INT, 2, 0, 50)
    p.add('gSwitch', T.BOOL, 1)
    p.place = p.add('gElsewhere', T.REF, 0.5, 0.0, 5.0)
    return p


def apply(data, rows):
    """What the emulator does: each line goes in only when the bytes it expects are there."""
    image = T.Image(data)
    memory = {}
    for at, old, new in rows:
        there = image.read(at, len(old))
        assert there == old or (there is None and not any(old)), hex(at)
        assert len(old) == len(new)
        memory[at] = new
    return memory


def test_reads_values_and_ranges(game):
    got = {s.name: (s.kind, s.value, s.lo, s.hi) for s in T.scan(game.build()).settings}
    assert got == {'gSpeedNarrow': ('float', 5.0, 0.0, 100.0), 'gSpeedWide': ('float', 15.0, -1.0, 90.0),
                   'gFrames': ('int', 2, 0, 50), 'gSwitch': ('bool', 1, 0, 1), 'gElsewhere': ('ref', 0.5, 0.0, 5.0)}


@pytest.mark.parametrize('name,value,lo', [('gSpeedNarrow', 7.5, 0.0), ('gSpeedWide', 30.0, -1.0)])
def test_a_changed_number_is_loaded_from_its_own_place(game, name, value, lo):
    data = game.build()
    c = T.scan(data)
    memory = apply(data, T.lines(c, {name: value}))
    s = c.by_key()[name]
    load = memory[s.at]
    assert load[:4] == s.old[:4]                                    # the same instruction, another address
    slot = s.at + 8 + struct.unpack('<i', load[4:])[0]
    assert struct.unpack('<ff', memory[slot]) == (value, lo)
    assert c.cave <= slot < c.cave + c.cave_size


def test_two_changes_never_share_a_place(game):
    c = T.scan(game.build())
    rows = T.lines(c, {'gSpeedNarrow': 1, 'gSpeedWide': 2, 'gFrames': 3, 'gSwitch': False, 'gElsewhere': 4})
    spans = sorted((at, at + len(new)) for at, _old, new in rows)
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))
    by = {at: new for at, _old, new in rows}
    assert by[game.place] == struct.pack('<f', 4)
    assert by[c.by_key()['gFrames'].at] == struct.pack('<i', 3) and by[c.by_key()['gSwitch'].at] == b'\0'


@pytest.mark.parametrize('name,value', [('gSpeedNarrow', 101), ('gSpeedNarrow', float('nan')), ('gSpeedNarrow', '5'),
                                        ('gSpeedNarrow', True), ('gFrames', 2.5), ('gFrames', -1), ('gSwitch', 2), ('gGone', 1)])
def test_a_bad_value_is_refused(game, name, value):
    with pytest.raises(ValueError):
        T.lines(T.scan(game.build()), {name: value})


def test_the_games_own_value_writes_nothing(game):
    assert T.xml(T.scan(game.build()), {'gSpeedNarrow': 5.0, 'gFrames': 2}, '01.60') is None


def test_the_file_says_what_was_there_before(game):
    c = T.scan(game.build())
    root = ET.fromstring(T.xml(c, {'gSpeedNarrow': 7.5}, '01.60'))
    rows = [(int(x.get('Address'), 16) - T.BASE, bytes.fromhex(x.get('Expect')), bytes.fromhex(x.get('Value'))) for x in root.iter('Line')]
    assert rows == T.lines(c, {'gSpeedNarrow': 7.5}) and {x.get('Type') for x in root.iter('Line')} == {'bytes'}
    with pytest.raises(ValueError):
        T.xml(c, {'gSpeedNarrow': 7.5}, '1.60" x="')


def test_the_same_name_twice_stays_apart(game):
    game.add('gSpeedNarrow', T.FLOAT, 9.0, 0.0, 10.0)
    assert {s.key: s.value for s in T.scan(game.build()).settings if s.name == 'gSpeedNarrow'} == {'gSpeedNarrow': 5.0, 'gSpeedNarrow #2': 9.0}


@pytest.mark.parametrize('data', [b'', b'nothing', b'\x7fELF' + bytes(20), b'\x4f\x15\x3d\x1d' + bytes(200)])
def test_another_file_is_refused(data):
    with pytest.raises(T.TunerError):
        T.scan(data)


def test_a_description_does_not_hide_the_code_name():
    p = Program()
    p.add('gPickupStickRadius', T.FLOAT, 0.75, 0.0, 5.0, about='Normal stick pickup radius (FEET)', path='AI/Pickups/AcquireTuning')
    p.add('gPuckFrames', T.INT, 2, 0, 50)
    a, b = T.scan(p.build()).settings
    assert (a.key, a.code, a.path) == ('Normal stick pickup radius (FEET)', 'gPickupStickRadius', 'AI/Pickups/AcquireTuning')
    assert (b.key, b.code, b.path) == ('gPuckFrames', '', '')


def emulator(data, text, app_ver='01.60'):
    """What Tallcedar-native's ApplyOvertimePatches does with the file (memory_patcher.cpp): an entry goes in whole, and only
    when every line's Expect is what the loaded game holds there; otherwise nothing of it. {address: bytes} or None."""
    image, out = T.Image(data), None
    for entry in ET.fromstring(text).iter('Metadata'):
        if entry.get('isEnabled') != 'true' or entry.get('AppVer') != app_ver:
            continue
        writes = {}
        for line in entry.iter('Line'):
            at, expect = int(line.get('Address'), 16) - T.BASE, bytes.fromhex(line.get('Expect') or '')
            there = image.read(at, len(expect))
            if there is None and at >= image.code[2]:           # past the code's file bytes the loaded game holds zeros
                there = bytes(len(expect))
            if there != expect:
                writes = None
                break
            writes[at] = bytes.fromhex(line.get('Value'))
        if writes:
            out = {**(out or {}), **writes}
    return out


def _two(first, second, kind, value, lo=0, hi=50):
    """A game with two settings of one kind and the same value, and one with the same two settings in the other order."""
    one, two = Program(), Program()
    one.add(first, kind, value, lo, hi)
    one.add(second, kind, value, lo, hi)
    two.record = one.record - 0x58                  # the same two records in memory, filled in the other order
    two.add(second, kind, value, lo, hi)
    two.record = one.record - 2 * 0x58
    two.add(first, kind, value, lo, hi)
    return one.build(), two.build()


@pytest.mark.parametrize('kind,value,new', [(T.BOOL, 1, 0), (T.INT, 2, 9), (T.REF, 0.5, 4.0), (T.FLOAT, 5.0, 7.5)])
def test_a_tuning_is_not_applied_to_another_game_file_of_the_same_version(kind, value, new):
    mine, other = _two('gFirstOne', 'gOtherOne', kind, value)
    text = T.xml(T.scan(mine), {'gFirstOne': new}, '01.60')
    assert emulator(mine, text) is not None
    # The other file (another region's, or another dump with the same APP_VER) has gOtherOne where this one has gFirstOne, with
    # the same bytes: the line must not change gOtherOne there.
    assert emulator(other, text) is None


def test_a_file_written_before_the_marks_still_reads_as_the_same_tuning(game):
    c = T.scan(game.build())
    values = {'gSpeedNarrow': 7.5, 'gSwitch': 0, 'gFrames': 3}
    assert T.applied(c, T.xml(c, values, '01.60', marks=False)) == values
    assert T.applied(c, T.xml(c, values, '01.60')) == values
    memory = emulator(game.build(), T.xml(c, values, '01.60'))
    assert memory[c.by_key()['gSwitch'].at] == b'\0' and memory[c.by_key()['gFrames'].at] == struct.pack('<i', 3)
