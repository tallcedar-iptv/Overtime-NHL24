"""The Suite's Teams page (teams_ctl.py): which pictures a team has, and Replace, Export, Restore and colours on a made-up game."""
import copy
import pathlib
import sys

import pytest

import fake_mods
import test_putback as tp
from overtime_roster.app import (paths, suite_engine, suite_gen4b as g4, suite_image, suite_keep, suite_restore, suite_t3db, suite_texcat,
                                 suite_legacy, suite_oodle, suite_texthumb, suite_texture, teams_ctl, utah_colours)
from test_mods_tab import ask_answer, do_revert, run, settle, setup_env, view
from test_putback import BLUE, GREEN, RED, STOCK, install, logo, picture, undo_all
from test_suite_changes import DB, changes
from test_suite_t3db import _db_bytes, _field, _table
from test_suite_tab import _movie

LOGOS = 'ui/textures/common/teamlogos/'
SMALL, LARGE, OTHER = LOGOS + 'extrasmall/t1', LOGOS + 'large/t1', LOGOS + 'large/t7'
CREST, LINE = 'content/common/logo/winnipeg/logo_winnipeg_color', 'content/worlds/rink/textures/centerline/ice_centerline_4_color'
FIELDS = [('buDa', 10), ('lOnr', 15), ('bEYE', 8), ('KFqt', 11), ('qhxt', 3), ('XooE', 24), ('FRXv', 24), ('tBBf', 24)]


def teams_db(first=0x112233, rows=None):
    """number, logo number, center line, the center ice logo's own number and type (both counted from -1), colours."""
    fields, at = [_field('cXHn', 0, 0, 160)], 160
    for name, bits in FIELDS:
        fields.append(_field(name, 3, at, bits))
        at += bits
    size = (at + 7) // 8
    rows = rows or [('Anaheim Ducks', 0, 0, 4, 1, 0, 1, 2, 3), ('Winnipeg Jets', 1, 1, 4, 1, 0, first, 0x445566, 0x778899),
                    ('Vegas Golden Knights', 30, 7, 9, 23, 1, 4, 5, 6), ('Circuit 1 Team 1', 400, 1, 4, 0, 0, 0, 0, 0)]
    out = []
    for name, *values in rows:
        whole, place = 0, 160
        for (_field_name, bits), value in zip(FIELDS, values):
            whole |= value << place
            place += bits
        out.append((whole | int.from_bytes(name.encode().ljust(20, b'\0'), 'little')).to_bytes(size, 'little'))
    return _db_bytes([_table('kOtt', fields, out, cap=max(8, len(out)), row_size=size)])


@pytest.fixture
def app(tmp_path, monkeypatch):
    for n, name in enumerate((SMALL, LARGE, OTHER, CREST, LINE)):
        monkeypatch.setitem(tp.GUID, ('base', name), f'000002{n:02x}-1111-2222-3333-444444444444')
    stock = tp.tables({k: STOCK for k in tp.GUID}, files=[(DB, teams_db())])
    mod = tp.tables({k: BLUE for k in tp.GUID}, _movie('espn', 'x=5', tail=b'PACKAGE'), [(DB, teams_db(0xABCDEF))])
    files = [{'path': p, 'stock_bytes': stock[p], 'mod_bytes': mod[p], 'ranges': [[0, len(mod[p])]]} for p in stock]
    root, p, _pkg, _snap = setup_env(tmp_path, monkeypatch, files=files)
    a = {**tp.start(), 'root': str(root), 'p': p, 'tmp': tmp_path, 'stock': fake_mods.tree_hashes(root)}
    monkeypatch.setattr(a['ctl'].parts['suite'], '_ensure_oodle_job', lambda: {'ok': True})      # nothing here is packed with it
    return a


def page(a):
    return view(a['ctl'], 'suite_team')


def read(a, team=2):
    run(a['ctl'], a['api'].suite_team_read)
    assert page(a)['state'] == 'ready', a['ctl'].status
    if page(a)['team'] != team:
        a['api'].suite_team_pick(team)
    return page(a)


def tile(a, slot):
    return next(p for g in page(a)['groups'] for p in g['pictures'] if p['file'] == slot)


