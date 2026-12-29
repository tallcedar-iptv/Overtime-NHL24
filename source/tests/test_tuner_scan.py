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

    def add_carried_label(self, name, kind, value, lo=0.0, hi=1.0, about='', path=''):
        """A record whose description register was set more than 400 bytes before it is stored."""
        r, self.record = self.record, self.record + 0x58
        self.rip(b'\x4c\x8d\x3d', self.const((about or name).encode() + b'\0'))
        self.code += b'\x90' * 500
        self.rip(b'\x48\x8d\x0d', self.const(name.encode() + b'\0'))
        self.rip(b'\x48\x89\x0d', r + 0x10)
        if path:
            self.rip(b'\x48\x8d\x15', self.const(path.encode() + b'\0'))
            self.rip(b'\x48\x89\x15', r + 0x08)
        self.rip(b'\x4c\x89\x3d', r + 0x18)
        self.rip(b'\xc7\x05', r + 0x20, struct.pack('<I', kind))
        assert kind == T.FLOAT
        self.rip(b'\xc5\xfb\x10\x05', self.const(struct.pack('<ff', value, lo)))
        self.rip(b'\xc5\xf8\x13\x05', r + 0x38)
        self.rip(b'\xc7\x05', r + 0x40, struct.pack('<f', hi))
        self.code += b'\x90' * T.WINDOW
        return r

    def add_int_movabs(self, name, value, lo, hi, about='', path=''):
        """A whole number whose starting value and smallest are one 64-bit number."""
        r, self.record = self.record, self.record + 0x58
        self.rip(b'\x48\x8d\x0d', self.const(name.encode() + b'\0'))
        self.rip(b'\x48\x89\x0d', r + 0x10)
        if path:
            self.rip(b'\x48\x8d\x15', self.const(path.encode() + b'\0'))
            self.rip(b'\x48\x89\x15', r + 0x08)
        if about:
            self.rip(b'\x48\x8d\x0d', self.const(about.encode() + b'\0'))
        self.rip(b'\x48\x89\x0d', r + 0x18)
        self.rip(b'\xc7\x05', r + 0x20, struct.pack('<I', T.INT))
        self.code += b'\x48\xb8' + struct.pack('<ii', value, lo)
        self.rip(b'\x48\x89\x05', r + 0x38)
        self.rip(b'\xc7\x05', r + 0x40, struct.pack('<i', hi))
        self.code += b'\x90' * T.WINDOW
        return r

    def add_float_dword(self, name, value, hi, about='', path=''):
        """A float loaded one word at a time, so its smallest is zero."""
        r, self.record = self.record, self.record + 0x58
        self.rip(b'\x48\x8d\x0d', self.const(name.encode() + b'\0'))
        self.rip(b'\x48\x89\x0d', r + 0x10)
        if path:
            self.rip(b'\x48\x8d\x15', self.const(path.encode() + b'\0'))
            self.rip(b'\x48\x89\x15', r + 0x08)
        if about:
            self.rip(b'\x48\x8d\x0d', self.const(about.encode() + b'\0'))
        self.rip(b'\x48\x89\x0d', r + 0x18)
        self.rip(b'\xc7\x05', r + 0x20, struct.pack('<I', T.FLOAT))
        self.rip(b'\xc5\xf9\x6e\x05', self.const(struct.pack('<f', value)))
        self.rip(b'\xc5\xf9\xd6\x05', r + 0x38)
        self.rip(b'\xc7\x05', r + 0x40, struct.pack('<f', hi))
        self.code += b'\x90' * T.WINDOW
        return r

    def add_far_metadata(self, name, kind, value, lo, hi):
        """A record whose names are stored 200 bytes before its kind."""
        r, self.record = self.record, self.record + 0x58
        self.rip(b'\x48\x8d\x0d', self.const(name.encode() + b'\0'))
        self.rip(b'\x48\x89\x0d', r + 0x10)
        self.rip(b'\x48\x8d\x15', self.const(b'AI/Far\0'))
        self.rip(b'\x48\x89\x15', r + 0x08)
        self.rip(b'\x48\x89\x0d', r + 0x18)
        self.code += b'\x90' * 200
        self.rip(b'\xc7\x05', r + 0x20, struct.pack('<I', kind))
        assert kind == T.INT
        self.rip(b'\x48\xc7\x05', r + 0x38, struct.pack('<i', value))
        self.rip(b'\xc7\x05', r + 0x40, struct.pack('<i', hi))
        self.code += b'\x90' * T.WINDOW
        return r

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


