"""The jersey stamp reader, with made-up stamps and pictures only."""
import time

import pytest

from overtime_roster.app import suite_gen4b, suite_stamp
from overtime_roster.app.suite_common import SuiteError

BASE = (10, 20, 30, 77)          # the base's colour; its alpha is not 255, to show that it is kept


def hot(i, kind, name, r=0, sx=0.1, sy=0.1, tx=0.5, ty=0.5, on=1, extra=''):
    return (f'<hotspot id="{i}" type="{kind}" name="{name}" enable="{on}.0" r="{r}" sx="{sx}" sy="{sy}" tx="{tx}" '
            f'ty="{ty}" {extra}/>')


def stamp(*spots, tag='jersey'):
    return f'\x00\x01junk<hotspots><{tag}>\n    {"".join(spots)}\n</{tag}></hotspots>\x00'.encode('latin-1')


# --- reading the file --------------------------------------------------------------------------------------------------
def test_parse_reads_every_value():
    data = stamp(hot(3, 'font', 'name', r=90, sx=0.25, sy=0.05, tx=0.75, ty=0.8,
                     extra='fsx="1.1" fsy="0.9" ftx="0.02" fty="-0.03" fcurve="0.5" fshear="0.25"'),
                 hot(4, 'brand', 'sponsor', on=0))
    name, sponsor = suite_stamp.parse(data)
    assert name == suite_stamp.Hotspot(3, 'font', 'name', True, 90, 0.25, 0.05, 0.75, 0.8, 1.1, 0.9, 0.02, -0.03, 0.5, 0.25)
    assert (sponsor.enabled, sponsor.fsx, sponsor.fsy, sponsor.fcurve) == (False, 1.0, 1.0, 0.0)


def test_parse_takes_the_garments_block_or_the_only_one():
    two = stamp(hot(1, 'brand', 'a')) + stamp(hot(2, 'brand', 'b'), tag='pant')
    assert [s.id for s in suite_stamp.parse(two, 'pant')] == [2]
    assert [s.id for s in suite_stamp.parse(stamp(hot(1, 'brand', 'a')), 'pant')] == [1]
    assert suite_stamp.parse(two, 'sock') == []


@pytest.mark.parametrize('data', [
    b'', b'\xff' * 1000, b'<jersey>', b'<jersey></jersey>', b'<jersey><hotspot id="1"', None, 'text', 12,
    b'<jersey>' + b'<hotspot ' * 100_000 + b'</jersey>',
    b'<jersey><hotspot ' + b'a' * 500_000 + b'/></jersey>',
    b'<jersey><hotspot ' + b'a="' * 100_000 + b'/></jersey>',
    b'<a>' + b' ' * 500_000 + b'<b>' * 50_000,
    b'<x>' * 200_000,
    b'z' * (5 * 1024 * 1024),
])
def test_bad_input_is_quick_and_harmless(data):
    start = time.perf_counter()
    spots = suite_stamp.parse(data)
    assert all(not s.enabled for s in spots)
    assert time.perf_counter() - start < 2


def test_bad_numbers_become_nothing_to_draw():
    data = stamp(hot(1, 'brand', '0', sx='nan', sy='1e999', tx='abc', r='inf'))
    (spot,) = suite_stamp.parse(data)
    assert (spot.sx, spot.sy, spot.tx, spot.r) == (0, 0, 0, 0)
    base = bytes(BASE) * 64
    assert suite_stamp.compose(8, base, {0: (bytes((255,) * 4), 1, 1)}, [spot]) == base


def test_many_spots_are_capped():
    assert len(suite_stamp.parse(stamp(*[hot(i, 'brand', 'a') for i in range(400)]))) == suite_stamp.MAX_SPOTS


def test_brand_layers():
    spots = suite_stamp.parse(stamp(hot(1, 'brand', 'sponsor'), hot(2, 'font', 'name'), hot(3, 'brand', 'branding3'),
                                    hot(4, 'brand', '5'), hot(5, 'brand', 'left')))
    assert [(s.id, layer) for s, layer in suite_stamp.brands(spots)] == [(1, 0), (3, 3), (4, 5), (5, 3)]


