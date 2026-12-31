"""design_views and ai/browser.py: a design's jersey drawn on a model by the page's viewer in a browser without a window. The model, the
sheets and the pictures are all made up here. Skipped where there is no Edge or Chrome."""
import array
import base64
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time

import pytest

import fake_gen4b
from overtime_roster.ai import actions, browser, mcp, views
from overtime_roster.ai.makers import find_edge
from overtime_roster.app import design_folder, procs, suite_bc, suite_image, suite_jersey3d as view3d
from test_suite_jersey3d import FOLDER, NAME, Game

edge = pytest.mark.skipif(os.name != 'nt' or not find_edge(), reason='no Edge or Chrome here')

RED, BLUE, GREY, WHITE = (200, 0, 0, 255), (0, 0, 200, 255), (90, 90, 90, 255), (255, 255, 255, 255)
GLYPH = {'L': ('X....', 'X....', 'X....', 'X....', 'X....', 'X....', 'XXXXX'),
         'R': ('XXXX.', 'X...X', 'X...X', 'XXXX.', 'X.X..', 'X..X.', 'X...X')}
SIDE = 256                      # of the design's jersey picture: a sleeve has a quarter of it, a letter cell 16 pixels
CELL = 16


# --- a made-up jersey -----------------------------------------------------------------------------------------------------------
def quad(x0, x1, y0, y1, z, uv):
    """One square facing +z (z > 0) or -z, its picture the right way round for who looks at it. uv: (u0, v0, u1, v1), v down."""
    u0, v0, u1, v1 = uv
    left, right = (x0, x1) if z > 0 else (x1, x0)
    return {'pos': array.array('f', [left, y0, z, right, y0, z, left, y1, z, right, y1, z]),
            'nrm': array.array('f', [0, 0, 1 if z > 0 else -1] * 4),
            'uv': array.array('f', [u0, v1, u1, v1, u0, v0, u1, v0]),
            'idx': array.array('I', [0, 1, 2, 2, 1, 3])}


def sleeves_model():
    """Torso and two sleeves, front and back, in one section as the jersey is read. The player's left is +x. Sheet: left sleeve top
    left, right sleeve top right, torso below."""
    out = []
    for z in (0.1, -0.1):
        out += [quad(-0.3, 0.3, 0.0, 1.0, z, (0.0, 0.5, 1.0, 1.0)), quad(0.4, 1.0, 0.3, 0.9, z, (0.0, 0.0, 0.5, 0.5)),
                quad(-1.0, -0.4, 0.3, 0.9, z, (0.5, 0.0, 1.0, 0.5))]
    one = {k: array.array(out[0][k].typecode) for k in out[0]}
    for i, q in enumerate(out):
        one['pos'] += q['pos']
        one['nrm'] += q['nrm']
        one['uv'] += q['uv']
        one['idx'] += array.array('I', [v + 4 * i for v in q['idx']])
    return [one]


