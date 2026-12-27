"""A jersey for the 3D view (suite_jersey3d), its route, and the page's side of it (web/js/tabs/jersey-view.js). Made-up data only."""
import base64
import json
import os
import pathlib
import random
import shutil
import struct
import subprocess
import urllib.error
import urllib.request

import pytest

import fake_gen4b
from overtime_roster.app import suite_bc, suite_gen4b, suite_jersey3d as view3d, suite_jerseys, suite_texcat
from overtime_roster.app.suite_common import Cancelled, SuiteError
from overtime_roster.window import server
from test_suite_jerseys import BOSTON, page, read  # noqa: F401
from test_suite_mesh import make_mesh, section
from test_suite_tab import make_app  # noqa: F401

FOLDER = suite_jerseys.ROOT + 'nhl/boston/adidas/home'
SLOT, NAME = f'{FOLDER}/jersey_adidas_boston_home_color', 'adidas_boston_home'
KEY = suite_texcat.key(SLOT)
OLD = '''<hotspots><jersey>
 <hotspot enable="1.0" id="0" name="name" sx="0.2" sy="0.05" tx="0.5" ty="0.6"/>
 <hotspot enable="1.0" id="2" name="number_arm_right" sx="0.07" sy="0.07" tx="0.25" ty="0.5"/>
 <hotspot enable="1.0" id="3" name="number_arm_left" sx="0.07" sy="0.07" tx="0.75" ty="0.5"/>
 <hotspot enable="0.0" id="6" name="number_front" sx="0.06" sy="0.06" tx="0.4" ty="0.4"/>
 <hotspot enable="1.0" id="5" name="captain" sx="0.06" sy="0.06" tx="0.58" ty="0.37"/>
</jersey></hotspots>'''


@pytest.fixture(autouse=True)
def _nothing_left():
    yield
    view3d.set_source(None)
    view3d.clear()


