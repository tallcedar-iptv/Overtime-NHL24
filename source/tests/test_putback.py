"""Overtime's own edits that came off for a package go back only when asked, made again on the new files. A made-up game
with center ice logos (one that the update also has), scoreboard movies and a package that changes a logo itself."""
import json
import os
import pathlib

import pytest

import fake_gen4b as fg
import fake_mods
from overtime_roster.app import mods_own, paths, suite_centerice, suite_engine, suite_gen4b as g4, suite_keep, suite_legacy, suite_scorebug
from overtime_roster.window import main as app_main
from test_mods_tab import ask_answer, do_apply_ask, do_check, do_import, do_revert, run, settle, setup_env, view
from test_suite_centerice import _mips_bc7
from test_suite_tab import _index_raw, _movie, _stock_movie

SIZE = 128                              # wide enough for the red line's gap to be checked
BASE = 'game\\Data\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\'
UPDATE = 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\'
GUID = {('base', 1): '00000001-1111-2222-3333-444444444444', ('update', 1): '00000002-1111-2222-3333-444444444444',
        ('base', 22): '00000003-1111-2222-3333-444444444444', ('base', 'pic'): '00000004-1111-2222-3333-444444444444'}
PIC = 'content/things/pic_color'
MOVIES = dict(zip(suite_scorebug.GAME_FILES, ('00000011-1111-2222-3333-444444444444', '00000012-1111-2222-3333-444444444444')))
INDEX = '11111111-2222-3333-4444-555555555555'
STOCK, RED, GREEN, BLUE = (90, 90, 90), (200, 0, 0), (0, 200, 0), (0, 0, 200)


def picture(colour):
    return {'w': SIZE, 'h': SIZE, 'rgba': bytes((*colour, 255)) * (SIZE * SIZE)}


def tables(colours, movie=None, files=()):
    """The four files of the game with these logo colours: {path: bytes}. `files`: more of the game's own files, (name, bytes)."""
    movie = movie or _stock_movie()
    out = {}
    for where, folder, patch in (('base', BASE, 0), ('update', UPDATE, 1)):
        cas, bundles, chunks = bytearray(), [], []

        def put(data):
            cas.extend(data)
            return {'patch': patch, 'catalog': 1, 'cas': 0, 'offset': len(cas) - len(data), 'size': len(data)}
        for (at, slot), guid in GUID.items():
            if at == where:
                raw = _mips_bc7(picture(colours[at, slot])['rgba'], SIZE, SIZE, 2)
                res = fg.stored_blocks(fg.texture_res(SIZE, SIZE, mips=2, fmt_byte=67, chunk_guid=guid))
                name = PIC if slot == 'pic' else slot if isinstance(slot, str) else suite_centerice.slot_name(slot)
                man = fg.manifest_bytes(res=[{'name': name, 'original_size': len(res), 'type': 5}],
                                        chunks=[{'guid': guid, 'logical_offset': 0, 'logical_size': len(raw)}])
                bundles.append({'entries': [put(man), put(res), put(fg.stored_blocks(raw))]})
        if where == 'base':
            more = [(n, f'000001{i:02x}-1111-2222-3333-444444444444', raw) for i, (n, raw) in enumerate(files)]
            own = [(n, g, movie) for n, g in MOVIES.items()] + more
            index = _index_raw([{'name': n, 'guid': g, 'raw': raw} for n, g, raw in own])
            for guid, raw in [(INDEX, index)] + [(g, raw) for _n, g, raw in own]:
                chunks.append({'guid': guid, 'loc': put(fg.stored_blocks(raw))})
        out[folder + 'layout.toc'], out[folder + 'cas_00.cas'] = fg.toc_bytes(bundles, chunks), bytes(cas)
    return out


@pytest.fixture
def app(tmp_path, monkeypatch):
    stock = tables({k: STOCK for k in GUID})
    mod = tables({k: BLUE for k in GUID}, _movie('espn', 'x=5', tail=b'PACKAGE'))
    files = [{'path': p, 'stock_bytes': stock[p], 'mod_bytes': mod[p], 'ranges': [[0, len(mod[p])]]} for p in stock]
    root, p, _pkg, _snap = setup_env(tmp_path, monkeypatch, files=files)
    return {**start(), 'root': str(root), 'p': p, 'tmp': tmp_path, 'stock': fake_mods.tree_hashes(root)}


