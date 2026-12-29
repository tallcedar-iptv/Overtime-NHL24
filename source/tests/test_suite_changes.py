"""One of Overtime's own edits taken out alone (suite_restore.py) and the list of them on Mods & restore (changes_ctl.py): in any
order, on top of a package, after a Revert, with the game running and with files another program changed. Made-up game files."""
import json
import os
import pathlib
import time

import pytest

import fake_mods
import test_putback as tp
from overtime_roster.app import (mods_own, paths, procs, suite_engine, suite_gen4b as g4, suite_image, suite_keep, suite_legacy,
                                 suite_modlib, suite_restore, suite_scorebug, suite_t3db, suite_texture)
from overtime_roster.window import server
from test_mods_tab import ask_answer, do_revert, run, settle, setup_env, view
from test_putback import BLUE, GREEN, PIC, RED, STOCK, bug_of, colour_of, install, logo, picture, scorebug, shown, undo_all
from test_suite_t3db import _sample_db
from test_suite_tab import _movie, _stock_movie

ICE = suite_restore.suite_keep.suite_centerice.slot_name
DB = suite_t3db.DB_LEGACY['nhl_game']


def cell(db, row, value):
    buf = bytearray(db)
    suite_t3db.set_cell(buf, 'AAAA', row, 'vfEq', value)
    return suite_t3db.save_db(buf, db)[0]


@pytest.fixture
def app(tmp_path, monkeypatch):
    stock = tp.tables({k: STOCK for k in tp.GUID}, files=[(DB, _sample_db())])
    mod = tp.tables({k: BLUE for k in tp.GUID}, _movie('espn', 'x=5', tail=b'PACKAGE'), [(DB, cell(_sample_db(), 1, '900'))])
    files = [{'path': p, 'stock_bytes': stock[p], 'mod_bytes': mod[p], 'ranges': [[0, len(mod[p])]]} for p in stock]
    root, p, _pkg, _snap = setup_env(tmp_path, monkeypatch, files=files)
    return {**tp.start(), 'root': str(root), 'p': p, 'tmp': tmp_path, 'stock': fake_mods.tree_hashes(root)}


def changes(a):
    """The list as the page gets it, once the look at the files is over."""
    for _try in range(200):
        rows = view(a['ctl'], 'suite_mods')['changes']
        if not any(r['checking'] for r in rows):
            return rows
        time.sleep(0.02)
    raise AssertionError('the look at the files did not end')


def restore(a, n=0):
    """Presses Restore on the n-th line (0: the newest) and answers yes."""
    asked = a['api'].suite_change_restore(changes(a)[n]['id'])
    assert 'asked' in asked, asked
    ask_answer(a['ctl'], a['api'], asked['asked'], 'go')
    return a['ctl'].status


def pictures(a, **colours):
    """Several pictures as one edit: pic=, ice1=, ice22=."""
    names = {'pic': PIC, 'ice1': ICE(1), 'ice22': ICE(22)}
    made = []
    for name, colour in colours.items():
        path = a['tmp'] / f'{name}.png'
        path.write_bytes(suite_image.write_png(tp.SIZE, tp.SIZE, picture(colour)['rgba']))
        made.append({'slot': names[name], 'source': str(path)})
    suite_modlib.save_mod({'format': 1, 'name': 'Mine', 'kind': 'textures', 'replacements': made})
    run(a['ctl'], a['ctl'].parts['suite']._run_mods_apply)
    assert f'Applied {len(made)} replacement' in a['ctl'].status['text'], a['ctl'].status


def database(a):
    return suite_legacy.read_legacy(a['root'], g4.build_index(a['root']), DB)


def number(a, row):
    return suite_t3db.get_cell(database(a), 'AAAA', row, 'vfEq')


def write_number(a, row, value):
    old = database(a)
    suite_t3db.save_game_db(a['root'], g4.build_index(a['root']), cell(old, row, value), old)
    a['ctl'].parts['suite']._refresh_after_write()


def labels(a):
    return [r['label'] for r in changes(a)]