def own(a, colour):
    """A picture with a see-through right half: Center Ice takes it as a finished logo."""
    path, row = a['tmp'] / 'own.png', bytes((*colour, 255)) * (tp.SIZE // 2) + bytes(4) * (tp.SIZE // 2)
    path.write_bytes(suite_image.write_png(tp.SIZE, tp.SIZE, row * tp.SIZE))
    return str(path)


def colour(a, slot):
    got = suite_image.read_image_any(suite_texture.preview_png(a['root'], g4.build_index(a['root']), slot)['png'])
    return tuple(round(c / 10) * 10 for c in got['rgba'][(20 * got['w'] + 20) * 4:][:3])


def replace(a, slot, shade):
    run(a['ctl'], a['api'].suite_team_replace, tile(a, slot)['key'], own(a, shade))
    assert a['ctl'].status['text'].startswith('Replaced '), a['ctl'].status


def restore(a, slot):
    asked = a['api'].suite_team_restore(tile(a, slot)['key'])
    ask_answer(a['ctl'], a['api'], asked['asked'], 'go')
    return a['ctl'].status


def test_a_teams_pictures_in_plain_words(app):
    assert page(app)['state'] == 'idle' and page(app)['teams'] == []
    got = read(app)
    assert [t['name'] for t in got['teams']] == ['Anaheim Ducks', 'Vegas Golden Knights', 'Winnipeg Jets']     # no online team
    assert [(g['label'], [p['title'] for p in g['pictures']]) for g in got['groups']] == [
        ('Logo', ['Logo, large', 'Logo, extra small']), ('Center ice and rink', ['Center ice logo', 'Center line']),
        ('Crest on the jersey', ['Crest'])]
    assert tile(app, LARGE)['w'] == tp.SIZE and not any(p['mine'] for g in got['groups'] for p in g['pictures'])
    assert got['shared'] == [{'what': 'center line', 'names': ['Anaheim Ducks'], 'more': 0}]
    assert [(g['label'], [(c['label'], c['value']) for c in g['colours']]) for g in got['colours']] == [
        ('Menus', [('First', '112233'), ('Second', '445566')]), ('TV graphics', [('First', '778899')])]


def test_a_center_logo_of_another_number(app):
    """Its own number counts only when the game says so."""
    got = read(app, 31)
    assert [p['file'] for g in got['groups'] for p in g['pictures']] == [OTHER, teams_ctl.suite_centerice.slot_name(22)]


def test_names_from_the_games_own_folders():
    names = [LOGOS + n for n in ('hutcardrare/t_gold_1', 'hutcardplayoffs/t1_fr', 'hutcardmedium/t1_alternate', 'large/spengler_1',
                                 'largestylized/left/t1', 'smallglossy/t1', 'mediummono/t_0', 'large/t706.')]
    names += ['ui/textures/common/creationzone/nhl_logos/t1', 'ui/textures/common/teamselect/favoriteteam/cities/t1',
              'ui/textures/common/arenas/a1', 'content/worlds/rink/textures/centerlogo/ice_centerlogo_blank_color']
    found = teams_ctl.pictures(names)
    assert list(found['art']) == [1] and not found['ice']
    titles = {teams_ctl._title(s, suite_texcat.classify(s)): g for g, s in found['art'][1]}
    assert titles == {'Logo, card, gold': 'card', 'Logo, card, playoffs, French': 'card', 'Logo, card, medium, alternate': 'card',
                      'Logo, large, styled, left half': 'styled', 'Logo, small, glossy': 'styled', 'Logo, Create zone': 'menu',
                      'City picture': 'menu', 'Arena picture': 'menu'}


def test_replace_shows_at_once_and_restore_gives_the_games_own_back(app):
    read(app)
    before = tile(app, LARGE)['key']
    replace(app, LARGE, RED)
    assert page(app)['state'] == 'ready' and tile(app, LARGE)['mine']       # no second read of the whole game
    assert colour(app, LARGE) == RED and colour(app, SMALL) == colour(app, OTHER) == STOCK
    body = suite_texthumb.get(before)
    got = suite_image.read_image_any(body)
    assert got['rgba'][0] > 150 and got['rgba'][1] < 60                     # the small picture is the new one
    replace(app, LARGE, GREEN)
    replace(app, SMALL, RED)
    assert restore(app, LARGE)['text'] == 'Restored: Winnipeg Jets: Logo, large.'
    assert colour(app, LARGE) == STOCK and colour(app, SMALL) == RED        # under both of its changes, and only that picture
    assert not tile(app, LARGE)['mine'] and tile(app, SMALL)['mine'] and len(changes(app)) == 1
    restore(app, SMALL)
    assert page(app)['state'] == 'ready'
    undo_all(app)
    assert fake_mods.tree_hashes(app['root']) == app['stock']


def test_center_ice_goes_through_its_own_converter(app):
    read(app)
    ice = teams_ctl.suite_centerice.slot_name(1)
    replace(app, ice, RED)
    assert suite_keep.live(app['root'])['entries'][-1]['kind'] == 'centerice'
    assert tp.colour_of(app, 1) == RED and tile(app, ice)['mine'] and tile(app, ice)['ice'] == 1
    logo(app, 1, GREEN)                                                     # and once more on its own page
    read(app)
    restore(app, ice)
    assert tp.colour_of(app, 1) == STOCK and changes(app) == []


def test_restore_on_top_of_a_package_gives_the_packages_picture(app):
    install(app)
    installed = colour(app, LARGE)
    read(app)
    replace(app, LARGE, RED)
    replace(app, SMALL, GREEN)
    restore(app, LARGE)
    assert colour(app, LARGE) == installed == BLUE and colour(app, SMALL) == GREEN
    do_revert(app)
    assert fake_mods.tree_hashes(app['root']) == app['stock']
    assert page(app)['state'] == 'stale'                                    # other files: the page reads again


def test_colours_are_one_change_with_its_own_restore(app):
    got = read(app)
    assert app['api'].suite_team_colours({'XooE': '112233'})['error'] == teams_ctl.MSG_SAME
    for wrong in ({'XooE': 'red'}, {'XooE': '12345'}, {'cXHn': '112233'}):
        assert app['api'].suite_team_colours(wrong)['error'] == teams_ctl.MSG_COLOUR
    run(app['ctl'], app['api'].suite_team_colours, {'XooE': '#00ff00', 'tBBf': '0000FF'})
    assert app['ctl'].status['tone'] == 'good', app['ctl'].status
    assert [c['value'] for g in page(app)['colours'] for c in g['colours']] == ['00FF00', '445566', '0000FF']
    app['api'].suite_team_pick(31)
    run(app['ctl'], app['api'].suite_team_colours, {'XooE': 'FFFFFF'})
    rows = changes(app)
    assert [r['label'] for r in rows] == ['Team colours: Vegas Golden Knights', 'Team colours: Winnipeg Jets']
    asked = app['api'].suite_change_restore(rows[1]['id'])
    ask_answer(app['ctl'], app['api'], asked['asked'], 'go')
    teams = teams_ctl.read_teams(suite_t3db.read_game_db(app['root'], g4.build_index(app['root'])))
    assert teams[2]['colours'] == {'XooE': 0x112233, 'FRXv': 0x445566, 'tBBf': 0x778899} and teams[31]['colours']['XooE'] == 0xFFFFFF
    assert got['key'] != page(app)['key'] and page(app)['state'] == 'ready'


def test_export(app, tmp_path):
    read(app)
    folder = tmp_path / 'out'
    folder.mkdir()
    run(app['ctl'], app['api'].suite_team_export, tile(app, LARGE)['key'], str(folder))
    (made,) = folder.iterdir()
    assert suite_image.read_image_any(made.read_bytes())['w'] == tp.SIZE
    assert app['api'].suite_team_export(tile(app, LARGE)['key'], str(folder / 'none'))['error']


def test_refusals(app, monkeypatch):
    assert app['api'].suite_team_replace('0' * 16, own(app, RED))['error'] == teams_ctl.MSG_READ_FIRST
    read(app)
    other = suite_texcat.key(OTHER)
    assert app['api'].suite_team_replace(other, own(app, RED))['error'] == teams_ctl.MSG_NO_PICTURE
    assert 'not there' in app['api'].suite_team_replace(tile(app, LARGE)['key'], str(app['tmp'] / 'gone.png'))['error']
    before = fake_mods.tree_hashes(app['root'])
    restore(app, LARGE)
    assert app['ctl'].status['text'] == suite_restore.MSG_SLOT
    monkeypatch.setattr(suite_engine, 'game_problem', lambda *a, **k: suite_engine.MSG_GAME_RUNNING)
    for go in (lambda: app['api'].suite_team_replace(tile(app, LARGE)['key'], own(app, RED)),
               lambda: app['api'].suite_team_colours({'XooE': 'FFFFFF'})):
        run(app['ctl'], go)
        assert app['ctl'].status['text'] == suite_engine.MSG_GAME_RUNNING
    restore(app, LARGE)
    assert app['ctl'].status['text'] == suite_engine.MSG_GAME_RUNNING and fake_mods.tree_hashes(app['root']) == before


def test_files_changed_by_another_program_are_read_again(app):
    read(app)
    replace(app, LARGE, RED)
    path = next(p for p in pathlib.Path(app['root'], *tp.BASE.strip('\\').split('\\')).iterdir() if p.suffix == '.cas')
    with open(path, 'ab') as f:
        f.write(b'other')
    app['ctl'].parts['suite'].shown()
    assert page(app)['state'] == 'stale' and page(app)['groups'] == []
    assert app['api'].suite_team_restore(suite_texcat.key(LARGE))['error'] == teams_ctl.MSG_READ_FIRST
    read(app)
    assert restore(app, LARGE)['text'] == suite_restore.MSG_OTHER or app['ctl'].status['tone'] == 'bad'
    assert colour(app, LARGE) == RED


def test_the_index_that_follows_a_write_is_the_one_a_full_read_makes(app):
    """follow() against build_index, for a write of pictures, one of a database and an undo."""
    root, backups = app['root'], paths.app_path(paths.BACKUPS, 'suite')
    index = g4.build_index(root)
    first = copy.deepcopy(index)
    done = suite_texture.apply_textures(root, backups, None, [(LARGE, {'source': own(app, RED)}), (SMALL, {'source': own(app, GREEN)})],
                                        known_index=lambda r: (index, g4.index_key(r)), follow=True)
    assert done['index'] is index and index == g4.build_index(root) != first and done['index_key'] == g4.index_key(root)
    db = suite_t3db.read_game_db(root, index)
    done = suite_t3db.save_game_db(root, index, teams_db(0x998877), db, known_index=lambda r: (index, g4.index_key(r)), follow=True)
    assert done['index'] is index and index == g4.build_index(root)
    entry = suite_keep.live(root)['entries'][-1]
    was = g4.toc_digests(root)
    suite_engine.undo_last(root, backups)
    g4.follow(index, root, entry['toc_written'], was)
    assert index == g4.build_index(root)
    undo_all(app)
    g4.follow(index, root, index['tocs'], was)
    assert index == first


def outside(a):
    """Another program adds to a .cas file."""
    path = next(p for p in pathlib.Path(a['root'], *tp.BASE.strip('\\').split('\\')).iterdir() if p.suffix == '.cas')
    with open(path, 'ab') as f:
        f.write(b'other')


def test_one_read_is_enough_after_an_outside_change(app):
    read(app)
    outside(app)
    run(app['ctl'], app['api'].suite_team_read)                             # nothing told the Suite yet
    assert page(app)['state'] == 'ready' and page(app)['groups']


def test_files_that_change_while_they_are_read(app, monkeypatch):
    read(app)
    part, suite = app['ctl'].parts['teams'], app['ctl'].parts['suite']
    monkeypatch.setattr(part, '_load', lambda *x, real=part._load: (outside(app), real(*x))[1])
    run(app['ctl'], app['api'].suite_team_read)
    suite.shown()
    assert page(app)['state'] == 'stale'                                    # never shown as what is in the game now
    js = (pathlib.Path(teams_ctl.__file__).parents[1] / 'web/js/tabs/suite-team.js').read_text(encoding='utf-8')
    assert "state === 'stale' && free && !again) { setAgain(true); call('suite_team_read'); }" in js      # by itself once, then a button


def utah_patch(monkeypatch):
    """Overtime's own colour data, cut to the colours the made-up database has."""
    edits = [e for e in utah_colours.load_patch()['nhl_game']['edits'] if e['tag'] == 'kOtt' and e['field'] in ('XooE', 'FRXv', 'tBBf')]
    monkeypatch.setattr(utah_colours, 'load_patch', lambda: {'nhl_game': {'legacy_path': DB, 'edits': edits}})
    monkeypatch.setattr(utah_colours, 'GAME_DBS', ('nhl_game',))
    monkeypatch.setattr(suite_oodle, 'available', lambda: sys._getframe(1).f_code.co_name == '_apply_utah_colours')     # packing goes without it
    return {e['field']: (e['was'], e['value']) for e in edits}


def with_arizona(a, colours):
    was = [colours[f][0] for f in ('XooE', 'FRXv', 'tBBf')]
    rows = [(f'Team {n}', n, 0, 4, 1, 0, *was) for n in range(23)]
    suite_legacy.replace_legacy(a['root'], g4.build_index(a['root']), {DB: teams_db(rows=rows)}, kind='legacy', note='x')
    a['ctl'].parts['suite']._refresh_after_write()
    read(a, teams_ctl.UTAH)


def utah_now(a):
    return teams_ctl.read_teams(suite_t3db.read_game_db(a['root'], g4.build_index(a['root'])))[teams_ctl.UTAH]['colours']


def apply_utah(a):
    got = []
    a['ctl'].job('Utah', lambda: a['ctl'].parts['setup']._apply_utah_colours(a['root']), got.append)
    settle(a['ctl'])
    return got[0]


def test_setups_utah_colours_show_at_once(app, monkeypatch):
    colours = utah_patch(monkeypatch)
    with_arizona(app, colours)
    assert apply_utah(app)['state'] == 'applied' and utah_now(app) == {f: v[1] for f, v in colours.items()}
    assert page(app)['state'] == 'stale' and changes(app)[0]['label'] == 'Utah team colours'
    read(app, teams_ctl.UTAH)
    assert page(app)['colours'][0]['colours'][0]['value'] == f"{colours['XooE'][1]:06X}"


def test_the_utah_update_leaves_the_players_own_colour(app, monkeypatch):
    colours = utah_patch(monkeypatch)
    with_arizona(app, colours)
    run(app['ctl'], app['api'].suite_team_colours, {'XooE': '123456'})
    done = apply_utah(app)
    assert done['state'] == 'applied', done
    want = {f: v[1] for f, v in colours.items()}
    assert utah_now(app) == {**want, 'XooE': 0x123456} and '1 colour ' in done['result']['notes'][0]
    index = g4.build_index(app['root'])
    got = utah_colours.check_game(app['root'], index, own=suite_keep.own_cells(app['root']))
    assert (got['state'], got['own']) == ('applied', 1)
    ident = changes(app)[1]['id']                                           # the two are still told apart
    ask_answer(app['ctl'], app['api'], app['api'].suite_change_restore(ident)['asked'], 'go')
    assert utah_now(app) == {**want, 'XooE': colours['XooE'][0]}
    assert apply_utah(app)['state'] == 'applied' and utah_now(app) == want


def test_a_colour_somebody_else_set_still_stops_the_utah_update(app, monkeypatch):
    colours = utah_patch(monkeypatch)
    with_arizona(app, colours)
    run(app['ctl'], app['api'].suite_team_colours, {'XooE': '123456'})
    index = g4.build_index(app['root'])
    db = suite_t3db.read_game_db(app['root'], index)
    buf = bytearray(db)
    suite_t3db.set_cell(buf, 'kOtt', 22, 'XooE', 0x654321)                  # the same colour, but not from the Teams page
    suite_t3db.save_game_db(app['root'], index, buf, db)
    before = fake_mods.tree_hashes(app['root'])
    assert apply_utah(app)['state'] == 'problem' and fake_mods.tree_hashes(app['root']) == before


def test_the_pages_hear_that_a_job_is_over(app, monkeypatch):
    read(app)
    ctl, heard = app['ctl'], []
    monkeypatch.setattr(ctl.host, 'changed', lambda *names, real=ctl.host.changed: (heard.append((ctl.busy, set(names))), real(*names))[1])
    with ctl.working('Something else'):
        assert page(app)['busy']
    assert any(busy is None and {'suite_mods', 'suite_team'} <= names for busy, names in heard)
    heard.clear()
    ctl.parts['suite']._push_job_slices()
    assert any('suite_team' in names for _busy, names in heard)


@pytest.mark.parametrize('what', ['files', 'folder'])
def test_the_game_changed_while_a_window_was_open(app, monkeypatch, what):
    read(app)
    replace(app, LARGE, RED)
    suite, key = app['ctl'].parts['suite'], tile(app, LARGE)['key']

    def change():
        if what == 'files':
            outside(app)
        else:
            monkeypatch.setattr(suite, '_current_root', lambda: str(app['tmp'] / 'other'))
    asked = app['api'].suite_team_restore(key)
    before = colour(app, LARGE)
    picked = own(app, GREEN)

    def pick(*_a, **_k):
        change()
        return picked
    monkeypatch.setattr(app['ctl'].host, 'pick', pick)
    run(app['ctl'], app['api'].suite_team_replace, key)
    assert app['ctl'].status['text'] == teams_ctl.MSG_CHANGED
    app['ctl'].say('')
    read_again = app['ctl'].parts['teams'].game
    assert read_again is not None
    ask_answer(app['ctl'], app['api'], asked['asked'], 'go')
    assert app['ctl'].status['text'] == teams_ctl.MSG_CHANGED and colour(app, LARGE) == before == RED


def test_the_toc_files_of_a_long_history_are_not_kept(app):
    for shade in (RED, GREEN, BLUE):
        logo(app, 1, shade)
    root = app['root']
    past = suite_restore._Past(root, g4.build_index(root), suite_keep.live(root)['entries'])
    assert all(past.touched(n) for n in range(3)) and past._bytes == {}