def start():
    host, ctl, api = app_main.build(reopen=False)
    return {'host': host, 'ctl': ctl, 'api': api}


def shown(a):
    return view(a['ctl'], 'putback')


def labels(a):
    return [i['label'] for i in shown(a)['items']]


def logo(a, slot, colour, **kw):
    suite = a['ctl'].parts['suite']
    run(a['ctl'], suite._run_centerice_apply, slot, picture(colour))
    assert 'Applied center ice' in a['ctl'].status['text'], a['ctl'].status


def scorebug(a, **values):
    suite = a['ctl'].parts['suite']
    suite.scorebug_style('espn')
    settle(a['ctl'])
    for key, value in values.items():
        suite.scorebug_set(key, value)
    run(a['ctl'], suite._run_scorebug_apply)
    assert 'Wrote the ESPN+' in a['ctl'].status['text'], a['ctl'].status


def pictures(a, colour, slot=PIC):
    """Through the mod list, as the Textures page does."""
    from overtime_roster.app import suite_image, suite_modlib
    path = a['tmp'] / 'own.png'
    path.write_bytes(suite_image.write_png(SIZE, SIZE, picture(colour)['rgba']))
    suite_modlib.save_mod({'format': 1, 'name': 'Mine', 'kind': 'textures', 'replacements': [{'slot': slot, 'source': str(path)}]})
    run(a['ctl'], a['ctl'].parts['suite']._run_mods_apply)
    assert 'Applied 1 replacement' in a['ctl'].status['text'], a['ctl'].status
    path.unlink()                               # the player's own file may be gone when it is wanted again


def colour_of(a, slot):
    """What the game shows (the update's copy when there is one), at a place away from the red line."""
    index = g4.build_index(a['root'])
    if slot == PIC:
        from overtime_roster.app import suite_image, suite_texture
        got = suite_image.read_image_any(suite_texture.preview_png(a['root'], index, PIC)['png'])
        rgba, w = got['rgba'], got['w']
    else:
        image = suite_centerice.read_stock(a['root'], index, slot)['image']
        rgba, w = image['rgba'], image['w']
    return tuple(round(c / 10) * 10 for c in rgba[(20 * w + 20) * 4:][:3])


def bug_of(a):
    return suite_scorebug.read_game(a['root'], g4.build_index(a['root']))


def install(a):
    do_import(a)
    do_check(a)
    ask_answer(a['ctl'], a['api'], do_apply_ask(a), 'install')
    assert view(a['ctl'])['item']['status'] == 'installed', a['ctl'].status


def put_back(a, keys=None):
    keys = [i['id'] for i in shown(a)['items'] if not i['cannot']] if keys is None else keys
    return run(a['ctl'], a['api'].putback_apply, keys)


def undo_all(a):
    suite = a['ctl'].parts['suite']
    n = 0
    while suite_keep.live(a['root'])['entries']:
        run(a['ctl'], suite._run_mods_undo)
        n += 1
        assert n < 10, a['ctl'].status
    return n


def test_everything_goes_back_after_a_restart_and_revert_is_still_exact(app):
    logo(app, 1, RED)
    scorebug(app, x='120')
    pictures(app, GREEN)
    assert shown(app)['items'] == []
    install(app)
    assert colour_of(app, 1) == colour_of(app, PIC) == BLUE and bug_of(app)['settings'] == 'x=5'
    app = {**app, **start()}                                    # the app was closed and opened again
    assert labels(app) == [f'Center ice logo: {suite_centerice.slot_label(1)}', 'Scorebug: ESPN+', '1 replaced picture']
    assert shown(app)['package'] is True and not any(i['cannot'] for i in shown(app)['items'])
    assert colour_of(app, 1) == BLUE                            # nothing went back by itself
    installed = fake_mods.tree_hashes(app['root'])
    put_back(app)
    assert app['ctl'].status['text'].startswith('Put back: '), app['ctl'].status
    assert shown(app)['items'] == []
    assert colour_of(app, 1) == RED and colour_of(app, PIC) == GREEN and colour_of(app, 22) == BLUE
    assert (bug_of(app)['style'], bug_of(app)['settings']) == ('espn', 'x=120')
    assert undo_all(app) == 3                                   # each one is its own Undo
    assert fake_mods.tree_hashes(app['root']) == installed
    logo(app, 1, RED)
    scorebug(app, x='121')
    do_revert(app)
    assert fake_mods.tree_hashes(app['root']) == app['stock'], app['ctl'].status
    assert labels(app) == [f'Center ice logo: {suite_centerice.slot_label(1)}', 'Scorebug: ESPN+']
    assert shown(app)['package'] is False
    put_back(app)
    assert colour_of(app, 1) == RED and bug_of(app)['settings'] == 'x=121'
    undo_all(app)
    assert fake_mods.tree_hashes(app['root']) == app['stock']