def test_the_list_names_every_edit_and_shows_the_picture(app):
    logo(app, 1, RED)
    scorebug(app, x='120')
    pictures(app, pic=GREEN, ice22=RED)
    write_number(app, 0, '7')
    rows = changes(app)
    assert [r['label'] for r in rows] == ['Write the nhl_game database', '2 replaced pictures', 'Scorebug: ESPN+',
                                          'Center ice logo: ' + suite_keep.suite_centerice.slot_label(1)]
    assert all(r['can'] and r['when'] and not r['why'] for r in rows)
    assert len(rows[1]['about']) == 2
    assert [bool(r['pic']) for r in rows] == [False, True, False, True]
    code, body, kind, _cache = server.preview_response(rows[1]['pic'])
    assert (code, kind) == (200, 'image/png') and body.startswith(b'\x89PNG')
    for wrong in ('edits/', 'edits/../undo.json', 'edits/' + 'a' * 64 + '.png', rows[1]['pic'][:-3] + 'dds'):
        assert server.preview_response(wrong)[0] == 404


@pytest.mark.parametrize('order', [(3, 2, 1, 0), (0, 1, 2, 3), (1, 3, 0, 2), (2, 0, 3, 1)])
def test_restore_in_any_order_gives_back_what_was_there_and_leaves_the_rest(app, order):
    edits = [lambda: logo(app, 1, RED), lambda: scorebug(app, x='120'), lambda: pictures(app, pic=GREEN), lambda: write_number(app, 0, '7')]
    for edit in edits:
        edit()

    def seen():
        return [colour_of(app, 1), bug_of(app)['state'], colour_of(app, PIC), number(app, 0)]
    mine, own = seen(), [STOCK, 'stock', STOCK, '1']
    assert mine == [RED, 'custom', GREEN, '7']
    still = [3, 2, 1, 0]                                        # as the list has them: newest first
    for which in order:
        assert restore(app, still.index(which))['tone'] == 'good', app['ctl'].status
        still.remove(which)
        assert seen() == [mine[n] if n in still else own[n] for n in range(4)]
        assert len(changes(app)) == len(still)
    undo_all(app)
    assert fake_mods.tree_hashes(app['root']) == app['stock']


def test_the_newest_edit_is_undone_exactly(app):
    logo(app, 22, RED)
    before = fake_mods.tree_hashes(app['root'])
    pictures(app, pic=GREEN)
    restore(app)
    assert fake_mods.tree_hashes(app['root']) == before and len(suite_keep.live(app['root'])['entries']) == 1


def test_undo_brings_the_edit_back(app):
    logo(app, 1, RED)
    logo(app, 22, GREEN)
    before = fake_mods.tree_hashes(app['root'])
    restore(app, 1)
    assert colour_of(app, 1) == STOCK and labels(app) == ['Center ice logo: ' + suite_keep.suite_centerice.slot_label(22)]
    run(app['ctl'], app['ctl'].parts['suite']._run_mods_undo)
    assert fake_mods.tree_hashes(app['root']) == before and colour_of(app, 1) == RED and len(changes(app)) == 2


def test_a_newer_edit_of_the_same_thing_goes_first(app):
    logo(app, 1, RED)
    logo(app, 1, GREEN)
    logo(app, 22, RED)
    rows = changes(app)
    assert [r['can'] for r in rows] == [True, True, False]
    assert suite_restore.MSG_COVERED.split('{')[0] in rows[2]['why']
    before = fake_mods.tree_hashes(app['root'])
    assert app['api'].suite_change_restore(rows[2]['id'])['error'] == rows[2]['why']
    with pytest.raises(suite_restore.SuiteError) as err:        # and the engine itself says no, not only the page
        suite_restore.restore(app['root'], name=rows[2]['id'])
    assert err.value.code == 'covered' and fake_mods.tree_hashes(app['root']) == before
    restore(app, 1)
    assert colour_of(app, 1) == RED                             # the edit under it shows again
    restore(app, 1)
    assert colour_of(app, 1) == STOCK and colour_of(app, 22) == RED