def test_a_newly_read_setting_never_takes_the_number_of_an_older_one():
    """Saved changes and tuning files hold the numbered name, so settings 0.1.40 could read keep the number they had."""
    p = Program()
    p.add('gSame', T.INT, 8, 0, 50)
    p.add_int_movabs('gSame', 30, 1, 50)
    p.add_far_metadata('gSame', T.INT, 31, 0, 50)
    p.add('gSame', T.INT, 20, 0, 50)
    p.add_float_dword('gLater', 3.0, 9.0)
    p.add('gLater', T.FLOAT, 5.0, 0.0, 9.0)
    c = T.scan(p.build())
    assert {s.key: s.value for s in c.settings} == {'gSame': 8, 'gSame #2': 20, 'gSame #3': 30, 'gSame #4': 31,
                                                    'gLater': 5.0, 'gLater #2': 3.0}
    assert [s.value for s in c.settings] == [8, 30, 31, 20, 3.0, 5.0]         # the list keeps the game's order


def test_a_label_kept_in_a_register_from_far_before_keeps_the_code_name():
    p = Program()
    p.add_carried_label('gGuardingActionEffort', T.FLOAT, 0.5, 0.0, 1.0, about='Effort', path='AI/Checking/CPU/Guarding')
    data = p.build()
    c = T.scan(data)
    s = c.by_key()['gGuardingActionEffort']
    assert (s.name, s.code, s.kind, s.value, s.lo, s.hi, s.path) == (
        'gGuardingActionEffort', '', 'float', 0.5, 0.0, 1.0, 'AI/Checking/CPU/Guarding')
    rows = T.lines(c, {'gGuardingActionEffort': 0.95})
    memory = apply(data, rows)
    s = c.by_key()['gGuardingActionEffort']
    load = memory[s.at]
    assert load[:4] == s.old[:4]
    slot = s.at + 8 + struct.unpack('<i', load[4:])[0]
    assert memory[slot] == struct.pack('<ff', 0.95, 0.0)


@pytest.mark.parametrize('value,lo', [(0, -100), (-5, -100), (12, 0)])
def test_a_whole_number_and_its_smallest_as_one_64_bit_number(value, lo):
    p = Program()
    p.add_int_movabs('gHybridTolerance', value, lo, 100)
    data = p.build()
    c = T.scan(data)
    s = c.by_key()['gHybridTolerance']
    assert (s.kind, s.value, s.lo, s.hi) == ('int', value, lo, 100)
    rows = T.lines(c, {'gHybridTolerance': 25})
    memory = apply(data, rows)
    assert memory[s.at] == struct.pack('<i', 25)
    image = T.Image(data)
    assert image.read(s.at + 4, 4) == struct.pack('<i', lo)
    assert T.applied(c, T.xml(c, {'gHybridTolerance': 25}, '01.60')) == {'gHybridTolerance': 25}


def test_a_float_loaded_one_word_at_a_time_has_its_smallest_zero():
    p = Program()
    p.add_float_dword('gAudioFrames', 150.0, 4000.0, path='NIS/Overlays')
    data = p.build()
    c = T.scan(data)
    s = c.by_key()['gAudioFrames']
    assert (s.kind, s.value, s.lo, s.hi) == ('float', 150.0, 0.0, 4000.0)
    memory = apply(data, T.lines(c, {'gAudioFrames': 200.0}))
    load = memory[s.at]
    assert load[:4] == s.old[:4]
    slot = s.at + 8 + struct.unpack('<i', load[4:])[0]
    assert struct.unpack('<ff', memory[slot]) == (200.0, 0.0)
    assert c.cave <= slot < c.cave + c.cave_size


def test_a_record_whose_names_are_stored_further_before_its_kind_is_still_read():
    p = Program()
    p.add_far_metadata('gFarTicks', T.INT, 7, 0, 50)
    s = T.scan(p.build()).by_key()['gFarTicks']
    assert (s.kind, s.value, s.lo, s.hi, s.path) == ('int', 7, 0, 50, 'AI/Far')