def test_unticked_stays_off_and_the_package_keeps_its_own(app):
    logo(app, 1, RED)
    logo(app, 22, GREEN)
    install(app)
    put_back(app, ['ice:22'])
    assert colour_of(app, 22) == GREEN and colour_of(app, 1) == BLUE
    assert shown(app)['items'] == []                            # answered
    assert app['api'].putback_apply(['ice:1'])['error']


def test_leave_them_off(app):
    logo(app, 1, RED)
    install(app)
    before = fake_mods.tree_hashes(app['root'])
    app['api'].putback_drop()
    assert shown(app)['items'] == [] and fake_mods.tree_hashes(app['root']) == before
    assert {**app, **start()} and shown({**app, **start()})['items'] == []


def test_a_logo_an_older_version_put_in_the_copy_never_shown(app, monkeypatch):
    """0.1.33 kept no recipe and wrote the base copy. The picture is read from the bytes it added, then goes in the update."""
    def older(root, index, slot, image, **kw):
        raw = _mips_bc7(suite_centerice.cut_red_line(image['rgba'], SIZE, SIZE), SIZE, SIZE, 2)
        return g4.plan_chunks(root, index, [(GUID['base', 1], raw)])
    with monkeypatch.context() as m:
        m.setattr(suite_centerice, 'plan_centerice', older)
        m.setattr(suite_keep, 'for_centerice', lambda *a: None)
        logo(app, 1, RED)
    assert colour_of(app, 1) == STOCK
    logo(app, 22, GREEN)                                        # and a later edit on top of it
    install(app)
    assert [i['cannot'] for i in shown(app)['items']] == ['', '']
    put_back(app)
    assert colour_of(app, 1) == RED and colour_of(app, 22) == GREEN