def test_an_edit_partly_under_a_newer_one(app):
    pictures(app, pic=RED, ice22=RED)
    logo(app, 22, GREEN)
    logo(app, 1, BLUE)
    row = changes(app)[2]
    assert row['can'] and row['note'].startswith('1 of its pictures is')
    assert 'in the list' in restore(app, 2)['text']
    assert (colour_of(app, PIC), colour_of(app, 22), colour_of(app, 1)) == (STOCK, GREEN, BLUE)
    assert labels(app)[2].startswith('Picture: ') and not changes(app)[2]['can']
    restore(app, 1)
    assert colour_of(app, 22) == RED                            # its other picture was never lost
    assert changes(app)[1]['can']
    restore(app, 1)
    assert colour_of(app, 22) == STOCK and colour_of(app, 1) == BLUE and len(changes(app)) == 1


def test_cells_of_one_database_are_told_apart(app):
    write_number(app, 0, '7')
    write_number(app, 1, '8')
    restore(app, 1)
    assert (number(app, 0), number(app, 1)) == ('1', '8')
    write_number(app, 1, '9')                                   # the same cell again: the older edit is under it
    assert restore(app, 1)['tone'] == 'bad' and 'newer change' in app['ctl'].status['text']
    assert changes(app)[1]['problem'] == app['ctl'].status['text']
    assert (number(app, 0), number(app, 1)) == ('1', '9')
    restore(app, 0)
    restore(app, 0)
    assert (number(app, 0), number(app, 1)) == ('1', '2')


def test_a_cell_changed_and_changed_back_belongs_to_the_newest(app):
    for value in ('7', '8', '7'):
        write_number(app, 0, value)
    write_number(app, 1, '5')
    assert restore(app, 3)['tone'] == 'bad' and number(app, 0) == '7'


def test_rows_added_by_an_edit(app):
    old = database(app)
    buf = bytearray(old)
    suite_t3db.insert_record(buf, 'AAAA', 2, copy_of=0)
    suite_t3db.save_game_db(app['root'], g4.build_index(app['root']), buf, old)
    write_number(app, 1, '8')
    assert restore(app, 1)['text'] == suite_restore.MSG_ROWS
    restore(app, 0)
    restore(app, 0)
    assert database(app) == old


def test_with_a_package_installed_the_packages_own_comes_back(app):
    install(app)
    installed = fake_mods.tree_hashes(app['root'])
    logo(app, 1, RED)
    scorebug(app, x='120')
    write_number(app, 0, '7')
    pictures(app, pic=GREEN)
    for _n in range(3):
        restore(app, 1)
    assert colour_of(app, 1) == BLUE and bug_of(app)['settings'] == 'x=5' and (number(app, 0), number(app, 1)) == ('1', '900')
    assert colour_of(app, PIC) == GREEN and len(changes(app)) == 1
    restore(app)
    assert fake_mods.tree_hashes(app['root']) != installed      # what the single restores wrote is still there...
    do_revert(app)
    assert fake_mods.tree_hashes(app['root']) == app['stock']   # ...and leaves with the package, exactly
    assert shown(app)['items'] == []                            # nothing the player took out is offered again


def test_after_an_install_and_a_revert_only_what_is_in_the_game_is_listed(app):
    logo(app, 1, RED)
    logo(app, 22, GREEN)
    restore(app, 1)
    install(app)
    assert changes(app) == []
    assert [i['id'] for i in shown(app)['items']] == ['ice:22']
    tp.put_back(app)
    assert len(changes(app)) == 1 and colour_of(app, 22) == GREEN
    do_revert(app)
    assert changes(app) == [] and fake_mods.tree_hashes(app['root']) == app['stock']
    assert [i['id'] for i in shown(app)['items']] == ['ice:22']
    tp.put_back(app)
    logo(app, 1, RED)
    restore(app, 1)
    assert (colour_of(app, 22), colour_of(app, 1)) == (STOCK, RED)