def test_stamp_of_a_sheet_and_reading_it(monkeypatch):
    folder = 'content/x/nhl/florida/adidas/home'
    ebx = f'{folder}/stamp_jersey_adidas_florida_home'
    index = {'ebx': {ebx: {'loc': {'size': 10}}}}
    for slot in ('jersey_adidas_florida_home_color', 'jersey_adidas_florida_home_base_color'):
        assert suite_stamp.stamp_name(index, f'{folder}/{slot}') == ebx
    assert suite_stamp.stamp_name(index, f'{folder}/pant_adidas_florida_home_color') is None
    assert suite_stamp.stamp_name(index, f'{folder}/jersey_adidas_florida_home_normal') is None
    assert suite_stamp.read_spots(index, 'content/old/jersey_rbk_old_home_color') is None
    monkeypatch.setattr(suite_gen4b, 'read_location', lambda i, loc: stamp(hot(9, 'brand', 'a')))
    monkeypatch.setattr(suite_gen4b.ChunkBlocks, 'decode_or_raw', staticmethod(lambda stored, oodle=None: stored))
    assert [s.id for s in suite_stamp.read_spots(index, f'{folder}/jersey_adidas_florida_home_color')] == [9]

    def broken(i, loc):
        raise OSError('gone')
    monkeypatch.setattr(suite_gen4b, 'read_location', broken)
    with pytest.raises(SuiteError):
        suite_stamp.read_spots(index, f'{folder}/jersey_adidas_florida_home_color')


def test_glyph_cells():
    assert suite_stamp.glyphs('number_back', '27', 2048) == [(640, 448, 320, 512), (640, 960, 320, 512)]
    assert suite_stamp.glyphs('number_arm_left', '27') == [(192, 736, 96, 160), (672, 736, 96, 160)]
    assert suite_stamp.glyphs('captain', 'c', 2048) == [(1664, 320, 384, 448)]
    assert suite_stamp.glyphs('name', 'Aé ?i', 2048) == [suite_stamp.LETTERS[c] for c in 'AE I']
    assert suite_stamp.LETTERS['I'] == (1024, 0, 64, 192) and suite_stamp.LETTERS['O'] == (1920, 0, 128, 192)
    assert suite_stamp.LETTERS['W'] == (960, 192, 128, 192)
    assert suite_stamp.glyphs('patch', '1') == [] and suite_stamp.glyphs('name', '') == []


# --- drawing -----------------------------------------------------------------------------------------------------------
F = ['######',
     '#.....',
     '#.....',
     '####..',
     '#.....',
     '#.....',
     '#.....',
     '#.....']


