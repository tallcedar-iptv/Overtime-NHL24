"""Thumbnails of texture slots (suite_texthumb) and the preview server's tex-thumb route."""
import os
import random
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib

import pytest

import fake_gen4b
from overtime_roster.app import suite_bc, suite_gen4b, suite_image, suite_oodle
from overtime_roster.app import suite_texthumb as thumbs
from overtime_roster.app.suite_bc import mip_bytes
from overtime_roster.app.suite_common import SuiteError
from overtime_roster.window import server

CAS_REL = ('game', 'Data', 'Gen4b', 'superbundlelayout', 'nhl_installpackage_01', 'cas_00.cas')
KEY = '0123456789abcdef'
BLOCK = suite_bc.BLOCK_BYTES


@pytest.fixture(autouse=True)
def _no_oodle_left():
    yield
    suite_oodle.reset()
    thumbs.set_source(None)


class Game:
    """A root with one CAS file, and the parts of an index and a scan row that thumb_png reads."""

    def __init__(self, tmp_path, name='root'):
        self.root = str(tmp_path / name)
        self.cas = os.path.join(self.root, *CAS_REL)
        os.makedirs(os.path.dirname(self.cas))
        open(self.cas, 'wb').close()
        self.index = {'root': self.root, 'toc_refs': {}, 'chunks': {}}
        self.rows = {}

    def put(self, stored):
        with open(self.cas, 'ab') as f:
            at = f.tell()
            f.write(stored)
        return {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': at, 'size': len(stored)}

    def texture(self, slot, fmt, w, h, data=None, *, mips=1, slices=1, stored=None, key=KEY, copy='toc'):
        total = sum(mip_bytes(max(1, w >> i), max(1, h >> i), BLOCK[fmt]) for i in range(mips)) * slices
        data = bytes(total) if data is None else data
        data += bytes(total - len(data))
        guid = f'guid-{len(self.rows)}'
        loc = self.put(fake_gen4b.stored_blocks(data) if stored is None else stored)
        if copy == 'toc':
            self.index['toc_refs'][guid] = [loc]
        else:
            self.index['chunks'][guid] = [{'loc': loc, 'logical_offset': copy[0], 'logical_size': copy[1]}]
        self.rows[key] = {'slot': slot, 'fmt': fmt, 'w': w, 'h': h, 'mips': mips, 'slices': slices,
                          'chunk_guid': guid, 'index_key': ''}
        return self.rows[key]

    def seal(self):
        """Give every row the folder's index key, as a scan does."""
        for row in self.rows.values():
            row['index_key'] = suite_gen4b.index_key(self.root)
        return self

    def source(self, key):
        row = self.rows.get(key)
        return (self.root, self.index, row) if row else None


def _pixels(png):
    image = suite_image.read_image(png)
    return image['w'], image['h'], bytes(image['rgba'])


def _random_blocks(fmt, w, h, seed):
    rng = random.Random(seed)
    data = bytearray(rng.randbytes(mip_bytes(w, h, BLOCK[fmt])))
    if fmt == 'bc7':
        for at in range(0, len(data), 16):
            data[at] |= 1 << rng.randrange(8)          # a mode in every block
    return bytes(data)


def _solid_bc3(r5, alpha):
    colour = (r5 << 11).to_bytes(2, 'little')
    return bytes((alpha, alpha)) + bytes(6) + colour + colour + bytes(4)


@pytest.mark.parametrize('fmt', ['bc1', 'bc3', 'bc4', 'bc5', 'bc7'])
def test_small_texture_has_the_same_pixels_as_the_full_decoder(fmt):
    data = _random_blocks(fmt, 32, 24, 7)
    png, w, h = thumbs.render(fmt, data, 32, 24)
    assert (w, h) == (32, 24)
    want = bytearray(suite_bc.decode_image(fmt, data, 32, 24))
    for at in range(0, len(want), 4):
        if not want[at + 3]:
            want[at:at + 3] = bytes(3)                 # a see-through pixel carries no colour
    assert _pixels(png)[2] == bytes(want)


def test_bc7_mode_6_short_cut_agrees_with_the_decoder():
    rng = random.Random(3)
    for _ in range(300):
        block = bytearray(rng.randbytes(16))
        block[0] = (block[0] & 0x80) | 0x40
        block = bytes(block)
        px = suite_bc._decode_bc7_block(block)
        for per_side in (1, 2):
            got = thumbs._bc7_mode6(block, per_side)
            size = 4 // per_side
            for i, sample in enumerate(got):
                x0, y0 = i % per_side * size, i // per_side * size
                inside = [px[y * 4 + x] for y in range(y0, y0 + size) for x in range(x0, x0 + size)]
                alpha = sum(p[3] for p in inside) / len(inside)
                assert abs((sample >> 96) / len(inside) - alpha) <= 2.5
                if alpha > 64:
                    red = sum(p[0] for p in inside) / len(inside)     # the colour at the average weight
                    assert abs((sample & 0xFFFFFFFF) / (sample >> 96) - red) <= 2.5


@pytest.mark.parametrize('w,h,want', [(1024, 1024, (160, 160)), (512, 340, (160, 106)), (256, 1024, (40, 160)),
                                      (2048, 2048, (160, 160)), (88, 88, (88, 88))])
def test_the_long_side_is_160_and_nothing_is_made_bigger(w, h, want):
    png, pw, ph = thumbs.render('bc3', _solid_bc3(31, 255) * (mip_bytes(w, h, 16) // 16), w, h)
    assert (pw, ph) == want
    got_w, got_h, rgba = _pixels(png)
    assert (got_w, got_h) == want
    assert rgba == b'\xff\x00\x00\xff' * (pw * ph)


def test_see_through_pixels_do_not_darken_or_tint_a_logo_edge():
    # solid red blocks between see-through blocks that hold black
    w = 1024
    flat = bytearray(mip_bytes(w, w, 16))
    for by in range(256):
        for bx in range(256):
            at = suite_bc.tiled_block_offset(bx, by, w, w, 16)
            flat[at:at + 16] = _solid_bc3(31, 255) if (bx + by) % 2 else _solid_bc3(0, 0)
    rgba = _pixels(thumbs.render('bc3', bytes(flat), w, w)[0])[2]
    for at in range(0, len(rgba), 4):
        if rgba[at + 3]:
            assert rgba[at:at + 3] == b'\xff\x00\x00'
    assert 0 < sum(rgba[3::4]) < 255 * len(rgba) // 4


def test_a_model_sheet_ignores_alpha_and_an_empty_alpha_never_gives_a_blank_tile(tmp_path):
    game = Game(tmp_path)
    block = _solid_bc3(31, 40)
    model = game.texture('content/character/mascot_color', 'bc3', 16, 16, block * 64, key='1' * 16)
    logo = game.texture('ui/textures/common/teamlogos/t1', 'bc3', 16, 16, block * 64, key='2' * 16)
    empty = game.texture('ui/textures/x', 'bc3', 16, 16, _solid_bc3(31, 0) * 64, key='3' * 16)
    assert _pixels(thumbs.thumb_png(game.root, game.index, model))[2][:4] == b'\xff\x00\x00\xff'
    assert _pixels(thumbs.thumb_png(game.root, game.index, logo))[2][:4] == b'\xff\x00\x00\x28'
    assert _pixels(thumbs.thumb_png(game.root, game.index, empty))[2][:4] == b'\xff\x00\x00\xff'


def _bc1(colour, half=None):
    """One BC1 block of a 565 colour; with `half` the lower two rows have that one."""
    if half is None:
        return colour.to_bytes(2, 'little') * 2 + bytes(4)
    first, second = max(colour, half), min(colour, half)
    top, low = (0, 0x55) if first == colour else (0x55, 0)
    return first.to_bytes(2, 'little') + second.to_bytes(2, 'little') + bytes((top, top, low, low))


def test_a_plain_file_that_the_game_paints_shows_its_shape(tmp_path):
    game = Game(tmp_path)
    crest = game.texture('content/common/logo/x/logo_x_color', 'bc1', 16, 16, _bc1(0) * 64, key='1' * 16)
    first = game.texture('content/common/logo/x/logo_x_recolor1', 'bc1', 16, 16, _bc1(0xF800, 0x07E0) * 64, key='2' * 16)
    cut = game.texture('content/common/logo/x/logo_x_alpha', 'bc1', 16, 16, _bc1(0xFFFF, 0) * 64, key='3' * 16)
    asked = []

    def parts(row):
        asked.append(row['slot'])
        return [first], cut

    plain = _pixels(thumbs.thumb_png(game.root, game.index, crest))[2]
    assert set(plain[0::4]) == {0}                                       # nobody to ask: as it is in the file
    w, h, rgba = _pixels(thumbs.thumb_png(game.root, game.index, crest, parts=parts))
    assert (w, h) == (16, 16) and rgba[0] == thumbs.PAINT[0]             # the first colour's shade ...
    assert rgba[3] == 255 and rgba[2 * 16 * 4 + 3] == 0                  # ... cut out by the alpha file
    # a picture that has something in it is never replaced, and its neighbours are not even looked up
    asked.clear()
    thumbs.thumb_png(game.root, game.index, first, parts=parts)
    assert asked == []
    # no layers, or empty ones: the plain picture stays
    dark = game.texture('content/common/logo/x/logo_x_recolor2', 'bc1', 16, 16, _bc1(0) * 64, key='4' * 16)
    for layers in ([], [dark]):
        png = thumbs.thumb_png(game.root, game.index, crest, parts=lambda row, got=layers: (got, None))
        assert _pixels(png)[2] == plain


def test_a_flat_sheet_with_a_shape_in_its_alpha_uses_it(tmp_path):
    game = Game(tmp_path)
    clear, solid = _solid_bc3(31, 0), _solid_bc3(31, 255)
    row = game.texture('content/worlds/mark_color', 'bc3', 16, 16, (clear + solid) * 32)
    alpha = _pixels(thumbs.thumb_png(game.root, game.index, row))[2][3::4]
    assert set(alpha) == {0, 255}


def test_an_ice_marking_is_cut_out_and_a_model_sheet_is_not(tmp_path):
    game = Game(tmp_path)
    data = (_solid_bc3(31, 0) + _solid_bc3(0, 255)) * 32                 # two colours, so neither is a flat sheet
    mark = game.texture('content/worlds/rink/textures/hotspot/ice_hotspot_0_2_color', 'bc3', 16, 16, data)
    sheet = game.texture('content/worlds/mascot_color', 'bc3', 16, 16, data, key='5' * 16)
    assert set(_pixels(thumbs.thumb_png(game.root, game.index, mark))[2][3::4]) == {0, 255}
    assert set(_pixels(thumbs.thumb_png(game.root, game.index, sheet))[2][3::4]) == {255}


def test_a_very_tall_strip_shows_its_top(tmp_path):
    game = Game(tmp_path)
    w, h = 64, 4096
    data = bytearray(_solid_bc3(0, 255) * (mip_bytes(w, h, 16) // 16))
    for by in range(32):                                                 # the top 128 lines are red
        for bx in range(16):
            at = suite_bc.tiled_block_offset(bx, by, w, h, 16)
            data[at:at + 16] = _solid_bc3(31, 255)
    row = game.texture('a_color', 'bc3', w, h, bytes(data))
    assert _pixels(thumbs.thumb_png(game.root, game.index, row)) == (64, 128, b'\xff\x00\x00\xff' * 64 * 128)


def test_only_the_blocks_of_the_small_mip_are_unpacked(tmp_path):
    codec = fake_gen4b.reverse_codec()
    calls = []

    class Counting:
        available = staticmethod(lambda: True)
        compress = staticmethod(codec.compress)

        @staticmethod
        def decompress(payload, raw_size):
            calls.append(raw_size)
            return codec.decompress(payload, raw_size)

    w = 1024
    sizes = [mip_bytes(max(1, w >> i), max(1, w >> i), 16) for i in range(11)]
    data = bytearray(sum(sizes) * 2)
    at = (sizes[0] + sizes[1]) * 2                       # mip 2 (256 x 256), layer 0
    data[at:at + sizes[2]] = _solid_bc3(31, 255) * (sizes[2] // 16)
    stored = b''.join(fake_gen4b.oodle_block(bytes(data[i:i + 262144]), codec) for i in range(0, len(data), 262144))
    game = Game(tmp_path)
    row = game.texture('a', 'bc3', w, w, bytes(data), mips=11, slices=2, stored=stored)
    png = thumbs.thumb_png(game.root, game.index, row, oodle=Counting)
    assert _pixels(png) == (160, 160, b'\xff\x00\x00\xff' * 160 * 160)
    assert len(calls) == 1 and len(data) > 10 * 262144


@pytest.mark.parametrize('stored', [True, False])
def test_a_tail_only_bundle_copy_and_a_raw_chunk(tmp_path, stored):
    sizes = [mip_bytes(512 >> i, 512 >> i, 16) for i in range(3)]
    tail = _solid_bc3(31, 255) * (sizes[1] // 16) + bytes(sizes[2])
    game = Game(tmp_path)
    row = game.texture('a', 'bc3', 512, 512, mips=3, copy=(sizes[0], len(tail)),
                       stored=fake_gen4b.stored_blocks(tail) if stored else b'\x11' * 8 + tail[8:])
    if stored:
        assert _pixels(thumbs.thumb_png(game.root, game.index, row))[2][:4] == b'\xff\x00\x00\xff'
    else:                                                # raw bytes of the wrong length: refused
        game.index['chunks'][row['chunk_guid']][0]['logical_size'] += 16
        with pytest.raises(SuiteError):
            thumbs.thumb_png(game.root, game.index, row)


@pytest.mark.parametrize('damage', [b'', b'\x00\x00\x04\x00\x00\x70\x04\x00' + bytes(100), b'\x55' * 40])
def test_damaged_data_and_impossible_rows_raise(tmp_path, damage):
    game = Game(tmp_path)
    row = game.texture('a', 'bc3', 64, 64, stored=damage)
    with pytest.raises(SuiteError):
        thumbs.thumb_png(game.root, game.index, row)
    for bad in ({'fmt': 'bc6'}, {'w': 0}, {'h': 100000}, {'mips': 0}, {'slices': None}, {'chunk_guid': 'none'}):
        with pytest.raises(SuiteError):
            thumbs.thumb_png(game.root, game.index, dict(row, **bad))


def _service(tmp_path, game, **options):
    service = thumbs.Service(str(tmp_path / 'cache'), **options)
    service.set_source(game.source)
    return service


def test_service_caches_on_disk_under_the_index_key(tmp_path, monkeypatch):
    game = Game(tmp_path)
    row = game.texture('a', 'bc1', 32, 32)
    game.seal()
    service = _service(tmp_path, game)
    body = service.get(KEY)
    assert body.startswith(suite_image.PNG_SIG)
    path = tmp_path / 'cache' / row['index_key'] / (KEY + '.png')
    assert path.read_bytes() == body
    monkeypatch.setattr(thumbs, 'thumb_png', lambda *a, **k: pytest.fail('decoded again'))
    assert service.get(KEY) == body
    monkeypatch.undo()
    path.write_bytes(body[:20])                          # cut short by a crash
    assert service.get(KEY) == body and path.read_bytes() == body


def test_the_large_picture_is_its_own_file(tmp_path):
    game = Game(tmp_path)
    row = game.texture('a', 'bc3', 1024, 512, _solid_bc3(31, 255) * (mip_bytes(1024, 512, 16) // 16))
    game.seal()
    service = _service(tmp_path, game)
    assert _pixels(service.get(KEY))[:2] == (160, 80) and _pixels(service.get(KEY + '-l'))[:2] == (400, 200)
    assert sorted(p.name for p in (tmp_path / 'cache' / row['index_key']).iterdir()) == [KEY + '-l.png', KEY + '.png']


def test_service_does_nothing_before_the_page_gives_a_lookup_and_takes_only_keys(tmp_path):
    service = thumbs.Service(str(tmp_path / 'cache'))
    assert service.get(KEY) is None
    asked = []
    service.set_source(lambda key: asked.append(key))
    for bad in ('', '..', '../' + KEY, KEY.upper(), KEY + '\n', KEY + '0', 'a' * 15, None, 'C:\\x'):
        assert service.get(bad) is None
    assert asked == [] and not (tmp_path / 'cache').exists()
    service.set_source(lambda key: 1 / 0)                # the page's state changed under the call
    assert service.get(KEY) is None


def test_service_says_none_when_the_game_folder_changed(tmp_path, monkeypatch):
    monkeypatch.setattr(thumbs, 'CHECK_EVERY', 0.0)
    game = Game(tmp_path)
    game.texture('a', 'bc1', 32, 32)
    game.seal()
    service = _service(tmp_path, game)
    real = thumbs.thumb_png

    def change_while_reading(root, index, row, **_more):
        body = real(root, index, row)
        game.put(b'mod installed')
        time.sleep(0.05)
        return body

    monkeypatch.setattr(thumbs, 'thumb_png', change_while_reading)
    assert service.get(KEY) is None
    monkeypatch.setattr(thumbs, 'thumb_png', real)
    assert service.get(KEY) is None                      # the row is still from before
    assert not (tmp_path / 'cache').exists()
    game.seal()
    assert service.get(KEY)
    os.remove(game.cas)
    game.rows[KEY]['index_key'] = suite_gen4b.index_key(game.root)
    assert service.get(KEY) is None


def test_missing_oodle_is_tried_again_and_damage_is_not(tmp_path, monkeypatch):
    codec = fake_gen4b.reverse_codec()
    game = Game(tmp_path)
    game.texture('a', 'bc1', 32, 32, stored=fake_gen4b.oodle_block(bytes(512), codec))
    game.texture('b', 'bc1', 32, 32, stored=b'\x55' * 40, key='b' * 16)
    game.seal()
    service = _service(tmp_path, game)
    assert service.get(KEY) is None and service.get('b' * 16) is None
    suite_oodle.set_codec(codec)
    assert service.get(KEY)
    monkeypatch.setattr(thumbs, 'thumb_png', lambda *a, **k: pytest.fail('tried the damaged one again'))
    assert service.get('b' * 16) is None


def test_at_most_two_decodes_and_those_who_left_are_dropped(tmp_path, monkeypatch):
    game = Game(tmp_path)
    keys = [f'{i:016x}' for i in range(12)]
    for key in keys:
        game.texture(key, 'bc1', 32, 32, key=key)
    game.seal()
    service = _service(tmp_path, game, waiting=8)
    release, running, most, made = threading.Event(), [], [], []

    def slow(root, index, row, **_more):
        running.append(1)
        most.append(len(running))
        release.wait(10)
        running.pop()
        made.append(row['slot'])
        return suite_image.write_png(1, 1, bytes(4))

    monkeypatch.setattr(thumbs, 'thumb_png', slow)
    left = threading.Event()
    got = {}

    def ask(key, gone=None):
        try:
            got[key] = service.get(key, gone)
        except thumbs.Busy:
            got[key] = 'busy'

    first = [threading.Thread(target=ask, args=(k,)) for k in keys[:2]]
    rest = [threading.Thread(target=ask, args=(k, left.is_set)) for k in keys[2:10]]
    for t in first:
        t.start()
    while len(running) < 2:
        time.sleep(0.01)
    for t in rest:
        t.start()
    while service._waiting < 8:
        time.sleep(0.01)
    ask(keys[10])
    assert got[keys[10]] == 'busy'
    left.set()
    for t in rest:
        t.join(5)
    release.set()
    for t in first:
        t.join(5)
    assert max(most) == 2 and sorted(made) == keys[:2]
    assert all(got[k] is None for k in keys[2:10])
    assert service.get(keys[11])                         # the slots are free again
    assert service._waiting == 0


def test_the_disk_cache_stays_within_its_limits(tmp_path):
    cache = thumbs.DiskCache(str(tmp_path), limit=1000, files=50)
    body = suite_image.PNG_SIG + bytes(84) + thumbs._PNG_END
    (tmp_path / 'aaaaaaaa').mkdir()
    stale = tmp_path / 'aaaaaaaa' / 'x.png.1-2.tmp'
    stale.write_bytes(b'x')
    os.utime(stale, (1, 1))
    (tmp_path / 'notes').mkdir()
    (tmp_path / 'notes' / 'keep.png').write_bytes(bytes(5000))
    for i in range(30):
        cache.put('aaaaaaaa' if i < 5 else 'bbbbbbbb', f'{i:016x}', body)
        if i < 5:
            os.utime(cache.path('aaaaaaaa', f'{i:016x}'), (100 + i, 100 + i))
    kept = [p for p in tmp_path.rglob('*.png') if p.parent.name != 'notes']
    assert 0 < sum(p.stat().st_size for p in kept) <= 1000
    assert not stale.exists() and not (tmp_path / 'aaaaaaaa').exists()
    assert (tmp_path / 'notes' / 'keep.png').exists()


def test_both_servers_answer_the_route(tmp_path, monkeypatch):
    game = Game(tmp_path)
    game.texture('a', 'bc1', 32, 32)
    game.seal()
    monkeypatch.setattr(thumbs.SERVICE, '_cache', thumbs.DiskCache(str(tmp_path / 'cache')))
    srv = server.start_preview_server()
    try:
        def fetch(path, tag=''):
            request = urllib.request.Request(srv.url + path, headers={'If-None-Match': tag} if tag else {})
            try:
                with urllib.request.urlopen(request, timeout=10) as reply:
                    return reply.status, reply.read(), reply.headers
            except urllib.error.HTTPError as err:
                return err.code, err.read(), err.headers

        code, body, _head = fetch(f'tex-thumb/{KEY}.png')
        assert (code, body) == (404, b'')                # nothing before the page set its lookup
        thumbs.set_source(game.source)
        code, body, head = fetch(f'tex-thumb/{KEY}.png')
        assert code == 200 and body.startswith(suite_image.PNG_SIG)
        assert head['Content-Type'] == 'image/png' and head['Cache-Control'] == 'no-cache'
        assert head['X-Content-Type-Options'] == 'nosniff'
        assert fetch(f'tex-thumb/{KEY}.png', head['ETag'])[:2] == (304, b'')
        assert fetch(f'tex-thumb/{KEY}-l.png')[0] == 200 and fetch(f'tex-thumb/{KEY}-x.png')[0] == 404
        for bad in ('tex-thumb/', f'tex-thumb/{KEY}', f'tex-thumb/x/{KEY}.png', f'tex-thumb/..%2f{KEY}.png',
                    'tex-thumb/' + 'f' * 16 + '.png', f'tex-thumb/{KEY}.png.png'):
            assert fetch(bad)[:2] == (404, b''), bad
        assert server.preview_reply(f'tex-thumb/{KEY}.png')[0] == 200      # browser mode's server uses this
        monkeypatch.setattr(thumbs, 'get', lambda key, gone=None: (_ for _ in ()).throw(thumbs.Busy()))
        assert fetch(f'tex-thumb/{KEY}.png')[:2] == (503, b'')
    finally:
        srv.shutdown()
        srv.server_close()


def test_the_app_can_exit_while_a_thumbnail_is_being_made(tmp_path):
    script = tmp_path / 'leave.py'
    script.write_text(
        'import sys, threading, time, urllib.request\n'
        'from overtime_roster.app import suite_texthumb as t\n'
        'from overtime_roster.window import server\n'
        'started = threading.Event()\n'
        'def look(key):\n'
        '    started.set(); time.sleep(60)\n'
        't.set_source(look)\n'
        's = server.start_preview_server()\n'
        "threading.Thread(target=urllib.request.urlopen, args=(s.url + 'tex-thumb/' + 'a' * 16 + '.png',), "
        'daemon=True).start()\n'
        'assert started.wait(10)\n', encoding='utf-8')
    source = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = dict(os.environ, PYTHONPATH=source, OT24_APP_DIR=str(tmp_path / 'app'))
    done = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, timeout=40)
    assert done.returncode == 0, done.stderr


def test_a_mods_picture_in_its_own_bundle_comes_before_the_table(tmp_path):
    """A package may change only the bundle's copy: the game draws that one, so the small picture and the large one do too."""
    game = Game(tmp_path)
    row = game.texture('ui/x/p73', 'bc3', 4, 4, _solid_bc3(31, 255))
    new = game.put(fake_gen4b.stored_blocks(_solid_bc3(0, 255) + bytes(1008)))
    game.index['chunks'][row['chunk_guid']] = [{'loc': new, 'logical_offset': 0, 'logical_size': 1024, 'bundle_id': 'b1'}]
    assert _pixels(thumbs.thumb_png(game.root, game.index, row))[2][0] > 200            # not known to be its bundle: as before
    game.index['res'] = {'ui/x/p73': {'bundle_id': 'b1'}}
    assert _pixels(thumbs.thumb_png(game.root, game.index, row))[2][0] == 0
    table = {'kind': 'toc', 'ref': {}, 'logical_offset': 0, 'raw': b'old!'}
    bundle = {'kind': 'bundle', 'ref': {'bundle_id': 'b1'}, 'logical_offset': 0, 'raw': b'new!'}
    from overtime_roster.app import suite_texture
    assert suite_texture._select_chunk([table, bundle], 4, 'x', 'b1') == b'new!'
    assert suite_texture._select_chunk([table, bundle], 4, 'x', 'b2') == b'old!'
    assert suite_texture._select_chunk([table, {**bundle, 'raw': b'sm'}], 4, 'x', 'b1') == b'old!'      # a part is no picture
