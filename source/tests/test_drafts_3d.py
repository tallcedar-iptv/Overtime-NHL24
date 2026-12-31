"""A draft on the player in the Drafts window: what the page asks the app's own preview server for (draft_design.py,
window/server.py), and the page itself in jsdom (tests/drafts_3d_harness.mjs). Made-up game and design."""
import json
import os
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from overtime_roster.ai import browser, views
from overtime_roster.app import design_folder, draft_design, suite_image, suite_jersey3d
from overtime_roster.window import server
from test_design_views import BLUE, GREY, RED, WHITE, Smooth, edge, piece_model, write_design
from test_suite_jersey3d import FOLDER as MADE, NAME

NODE, JSDOM = shutil.which('node'), os.environ.get('OT24_JSDOM', '')
needs_dom = pytest.mark.skipif(NODE is None or not (Path(JSDOM) / 'node_modules' / 'jsdom').is_dir(), reason='set OT24_JSDOM')
FOLDER = 'content/character/skater/league/nhl/boston/adidas/home'
OTHER = 'content/character/skater/league/nhl/boston/rbk/home'


def slot(piece, folder=FOLDER, end='_color'):
    make = folder.split('/')[-2]
    return f'{folder}/{piece}_{make}_boston_home{end}'


def flat(colour):
    return bytes(colour) * 16


@pytest.fixture
def drafts(tmp_path, monkeypatch):
    monkeypatch.setattr(draft_design.paths, 'app_path', lambda *a: str(tmp_path.joinpath('app', *a)))

    def put(name, pictures):
        return write_design(tmp_path, {s: (4, flat(c), flat(GREY)) for s, c in pictures.items()}, name)
    put('Home set', {slot('jersey'): RED, slot('pant'): BLUE, slot('sock'): WHITE})
    put('Red gear', {slot('pant'): RED, slot('sock'): RED})
    put('Old gear', {slot('pant', OTHER): RED})
    put('Pants only', {slot('pant'): RED})
    return put


def get(rel):
    return server.preview_response(rel)


def test_the_view_of_a_draft_and_the_gear_of_others(drafts):
    assert draft_design.view('Home set') == {'pieces': ['jersey', 'pant', 'sock'], 'gear': [
        {'name': 'Pants only', 'pieces': ['pant']}, {'name': 'Red gear', 'pieces': ['pant', 'sock']}]}      # not another make's
    assert draft_design.view('Pants only') is None


def test_the_pictures_come_raw_and_only_by_a_drafts_name(drafts):
    for piece, colour in (('jersey', RED), ('pant', BLUE), ('sock', WHITE)):
        code, body, ctype, cache = get(f'draft-3d/Home%20set/{piece}.rgba')
        assert (code, ctype, cache) == (200, 'application/octet-stream', 'no-store')
        assert struct.unpack('<II', body[:8]) == (4, 4) and body[8:] == flat(colour)
    assert get('draft-3d/Red%20gear/pant.rgba')[1][8:] == flat(RED)
    for bad in ('draft-3d/Home set/design.json', 'draft-3d/Home set/font.rgba', 'draft-3d/../jersey.rgba', 'draft-3d/..%2F..%2Fx/jersey.rgba',
                'draft-3d/C:%5Cx/jersey.rgba', 'draft-3d/Nobody/jersey.rgba', 'draft-3d/Home set/guides/x.rgba', 'draft-3d/Home set'):
        assert get(bad)[0] == 404, bad


def test_a_picture_that_is_a_link_or_the_wrong_size_is_refused(drafts, monkeypatch):
    folder = drafts('Linked', {slot('jersey'): RED})
    file = folder / (slot('jersey').rpartition('/')[2] + '.png')
    real = design_folder.is_link
    monkeypatch.setattr(design_folder, 'is_link', lambda path: str(path) == str(file) or real(path))
    assert get('draft-3d/Linked/jersey.rgba')[0] == 404
    monkeypatch.setattr(design_folder, 'is_link', real)
    file.write_bytes(suite_image.write_png(8, 8, bytes(RED) * 64))
    assert get('draft-3d/Linked/jersey.rgba')[0] == 404


def test_the_model_is_the_drafts_own_jersey(drafts, monkeypatch):
    asked = []
    monkeypatch.setattr(suite_jersey3d.SERVICE, 'get_found', lambda found, gone=None: asked.append(found) or b'OTJ1')
    assert get('draft-3d/Home set/model.bin')[0] == 404                  # nothing was read yet
    draft_design.keep_model('Home set', ('root', 'index', 'k'))
    assert get('draft-3d/Home set/model.bin')[:2] == (200, b'OTJ1')
    assert asked == [('root', 'index', slot('jersey'), 'k')]
    assert get('draft-3d/Red gear/model.bin')[0] == 404
    draft_design._MODEL.clear()


@needs_dom
@pytest.mark.parametrize('scenario', ['kit', 'no_view', 'swap', 'gear'])
def test_the_pages(scenario):
    web = Path(__file__).resolve().parents[1] / 'overtime_roster' / 'web' / 'js'
    out = subprocess.run([NODE, str(Path(__file__).with_name('drafts_3d_harness.mjs')), str(web), scenario], capture_output=True, text=True,
                         timeout=120, env={**os.environ, 'OT24_JSDOM': JSDOM})
    assert out.returncode == 0, out.stdout + out.stderr


@edge
def test_a_sheet_that_is_not_painted_any_more_is_the_games_again(tmp_path, monkeypatch):
    """The Studio passes painted.pant and painted.sock only while it paints them: absent is the game's own sheet again."""
    game = Smooth(tmp_path / 'game')
    monkeypatch.setattr(suite_jersey3d, 'read_model', lambda index, name: piece_model(name))
    model = suite_jersey3d.build(game.root, game.index, f'{MADE}/jersey_{NAME}_color', '')
    script = r'''
import { makeViewer, readModel } from 'jersey-view.js';
const canvas = document.createElement('canvas'); canvas.width = canvas.height = 128;
const viewer = makeViewer(canvas), gl = canvas.getContext('webgl2');
viewer.load(readModel(inputs.model.slice().buffer));
const look = (name) => { viewer.draw({ turn: 0, tilt: 0, zoom: 1 }); const seen = new Uint8Array(128 * 128 * 4);
  gl.readPixels(0, 0, 128, 128, gl.RGBA, gl.UNSIGNED_BYTE, seen); output(name, seen); };
look('before');
for (const piece of ['pant', 'sock']) viewer.sheet(piece, { w: 4, h: 4, rgba: new Uint8Array(64).fill(255) });
look('painted');
for (const piece of ['pant', 'sock']) viewer.sheet(piece, {}[piece]);      // as JerseyView asks with the key absent
look('after');
'''
    got = browser.run(views.MODULES, script, {'model': model}, 120)
    assert got['painted'] != got['before'] and got['after'] == got['before']