class Game:
    """One jersey in a made-up game: every file is a stored block in one CAS file."""

    def __init__(self, tmp_path, leave_out=()):
        self.root = str(tmp_path / 'root')
        self.cas = pathlib.Path(self.root, 'game', 'Data', 'Gen4b', 'superbundlelayout', 'nhl_installpackage_01', 'cas_00.cas')
        self.cas.parent.mkdir(parents=True)
        self.cas.write_bytes(b'')
        self.index = {'root': self.root, 'res': {}, 'ebx': {}, 'chunks': {}, 'toc_refs': {}}
        self.count = 0
        for piece, model in {'jersey': view3d.JERSEY_MODEL.format(make='adidas'), **view3d.MODELS}.items():
            res, chunk, meta = make_mesh([section(), section('shadow')], inline=piece == 'jersey', guid=self.guid())
            self.res(model, res, meta)
            if chunk:
                self.index['toc_refs'][self.last] = [self.put(chunk)]
            if piece not in leave_out:
                self.sheet(f'{FOLDER}/{piece}_{NAME}_color', 'bc1', 64, 64)
        self.sheet(f'{FOLDER}/font_{NAME}_color', 'bc3', 32, 32)
        self.index['ebx'][f'{FOLDER}/hotspots_{NAME}'] = {'loc': self.put(b'EBX\0' + OLD.encode() + b'\0')}

    def guid(self):
        self.count += 1
        self.last = f'00000000-0000-0000-0000-{self.count:012x}'
        return self.last

    def put(self, raw):
        with open(self.cas, 'ab') as f:
            at = f.tell()
            f.write(fake_gen4b.stored_blocks(raw))
            return {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': at, 'size': f.tell() - at}

    def res(self, name, raw, meta=bytes(16)):
        self.index['res'][name] = {'loc': self.put(raw), 'meta': meta}

    def sheet(self, name, fmt, w, h, mips=4):
        size = suite_bc.BLOCK_BYTES[fmt]
        data = random.Random(name).randbytes(sum(suite_bc.mip_bytes(w >> m, h >> m, size) for m in range(mips)))
        self.res(name, fake_gen4b.texture_res(w=w, h=h, slices=1, mips=mips, fmt_byte=0 if fmt == 'bc1' else 60, block_bytes=size,
                                              chunk_guid=self.guid()))
        self.index['toc_refs'][self.last] = [self.put(data)]
        return data

    def build(self, **kw):
        return unpack(view3d.build(self.root, self.index, SLOT, '', **kw))

    def serve(self):
        view3d.set_source(lambda key: (self.root, self.index, SLOT, suite_gen4b.index_key(self.root)) if key == KEY else None)
        return self


def unpack(body):
    assert body[:4] == view3d.MAGIC and len(body) % 8 == 0
    size, = struct.unpack_from('<I', body, 4)
    head = json.loads(body[8:8 + size])
    assert size % 8 == 0 and all(at % 8 == 0 for at, _n in head['blobs'])
    return head, [body[8 + size + at:8 + size + at + n] for at, n in head['blobs']]


def test_one_jersey(tmp_path):
    head, blobs = Game(tmp_path).build()
    assert [p['piece'] for p in head['parts']] == ['jersey', 'pant', 'sock'] and head['missing'] == []
    part = head['parts'][0]
    assert len(blobs[part['pos']]) == 48 and struct.unpack('<6I', blobs[part['idx']]) == (0, 1, 2, 2, 1, 3)
    assert part['sheet']['fmt'] == 'bc1' and [lv[:2] for lv in part['sheet']['levels']] == [[64, 64], [32, 32], [16, 16], [8, 8]]
    assert [len(blobs[lv[2]]) for lv in part['sheet']['levels']] == [2048, 512, 128, 32]
    assert head['letters']['font']['fmt'] == 'bc3'
    assert [(s['name'], s['turn']) for s in head['letters']['spots']] == [('name', 0), ('number_arm_right', 90), ('number_arm_left', 270)]


@pytest.mark.parametrize('fmt, w, h', [('bc1', 64, 64), ('bc3', 32, 64), ('bc7', 48, 16)])
def test_the_blocks_come_out_in_reading_order(fmt, w, h):
    size = suite_bc.BLOCK_BYTES[fmt]
    data = random.Random(1).randbytes(suite_bc.mip_bytes(w, h, size))
    want = b''.join(data[at:at + size] for y in range(h // 4) for x in range(w // 4) for at in [suite_bc.tiled_block_offset(x, y, w, h, size)])
    assert view3d.in_reading_order(data, w, h, size) == want
    with pytest.raises(SuiteError):
        view3d.in_reading_order(data[1:], w, h, size)


def test_a_big_sheet_goes_out_small(tmp_path):
    game = Game(tmp_path)
    assert [lv[:2] for lv in view3d.read_sheet(game.root, game.index, SLOT, '', side=16)['levels']] == [(16, 16), (8, 8)]


def test_missing_pieces(tmp_path):
    assert Game(tmp_path / 'a', leave_out=('pant',)).build()[0]['missing'] == ['pant']
    game = Game(tmp_path / 'b')
    del game.index['ebx'][f'{FOLDER}/hotspots_{NAME}']
    assert game.build()[0]['letters'] is None
    game.index['res'][view3d.MODELS['sock']]['loc'] = game.put(b'junk' * 40)
    assert game.build()[0]['missing'] == ['sock']
    del game.index['res'][view3d.JERSEY_MODEL.format(make='adidas')]
    with pytest.raises(SuiteError, match='no 3D view'):
        game.build()
    with pytest.raises(SuiteError, match='no 3D view'):
        view3d.build(game.root, game.index, 'a/b/ccm/home/jersey_ccm_b_home_color', '')


def test_places_of_the_lettering():
    def one(text):
        return view3d.parse_spots(f'<jersey><hotspot {text}/></jersey>'.encode())
    place = 'sx="0.1" sy="0.1" tx="0.5" ty="0.25"'
    assert one(f'enable="1.0" type="font" name="name" r="7.5" {place} fsx="0.8"')[0] == {
        'name': 'name', 'x': .5, 'y': .75, 'w': .1, 'h': .1, 'turn': 7.5, 'fx': .8, 'fy': 1, 'dx': 0, 'dy': 0}
    assert one(f'enable="1" name="number_front" r="0" {place}')[0]['turn'] == one(f'enable="1" name="number_front" r="180" {place}')[0]['turn'] == 180
    for bad in (f'enable="0.0" name="name" {place}', f'enable="1" type="brand" name="name" {place}', 'enable="1" name="name" sx="0" sy="1"',
                'enable="1" name="name" sx="nan" sy="1"', 'enable="x" name="name" sx="1" sy="1"', f'enable="1" name="other" {place}', ''):
        assert one(bad) == []
    assert view3d.parse_spots(b'\xff\0no list') == []


def test_kept_in_memory_up_to_a_limit(tmp_path, monkeypatch):
    game = Game(tmp_path)
    key, other = suite_gen4b.index_key(game.root), KEY[::-1]
    game.index['res'].update({n.replace('home', 'away'): v for n, v in list(game.index['res'].items())})
    slots = {KEY: SLOT, other: SLOT.replace('home', 'away')}
    service = view3d.Service()
    service.set_source(lambda k: (game.root, game.index, slots[k], key) if k in slots else None)
    body = service.get(KEY)
    monkeypatch.setattr(view3d, 'read_sheet', lambda *a, **k: pytest.fail('read again'))
    assert service.get(KEY) is body and service.held() == len(body)
    monkeypatch.undo()
    service._memory = len(body) + 10
    service.get(other)
    assert list(service._kept) == [(key, slots[other])]
    service.clear()
    assert service.held() == 0


def test_it_stops_when_the_page_left_or_the_game_changed(tmp_path):
    game = Game(tmp_path).serve()
    asked = []
    with pytest.raises(Cancelled):
        view3d.get(KEY, lambda: asked.append(1) or len(asked) > 3)
    assert view3d.SERVICE.held() == 0
    view3d.set_source(lambda key: (game.root, game.index, SLOT, 'old'))
    with pytest.raises(SuiteError, match='changed'):
        view3d.get(KEY)
    game.serve()
    game.cas.unlink()
    with pytest.raises(SuiteError):
        view3d.get(KEY)
    assert view3d.SERVICE._waiting == 0


def test_the_route(tmp_path):
    Game(tmp_path).serve()
    srv = server.start_preview_server()

    def fetch(rel, origin=''):
        try:
            with urllib.request.urlopen(urllib.request.Request(srv.url + rel, headers={'Origin': origin} if origin else {})) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as err:
            return err.code, err.read(), err.headers
    try:
        code, body, head = fetch(f'jersey-3d/{KEY}.bin?v=1', 'http://127.0.0.1:5000')
        assert code == 200 and unpack(body)[0]['parts'] and head['Cache-Control'] == 'no-store'
        assert head['Access-Control-Allow-Origin'] == 'http://127.0.0.1:5000'
        for origin in ('', 'http://example.com', 'http://127.0.0.1.example.com', 'null'):
            assert 'Access-Control-Allow-Origin' not in fetch(f'jersey-3d/{KEY}.bin', origin)[2]
        for bad in ('0' * 16 + '.bin', KEY, f'x/{KEY}.bin', '..%2f'):
            assert fetch('jersey-3d/' + bad)[:2] == (404, view3d.MSG_NONE.encode())
        view3d.SERVICE._waiting = 4
        assert fetch(f'jersey-3d/{KEY}.bin')[0] == 503
    finally:
        view3d.SERVICE._waiting = 0
        srv.shutdown()
        srv.server_close()


def test_the_page_asks_with_the_key_of_the_small_picture(page):  # noqa: F811
    source = page['part'].jersey_model_source
    assert source('0' * 16) is None
    pic = next(j['pic'] for g in read(page, BOSTON)['groups'] for j in g['jerseys'] if j['pic'])
    root, index, slot, key = source(pic)
    assert suite_texcat.key(slot) == pic and slot in index['res'] and key == suite_gen4b.index_key(root) and source('0' * 16) is None
    page['part']._clear_jerseys_locked()
    assert source(pic) is None


VIEW = pathlib.Path(__file__).parents[1] / 'overtime_roster' / 'web' / 'js' / 'tabs' / 'jersey-view.js'
SCRIPT = r'''
const near = (a, b) => Math.abs(a - b) < 1e-6;
const must = (ok, what) => { if (!ok) throw new Error(what); };
const box = (list) => [0, 1].flatMap((k) => [Math.min(...list.map((c) => c[k])), Math.max(...list.map((c) => c[k]))]);
const spot = { name: 'number_back', x: 0.5, y: 0.25, w: 0.2, h: 0.2, turn: 0, fx: 1, fy: 1, dx: 0, dy: 0 };
let q = letterCorners(spot, { number: 24 }, 1000, 1000);
must(q.length === 12, 'two digits');
let [l, r, t, b] = box(q);
must(near(r - l, 0.2) && near(b - t, 0.16) && near((l + r) / 2, 0.5) && near((t + b) / 2, 0.25), 'fitted and centred: ' + [l, r, t, b]);
must(q[0][0] > q[1][0] && q[0][1] > q[2][1], 'the back is upside down on the sheet');
must(near(q[0][2], 640 / 2048) && near(q[0][3], 448 / 2048) && near(q[6][2], 1280 / 2048), 'the digits 2 and 4');
[l, r, t, b] = box(letterCorners({ ...spot, turn: 90 }, { number: 24 }, 1000, 1000));
must(near(b - t, 0.2) && near(r - l, 0.16), 'turned a quarter');
must(letterCorners({ ...spot, name: 'name' }, { name: "o’Réé-9%" }, 1000, 1000).length === 6 * 6, 'only characters the font has');
must(letterCorners(spot, { number: '' }, 1000, 1000).length === 0 && letterCorners(spot, {}, 1000, 1000).length === 0, 'nothing to write');
const got = readModel(new Uint8Array(Buffer.from(process.env.MODEL, 'base64')).buffer);
must(got.parts.length === 3 && got.parts[0].pos.length === 12 && got.parts[0].idx[5] === 3 && got.parts[0].sheet.levels[0].data.length === 2048, 'model');
must(got.letters.spots.length === 3, 'letters');
let threw = false; try { readModel(new ArrayBuffer(64)); } catch (e) { threw = true; } must(threw, 'junk');
console.log('OK');
'''


@pytest.mark.skipif(shutil.which('node') is None, reason='node is not installed')
def test_the_lettering_and_the_reader_of_the_page(tmp_path):
    game = Game(tmp_path)
    body = view3d.build(game.root, game.index, SLOT, '')
    text = VIEW.read_text(encoding='utf-8')
    code = '\n'.join(line for line in text.splitlines() if not line.startswith('import ')).replace('export ', '')
    done = subprocess.run([shutil.which('node'), '--input-type=module', '-'], input=code + SCRIPT, capture_output=True, text=True,
                          encoding='utf-8', timeout=60, env={**os.environ, 'MODEL': base64.b64encode(body).decode()})
    assert done.stdout.strip() == 'OK', done.stderr