def f_picture(w, h):
    """An F, white on clear, w by h."""
    out = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            if F[y * 8 // h][x * 6 // w] == '#':
                out[(y * w + x) * 4:(y * w + x) * 4 + 4] = b'\xff\xff\xff\xff'
    return bytes(out), w, h


def seen(sheet, size):
    """The drawn (white) part of the sheet, cut to its box, as rows of '#' and '.'."""
    lit = [(x, y) for y in range(size) for x in range(size) if sheet[(y * size + x) * 4] > 127]
    xs, ys = [p[0] for p in lit], [p[1] for p in lit]
    return [''.join('#' if sheet[(y * size + x) * 4] > 127 else '.' for x in range(min(xs), max(xs) + 1))
            for y in range(min(ys), max(ys) + 1)]


def turned(rows, ccw):
    for _ in range(ccw // 90 % 4):
        rows = [''.join(r) for r in zip(*rows)][::-1]
    return rows


def full(w, h):
    """f_picture(w, h) as rows."""
    pic = f_picture(w, h)[0]
    return [''.join('#' if pic[(y * w + x) * 4] else '.' for x in range(w)) for y in range(h)]


@pytest.mark.parametrize('r,turn', [(0, 180), (90, 270), (180, 0), (270, 90)])
def test_logo_turns_and_is_never_mirrored(r, turn):
    size = 64
    spots = suite_stamp.parse(stamp(hot(1, 'brand', '0', r=r, sx=12 / size, sy=16 / size)))
    out = suite_stamp.compose(size, bytes((0, 0, 0, 77)) * size * size, {0: f_picture(12, 16)}, spots)
    assert seen(out, size) == turned(full(12, 16), turn)
    assert seen(out, size) != turned([row[::-1] for row in full(12, 16)], turn)
    assert set(out[3::4]) == {77}


def test_a_pant_logo_turns_the_other_way_up():
    size = 64
    spots = suite_stamp.parse(stamp(hot(1, 'brand', '0', sx=12 / size, sy=16 / size)))
    out = suite_stamp.compose(size, bytes((0, 0, 0, 255)) * size * size, {0: f_picture(12, 16)}, spots, garment='pant')
    assert seen(out, size) == full(12, 16)


def test_place_of_a_logo_counts_ty_from_the_bottom():
    size = 32
    spots = suite_stamp.parse(stamp(hot(1, 'brand', '0', r=180, sx=4 / size, sy=4 / size, tx=0.25, ty=0.75)))
    out = suite_stamp.compose(size, bytes(BASE) * size * size, {0: (b'\xc8\x00\x00\xff', 1, 1)}, spots)
    changed = {(i // 4 % size, i // 4 // size) for i in range(0, len(out), 4) if out[i:i + 4] != bytes(BASE)}
    assert changed == {(x, y) for x in range(6, 10) for y in range(6, 10)}


def test_half_clear_logo_blends_and_keeps_alpha():
    size = 8
    spots = suite_stamp.parse(stamp(hot(1, 'brand', '0', sx=1, sy=1)))
    out = suite_stamp.compose(size, bytes(BASE) * size * size, {0: (bytes((210, 20, 30, 128)) * 4, 2, 2)}, spots)
    assert set(out[0::4]) == {round(210 * 128 / 255 + 10 * 127 / 255)} and set(out[3::4]) == {77}


def test_a_large_picture_of_fine_lines_is_averaged_without_dark_edges():
    """Every other column white, the rest clear black, drawn at a quarter: an even half-strong white, no stripes."""
    size = 32
    picture = (b'\xff\xff\xff\xff' + bytes(4)) * 32 * 64
    spots = suite_stamp.parse(stamp(hot(1, 'brand', '0', sx=0.5, sy=0.5)))
    out = suite_stamp.compose(size, bytes((0, 0, 0, 255)) * size * size, {0: (picture, 64, 64)}, spots)
    inside = {out[(y * size + x) * 4] for y in range(8, 24) for x in range(8, 24)}
    assert inside == {128}


def test_disabled_and_missing_layers_are_left_out():
    size = 16
    base = bytes(BASE) * size * size
    spots = suite_stamp.parse(stamp(hot(1, 'brand', '0', on=0), hot(2, 'brand', '1'),
                                    hot(3, 'font', 'number_back', on=0, sx=0.5, sy=0.5)))
    font = b'\xff' * 256 * 256 * 4
    assert suite_stamp.compose(size, base, {0: f_picture(6, 8)}, spots, font, 'AB', '1') == base


def test_no_font_or_no_text_draws_nothing():
    base = bytes(BASE) * 256
    spots = suite_stamp.parse(stamp(hot(1, 'font', 'name', sx=0.5, sy=0.5)))
    assert suite_stamp.compose(16, base, {}, spots, None, 'AB') == base
    assert suite_stamp.compose(16, base, {}, spots, b'\xff' * 256 * 256 * 4, '') == base


@pytest.mark.parametrize('size,base,pictures,font', [
    (16, b'123', {}, None),
    (0, b'', {}, None),
    (16, bytes(1024), {0: (b'12', 4, 4)}, None),
    (16, bytes(1024), {}, b'12345'),
])
def test_wrong_sizes_are_refused(size, base, pictures, font):
    spots = suite_stamp.parse(stamp(hot(1, 'brand', '0')))
    with pytest.raises(SuiteError):
        suite_stamp.compose(size, base, pictures, spots, font)


SIDE = 512
# (spot, what is written, the glyph drawn, the spot's turn in the file, how the F lies on the sheet)
LETTERING = [('name', 'name', 'F', 0, 180), ('number_back', 'number', '3', 0, 180), ('number_front', 'number', '3', 0, 0),
             ('number_arm_left', 'number', '3', 270, 90), ('number_arm_right', 'number', '3', 90, 270),
             ('captain', 'captain', 'C', 0, 0)]


def f_font(spot, char):
    """A font picture with an F in the cell of one character."""
    (x, y, w, h), = [tuple(map(int, c)) for c in suite_stamp.glyphs(spot, char, SIDE)]
    font, pic = bytearray(SIDE * SIDE * 4), f_picture(w, h)[0]
    for row in range(h):
        font[((y + row) * SIDE + x) * 4:((y + row) * SIDE + x + w) * 4] = pic[row * w * 4:(row + 1) * w * 4]
    return bytes(font), w, h


@pytest.mark.parametrize('spot,field,char,r,turn', LETTERING)
def test_lettering_reads_right_and_is_not_mirrored(spot, field, char, r, turn):
    font, w, h = f_font(spot, char)
    spots = suite_stamp.parse(stamp(hot(1, 'font', spot, r=r, sx=w / SIDE, sy=h / SIDE)))
    out = suite_stamp.compose(SIDE, bytes((0, 0, 0, 77)) * SIDE * SIDE, {}, spots, font, **{field: char})
    assert seen(out, SIDE) == turned(full(w, h), turn)
    assert set(out[3::4]) == {77}


@pytest.mark.parametrize('spot,side_of_tens', [('number_back', 'right'), ('number_front', 'left'),
                                               ('number_arm_left', 'bottom'), ('number_arm_right', 'top')])
def test_two_digits_are_in_reading_order(spot, side_of_tens):
    """2 is painted red and 7 green: the tens must come first as the wearer's number is read."""
    font = bytearray(SIDE * SIDE * 4)
    for char, colour in (('2', b'\xff\x00\x00\xff'), ('7', b'\x00\xff\x00\xff')):
        (x, y, w, h), = [tuple(map(int, c)) for c in suite_stamp.glyphs(spot, char, SIDE)]
        for row in range(y, y + h):
            font[(row * SIDE + x) * 4:(row * SIDE + x + w) * 4] = colour * w
    r = {'number_arm_left': 270, 'number_arm_right': 90}.get(spot, 0)
    spots = suite_stamp.parse(stamp(hot(1, 'font', spot, r=r, sx=0.3, sy=0.2)))
    out = suite_stamp.compose(SIDE, bytes((0, 0, 0, 255)) * SIDE * SIDE, {}, spots, bytes(font), number='27')

    def middle(channel):
        lit = [(i // 4 % SIDE, i // 4 // SIDE) for i in range(0, len(out), 4) if out[i + channel] > 127]
        return sum(p[0] for p in lit) / len(lit), sum(p[1] for p in lit) / len(lit)
    (rx, ry), (gx, gy) = middle(0), middle(1)
    assert {'left': rx < gx - 20, 'right': rx > gx + 20, 'top': ry < gy - 20, 'bottom': ry > gy + 20}[side_of_tens]


def test_a_full_jersey_is_drawn_in_time():
    size = 1024
    brand = [hot(i, 'brand', str(i), r=r, sx=s, sy=s, tx=tx, ty=0.5)
             for i, (r, s, tx) in enumerate([(180, 0.25, 0.2), (90, 0.1, 0.45), (270, 0.1, 0.6), (0, 0.05, 0.8)])]
    font_spots = [hot(10, 'font', 'name', sx=0.3, sy=0.06, ty=0.85), hot(11, 'font', 'number_back', sx=0.2, sy=0.2, ty=0.2),
                  hot(12, 'font', 'number_front', sx=0.08, sy=0.08, ty=0.3),
                  hot(13, 'font', 'number_arm_left', r=270, sx=0.1, sy=0.1, ty=0.4),
                  hot(14, 'font', 'number_arm_right', r=90, sx=0.1, sy=0.1, ty=0.6)]
    spots = suite_stamp.parse(stamp(*brand, *font_spots))
    pictures = {i: (bytes((200, 100, 50, 200)) * 256 * 256, 256, 256) for i in range(4)}
    base, font = bytes(BASE) * size * size, bytes((255, 255, 255, 255)) * size * size
    start = time.perf_counter()
    suite_stamp.compose(size, base, pictures, spots, font, 'HUBERDEAU', '27')
    assert time.perf_counter() - start < 3
