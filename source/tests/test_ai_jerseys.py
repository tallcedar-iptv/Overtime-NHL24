"""The bridge's jersey actions (ai/jerseys.py) on a made-up jersey. The painter and the page are the app's own files, run by Edge without
a window; the tests that need it are skipped where there is none."""
import base64
import json
import os
import struct
import subprocess

import pytest

import fake_gen4b
from overtime_roster.ai import actions, browser, jerseys, mcp, views
from overtime_roster.app import design_folder, jersey_studio as studio, paths, procs, suite_bc, suite_gen4b, suite_image, suite_jersey3d as view3d
from test_design_views import WRITES, _watching, edge, piece_model, slot
from test_jersey_studio import STAMP
from test_suite_jersey3d import FOLDER, NAME, SLOT, Game

AWAY = SLOT.replace('home', 'away')
CREST = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><circle cx="32" cy="32" r="28" fill="#F4F1E6"/>'
         '<rect x="20" y="12" width="24" height="40" fill="#C8102E" opacity="0.4"/></svg>')
LAYERS = [{'kind': 'fill', 'part': 'sleeves', 'colour': 'second'},
          {'kind': 'stripe', 'place': 'body', 'from': 20, 'width': 12, 'colour': 'second', 'edge': 'trim', 'edgeWidth': 2},
          {'kind': 'picture', 'spot': 'free', 'file': 'crest.png', 'x': 0.5, 'y': 0.75, 'width': 0.3, 'turn': 15}]


