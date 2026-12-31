"""Swap one that is in the game (suite_newjersey.py): a draft goes into an outfit a team has. Made-up game and design."""
import shutil

import pytest

import test_new_jersey as nj
from overtime_roster.app import procs, suite_engine, suite_image, suite_texcat, suite_newjersey as E, suite_texture
from test_new_jersey import (BOSTON, ROOT, SOURCE, TARGET, OTHER_MAKE, NINETEEN, SIDE, add, call, changes, design, game_root, make, make_app,  # noqa: F401
                             mips, picture, read, settle, slot, take_back, tree_hashes, view)

KIT = ('jersey_color', 'jersey_base_color', 'pant_color', 'pant_base_color', 'sock_color', 'sock_base_color', 'font_color',
       'helmetlogo_0_color')
ARIZONA = nj.UTAH                                            # the game's number of Arizona
ONE = ('jersey_color', 'pant_color', 'sock_color', 'font_color', 'helmetlogo_0_color')


@pytest.fixture
def app(tmp_path, monkeypatch, make_app):  # noqa: F811
    app = nj.make(tmp_path, monkeypatch, make_app)
    app['ctl'].session = None                               # a swap needs no roster
    yield app
    nj.suite_texthumb.set_source(None)


def outfit(app, folder=TARGET, design_folder=''):
    return next(o for o in E.list_outfits(app['part'], BOSTON, design_folder) if o['slot'] == slot(folder, 'jersey_color'))


def planned(app, folder=None, **kw):
    folder = folder or design(app, **kw)
    got = E.swap_plan(app['part'], folder, outfit(app)['id'], BOSTON)
    assert 'error' not in got, got
    return got


def test_the_outfits_of_a_team(app):
    read(app)
    got = E.list_outfits(app['part'], BOSTON, design(app))
    assert {o['slot'] for o in got} >= {slot(SOURCE, 'jersey_color'), slot(TARGET, 'jersey_color')}
    assert all(o['pic'] and o['style'] for o in got)
    assert outfit(app, design_folder=design_of(app))['why'] == ''


def restore(app):
    asked = app['api'].suite_change_restore(changes(app)[0]['id'])
    assert 'asked' in asked, asked
    app['api'].answer(asked['asked'], 'go')
    settle(app['ctl'])


def design_of(app):
    return str(app['tmp'] / 'design')


def test_the_swap_writes_the_outfits_own_pictures_only(app):
    read(app)
    before = {name: mips(app, name)[1][0][2] for name in [slot(TARGET, w) for w in nj.FORMATS] + [slot(SOURCE, w) for w in nj.FORMATS]}
    plan = planned(app)
    assert [w['slot'] for w in plan['writes']] == [slot(TARGET, w) for w in ('jersey_base_color', 'jersey_color', 'pant_color')]
    add(app, plan)
    changed = {name for name, raw in before.items() if mips(app, name)[1][0][2] != raw}
    assert changed == {slot(TARGET, 'jersey_base_color'), slot(TARGET, 'jersey_color'), slot(TARGET, 'pant_color')}
    row = changes(app)[0]
    assert row['label'] == plan['label'] and 'Boston' in row['label'] and not row['new_jersey']


def test_restore_gives_back_every_byte(app):
    read(app)
    before = tree_hashes(app['root'])
    add(app, planned(app))
    assert tree_hashes(app['root']) != before
    restore(app)
    assert tree_hashes(app['root']) == before


def test_restore_after_the_target_was_changed_before(app, tmp_path):
    read(app)
    first = planned(app)
    add(app, first)
    between = tree_hashes(app['root'])
    shutil.rmtree(app['tmp'] / 'design')
    folder = design(app)
    for what in ('jersey_color', 'jersey_base_color'):
        (app['tmp'] / 'design' / (slot(SOURCE, what).rsplit('/', 1)[1] + '.png')).write_bytes(suite_image.write_png(SIDE, SIDE, picture(5, 255)))
    second = planned(app, folder)
    assert E.MSG_ALREADY in second['warnings'] and E.MSG_ALREADY not in first['warnings']
    add(app, second)
    assert tree_hashes(app['root']) != between
    now = mips(app, slot(TARGET, 'jersey_color'))[1][0][2]
    restore(app)
    assert tree_hashes(app['root']) == between and mips(app, slot(TARGET, 'jersey_color'))[1][0][2] != now


def test_another_make_is_refused(app):
    read(app)
    before, folder = tree_hashes(app['root']), design(app)
    got = E.swap_plan(app['part'], folder, suite_texcat.key(slot(OTHER_MAKE, 'jersey_color')), ARIZONA)
    assert got == {'error': E.MSG_MAKES.format(a='Adidas', b='Reebok')}
    assert tree_hashes(app['root']) == before


def test_a_picture_the_outfit_lacks_is_left_out_and_named(app):
    read(app)
    files, folder = app['part'].jersey_game['files'], f'{ROOT}{TARGET}/'
    files[folder] = [n for n in files[folder] if 'pant_' not in n]
    plan = planned(app)
    assert slot(TARGET, 'pant_color') not in [w['slot'] for w in plan['writes']]
    assert E.MSG_LEFT_OUT.format(what='Pants') in plan['warnings']