def test_the_notice_offers_only_the_pictures_still_in(app):
    pictures(app, pic=RED, ice22=RED)
    logo(app, 22, GREEN)
    restore(app, 1)                                             # pic goes, ice22 stays under the newer logo
    install(app)
    items = suite_keep.load_notice(app['root'])['items']
    assert [i['key'] for i in items] == ['ice:22']
    tp.put_back(app)
    assert (colour_of(app, PIC), colour_of(app, 22)) == (BLUE, GREEN)


def test_a_package_that_went_in_over_an_edit(app):
    logo(app, 1, RED)
    entry = suite_keep.live(app['root'])['entries'][0]
    folder = pathlib.Path(paths.app_path(paths.BACKUPS, 'mods', 'x'))
    folder.mkdir(parents=True)
    (folder / 'state.json').write_text(json.dumps({'root': app['root'], 'status': 'installed', 'started': entry['when'] + 5}))
    (row,) = changes(app)
    assert not row['can'] and row['why'] == suite_engine.MSG_UNDER_PACKAGE


def test_a_running_game_stops_it(app, monkeypatch):
    logo(app, 1, RED)
    logo(app, 22, GREEN)
    before = fake_mods.tree_hashes(app['root'])
    ident = [r['id'] for r in changes(app)]
    monkeypatch.setattr(suite_engine, 'game_problem', lambda *a, **k: suite_engine.MSG_GAME_RUNNING)
    for name in ident:
        run(app['ctl'], app['ctl'].parts['changes'].run_restore, 'x', name)
        assert app['ctl'].status['text'] == suite_engine.MSG_GAME_RUNNING
        with pytest.raises(suite_restore.SuiteError, match='running'):
            suite_restore.restore(app['root'], name=name)
    assert fake_mods.tree_hashes(app['root']) == before and len(changes(app)) == 2


@pytest.mark.parametrize('ext', ['.toc', '.cas'])
def test_files_another_program_changed(app, ext):
    logo(app, 1, RED)
    logo(app, 22, GREEN)
    path = next(p for p in pathlib.Path(app['root'], *tp.BASE.strip('\\').split('\\')).iterdir() if p.suffix == ext)
    rows = changes(app)
    assert all(r['can'] for r in rows)
    with open(path, 'ab') as f:
        f.write(b'other')
    before = fake_mods.tree_hashes(app['root'])
    for r in rows:
        with pytest.raises(suite_restore.SuiteError) as err:
            suite_restore.restore(app['root'], name=r['id'])
        assert str(err.value) == suite_restore.MSG_OTHER
    assert [(r['can'], r['why']) for r in changes(app)] == [(False, suite_restore.MSG_OTHER)] * 2
    assert fake_mods.tree_hashes(app['root']) == before


def test_a_change_stopped_half_way_is_repaired_first(app):
    logo(app, 1, RED)
    snap = suite_engine.snapshot(app['root'], paths.app_path(paths.BACKUPS, 'suite'), 'textures', 'half')
    cas = next(c for c in snap['cas'] if 'game-UPDATE' in c['rel'])
    with open(os.path.join(app['root'], *cas['rel'].split('\\')), 'ab') as f:
        f.write(b'half')
    suite_engine._write_journal(snap['dir'], {'schema': 1, 'when': snap['when'], 'toc_written': [],
                                              'appends': {cas['rel']: {'before': cas['length'], 'after': cas['length'] + 9}}})
    app['ctl'].parts['suite']._refresh_after_write()
    (row,) = changes(app)
    assert row['why'] == suite_restore.MSG_HALF
    run(app['ctl'], app['ctl'].parts['suite']._run_mods_undo)
    restore(app)
    assert fake_mods.tree_hashes(app['root']) == app['stock']