def flat_sheet(game, name, fmt, side, rgb565, alpha=255):
    """A sheet of one colour with its half size copy, made of one block: no encoder, so 2048 wide costs nothing."""
    block = struct.pack('<HHI', rgb565, rgb565, 0)
    if fmt == 'bc3':
        block = bytes([alpha, alpha, 0, 0, 0, 0, 0, 0]) + block
    data = b''.join(block * ((side >> m) // 4) ** 2 for m in range(2))
    game.res(name, fake_gen4b.texture_res(w=side, h=side, slices=1, mips=2, fmt_byte=0 if fmt == 'bc1' else 60,
                                          block_bytes=len(block), chunk_guid=game.guid()))
    game.index['toc_refs'][game.last] = [game.put(data)]


@pytest.fixture
def game(tmp_path, monkeypatch):
    """Home and away of one jersey the Studio can use: sheets with and without logos at 2048, a stamp, two logos, a font."""
    g = Game(tmp_path / 'game')
    monkeypatch.setattr(suite_gen4b, 'read_chunk_all', lambda root, index, guid, **_kw: [
        {'logical_offset': 0, 'raw': suite_gen4b.ChunkBlocks.decode_or_raw(suite_gen4b.read_location(index, loc))}
        for loc in index['toc_refs'][guid]])
    monkeypatch.setattr(view3d, 'read_model', lambda index, name: piece_model(name))
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    for folder, name in ((FOLDER, NAME), (FOLDER.replace('home', 'away'), NAME.replace('home', 'away'))):
        flat_sheet(g, f'{folder}/jersey_{name}_color', 'bc1', 2048, 0x8000)
        flat_sheet(g, f'{folder}/jersey_{name}_base_color', 'bc3', 2048, 0x0010, alpha=51)
        for n in (0, 1):
            g.sheet(f'{folder}/branding_jersey_{name}_{n}_color', 'bc3', 32, 32)
        g.sheet(f'{folder}/font_{name}_color', 'bc3', 32, 32)
        g.index['ebx'][f'{folder}/stamp_jersey_{name}'] = {'loc': g.put(STAMP.encode())}
    return g


class Textures:
    def __init__(self, game):
        self.game = game

    def get(self):
        return self.game.root, '01.60', self.game.index, {}


@pytest.fixture
def bridge(game):
    b = actions.Bridge()
    b.textures = Textures(game)
    return b


def do(bridge, action, /, **k):
    return actions.BY_NAME[action].run(bridge, **k)


def made(bridge, name='Halifax', layers=True):
    do(bridge, 'new_jersey_design', name=name, slot=SLOT)
    do(bridge, 'jersey_picture', name=name, file='crest.png', svg=CREST, size=128)
    if layers:
        do(bridge, 'change_layers', name=name, layers=LAYERS)


def draft_pictures(draft):
    folder = paths.app_path('drafts', 'designs', draft)
    out = {}
    for n in sorted(os.listdir(folder)):
        if n.endswith('.png'):
            with open(os.path.join(folder, n), 'rb') as f:
                out[n] = f.read()
    return out


# --- the page's own "Use it" --------------------------------------------------------------------------------------------------------
# The Studio's component as the page mounts it, with Python's answers and files handed to it: the design is picked and "Use it" pressed.
PRESS = r'''
import { html } from 'lib.js';
import { connect } from 'bridge.js';
import { JerseyStudio } from 'jersey-studio.js';
const job = JSON.parse(new TextDecoder().decode(inputs.job));
window.fetch = async (url) => {
  const u = String(url).split('?')[0];
  const body = u.includes('jersey-3d/') ? inputs.model : u.includes('/pic/') ? inputs.crest : u.endsWith('-2048.bin') ? inputs.final : inputs.small;
  return new Response(body.slice());
};
let used;
const handed = new Promise((done) => { used = done; });
window.pywebview = { api: {
  ready: async () => ({ slices: { studio: { designs: [{ name: job.name, make: 'adidas' }], busy: false } } }),
  studio_load: async () => ({ design: job.design, pictures: ['crest.png'] }),
  studio_save: async () => ({}),
  studio_use: async (name, look, pic, painted, replaced) => { used({ look, painted, replaced }); return {}; },
} };
await connect();
const box = document.body.appendChild(document.createElement('div'));
window.ReactDOM.createRoot(box).render(html`<${JerseyStudio} jersey=${{ pic: 'p', title: 'Home' }} base="x/" version="" onClose=${() => {}}/>`);
const press = async (find) => {
  for (;;) {
    const button = find();
    if (button && !button.disabled) return button.click();
    await new Promise((d) => setTimeout(d, 100));
  }
};
const named = (text) => () => [...box.querySelectorAll('button')].concat([...document.querySelectorAll('button')]).find((b) => b.textContent.trim() === text);
await press(() => document.querySelector('.js-mine button.r'));
if (job.look !== 'home') await press(named(job.look[0].toUpperCase() + job.look.slice(1)));
await press(named('Use it…'));
const got = await handed;
for (const [what, b64] of Object.entries(got.painted)) if (b64) output(what, Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)));
output('replaced', new TextEncoder().encode(JSON.stringify([got.look, got.replaced])));
'''


@edge
@pytest.mark.parametrize('look', ['home', 'away'])
def test_finish_gives_the_same_sheets_as_use_it_on_the_page(bridge, game, look):
    made(bridge)
    design = studio.load('Halifax')
    key = suite_gen4b.index_key(game.root)
    inputs = {'job': json.dumps({'name': 'Halifax', 'design': design, 'look': look}).encode(),
              'model': view3d.build(game.root, game.index, SLOT, key), 'small': studio.source(game.root, game.index, SLOT, 1024),
              'final': studio.source(game.root, game.index, SLOT, 2048), 'crest': studio.picture_bytes('Halifax', 'crest.png')}
    tabs = os.path.join(views.WEB, 'js', 'tabs', 'jersey-studio.js')
    modules = [*views.MODULES[:2], os.path.join(views.WEB, 'vendor', 'htm.module.js'), os.path.join(views.WEB, 'js', 'lib.js'),
               os.path.join(views.WEB, 'js', 'bridge.js'), tabs]
    page = browser.run(modules, PRESS, inputs, 240)
    pressed, replaced = json.loads(page['replaced'])
    assert pressed == look and replaced == [], 'a free picture empties none of the game\'s logos'
    by_page = studio.finish(game.root, game.index, key, SLOT, 'Halifax', look,
                            {what: page.get(what) for what in ('base', 'colour', 'font')}, replaced, '01.60')
    said = do(bridge, 'finish_jersey_design', name='Halifax', look=look)
    ours, theirs = draft_pictures(said['draft']), draft_pictures(by_page)
    assert said['draft'] != by_page and list(ours) == list(theirs) and len(ours) == 5, 'both sheets, the lettering and the two logos'
    for name, data in ours.items():
        assert data == theirs[name], name
    colour = suite_image.read_image(ours[f'jersey_{NAME}_color.png'])
    assert colour['w'] == 2048 and len(set(colour['rgba'][0:: 4 * 997])) > 1, 'something was painted'


# --- the actions --------------------------------------------------------------------------------------------------------------------
@edge
def test_a_design_from_new_to_view_to_draft_stays_in_the_drafts_folder(bridge, game, tmp_path):
    before = {p: p.read_bytes() for p in (tmp_path / 'game').rglob('*') if p.is_file()}
    del WRITES[:]
    _watching.append(1)
    try:
        said = do(bridge, 'new_jersey_design', name='Halifax', slot=SLOT,
                  design={'layers': [{'kind': 'picture', 'spot': 'crest', 'file': 'crest.png'}]})
        assert said['make'] == 'adidas' and said['looks'] == ['home', 'away', 'third'] and 'jersey_picture' in said['problems'][0]
        with pytest.raises(actions.ActionError, match='crest.png is not in the design'):
            do(bridge, 'finish_jersey_design', name='Halifax', look='home')
        picture = do(bridge, 'jersey_picture', name='Halifax', file='crest.png', svg=CREST, size=128)
        assert suite_image.read_image(base64.b64decode(picture['image_png']))['rgba'][3] == 0          # see-through stays
        assert do(bridge, 'change_layers', name='Halifax', layers=LAYERS)['problems'] == []
        assert do(bridge, 'read_jersey_design')['designs'] == [{'name': 'Halifax', 'make': 'adidas', 'slot': SLOT}]
        read = do(bridge, 'read_jersey_design', name='Halifax')
        assert read['design']['layers'] == LAYERS and read['pictures'] == ['crest.png'] and read['slot'] == SLOT
        seen = do(bridge, 'view_jersey_design', name='Halifax', sides=['front', 'back'], size=256)
        front, back = (suite_image.read_image(base64.b64decode(b)) for b in seen['images_png'])
        assert front['w'] == 256 and front['rgba'] != back['rgba'] and seen['slot'] == SLOT
        away = do(bridge, 'view_jersey_design', name='Halifax', look='away', sides=['front'], size=256, slot=AWAY)
        assert away['slot'] == AWAY and away['images_png'][0] != seen['images_png'][0]
        done = do(bridge, 'finish_jersey_design', name='Halifax', look='away', slot=AWAY)
    finally:
        _watching.clear()
    assert done['slot'] == AWAY
    assert f'jersey_{NAME.replace("home", "away")}_base_color.png' in draft_pictures(done['draft'])
    drafts = os.path.realpath(paths.app_path('drafts'))
    temp = os.path.realpath(os.environ['TEMP'])

    def allowed(path):
        real = os.path.realpath(path)
        return real.startswith(drafts) or real == os.path.realpath(paths.home_path()) or (real.startswith(temp) and 'ot24-' in real)
    outside = [p for p in WRITES if os.path.isabs(p) and not allowed(p)]
    assert WRITES and outside == [], outside
    assert {p: p.read_bytes() for p in (tmp_path / 'game').rglob('*') if p.is_file()} == before


@edge
def test_a_design_with_a_problem_changes_nothing(bridge):
    made(bridge)
    before = studio.load('Halifax')
    for wrong in ({'layers': [{'kind': 'blob'}]}, {'colours': {'away': {}}}, {'letters': {'fill': 'pink'}}, {'start': {'kind': 'x'}}):
        with pytest.raises(actions.ActionError, match='Nothing was changed'):
            do(bridge, 'change_layers', name='Halifax', **wrong)
    assert studio.load('Halifax') == before
    with pytest.raises(actions.ActionError, match='Nothing was changed'):
        do(bridge, 'new_jersey_design', name='Other', slot=SLOT, design={'layers': [{'kind': 'blob'}]})
    assert [n for n, _m, _w in studio.names()] == ['Halifax']


@pytest.mark.parametrize('args, says', [
    ({'name': '../x', 'slot': SLOT}, 'letters and numbers'), ({'name': 'a', 'slot': 'a/b'}, 'no texture|3D view'),
    ({'name': 'a', 'slot': SLOT.replace('_color', '_base_color')}, '_color'),
    ({'name': 'a', 'slot': SLOT.replace('_color', '_colour')}, 'no texture'),
    ({'name': 'a', 'slot': SLOT, 'design': {'make': 'rbk'}}, 'design may hold')])
def test_new_refuses_in_one_sentence(bridge, args, says):
    with pytest.raises(actions.ActionError, match=says):
        do(bridge, 'new_jersey_design', **args)
    assert studio.names() == []


def test_a_jersey_the_studio_cannot_use(bridge, game):
    del game.index['ebx'][f'{FOLDER}/stamp_jersey_{NAME}']
    with pytest.raises(actions.ActionError, match='cannot use it'):
        do(bridge, 'new_jersey_design', name='a', slot=SLOT)


def test_names_pictures_and_other_makes(bridge, game, monkeypatch):
    studio.save('Halifax', {'format': studio.FORMAT, 'version': 1, 'make': 'adidas', 'start': {'kind': 'blank'}, 'colours': {'home': {}},
                            'layers': []})
    monkeypatch.setattr(browser, 'run', lambda *a, **k: pytest.fail('drawn'))
    with pytest.raises(actions.ActionError, match='already'):
        do(bridge, 'new_jersey_design', name='halifax', slot=SLOT)
    for file in ('../x.png', 'x.jpg', '.x.png', 'con.png', 'for.json', 'a/b.png'):
        with pytest.raises(actions.ActionError, match='name of a picture'):
            do(bridge, 'jersey_picture', name='Halifax', file=file, svg=CREST)
    for svg, says in (('<svg viewBox="0 0 1 1"><script/></svg>', 'not allowed'),
                      ('<svg viewBox="0 0 1 1"><image href="original:"/></svg>', 'photo:'),
                      ('<svg viewBox="0 0 1 1"><image href="https://x/a.png"/></svg>', 'photo:')):
        with pytest.raises(actions.ActionError, match=says):
            do(bridge, 'jersey_picture', name='Halifax', file='crest.png', svg=svg)
    with pytest.raises(actions.ActionError, match='not there'):
        do(bridge, 'view_jersey_design', name='none')
    with pytest.raises(actions.ActionError, match='no jersey picked'):          # made on the page: no for.json
        do(bridge, 'view_jersey_design', name='Halifax')
    with pytest.raises(actions.ActionError, match='no away colours'):
        do(bridge, 'finish_jersey_design', name='Halifax', look='away', slot=SLOT)
    with pytest.raises(actions.ActionError, match='adidas jerseys, and that jersey is rbk'):
        do(bridge, 'view_jersey_design', name='Halifax', slot=SLOT.replace('/adidas/', '/rbk/'))


@pytest.mark.parametrize('action, args', [
    ('new_jersey_design', {'name': 'a', 'slot': SLOT}), ('change_layers', {'name': 'a', 'layers': []}),
    ('jersey_picture', {'name': 'a', 'file': 'a.png', 'svg': CREST}), ('view_jersey_design', {'name': 'a'}),
    ('finish_jersey_design', {'name': 'a', 'look': 'home'})])
def test_refused_while_the_game_runs(bridge, monkeypatch, action, args):
    monkeypatch.setattr(procs, 'game_running', lambda: True)
    monkeypatch.setattr(browser, 'run', lambda *a, **k: pytest.fail('drawn while the game runs'))
    with pytest.raises(actions.ActionError, match='NHL 24 is running'):
        do(bridge, action, **args)
    assert not os.path.exists(paths.app_path('drafts'))


@edge
def test_over_mcp(bridge):
    server = mcp.Server(bridge)

    def call(name, /, **arguments):
        reply = server.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': arguments}})
        assert not reply['result']['isError'], reply
        return [c['type'] for c in reply['result']['content']]
    assert call('new_jersey_design', name='m', slot=SLOT) == ['text']
    assert call('jersey_picture', name='m', file='crest.png', svg=CREST, size=128) == ['text', 'image']
    assert call('view_jersey_design', name='m', sides=['front', 'back'], size=256) == ['text', 'image', 'image']


def test_the_blank_design_is_the_pages():
    with open(os.path.join(views.WEB, 'js', 'jersey-paint.js'), encoding='utf-8') as f:
        text = f.read()
    for look, set_ in jerseys.COLOURS.items():
        assert f"{look}: {{ main: '{set_['main']}', second: '{set_['second']}', trim: '{set_['trim']}' }}" in text
    assert "letters: { fill: 'trim', edge: 'second' }" in text and jerseys.LETTERS == {'fill': 'trim', 'edge': 'second'}


@pytest.mark.parametrize('file', ['con.png', 'COM1.png', ' crest.png'])
def test_a_picture_name_jersey_picture_refuses_is_refused_in_the_layers_too(bridge, monkeypatch, file):
    """REVIEW-B B05: checkDesign takes con.png and " crest.png", jersey_picture never draws them, so finish stayed refused for good."""
    monkeypatch.setattr(browser, 'run', lambda *a, **k: {'problems': b'[]'})          # checkDesign takes these names
    layers = [{'kind': 'picture', 'spot': 'crest', 'file': file}]
    with pytest.raises(actions.ActionError, match='Nothing was changed'):
        do(bridge, 'new_jersey_design', name='Halifax', slot=SLOT, design={'layers': layers})
    assert studio.names() == []
    do(bridge, 'new_jersey_design', name='Halifax', slot=SLOT)
    before = studio.load('Halifax')
    with pytest.raises(actions.ActionError, match='Nothing was changed'):
        do(bridge, 'change_layers', name='Halifax', layers=layers)
    assert studio.load('Halifax') == before


def test_a_change_the_painter_refuses_changes_nothing(bridge, monkeypatch):
    """test_a_design_with_a_problem_changes_nothing needs Edge; here checkDesign's answer is made up, so it runs everywhere."""
    answer = {'problems': b'[]'}
    monkeypatch.setattr(browser, 'run', lambda *a, **k: answer)
    do(bridge, 'new_jersey_design', name='Halifax', slot=SLOT, design={'layers': [{'kind': 'fill', 'part': 'body', 'colour': 'main'}]})
    before = studio.load('Halifax')
    answer['problems'] = b'["The second layer has no colour."]'
    with pytest.raises(actions.ActionError, match='Nothing was changed. The second layer has no colour.'):
        do(bridge, 'change_layers', name='Halifax', layers=[])
    with pytest.raises(actions.ActionError, match='Nothing was changed'):
        do(bridge, 'new_jersey_design', name='Other', slot=SLOT)
    assert studio.load('Halifax') == before and [n for n, _m, _w in studio.names()] == ['Halifax']
    assert not os.path.exists(os.path.join(studio.home(), 'Other'))


# --- the whole kit ------------------------------------------------------------------------------------------------------------------
GEAR = {'pants': {'colour': 'second', 'logos': 'crest'}, 'socks': {'colour': 'trim'}, 'helmet': {'logo': 'crest'}}


@pytest.fixture
def outfit(game):
    """The home jersey's pants, socks, pants logo and helmet logo, with the pants' place for a team logo."""
    for name, colour in (('pant_{}_color', 0xF800), ('sock_{}_color', 0x001F)):
        flat_sheet(game, f'{FOLDER}/{name.format(NAME)}', 'bc1', 256, colour)
    for name, w, h in (('branding_pant_{}_0_color', 32, 32), ('helmetlogo_{}_0_color', 64, 32)):
        game.sheet(f'{FOLDER}/{name.format(NAME)}', 'bc3', w, h)
    stamp = '<pant><hotspot id="0" type="brand" name="team_logo" enable="0" r="180" sx="0.2" sy="0.2" tx="0.5" ty="0.5"/></pant>'
    game.index['ebx'][f'{FOLDER}/stamp_pant_{NAME}'] = {'loc': game.put(stamp.encode())}
    return game


@edge
def test_a_design_with_gear_is_seen_and_finished_as_a_whole_kit(bridge, outfit):
    made(bridge)
    plain = do(bridge, 'view_jersey_design', name='Halifax', sides=['front'], size=256)['images_png'][0]
    with pytest.raises(actions.ActionError, match='gear: pants'):
        do(bridge, 'change_layers', name='Halifax', gear={'pants': {'colour': 'red'}})
    do(bridge, 'change_layers', name='Halifax', gear=GEAR, layers=[*LAYERS, {'kind': 'picture', 'spot': 'crest', 'file': 'crest.png'},
                                                                   {'kind': 'stripe', 'place': 'sleeves', 'from': 5, 'width': 6, 'colour': 'second'},
                                                                   {'kind': 'clear', 'spot': 'marks'}])
    assert do(bridge, 'view_jersey_design', name='Halifax', sides=['front'], size=256)['images_png'][0] != plain
    done = do(bridge, 'finish_jersey_design', name='Halifax', look='home')
    got = draft_pictures(done['draft'])
    for name in ('pant_{}_color', 'sock_{}_color', 'branding_pant_{}_0_color', 'helmetlogo_{}_0_color'):
        assert f'{name.format(NAME)}.png' in got and name.format(NAME) in done['made']
    pants = suite_image.read_image(got[f'pant_{NAME}_color.png'])['rgba']
    assert list(pants[:3]) != [248, 0, 0] and 'replaced by the crest' in done['note'] and 'sponsor, maker and league marks are emptied' in done['note']
    assert any('no pants sheet without logos' in s for s in done['left_out']), done['left_out']


@edge
def test_a_design_of_one_look_is_looked_at_and_finished(bridge):
    do(bridge, 'new_jersey_design', name='Third only', slot=SLOT, design={'colours': {'away': {'main': '#FFFFFF', 'second': '#C8102E', 'trim': '#1F3A93'}}})
    assert do(bridge, 'view_jersey_design', name='Third only', sides=['front'], size=256)['look'] == 'away'
    assert do(bridge, 'finish_jersey_design', name='Third only', look='away')['draft']
    with pytest.raises(actions.ActionError, match='no home colours'):
        do(bridge, 'finish_jersey_design', name='Third only', look='home')