def sleeves_picture():
    rgba = bytearray()
    for y in range(SIDE):
        for x in range(SIDE):
            if y >= SIDE // 2:
                rgba += bytes(GREY)
                continue
            letter, back = ('L', RED) if x < SIDE // 2 else ('R', BLUE)
            col, row = (x % (SIDE // 2) - 24) // CELL, (y - 8) // CELL
            inked = 0 <= col < 5 and 0 <= row < 7 and GLYPH[letter][row][col] == 'X'
            rgba += bytes(WHITE if inked else back)
    return bytes(rgba)


def piece_model(name):
    """The jersey, with plain squares under it for the pants and the socks, so that they are not hidden in one another."""
    if 'jersey' in name:
        return sleeves_model()
    low = -0.6 if 'pant' in name else -1.2
    return [quad(-0.3, 0.3, low, low + 0.5, 0.1, (0.0, 0.0, 1.0, 1.0)), quad(-0.3, 0.3, low, low + 0.5, -0.1, (0.0, 0.0, 1.0, 1.0))]


# --- a made-up game and design --------------------------------------------------------------------------------------------------
class Smooth(Game):
    """The same jersey with sheets that are pictures (soft colours), not noise, 256 wide with their smaller copies."""

    def sheet(self, name, fmt, w, h, mips=4):
        w = h = 256
        data = b''
        for m in range(7):
            n = w >> m
            rgba = bytearray()
            for y in range(n):
                for x in range(n):
                    u, v = x / n, y / n
                    rgba += bytes((int(40 + 180 * u), int(40 + 180 * v), int(220 - 150 * u), 255))
            data += suite_bc.encode_image(fmt, bytes(rgba), n, n)
        self.res(name, fake_gen4b.texture_res(w=w, h=h, slices=1, mips=7, fmt_byte=0 if fmt == 'bc1' else 60,
                                              block_bytes=suite_bc.BLOCK_BYTES[fmt], chunk_guid=self.guid()))
        self.index['toc_refs'][self.last] = [self.put(data)]
        self.pictures = getattr(self, 'pictures', {})
        self.pictures[name] = (w, suite_bc.decode_image(fmt, data[:suite_bc.mip_bytes(w, h, suite_bc.BLOCK_BYTES[fmt])], w, h))


def write_design(tmp_path, pictures, name='d'):
    """A design folder as start_design leaves it. pictures: {slot: (side, rgba, rgba the game has)}."""
    folder = tmp_path / 'app' / 'drafts' / 'designs' / name
    folder.mkdir(parents=True)
    items = []
    for slot, (side, rgba, original) in pictures.items():
        file = slot.rpartition('/')[2] + '.png'
        (folder / file).write_bytes(suite_image.write_png(side, side, rgba))
        items.append({'slot': slot, 'layer': 0, 'file': file, 'guide': 'guides/' + file, 'w': side, 'h': side,
                      'see_through': 'none', 'original': design_folder.fingerprint(side, side, original)})
    (folder / 'design.json').write_text(json.dumps({'format': design_folder.FORMAT, 'version': 1, 'game': '01.60', 'items': items}),
                                        encoding='utf-8')
    return folder


class Textures:
    def __init__(self, game):
        self.game = game

    def get(self):
        return self.game.root, '01.60', self.game.index, {}


def bridge_for(game):
    bridge = actions.Bridge()
    bridge.textures = Textures(game)
    return bridge


@pytest.fixture(autouse=True)
def quiet_pc(monkeypatch):
    monkeypatch.setattr(procs, 'game_running', lambda: False)


def slot(piece, end='_color'):
    return f'{FOLDER}/{piece}_{NAME}{end}'


def pictures_of(said):
    return [suite_image.read_image(base64.b64decode(b)) for b in said['images_png']]


def browsers_with(text):
    """The command lines of every browser process that names `text`."""
    ps = ('Get-CimInstance Win32_Process | Where-Object { ($_.Name -like "msedge*" -or $_.Name -like "chrome*") -and '
          '$_.CommandLine -like "*' + text + '*" } | ForEach-Object { $_.ProcessId }')
    done = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, timeout=60, check=True)
    return done.stdout.split()


@pytest.fixture
def profiles(monkeypatch):
    """The folders browser.py makes for itself in this test."""
    made, real = [], tempfile.mkdtemp

    def mkdtemp(*a, **k):
        made.append(real(*a, **k))
        return made[-1]
    monkeypatch.setattr(browser.tempfile, 'mkdtemp', mkdtemp)
    return made


# --- the browser ------------------------------------------------------------------------------------------------------------------
@edge
def test_bytes_go_in_and_come_back_unchanged_and_nothing_stays(profiles):
    data = bytes((i * 7 + i // 253) % 256 for i in range(1 << 20))              # colours of see-through pixels too
    out = browser.run([], "output('same', inputs.data); await new Promise((d) => setTimeout(d, 500)); output('late', new Uint8Array([7]));",
                      {'data': data})
    assert out == {'same': data, 'late': b'\x07'}
    assert profiles and not os.path.exists(profiles[0]) and browsers_with(os.path.basename(profiles[0])) == []


@edge
def test_work_that_is_neither_a_timer_nor_a_load_is_waited_for():
    script = ('const c = new OffscreenCanvas(2000, 2000); c.getContext("2d").fillRect(0, 0, 9, 9);'
              'for (let i = 0; i < 3; i++) await createImageBitmap(await c.convertToBlob());'
              'await new Promise((d) => setTimeout(d, 200)); output("done", new Uint8Array([1]));')
    for _ in range(3):
        assert browser.run([], script, {}) == {'done': b'\x01'}


@edge
def test_the_time_limit_ends_the_browser_and_everything_it_started(profiles):
    seen = []

    def look():
        for _ in range(20):
            if profiles and (found := browsers_with(os.path.basename(profiles[0]))):
                seen.extend(found)
                return
            time.sleep(0.2)
    watcher = threading.Thread(target=look)
    watcher.start()
    began = time.monotonic()
    with pytest.raises(actions.ActionError, match='stopped'):
        browser.run([], 'for (;;) {}', {}, seconds=12)
    watcher.join()
    assert time.monotonic() - began < 40
    assert seen, 'the watch never saw the browser, so it proves nothing'
    assert browsers_with(os.path.basename(profiles[0])) == [] and not os.path.exists(profiles[0])


@edge
def test_a_script_that_fails_says_so_in_one_sentence(profiles):
    with pytest.raises(actions.ActionError, match=r'^The browser could not draw the picture\. .*boom'):
        browser.run([], "throw new Error('boom')", {})
    assert not os.path.exists(profiles[0])


def test_one_at_a_time(monkeypatch):
    now, most = [], []

    def start(argv, out, seconds):
        now.append(1)
        most.append(len(now))
        time.sleep(0.2)
        out.write(b'<pre id="ot-done"></pre>')
        now.pop()
        return True
    monkeypatch.setattr(browser, '_start', start)
    monkeypatch.setattr(browser, 'find_edge', lambda: 'x.exe')
    threads = [threading.Thread(target=browser.run, args=([], '', {})) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert most == [1, 1, 1]


def test_no_browser_and_the_page_may_load_nothing(monkeypatch):
    monkeypatch.setattr(browser, 'find_edge', lambda: '')
    with pytest.raises(actions.ActionError, match='Neither Edge nor Chrome'):
        browser.run([], '', {})
    page = browser.build_page(views.MODULES, views.SCRIPT, {'a': b'</script>'})
    assert "default-src 'none'" in page and '--proxy-server=127.0.0.1:9' in browser.FLAGS
    assert 'http://' not in browser.PAGE_START + views.SCRIPT


# --- the pictures -----------------------------------------------------------------------------------------------------------------
def letter_on(image, half, colour):
    """The 5 by 7 cells of the letter on the sleeve of `colour` in the left (0) or right (1) half of the picture."""
    n, rgba = image['w'], image['rgba']
    def at(x, y):
        return rgba[(y * n + x) * 4:(y * n + x) * 4 + 3]

    def is_colour(p):
        r, g, b = p
        return (r > 90 and g < 60 and b < 60) if colour == 'red' else (b > 90 and r < 60 and g < 60)
    found = [(x, y) for y in range(n) for x in range(half * n // 2, (half + 1) * n // 2) if is_colour(at(x, y))]
    assert len(found) > 200, f'no {colour} sleeve in half {half}'
    left, right = min(x for x, _ in found), max(x for x, _ in found) + 1
    top, low = min(y for _, y in found), max(y for _, y in found) + 1
    rows = []
    for row in range(7):
        line = ''
        for col in range(5):                                    # the middle of the cell, measured on the 128 wide sleeve
            x = left + int((24 + CELL * col + CELL / 2) / 128 * (right - left))
            y = top + int((8 + CELL * row + CELL / 2) / 128 * (low - top))
            line += 'X' if min(at(x, y)) > 150 else '.'
        rows.append(line)
    return tuple(rows)


@edge
def test_the_letters_are_on_the_right_arms_and_not_mirrored(tmp_path, monkeypatch):
    game = Game(tmp_path / 'game', leave_out=('pant', 'sock'))
    del game.index['ebx'][f'{FOLDER}/hotspots_{NAME}']                          # no lettering over the sleeves
    monkeypatch.setattr(view3d, 'read_model', lambda index, name: sleeves_model())
    write_design(tmp_path, {slot('jersey'): (SIDE, sleeves_picture(), bytes(SIDE * SIDE * 4))})
    said = views.design_views(bridge_for(game), 'd', sides=['front', 'back'], size=512)
    front, back = pictures_of(said)
    assert letter_on(front, 1, 'red') == GLYPH['L'] and letter_on(front, 0, 'blue') == GLYPH['R']      # facing us: left is on the right
    assert letter_on(back, 0, 'red') == GLYPH['L'] and letter_on(back, 1, 'blue') == GLYPH['R']
    assert 'no 3D pant' in said['note'] and said['the_games_own'] == []


@edge
def test_the_bridge_draws_what_the_page_draws(tmp_path, monkeypatch):
    game = Smooth(tmp_path / 'game')
    monkeypatch.setattr(view3d, 'read_model', lambda index, name: piece_model(name))
    model = view3d.build(game.root, game.index, slot('jersey'), '')
    assert json.loads(model[8:8 + int.from_bytes(model[4:8], 'little')])['letters']['spots']
    job = {'size': 512, 'sides': [['front', views.TURNS['front']], ['back', views.TURNS['back']]], 'pictures': {},
           'text': {'name': 'Player', 'number': 24}, 'background': views.BACKGROUND}
    # the page: the game's own compressed sheets; the bridge: the same sheets as a design's RGBA pictures
    page = browser.run(views.MODULES, views.SCRIPT, {'model': model, 'job': json.dumps(job).encode()})
    write_design(tmp_path, {slot(what): (side, rgba, rgba) for what, (side, rgba) in
                            ((what, game.pictures[slot(what)]) for what in ('jersey', 'pant', 'sock', 'font'))})
    said = views.design_views(bridge_for(game), 'd', sides=['front', 'back'], size=512)
    assert set(said['drawn_with']) == {'jersey', 'pant', 'sock', 'font'}
    for side, got in zip(('front', 'back'), pictures_of(said)):
        apart = [abs(a - b) for a, b in zip(page[side], got['rgba'])]
        mean, far = sum(apart) / len(apart), sum(d > 32 for d in apart) / len(apart)
        print(f'{side}: mean difference {mean:.3f} of 255, {far:.4%} of values more than 32 apart')
        assert mean < 2.0 and far < 0.01, (side, mean, far)
    # and the comparison would notice: a design with another font (all see-through) or other pants is not the page's picture
    for what, name in (('font', 'nofont'), ('pant', 'pants')):
        changed = {slot(w): (game.pictures[slot(w)][0],) + (game.pictures[slot(w)][1],) * 2 for w in ('jersey', 'pant', 'sock', 'font')}
        side, rgba, _same = changed[slot(what)]
        other = bytearray(rgba)
        if what == 'font':
            other[3::4] = bytes(len(other) // 4)
        else:
            other[0::4] = bytes(255 - v for v in other[0::4])
        changed[slot(what)] = (side, bytes(other), rgba)
        write_design(tmp_path, changed, name)
        got = pictures_of(views.design_views(bridge_for(game), name, sides=['back'], size=512))[0]['rgba']
        assert sum(abs(a - b) > 32 for a, b in zip(page['back'], got)) > 500, what


@edge
def test_a_jersey_and_its_gear_from_two_designs_are_drawn_together(tmp_path, monkeypatch):
    game = Smooth(tmp_path / 'game')
    monkeypatch.setattr(view3d, 'read_model', lambda index, name: piece_model(name))
    whole, parts = {}, {}
    for what in ('jersey', 'pant', 'sock'):
        side, rgba = game.pictures[slot(what)]
        other = bytes(255 - v if i % 4 == 0 else v for i, v in enumerate(rgba))
        whole[slot(what)] = (side, other, rgba)
    write_design(tmp_path, whole, 'whole')
    write_design(tmp_path, {slot('jersey'): whole[slot('jersey')]}, 'shirt')
    # the gear design holds the old jersey too, as the guide says: it is not the one drawn
    write_design(tmp_path, {slot('jersey'): (whole[slot('jersey')][0],) + (whole[slot('jersey')][2],) * 2,
                            slot('pant'): whole[slot('pant')], slot('sock'): whole[slot('sock')]}, 'gear')
    want = pictures_of(views.design_views(bridge_for(game), 'whole', sides=['front'], size=512))[0]['rgba']
    said = views.design_views(bridge_for(game), 'shirt', sides=['front'], size=512, gear='gear')
    assert pictures_of(said)[0]['rgba'] == want
    assert set(said['drawn_with']) == {'jersey', 'pant', 'sock'} and 'gear' in said['note']
    alone = pictures_of(views.design_views(bridge_for(game), 'shirt', sides=['front'], size=512))[0]['rgba']
    assert alone != want


def test_a_gear_design_without_gear_gets_one_sentence(tmp_path, monkeypatch):
    game, folder = plain_design(tmp_path, monkeypatch)
    monkeypatch.setattr(browser, 'run', lambda *a, **k: pytest.fail('drawn without the gear'))
    with pytest.raises(actions.ActionError, match='no pants, socks or lettering'):
        views.design_views(bridge_for(game), 'd', gear='d')


# --- what it refuses and where it writes ------------------------------------------------------------------------------------------
def plain_design(tmp_path, monkeypatch, end='_color', name='d'):
    game = Game(tmp_path / 'game', leave_out=())
    monkeypatch.setattr(view3d, 'read_model', lambda index, name_: sleeves_model())
    rgba = sleeves_picture()
    return game, write_design(tmp_path, {slot('jersey', end): (SIDE, rgba, rgba)}, name)


def test_refused_while_the_game_runs(tmp_path, monkeypatch):
    game, folder = plain_design(tmp_path, monkeypatch)
    monkeypatch.setattr(browser, 'run', lambda *a, **k: pytest.fail('drawn while the game runs'))
    monkeypatch.setattr(procs, 'game_running', lambda: True)
    with pytest.raises(actions.ActionError, match='NHL 24 is running'):
        views.design_views(bridge_for(game), 'd')

    def unsure():
        raise OSError
    monkeypatch.setattr(procs, 'game_running', unsure)
    with pytest.raises(actions.ActionError, match='did not say'):
        views.design_views(bridge_for(game), 'd')
    assert not (folder / 'views').exists()


@pytest.mark.parametrize('args, says', [({'sides': ['top']}, 'sides'), ({'sides': []}, 'sides'), ({'size': 100}, 'size'),
                                        ({'size': 2000}, 'size'), ({'number': 100}, 'number'), ({'design': '../x'}, 'design name'),
                                        ({'design': 'none'}, 'No design')])
def test_wrong_arguments_get_one_sentence(tmp_path, monkeypatch, args, says):
    game, _folder = plain_design(tmp_path, monkeypatch)
    with pytest.raises(actions.ActionError, match=says):
        views.design_views(bridge_for(game), **{'design': 'd', **args})


def test_wrong_pictures_and_designs_get_one_sentence(tmp_path, monkeypatch):
    game, folder = plain_design(tmp_path, monkeypatch)
    monkeypatch.setattr(browser, 'run', lambda *a, **k: pytest.fail('drawn'))
    file = folder / f'jersey_{NAME}_color.png'
    for data, says in ((suite_image.write_png(8, 8, bytes(256)), 'needs to be'), (b'junk', 'not a PNG'),
                       (file.read_bytes()[:40], 'could not be read')):
        file.write_bytes(data)
        with pytest.raises(actions.ActionError, match=says):
            views.design_views(bridge_for(game), 'd')
    file.unlink()
    with pytest.raises(actions.ActionError, match='not in the design'):
        views.design_views(bridge_for(game), 'd')
    write_design(tmp_path, {slot('pant'): (8, bytes(256), bytes(256))}, 'pants')
    with pytest.raises(actions.ActionError, match='no jersey picture'):
        views.design_views(bridge_for(game), 'pants')


WRITES = []
_watching = []


def _hook(event, args):
    if not _watching:
        return
    if event == 'open' and args and isinstance(args[0], (str, bytes, os.PathLike)):
        mode = args[1] if len(args) > 1 else None
        if isinstance(mode, str) and set(mode) & set('wax+'):
            WRITES.append(os.fsdecode(args[0]))
    elif event in ('os.remove', 'os.rename', 'os.mkdir', 'os.rmdir', 'shutil.rmtree'):
        WRITES.extend(os.fsdecode(a) for a in args[:2] if isinstance(a, (str, bytes, os.PathLike)))


sys.addaudithook(_hook)


@edge
def test_it_writes_only_in_the_design_and_its_own_temporary_folder(tmp_path, monkeypatch, profiles):
    game, folder = plain_design(tmp_path, monkeypatch, end='_base_color')
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    del WRITES[:]
    _watching.append(1)
    try:
        said = views.design_views(bridge_for(game), 'd', size=256)
    finally:
        _watching.clear()
    assert said['pictures'] == ['views/front.png', 'views/side.png', 'views/back.png'] and 'logos are missing' in said['note']
    assert said['the_games_own'] == ['pant', 'sock']
    new = {p for p in tmp_path.rglob('*') if p.is_file()} - set(before)
    assert new == {folder / 'views' / f'{s}.png' for s in ('front', 'side', 'back')}
    assert all(p.read_bytes() == b for p, b in before.items())
    allowed = [os.path.realpath(folder.parents[1]), *(os.path.realpath(p) for p in profiles)]
    # rmtree names what is inside the temporary folder by its own name only
    outside = [p for p in WRITES if os.path.isabs(p) and not any(os.path.realpath(p).startswith(a) for a in allowed)]
    assert WRITES and outside == [], outside
    assert not os.path.exists(profiles[0])
    rows = {slot('jersey', '_base_color'): {'w': SIDE, 'h': SIDE}}
    checked = design_folder.load_folder(folder, rows, '01.60')
    assert checked['message'] == design_folder.MSG_NOTHING and checked['problems'] == [] and len(checked['items']) == 1


@edge
def test_the_helper_gets_the_pictures_over_mcp(tmp_path, monkeypatch):
    game, _folder = plain_design(tmp_path, monkeypatch)
    server = mcp.Server(bridge_for(game))
    reply = server.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                           'params': {'name': 'design_views', 'arguments': {'design': 'd', 'sides': ['left', 'right'], 'size': 256}}})
    assert not reply['result']['isError'], reply
    content = reply['result']['content']
    assert [c['type'] for c in content] == ['text', 'image', 'image'] and 'images_png' not in content[0]['text']
    assert content[1]['data'] != content[2]['data']


def test_a_views_folder_that_is_a_link_is_not_written(tmp_path, monkeypatch):
    if os.name != 'nt':
        pytest.skip('junctions are Windows\' own')
    game, folder = plain_design(tmp_path, monkeypatch)
    away = tmp_path / 'away'
    away.mkdir()
    subprocess.run(['cmd', '/c', 'mklink', '/J', str(folder / 'views'), str(away)], check=True, capture_output=True)
    monkeypatch.setattr(browser, 'run', lambda modules, script, inputs, seconds: {s: bytes(256 * 256 * 4) for s in ('front', 'side', 'back')})
    with pytest.raises(actions.ActionError, match='link'):
        views.design_views(bridge_for(game), 'd', size=256)
    assert list(away.iterdir()) == []