def test_the_game_running_refuses(app, monkeypatch):
    read(app)
    plan, before = planned(app), tree_hashes(app['root'])
    monkeypatch.setattr(procs, 'processes', lambda: [(1, 'nhl24.exe')])
    assert E.apply(app['part'], plan) == {'error': suite_engine.MSG_GAME_RUNNING}
    assert tree_hashes(app['root']) == before


def test_a_design_changed_after_the_check_writes_nothing(app):
    read(app)
    plan, before = planned(app), tree_hashes(app['root'])
    with open(plan['writes'][0]['layers'][0], 'wb') as f:
        f.write(suite_image.write_png(SIDE, SIDE, picture(1, 255)))
    assert E.apply(app['part'], plan) == {'error': E.MSG_PLAN_OLD}
    assert tree_hashes(app['root']) == before


def test_a_shared_picture_is_refused(tmp_path, monkeypatch, make_app):  # noqa: F811
    app = nj.make(tmp_path, monkeypatch, make_app, shared=(slot(TARGET, 'jersey_color'), slot(SOURCE, 'jersey_color')))
    read(app)
    got = E.swap_plan(app['part'], design(app), outfit(app)['id'], BOSTON)
    assert got == {'error': E.MSG_SHARED}


def test_a_sheet_without_logos_in_the_older_format_goes_in_solid(tmp_path, monkeypatch, make_app):  # noqa: F811
    """833 of the game's 2620 sheets without logos are bc1: solid, with no map of the cloth to keep. A kit with one goes in whole."""
    full = {'jersey_color': ('bc7', 66, 16), 'sock_color': ('bc1', 0, 8), 'sock_base_color': ('bc1', 0, 8)}
    monkeypatch.setattr(nj, 'FORMATS', full)
    app = nj.make(tmp_path, monkeypatch, make_app)
    read(app)
    game = app['part'].jersey_game
    rows = [suite_texture.slot_row(game['root'], game['index'], slot(SOURCE, w), game['key']) for w in full]
    drawn = app['tmp'] / 'kit'
    nj.design_folder.save_folder(game['root'], game['index'], rows, str(drawn), app['part'].ctl.parts['design']._version())
    for what in full:                                     # drawn on a sheet that has a map: its alpha is low
        (drawn / (slot(SOURCE, what).rsplit('/', 1)[1] + '.png')).write_bytes(suite_image.write_png(SIDE, SIDE, bytes((200, 30, 60, 40)) * SIDE ** 2))
    plan = planned(app, str(drawn))
    assert slot(TARGET, 'sock_base_color') in [w['slot'] for w in plan['writes']]
    add(app, plan)
    game = app['part'].jersey_game
    data = suite_texture.read_slot(game['root'], game['index'], slot(TARGET, 'sock_base_color'))
    res = data['res']
    at = suite_texture.texture_offset(res, 0, 0)
    got = suite_texture.suite_bc.decode_image(data['fmt'], data['chunk'][at:at + res.mip_sizes[0]], res.width, res.height)
    assert set(got[3::4]) == {255}
    assert all(abs(a - b) < 9 for a, b in zip(got[:3], (200, 30, 60)))


def test_a_full_kit_onto_a_one_sheet_outfit(tmp_path, monkeypatch, make_app):  # noqa: F811
    """114 of 279 adidas outfits of the NHL have one sheet each: jersey, pants, socks, lettering, helmet logo."""
    full = {'jersey_color': ('bc1', 0, 8), 'jersey_base_color': ('bc7', 66, 16), 'pant_color': ('bc1', 0, 8),
            'pant_base_color': ('bc7', 66, 16), 'sock_color': ('bc1', 0, 8), 'sock_base_color': ('bc1', 0, 8),
            'font_color': ('bc7', 66, 16), 'helmetlogo_0_color': ('bc1', 0, 8)}
    monkeypatch.setattr(nj, 'FORMATS', full)
    app = nj.make(tmp_path, monkeypatch, make_app, logos={SOURCE: [(0, 8), (1, 8)]})
    read(app)
    files, folder = app['part'].jersey_game['files'], f'{ROOT}{TARGET}/'
    files[folder] = [n for n in files[folder] if not n.endswith('_base_color')]
    game = app['part'].jersey_game
    slots = [slot(SOURCE, w) for w in full] + [nj.logo(SOURCE, 0), nj.logo(SOURCE, 1)]
    rows = [suite_texture.slot_row(game['root'], game['index'], s, game['key']) for s in slots]
    drawn = app['tmp'] / 'kit'
    nj.design_folder.save_folder(game['root'], game['index'], rows, str(drawn), app['part'].ctl.parts['design']._version())
    for what in full:
        (drawn / (slot(SOURCE, what).rsplit('/', 1)[1] + '.png')).write_bytes(suite_image.write_png(SIDE, SIDE, picture(3, 255)))
    plan = planned(app, str(drawn))
    assert sorted(w['slot'] for w in plan['writes']) == sorted(slot(TARGET, w) for w in ONE)
    assert E.MSG_ONE_SHEET_OUTFIT.format(what='jersey, pants and socks') in plan['warnings']
    assert not [w for w in plan['warnings'] if 'left out' in w]
    add(app, plan)