def test_a_scorebug_without_a_recipe_is_read_back_from_the_game(app, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(suite_keep, 'for_scorebug', lambda *a: None)
        scorebug(app, x='77')
    before = bug_of(app)
    install(app)
    assert labels(app) == ['Scorebug: ESPN+']
    put_back(app)
    assert bug_of(app) == before


def test_a_suite_job_cancelled_earlier_costs_no_edit(app, monkeypatch):
    """Its flag is still set when the edits come off. One edit has no recipe, so the files must be read."""
    monkeypatch.setattr(suite_keep, 'recipe_of', lambda entry, real=suite_keep.recipe_of: None if entry['kind'] == 'scorebug' else real(entry))
    logo(app, 1, RED)
    scorebug(app)
    suite = app['ctl'].parts['suite']
    suite._index = None
    suite._stop.set()
    install(app)
    assert {i['id'] for i in shown(app)['items']} == {'ice:1', 'scorebug'}
    suite._stop.set()
    put_back(app)
    assert shown(app)['items'] == [], app['ctl'].status


def test_what_cannot_be_made_again_is_named(app, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(suite_keep, 'for_textures', lambda *a: None)
        pictures(app, GREEN)
        m.setattr(suite_keep, 'for_centerice', lambda *a: None)
        logo(app, 1, RED)
    monkeypatch.setattr(suite_keep, '_old_logo', lambda *a: 1 / 0)
    name = suite_scorebug.GAME_FILES[0]
    suite_legacy.replace_legacy(app['root'], g4.build_index(app['root']), {name: _stock_movie() + b'db'}, kind='db',
                                note='Save nhl_game')
    install(app)
    items = shown(app)['items']
    assert [i['label'] for i in items] == ['1 replaced picture', f'Center ice logo: {suite_centerice.slot_label(1)}', 'Save nhl_game']
    assert [i['cannot'] for i in items] == [suite_keep.WHY_TEXTURES, suite_keep.WHY_ICE, suite_keep.WHY_DB]
    before = fake_mods.tree_hashes(app['root'])
    assert put_back(app, [i['id'] for i in items])['error']
    assert fake_mods.tree_hashes(app['root']) == before and len(shown(app)['items']) == 3
    app['api'].putback_drop()
    assert shown(app)['items'] == []


def test_a_lost_picture_is_said_and_stays_named(app):
    logo(app, 1, RED)
    logo(app, 22, GREEN)
    install(app)
    recipe = next(i for i in suite_keep.load_notice(app['root'])['items'] if i['key'] == 'ice:1')['recipe']
    pathlib.Path(suite_keep._folder(), recipe['image']).write_bytes(b'damaged')
    put_back(app)
    assert colour_of(app, 22) == GREEN and colour_of(app, 1) == BLUE
    assert [(i['id'], i['problem']) for i in shown(app)['items']] == [('ice:1', suite_keep.MSG_GONE)]


def test_an_edit_the_player_made_again_is_not_offered(app):
    logo(app, 1, RED)
    install(app)
    logo(app, 1, GREEN)
    assert shown(app)['items'] == []
    undo_all(app)
    assert len(shown(app)['items']) == 1                        # he took it out again: the old one is still kept
    logo(app, 1, GREEN)
    do_revert(app)
    put_back(app)
    assert colour_of(app, 1) == GREEN                           # the newest wins


def test_an_app_that_stopped_while_it_took_them_off(app):
    logo(app, 1, RED)
    logo(app, 22, GREEN)
    keep = app['ctl'].parts['putback']
    keep.before(app['root'], mods_own.look(app['root'])['entries'])
    suite_engine.undo_last(app['root'], paths.app_path(paths.BACKUPS, 'suite'))
    app = {**app, **start()}
    assert [i['id'] for i in shown(app)['items']] == ['ice:22']


def test_the_notice_belongs_to_one_game_folder(app, tmp_path):
    logo(app, 1, RED)
    install(app)
    mods = app['ctl'].parts['mods']
    here, mods._current_root = mods._current_root, str(tmp_path / 'another')
    assert shown(app)['items'] == []
    mods._current_root = here
    assert len(shown(app)['items']) == 1


def test_a_running_game_stops_it_and_the_notice_stays(app, monkeypatch):
    logo(app, 1, RED)
    install(app)
    before = fake_mods.tree_hashes(app['root'])
    monkeypatch.setattr(suite_engine, 'game_problem', lambda *a, **k: suite_engine.MSG_GAME_RUNNING)
    put_back(app)
    assert app['ctl'].status['text'] == suite_engine.MSG_GAME_RUNNING
    assert fake_mods.tree_hashes(app['root']) == before and len(shown(app)['items']) == 1


def test_utah_colours_go_back_unless_the_package_brings_its_own(app, monkeypatch):
    ctl, name = app['ctl'], suite_scorebug.GAME_FILES[0]
    suite_legacy.replace_legacy(app['root'], g4.build_index(app['root']), {name: _stock_movie() + b'u'}, kind='utah-colours',
                                note='Utah Mammoth team colours')
    install(app)                                                # the whole package: it decides the team colours
    assert [(i['label'], bool(i['cannot'])) for i in shown(app)['items']] == [('Utah team colours', True)]
    do_revert(app)
    assert [(i['label'], bool(i['cannot'])) for i in shown(app)['items']] == [('Utah team colours', False)]
    asked = []
    monkeypatch.setattr(ctl.parts['setup'], '_apply_utah_colours',
                        lambda root: asked.append(root) or {'state': 'applied', 'root': root, 'result': {'dir': 'd'}})
    put_back(app)
    assert asked == [app['root']] and shown(app)['items'] == []
    kept = ctl.prefs['setup']['utah_colours']
    assert kept['applied'] and kept['root'] == app['root'] and [r['root'] for r in kept['roots']] == [app['root']]


def test_a_logo_and_a_replaced_picture_of_the_same_file(app):
    """The later one is what the game showed."""
    name = suite_centerice.slot_name(22)
    logo(app, 22, GREEN)
    pictures(app, RED, name)
    install(app)
    assert labels(app) == ['1 replaced picture']
    put_back(app)
    assert colour_of(app, 22) == RED


def test_kept_files_are_deleted_only_when_old_and_unused(app):
    logo(app, 1, RED)
    folder = pathlib.Path(suite_keep._folder())
    used = {p.name for p in folder.iterdir()}
    for name, days in ((suite_keep._keep(b'old'), 40), (suite_keep._keep(b'new'), 1)):
        when = (folder / name).stat().st_mtime - days * 86400
        os.utime(folder / name, (when, when))
    for name in used:
        os.utime(folder / name, (1, 1))
    suite_keep.tidy()
    assert {p.name for p in folder.iterdir()} == used | {suite_keep._keep(b'new')}


def test_a_damaged_notice_shows_nothing(app):
    path = pathlib.Path(suite_keep._notice_path(app['root']))
    path.parent.mkdir(parents=True, exist_ok=True)
    for text in ('{', '[]', json.dumps({'schema': 1, 'items': [{}], 'next': []})):
        path.write_text(text)
        assert shown(app)['items'] == []


def test_the_page_asks_and_never_starts_by_itself():
    text = pathlib.Path(app_main.WEB, 'js', 'putback.js').read_text(encoding='utf-8')
    assert "call('putback_apply', ticked)" in text and "call('putback_drop')" in text and 'useEffect' not in text


def _failing_install(app, monkeypatch):
    from overtime_roster.app import mods_engine
    from overtime_roster.app.mods_pkg import ModsError

    def broken(*a, **k):
        raise ModsError("The game's file layout for this change is not one Overtime can rebuild safely; nothing was "
                        "changed. The stock files were put back.")
    monkeypatch.setattr(mods_engine, 'apply', broken)
    do_import(app)
    do_check(app)
    ask_answer(app['ctl'], app['api'], do_apply_ask(app), 'install')
    return view(app['ctl'])['message']


def test_a_failed_install_puts_the_scorebug_and_the_utah_colours_back(app, monkeypatch):
    """Smooth pack, job 6: the scorebug and team colours taken off for an install that failed come back by themselves."""
    ctl, name = app['ctl'], suite_scorebug.GAME_FILES[0]
    scorebug(app, x='120')
    suite_legacy.replace_legacy(app['root'], g4.build_index(app['root']), {name: _stock_movie() + b'u'}, kind='utah-colours',
                                note='Utah Mammoth team colours')
    asked = []
    monkeypatch.setattr(ctl.parts['setup'], '_apply_utah_colours',
                        lambda root: asked.append(root) or {'state': 'applied', 'root': root, 'result': {'dir': 'd'}})
    message = _failing_install(app, monkeypatch)
    assert 'already taken off' in message and 'Put back: ' in message, message
    assert 'Not put back' not in message, message
    assert (bug_of(app)['style'], bug_of(app)['settings']) == ('espn', 'x=120')
    assert asked == [app['root']]
    assert shown(app)['items'] == []                            # nothing left to put back by hand


def test_a_failed_install_leaves_other_edits_to_the_button(app, monkeypatch):
    logo(app, 1, RED)
    scorebug(app, x='77')
    message = _failing_install(app, monkeypatch)
    assert (bug_of(app)['style'], bug_of(app)['settings']) == ('espn', 'x=77'), message
    assert colour_of(app, 1) == STOCK                           # only the scorebug and colours come back by themselves
    assert labels(app) == [f'Center ice logo: {suite_centerice.slot_label(1)}']
    put_back(app)
    assert colour_of(app, 1) == RED


def test_a_scorebug_that_cannot_be_made_again_stays_on_the_notice(app, monkeypatch):
    scorebug(app, x='90')

    def fails(*a, **k):
        from overtime_roster.app.suite_common import SuiteError
        raise SuiteError('The scorebug files are not readable.')
    monkeypatch.setattr(suite_keep, 'again', fails)
    message = _failing_install(app, monkeypatch)
    assert 'Not put back: Scorebug: ESPN+' in message, message
    assert labels(app) == ['Scorebug: ESPN+']