def test_every_change_to_one_picture_at_once(app):
    """What Restore on the Teams page does: back to the picture under all of Overtime's own changes to it."""
    pictures(app, pic=RED, ice22=RED)
    logo(app, 22, GREEN)
    logo(app, 1, BLUE)
    suite_restore.restore(app['root'], slot=ICE(22))
    assert (colour_of(app, 22), colour_of(app, PIC), colour_of(app, 1)) == (STOCK, RED, BLUE)
    app['ctl'].parts['suite']._refresh_after_write()
    assert [r['label'] for r in changes(app)][1:] == ['Picture: Things pic']
    with pytest.raises(suite_restore.SuiteError, match='not changed this picture'):
        suite_restore.restore(app['root'], slot=ICE(22))
    undo_all(app)
    assert fake_mods.tree_hashes(app['root']) == app['stock']


def test_an_edit_without_a_recipe(app, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(suite_keep, 'for_textures', lambda *a: None)
        pictures(app, pic=RED, ice22=RED)
    logo(app, 1, RED)
    restore(app, 1)                                             # known from the .toc files alone
    assert (colour_of(app, PIC), colour_of(app, 22), colour_of(app, 1)) == (STOCK, STOCK, RED)
    undo_all(app)
    with monkeypatch.context() as m:
        m.setattr(suite_keep, 'for_textures', lambda *a: None)
        pictures(app, pic=RED, ice22=RED)
    logo(app, 22, GREEN)
    before = fake_mods.tree_hashes(app['root'])
    assert restore(app, 1)['tone'] == 'bad' and fake_mods.tree_hashes(app['root']) == before      # all or nothing
    with pytest.raises(suite_restore.SuiteError) as err:
        suite_restore.restore(app['root'], slot=PIC)
    assert str(err.value) == suite_restore.MSG_OLD


def test_a_change_of_unknown_files_goes_only_in_order(app):
    suite_legacy.replace_legacy(app['root'], g4.build_index(app['root']), {DB: cell(_sample_db(), 0, '7')}, kind='legacy', note='By hand')
    logo(app, 1, RED)
    assert restore(app, 1)['text'] == suite_restore.MSG_UNKNOWN
    restore(app, 0)
    restore(app, 0)
    assert fake_mods.tree_hashes(app['root']) == app['stock']


def test_utah_colours_taken_out_stay_out(app, monkeypatch):
    suite, setup = app['ctl'].parts['suite'], app['ctl'].parts['setup']
    monkeypatch.setattr(suite_restore, 'files_of', lambda e, real=suite_restore.files_of: (DB,) if e['kind'] == 'utah-colours' else real(e))
    suite_legacy.replace_legacy(app['root'], g4.build_index(app['root']), {DB: cell(_sample_db(), 0, '7')}, kind='utah-colours',
                                note='Utah Mammoth team colours')
    setup._set_setup(utah_colours={'applied': True, 'root': app['root'], 'roots': [{'root': app['root']}]})
    suite._refresh_after_write()
    write_number(app, 1, '8')
    assert labels(app)[1] == 'Utah team colours'
    restore(app, 1)
    assert (number(app, 0), number(app, 1)) == ('1', '8')
    kept = app['ctl'].prefs['setup']
    assert not kept.get('utah_colours') and 'utah_restored' not in kept


def test_a_database_opened_before_a_restore_is_not_written_over_it(app):
    write_number(app, 0, '7')
    old = database(app)
    write_number(app, 1, '8')
    restore(app, 0)
    write_number(app, 1, '9')
    with pytest.raises(suite_restore.SuiteError) as err:
        suite_t3db.save_game_db(app['root'], g4.build_index(app['root']), cell(old, 0, '3'), old)
    assert str(err.value) == suite_t3db.MSG_DB_MOVED and number(app, 1) == '9'


def test_the_tuning_is_one_line_with_its_own_restore(app, monkeypatch):
    ctl, part = app['ctl'], app['ctl'].parts['changes']
    build = type('B', (), {'id': 'hajdeo-vram', 'user_dir': str(app['tmp'] / 'user'), 'name': 'x', 'root': app['root']})()
    file = pathlib.Path(build.user_dir, 'patches', 'nhl24.overtime.xml')
    file.parent.mkdir(parents=True)
    monkeypatch.setattr(type(ctl.builds), 'current', property(lambda self: build))
    assert changes(app) == []
    file.write_text('<Patch/>')
    other = file.with_name('own.xml')
    other.write_text('mine')
    (row,) = changes(app)
    assert row['id'] == 'tuner' and row['can']
    with monkeypatch.context() as m:
        m.setattr(procs, 'game_running', lambda *a: True)
        ask_answer(ctl, app['api'], app['api'].suite_change_restore('tuner')['asked'], 'go')
        assert file.exists() and 'Close NHL 24' in changes(app)[0]['problem']
    ask_answer(ctl, app['api'], app['api'].suite_change_restore('tuner')['asked'], 'go')
    assert not file.exists() and other.exists() and changes(app) == []
    assert part.ctl.status['tone'] == 'good'


def apply_utah(a):
    """The Utah colours as Setup writes them, with a made-up change of one number."""
    setup, old = a['ctl'].parts['setup'], database(a)
    suite_legacy.replace_legacy(a['root'], g4.build_index(a['root']), {DB: cell(old, 0, '7')}, kind='utah-colours', note='Utah Mammoth team colours')
    setup._set_setup(utah_colours={'applied': True, 'root': a['root'], 'roots': [{'root': a['root']}]}, utah_restored=None)
    a['ctl'].parts['suite']._refresh_after_write()


@pytest.fixture
def utah(app, monkeypatch):
    monkeypatch.setattr(suite_restore, 'files_of', lambda e, real=suite_restore.files_of: (DB,) if e['kind'] == 'utah-colours' else real(e))
    return app


def test_restore_stock_utah_files_after_the_colours_were_taken_out_alone_once(utah):
    setup = utah['ctl'].parts['setup']
    apply_utah(utah)
    logo(utah, 1, RED)
    restore(utah, 1)
    apply_utah(utah)
    run(utah['ctl'], setup._run_utah_restore)
    assert number(utah, 0) == '1' and 'in the way' not in utah['ctl'].status['text'], utah['ctl'].status
    assert not utah['ctl'].prefs['setup'].get('utah_colours') and labels(utah) == ['Center ice logo: ' + suite_keep.suite_centerice.slot_label(1)]
    apply_utah(utah)
    write_number(utah, 1, '8')                                  # now one is really in the way
    run(utah['ctl'], setup._run_utah_restore)
    assert number(utah, 0) == '7' and 'in the way' in utah['ctl'].status['text'] and utah['ctl'].prefs['setup']['utah_colours']


def test_a_package_over_colours_that_were_taken_out_already(utah):
    apply_utah(utah)
    logo(utah, 1, RED)
    restore(utah, 1)
    entries = suite_keep.live(utah['root'])['entries']
    assert mods_own.names(entries) == ['a centre ice logo']
    install(utah)
    kept = utah['ctl'].prefs['setup']
    assert not kept.get('utah_off') and 'utah_restored' not in kept


def test_a_package_when_nothing_of_the_edits_is_in_the_game(utah):
    """Their bytes are still in the files, so they still come off first."""
    logo(utah, 1, RED)
    logo(utah, 1, GREEN)
    restore(utah, 0)
    logo(utah, 22, GREEN)
    restore(utah, 1)
    restore(utah, 0)
    entries = suite_keep.live(utah['root'])['entries']
    assert entries and changes(utah) == [] and mods_own.names(entries)
    install(utah)
    assert utah['ctl'].parts['mods'].state['status'] == 'installed'
    do_revert(utah)
    assert fake_mods.tree_hashes(utah['root']) == utah['stock'] and shown(utah)['items'] == []


@pytest.mark.parametrize('order', [(0, 0), (1, 0)])
def test_a_mod_list_applied_again_with_one_more_picture(app, order):
    """The second write finds the first picture in the game already: it is only the first one's."""
    pictures(app, pic=GREEN)
    pictures(app, pic=GREEN, ice22=RED)
    assert suite_keep.recipe_of(suite_keep.live(app['root'])['entries'][1])['same'] == [PIC]
    assert [(r['can'], r['note']) for r in changes(app)] == [(True, ''), (True, '')]
    logo(app, 1, BLUE)
    first, second = ({PIC: GREEN, 22: STOCK}, {PIC: STOCK, 22: RED})[order[0]], {PIC: STOCK, 22: STOCK}
    for n, want in zip(order, (first, second)):
        assert restore(app, 1 + n)['tone'] == 'good', app['ctl'].status
        assert {k: colour_of(app, k) for k in want} == want and colour_of(app, 1) == BLUE
    assert len(changes(app)) == 1


def test_a_picture_restored_out_of_two_lists_leaves_no_row_behind(app):
    pictures(app, pic=GREEN)
    pictures(app, pic=GREEN, ice22=RED)
    app['ctl'].parts['changes'].run_restore('x', slot=ICE(22))
    settle(app['ctl'])
    assert labels(app) == ['Picture: Things pic'] and changes(app)[0]['can']
    restore(app)
    assert colour_of(app, PIC) == STOCK and changes(app) == []


def test_two_lists_written_before_the_recipe_told_them_apart(app, monkeypatch):
    monkeypatch.setattr(suite_keep, 'note_same', lambda *a: None)
    pictures(app, pic=GREEN)
    pictures(app, pic=GREEN, ice22=RED)
    logo(app, 1, BLUE)
    assert restore(app, 1)['tone'] == 'good' and colour_of(app, PIC) == GREEN and len(changes(app)) == 2
    assert restore(app, 1)['tone'] == 'good' and colour_of(app, PIC) == STOCK and len(changes(app)) == 1


def test_a_bundle_copy_that_starts_before_its_part():
    """plan_chunks writes such a copy as everything up to the end of the chunk, so Restore takes it as that."""
    whole = b''.join(n.to_bytes(2, 'big') for n in range(2048))
    assert suite_restore._whole([((0, 0, None), whole), ((0, 8, (3000, 1000)), whole[2048:])]) == whole
    assert suite_restore._whole([((0, 0, None), whole), ((0, 8, (3000, 1000)), whole[3000:4000])]) == whole
    for wrong in (whole[2000:4048], whole[:2048]):
        with pytest.raises(suite_restore.SuiteError) as err:
            suite_restore._whole([((0, 0, None), whole), ((0, 8, (3000, 1000)), wrong)])
        assert err.value.code == 'copies'


def test_the_scorebug_page_after_its_scorebug_is_taken_out(app):
    def says():
        return view(app['ctl'], 'suite_scorebug')['in_game']['state']
    scorebug(app, x='120')
    assert says() == 'custom'
    logo(app, 1, RED)
    restore(app, 0)
    assert says() == 'custom'
    logo(app, 1, RED)
    restore(app, 1)
    assert says() == 'unknown' and bug_of(app)['state'] == 'stock'
    scorebug(app, x='130')
    run(app['ctl'], app['ctl'].parts['suite']._run_mods_undo)
    assert says() == 'unknown'


def test_an_index_is_not_followed_past_another_programs_change(app):
    """Another program writes a .toc file while the edit is planned: the edit goes on, but the index in memory is not right."""
    root = app['root']
    index = g4.build_index(root)
    other = next(p for r, p in g4.list_tocs(root) if 'game-UPDATE' not in r)
    src = app['tmp'] / 'x.png'
    src.write_bytes(suite_image.write_png(tp.SIZE, tp.SIZE, picture(RED)['rgba']))

    def planner(ctx):
        data = bytearray(pathlib.Path(other).read_bytes())
        last = g4.TocFile.load(bytes(data)).entries()[-1]
        data[last['loc_pos'] + 8:last['loc_pos'] + 12] = (last['size'] - 1).to_bytes(4, 'big')
        pathlib.Path(other).write_bytes(data)
        return suite_texture.plan_textures(root, ctx['index'], [(ICE(1), {'source': str(src)})])
    done = suite_engine.write_transaction(root, paths.app_path(paths.BACKUPS, 'suite'), 'textures', 'x', planner,
                                          known_index=lambda r: (index, g4.index_key(r)), follow=True)
    assert done['changed'] and done['index'] is None and 'index_key' not in done
