"""Cases an independent review of the Mods tab found: other folders' unfinished changes, packages that delete or replace
game files, and what the messages say when something stops half way."""
import os
import pathlib
import shutil
import time
import zlib

import pytest

import fake_mods
import fake_modscan as fm
from overtime_roster.app import mods_ctl, mods_engine, mods_own, mods_part, mods_pkg, paths, suite_engine, suite_legacy, suite_gen4b as g4
from overtime_roster.app.mods_pkg import ModsError
from overtime_roster.app.suite_common import SuiteError
from jobwait import settle
from test_mods_scan import (app, ask_answer, do_check, do_import, do_revert, install, loose, own_edit, run,  # noqa: F401
                            scan_of, table_bytes, view)
from test_mods_scan_odd import custom, locked, only_text

TOC2 = 'game\\Data\\Gen4b\\extra.toc'


def suite_dir():
    return paths.app_path(paths.BACKUPS, 'suite')


def killed_change(folder, kind='texture'):
    snap = suite_engine.snapshot(str(folder), suite_dir(), kind, 'killed')
    cas, toc = folder.joinpath(*fm.CAS.split('\\')), folder.joinpath(*fm.TOC.split('\\'))
    n = cas.stat().st_size
    cas.write_bytes(cas.read_bytes() + b'half'); toc.write_bytes(toc.read_bytes()[:-1] + b'x')
    suite_engine._write_journal(snap['dir'], {'schema': 1, 'when': snap['when'], 'toc_written': [fm.TOC],
                                              'appends': {fm.CAS: {'before': n, 'after': n + 4}}})


def remake(game, tmp, change):
    """The same package with its entries changed."""
    pkg = mods_pkg.read_package(str(game['p']))
    raw = game['p'].read_bytes(); files = []
    for e in pkg['entries']:
        stock = pathlib.Path(game['root'], *e['path'].split('\\')).read_bytes()
        mod = bytearray(stock[:e['mod_size']].ljust(e['mod_size'], b'\0')); p = 0
        data = zlib.decompress(raw[e['blob_offset']:e['blob_offset'] + e['blob_length']], -15)
        for o, l in e['ranges']: mod[o:o + l] = data[p:p + l]; p += l
        files.append({'path': e['path'], 'action': e['action'], 'stock_bytes': stock, 'mod_bytes': bytes(mod), 'ranges': [list(r) for r in e['ranges']]})
    files = change(files)
    return {**game, 'p': pathlib.Path(fake_mods.make_package(tmp / 'odd.cimspkg', files, name='Odd', version='1'))}


def put(which):
    def f(files):
        for x in files:
            if x['path'] == which: x.update(action='put', ranges=[[0, len(x['mod_bytes'])]])
        return files
    return f


def with_second(tmp, second_action, mod=None):
    """A second table lists THING-like data; the package deletes/changes that table or its CAS."""
    game = fm.make(tmp)
    data = fm.fg.stored_blocks(b'second' * 50)
    guid = '000000dd-1111-2222-3333-444444444444'
    toc = fm.fg.toc_bytes([], [{'guid': guid, 'loc': {'patch': 0, 'catalog': 1, 'cas': 5, 'offset': 0, 'size': len(data)}}])
    cas_rel = fm.CAS.replace('cas_00', 'cas_05')
    for rel, d in ((TOC2, toc), (cas_rel, data)):
        pathlib.Path(game['root'], *rel.split('\\')).write_bytes(d)
    f = {'toc': {'path': TOC2, 'action': 'delete', 'stock_bytes': toc},
         'cas': {'path': cas_rel, 'action': 'delete', 'stock_bytes': data},
         'cut': {'path': cas_rel, 'action': 'patch', 'stock_bytes': data, 'mod_bytes': data[:20], 'ranges': [[0, 20]]},
         'putcas': {'path': cas_rel, 'action': 'put', 'mod_bytes': b'Z' * len(data)}}[second_action]
    return remake(game, tmp, lambda files: files + [f]), guid, data


def test_another_folders_unfinished_change_is_left_alone(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    own_edit(root, b'logo' * 50)
    other = app['tmp'] / 'other'
    shutil.copytree(root, other)
    killed_change(other)
    half = fake_mods.tree_hashes(other)
    do_import(app)
    do_check(app)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    assert view(ctl)['item']['status'] == 'installed', view(ctl)['message']
    own_edit(root, b'on top' * 20)
    do_revert(app)
    assert loose(root) == fm.content()[fm.TEXT], view(ctl)['message']
    assert fake_mods.tree_hashes(other) == half
    assert any(b['orphan'] for b in suite_engine.find_backups(str(other), suite_dir())['entries'])


def test_revert_same_folder_orphan_nothing_written(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    stock = fake_mods.tree_hashes(root / 'game')
    do_import(app); do_check(app)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    own_edit(root, b'on top' * 20)
    suite_engine.snapshot(str(root), suite_dir(), 'texture', 'crashed before writing')
    for i in range(2):
        do_revert(app)
        if fake_mods.tree_hashes(root / 'game') == stock: break
    assert i == 0


def test_orphan_same_root(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    own_edit(root, b'logo' * 50)
    suite_engine.snapshot(str(root), suite_dir(), 'texture', 'crashed before writing')
    do_import(app); do_check(app)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    assert view(ctl)['item']['status'] == 'installed'


def test_all_ticked_without_team_art(tmp_path, app, monkeypatch):
    ctl, api = app['ctl'], app['api']
    game = custom(app['tmp'] / 'x', only_text())
    fake_mods.set_stock(app['root'], str(game['p']))
    do_import(app, game['p']); run(ctl, api.mods_scan)
    do_check(app)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    s = view(ctl); assert s['item']['status'] == 'installed', s['message']
    assert not mods_engine.sets_teams(str(app['root']))


@pytest.mark.parametrize('how', ['cancel', 'fail'])
def test_revert_message_after_edits_off(app, monkeypatch, how):
    ctl, api, root = app['ctl'], app['api'], app['root']
    do_import(app); do_check(app)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    own_edit(root, b'on top' * 20)
    real = mods_engine.revert
    def rev(*a, **k):
        if how == 'cancel': k['cancelled'] = lambda: True
        else: k['game_problem'] = lambda: 'NHL 24 is running.'
        return real(*a, **k)
    monkeypatch.setattr(mods_engine, 'revert', rev)
    do_revert(app)
    assert loose(root) == b'on top' * 20 or 'taken off' in view(ctl)['message']


def test_take_off_fails_half_way(app, monkeypatch):
    ctl, api, root = app['ctl'], app['api'], app['root']
    own_edit(root, b'logo' * 50)
    own_edit(root, b'utah' * 30, 'utah-colours', 'Utah')
    ctl.remember(setup={'utah_colours': {'applied': True, 'root': str(root)}})
    do_import(app); do_check(app)
    real, n = suite_engine.undo_last, []
    def undo(*a, **k):
        n.append(1)
        if len(n) == 2: raise SuiteError('NHL 24 is running.', 'process')
        return real(*a, **k)
    monkeypatch.setattr(suite_engine, 'undo_last', undo)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    assert 'utah_colours' not in ctl.prefs['setup']


def test_check_hint_with_interrupted_own_change(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    stock = fake_mods.tree_hashes(root / 'game')
    killed_change(root)
    do_import(app); do_check(app)
    hint = ctl.status['text']
    suite_engine.undo_last(str(root), suite_dir(), processes=lambda: [])
    assert mods_ctl.HINT_UNFINISHED in hint


@pytest.mark.parametrize('which', [fm.TOC, fm.CAS])
def test_put(tmp_path, which):
    game = remake(fm.make(tmp_path), tmp_path, put(which))
    before = fake_mods.tree_hashes(game['root'])
    package, scan = scan_of(game, tmp_path)
    if 'rosters' in locked(scan): return
    try: state = install(game, tmp_path, scan, package, {'text'} | locked(scan))
    except ModsError as e:
        assert fake_mods.tree_hashes(game['root']) == before
        raise
    assert suite_legacy.read_legacy(str(game['root']), {}, fm.DB) == game['stock'][fm.DB]
    assert table_bytes(game['root'], fm.PORTRAIT) == game['stock'][fm.PORTRAIT]
    mods_engine.revert(str(game['root']), state, state['dir'], game_problem=lambda: '')
    assert fake_mods.tree_hashes(game['root']) == before


@pytest.mark.parametrize('how', ['toc', 'cas', 'cut', 'putcas'])
def test_deleted_or_cut(tmp_path, how):
    game, guid, data = with_second(tmp_path, how)
    before = fake_mods.tree_hashes(game['root'])
    package, scan = scan_of(game, tmp_path)
    try: install(game, tmp_path, scan, package, {'text'} | locked(scan))
    except ModsError:
        assert fake_mods.tree_hashes(game['root']) == before
        return
    if 'other' in locked(scan): return
    toc = pathlib.Path(game['root'], *TOC2.split('\\'))
    assert toc.exists(), 'the table is gone though nothing says so'
    e = g4.TocFile.load(toc.read_bytes()).find(guid)
    cas = pathlib.Path(game['root'], *g4.cas_rel(str(game['root']), e['patch'], e['catalog'], e['cas']).split('\\'))
    assert cas.exists() and cas.read_bytes()[e['offset']:e['offset'] + e['size']] == data


def test_two_indexes(tmp_path, monkeypatch):
    I2, T2 = '000000f0-1111-2222-3333-444444444444', '000000f1-1111-2222-3333-444444444444'
    omake = fm.Build.make
    def mk(self, parts, meta=b'meta'):
        rt = fm.fg.toc_bytes
        t = b'M' * 60 if parts[fm.TEXT] != fm.content()[fm.TEXT] else b'S' * 60
        def tb(b, c):
            c.append({'guid': T2, 'loc': self.put(fm.fg.stored_blocks(t))})
            raw = fm._index_raw([fm._record(fm.TEXT, T2, 0, 60)]) + suite_legacy.marker_bytes(T2, 60)
            c.append({'guid': I2, 'loc': self.put(fm.fg.stored_blocks(raw))})
            return rt(b, c)
        fm.fg.toc_bytes = tb
        try: return omake(self, parts, meta)
        finally: fm.fg.toc_bytes = rt
    monkeypatch.setattr(fm.Build, 'make', mk)
    game = fm.make(tmp_path)
    def second():
        toc = g4.TocFile.load(pathlib.Path(game['root'], *fm.TOC.split('\\')).read_bytes()); e = toc.find(T2)
        return g4.ChunkBlocks.decode_or_raw(g4._read_cas_strict(str(game['root']), fm.CAS, e['offset'], e['size']))
    was = second()
    package, scan = scan_of(game, tmp_path)
    install(game, tmp_path, scan, package, {'portraits'} | locked(scan))
    assert 'text' in locked(scan) or second() == was


def test_layout_toc(tmp_path):
    game = fm.make(tmp_path)
    rel = 'game\\Data\\layout.toc'
    old = b'\x00\xd1\xce\x01' + bytes(g4.TOC_HEADER - 4) + b'superBundles old'; new = old[:-3] + b'new'
    pathlib.Path(game['root'], *rel.split('\\')).write_bytes(old)
    game = remake(game, tmp_path, lambda f: f + [{'path': rel, 'stock_bytes': old, 'mod_bytes': new, 'ranges': [[0, len(new)]]}])
    package, scan = scan_of(game, tmp_path)
    install(game, tmp_path, scan, package, {'portraits'} | locked(scan))
    assert 'other' in locked(scan) or pathlib.Path(game['root'], *rel.split('\\')).read_bytes() == old


def test_a_new_loose_file_locks_its_type(tmp_path, monkeypatch):
    new = 'db/new_rosters.db'; G = '000000ee-1111-2222-3333-444444444444'
    real = fm._index_raw
    def idx(records):
        return real(records + ([fm._record(new, G, 0, 4)] if flag[0] else []))
    flag = [False]
    monkeypatch.setattr(fm, '_index_raw', idx)
    omake = fm.Build.make
    def mk(self, parts, meta=b'meta'):
        flag[0] = fm.NEW_JERSEY in parts
        rt = fm.fg.toc_bytes
        def tb(b, c):
            if flag[0]: c.append({'guid': G, 'loc': self.put(fm.fg.stored_blocks(b'newf'))})
            return rt(b, c)
        fm.fg.toc_bytes = tb
        try: return omake(self, parts, meta)
        finally: fm.fg.toc_bytes = rt
    monkeypatch.setattr(fm.Build, 'make', mk)
    game = fm.make(tmp_path)
    package, scan = scan_of(game, tmp_path)
    assert scan['legacy'][new]['type'] in locked(scan)


def test_kill_everywhere(tmp_path, monkeypatch):
    """Stop at every flush/replace/state write of an install by type; revert from the backup alone."""
    game = fm.make(tmp_path); root = game['root']; before = fake_mods.tree_hashes(root)
    package, scan = scan_of(game, tmp_path)
    class Killed(BaseException): pass
    real_r, real_f = os.replace, mods_part.durable.flush
    for kill in (True, False):
        n = 0
        while True:
            n += 1; left = [n]
            def tick(real):
                def f(*a, **k):
                    left[0] -= 1
                    if left[0] == 0: raise (Killed() if kill else OSError(28, 'No space left on device'))
                    return real(*a, **k)
                return f
            with monkeypatch.context() as m:
                m.setattr(os, 'replace', tick(real_r)); m.setattr(mods_part.durable, 'flush', tick(real_f))
                if kill: m.setattr(mods_engine, '_rollback', lambda *a: ['killed'])
                try: install(game, tmp_path, scan, package, {'portraits'}); done = True
                except (ModsError, Killed): done = False
            states = mods_engine.find_states(str(root), str(tmp_path / 'backups'))
            assert not states['problems'], (kill, n, states['problems'])
            for s in states['states']: mods_engine.revert(str(root), s, s['dir'], game_problem=lambda: '')
            assert fake_mods.tree_hashes(root) == before, (kill, n)
            if done: break


def test_low_disk_takes_edits_off_first(app, monkeypatch):
    ctl, api, root = app['ctl'], app['api'], app['root']
    own_edit(root, b'logo' * 50)
    do_import(app); do_check(app)
    monkeypatch.setattr(shutil, 'disk_usage', lambda p: type('U', (), {'free': 1000, 'total': 1000, 'used': 0}))
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    assert loose(root) == b'logo' * 50


def test_cancel_text(app, monkeypatch):
    ctl, api, root = app['ctl'], app['api'], app['root']
    own_edit(root, b'logo' * 50)
    do_import(app); do_check(app)
    real = mods_engine.apply
    monkeypatch.setattr(mods_engine, 'apply', lambda *a, **k: real(*a, **{**k, 'cancelled': lambda: True}))
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    assert 'Nothing was changed' not in view(ctl)['message']


def test_hilals_only_is_told_that_the_colours_are_off(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    own_edit(root, b'utah' * 30, 'utah-colours', 'Utah')
    ctl.remember(setup={'utah_colours': {'applied': True, 'root': str(root)}})
    do_import(app)
    do_check(app)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    do_revert(app)
    assert mods_ctl.MSG_COLOURS_OFF.strip() in ctl.status['text']
    assert 'utah_off' not in ctl.prefs['setup']


def test_a_file_in_use_is_named_as_the_reason(app, monkeypatch):
    ctl, api = app['ctl'], app['api']
    do_import(app)
    do_check(app)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    with monkeypatch.context() as m:
        m.setattr(mods_engine, '_restore_entry', lambda *a, **k: (_ for _ in ()).throw(PermissionError(13, 'in use')))
        do_revert(app)
        assert 'Another program has game files open' in view(ctl)['message']
    do_revert(app)
    assert view(ctl)['item']['status'] == 'stock', view(ctl)['message']


def go(app):
    ask_answer(app['ctl'], app['api'], app['api'].mods_apply()['asked'], 'install')
    return view(app['ctl'])


def fresh(root, frm):
    shutil.rmtree(root / 'game')
    shutil.copytree(frm, root / 'game')


def test_fresh_copy_after_unfinished_change_install(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    shutil.copytree(root / 'game', app['tmp'] / 'fresh')
    own_edit(root, b'logo' * 50); killed_change(root)
    fresh(root, app['tmp'] / 'fresh')
    do_import(app); do_check(app)
    s = go(app)
    assert s['item']['status'] == 'installed'


def test_fresh_copy_after_unfinished_change_revert(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    shutil.copytree(root / 'game', app['tmp'] / 'fresh'); stock = fake_mods.tree_hashes(root / 'game')
    do_import(app); do_check(app); assert go(app)['item']['status'] == 'installed'
    killed_change(root)
    fresh(root, app['tmp'] / 'fresh')
    do_revert(app); s = view(ctl)
    assert s['item']['status'] == 'stock'


@pytest.mark.parametrize('edit', [False, True])
def test_half_written_change_on_top_then_revert(app, edit):
    ctl, api, root = app['ctl'], app['api'], app['root']
    stock = fake_mods.tree_hashes(root / 'game')
    do_import(app); do_check(app); go(app)
    if edit: own_edit(root, b'on top' * 20)
    killed_change(root); do_revert(app)
    assert fake_mods.tree_hashes(root / 'game') == stock, view(ctl)['message']


def test_damaged_orphan(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    other = app['tmp'] / 'other'; shutil.copytree(root, other)
    snap = suite_engine.snapshot(str(other), suite_dir(), 'texture', 'x')
    (pathlib.Path(snap['dir']) / 'snapshot.json').write_bytes(b'\0' * 50)
    do_import(app); do_check(app); s = go(app)
    assert s['item']['status'] == 'installed'


def test_scan_message_with_unfinished(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    killed_change(root); do_import(app); run(ctl, api.mods_scan)
    assert view(ctl)['message'] == mods_ctl.HINT_UNFINISHED


@pytest.mark.parametrize('name', [fm.DB, fm.TEXT])
@pytest.mark.parametrize('I2', ['00000000-1111-2222-3333-444444444444', 'f0000000-1111-2222-3333-444444444444'])
def test_extra_index_chunk_every_copy(tmp_path, monkeypatch, name, I2):
    T2 = '000000f1-1111-2222-3333-444444444444'
    omake = fm.Build.make
    def mk(self, parts, meta=b'meta'):
        rt = fm.fg.toc_bytes
        def tb(b, c):
            if fm.NEW_JERSEY in parts:
                d = parts[name] + b'!!'
                raw = fm._index_raw([fm._record(name, T2, 0, len(d))]) + suite_legacy.marker_bytes(T2, len(d))
                add = [{'guid': I2, 'loc': self.put(fm.fg.stored_blocks(raw))}, {'guid': T2, 'loc': self.put(fm.fg.stored_blocks(d))}]
                c[:] = add + c if I2[0] == '0' else c + add
            return rt(b, c)
        fm.fg.toc_bytes = tb
        try: return omake(self, parts, meta)
        finally: fm.fg.toc_bytes = rt
    monkeypatch.setattr(fm.Build, 'make', mk)
    game = fm.make(tmp_path)
    package, scan = scan_of(game, tmp_path)
    root = str(game['root'])
    install(game, tmp_path, scan, package, {'sound'} | locked(scan))
    toc = g4.TocFile.load(game['root'].joinpath(*fm.TOC.split('\\')).read_bytes()); out = []
    for c in suite_legacy.legacy_index_chunks(root, [name]):
        r = next(r for r in c['records'] if r['name'] == name); e = toc.find(r['guid'])
        raw = g4.ChunkBlocks.decode_or_raw(g4._read_cas_strict(root, g4.cas_rel(root, e['patch'], e['catalog'], e['cas']), e['offset'], e['size']))
        out.append((c['chunk_guid'][:8], raw[r['raw_offset']:r['raw_offset'] + r['raw_size']] == game['stock'][name]))
    assert locked(scan) or all(ok for _g, ok in out)


def test_install_on_fresh_copy(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    shutil.copytree(root / 'game', app['tmp'] / 'fresh')
    own_edit(root, b'logo' * 50)
    suite_engine.snapshot(str(root), suite_dir(), 'texture', 'killed')
    shutil.rmtree(root / 'game'); shutil.copytree(app['tmp'] / 'fresh', root / 'game')
    do_import(app); do_check(app)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    assert view(ctl)['item']['status'] == 'installed', view(ctl)['message']


@pytest.mark.parametrize('first,later', [(b'long logo' * 200, b'utah' * 30), (b'logo' * 5, b'long utah' * 200)], ids=['shorter', 'longer'])
def test_fresh_copy_then_a_new_own_edit(app, first, later):
    """killed change, fresh folders copied in, Utah colours go on again by themselves, then a package"""
    ctl, api, root = app['ctl'], app['api'], app['root']
    shutil.copytree(root / 'game', app['tmp'] / 'fresh')
    own_edit(root, first); killed_change(root)
    shutil.rmtree(root / 'game'); shutil.copytree(app['tmp'] / 'fresh', root / 'game')
    own_edit(root, later, 'utah-colours', 'Utah')
    do_import(app); do_check(app)
    s = go(app)
    assert s['item']['status'] == 'installed', s['message']
    assert not mods_own.interrupted(str(root))              # the old record is void: Undo last cannot replay it
    do_revert(app)
    assert loose(root) == fm.content()[fm.TEXT], view(ctl)['message']


@pytest.mark.parametrize('when', ['install', 'revert'])
def test_damaged_record_and_an_own_edit(app, when):
    ctl, api, root = app['ctl'], app['api'], app['root']
    other = app['tmp'] / 'other'; shutil.copytree(root, other)
    do_import(app)
    if when == 'revert':
        do_check(app)
        go(app)
    snap = suite_engine.snapshot(str(other), suite_dir(), 'texture', 'x')
    (pathlib.Path(snap['dir']) / 'snapshot.json').write_bytes(b'\0' * 50)
    own_edit(root, b'utah' * 30, 'utah-colours', 'Utah')
    if when == 'install':
        do_check(app)
        s, want = go(app), 'installed'
    else:
        do_revert(app)
        s, want = view(ctl), 'stock'
    assert s['item']['status'] == want, s['message']


def test_many_new_chunks_do_not_lock_everything(tmp_path, monkeypatch):
    omake = fm.Build.make
    def mk(self, parts, meta=b'meta'):
        rt = fm.fg.toc_bytes
        def tb(b, c):
            if fm.NEW_JERSEY in parts:
                c[:0] = [{'guid': f'{i:08x}-9999-2222-3333-444444444444', 'loc': self.put(fm.fg.stored_blocks(bytes([i]) * 900))} for i in range(1, 12)]
            return rt(b, c)
        fm.fg.toc_bytes = tb
        try: return omake(self, parts, meta)
        finally: fm.fg.toc_bytes = rt
    monkeypatch.setattr(fm.Build, 'make', mk)
    game = fm.make(tmp_path)
    toc = g4.TocFile.load(game['root'].joinpath(*fm.TOC.split('\\')).read_bytes())
    monkeypatch.setattr(suite_legacy, 'MAX_STORED_READ', sum(e['size'] for e in toc.entries()) + 3000)
    _p, scan = scan_of(game, tmp_path)
    assert locked(scan) <= {'other'}                        # too many to look into: said there, nothing else is held


TOC2 = 'game\\Data\\Gen4b\\extra.toc'                        # a table the package does not touch


def second_table(root):
    toc = fm.fg.toc_bytes([], [{'guid': '000000dd-1111-2222-3333-444444444444',
                                'loc': {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': 40}}])
    path = root.joinpath(*TOC2.split('\\'))
    path.write_bytes(toc)
    return path, toc


def half_on_second(root, path):
    """A Suite change stopped after it rewrote the table the package does not touch."""
    snap = suite_engine.snapshot(str(root), suite_dir(), 'texture', 'killed')
    path.write_bytes(path.read_bytes()[:-1] + b'x')
    suite_engine._write_journal(snap['dir'], {'schema': 1, 'when': snap['when'], 'toc_written': [TOC2], 'appends': {}})


@pytest.mark.parametrize('when', ['install', 'revert'])
def test_an_unfinished_change_under_a_later_edit_is_repaired(app, when):
    root = app['root']
    path, toc = second_table(root)
    do_import(app)
    if when == 'revert':
        do_check(app)
        go(app)
    half_on_second(root, path)
    own_edit(root, b'utah' * 30, 'utah-colours', 'Utah')
    if when == 'install':
        do_check(app)
        go(app)
    else:
        do_revert(app)
    assert view(app['ctl'])['item']['status'] == ('installed' if when == 'install' else 'stock')
    assert path.read_bytes() == toc


def test_a_repair_of_another_file_is_never_thrown_away(app, monkeypatch):
    """0.1.31 installed over a half-finished change: Revert leaves it to Undo last, which can still repair it."""
    root = app['root']
    path, toc = second_table(root)
    half_on_second(root, path)
    do_import(app)
    do_check(app)
    with monkeypatch.context() as m:
        m.setattr(mods_own, 'interrupted', lambda *a: False)
        m.setattr(mods_own, 'half_done', lambda *a: False)
        go(app)
    do_revert(app)
    assert view(app['ctl'])['item']['status'] == 'stock'
    assert mods_own.interrupted(str(root)) and path.read_bytes() != toc
    suite_engine.undo_last(str(root), suite_dir(), processes=lambda: [])
    assert path.read_bytes() == toc


def test_a_kept_record_is_never_replayed_over_an_installed_package(app):
    """A change to two tables, one outside the package, stopped half way; fresh folders; an install; then Undo last."""
    root = app['root']
    path, _toc = second_table(root)
    shutil.copytree(root / 'game', app['tmp'] / 'fresh')
    stock = fake_mods.tree_hashes(root / 'game')
    own_edit(root, b'logo' * 5)
    snap = suite_engine.snapshot(str(root), suite_dir(), 'texture', 'killed')
    for table in (root.joinpath(*fm.TOC.split('\\')), path):
        table.write_bytes(table.read_bytes()[:-1] + b'x')
    suite_engine._write_journal(snap['dir'], {'schema': 1, 'when': snap['when'], 'toc_written': [fm.TOC, TOC2], 'appends': {}})
    shutil.rmtree(root / 'game')
    shutil.copytree(app['tmp'] / 'fresh', root / 'game')
    do_import(app)
    do_check(app)
    s = go(app)
    assert s['item']['status'] == 'installed', s['message']
    installed = fake_mods.tree_hashes(root / 'game')
    with pytest.raises(suite_engine.SuiteError, match='on the Mods tab first'):
        suite_engine.undo_last(str(root), suite_dir(), processes=lambda: [])
    assert fake_mods.tree_hashes(root / 'game') == installed
    do_revert(app)
    assert fake_mods.tree_hashes(root / 'game') == stock


def test_install_asks_for_the_repair_of_a_change_outside_the_package(app):
    ctl, root = app['ctl'], app['root']
    path, toc = second_table(root)
    half_on_second(root, path)
    do_import(app)
    do_check(app)
    assert 'asked' not in app['api'].mods_apply()
    assert 'press Undo last' in ctl.status['text']
    suite_engine.undo_last(str(root), suite_dir(), processes=lambda: [])
    assert path.read_bytes() == toc
    do_check(app)
    assert go(app)['item']['status'] == 'installed'


G2, CAS9 = '000000dd-1111-2222-3333-444444444444', fm.CAS.replace('cas_00', 'cas_09')


def edit_outside(root):
    """A finished Suite edit of a picture whose files the package does not touch."""
    data = fm.fg.stored_blocks(b'second' * 50)
    root.joinpath(*CAS9.split('\\')).write_bytes(data)
    root.joinpath(*TOC2.split('\\')).write_bytes(fm.fg.toc_bytes(
        [], [{'guid': G2, 'loc': {'patch': 0, 'catalog': 1, 'cas': 9, 'offset': 0, 'size': len(data)}}]))
    done = g4.replace_chunks(str(root), g4.build_index(str(root)), [(G2, b'mypic!' * 50)], backups_dir=suite_dir(), oodle=None,
                             kind='texture', note='my picture', processes=lambda: [])
    assert done['changed']


@pytest.mark.parametrize('top', [False, True], ids=['', 'edit-on-top'])
def test_suite_never_restores_older_files_over_an_installed_package(app, top):
    """The edit stays on during the install. Restore stock would cut the package to pieces, and Revert would refuse."""
    ctl, api, root = app['ctl'], app['api'], app['root']
    game = custom(app['tmp'] / 'x', only_text(), over=[fm.THING])            # it writes inside an original .cas
    fake_mods.set_stock(root, str(game['p']))
    edit_outside(root)
    edited = fake_mods.tree_hashes(root / 'game')
    do_import(app, game['p'])
    do_check(app)
    assert go(app)['item']['status'] == 'installed'
    if top:
        own_edit(root, b'on top' * 20)
    installed = fake_mods.tree_hashes(root / 'game')
    ctl.parts['suite'].shown()
    settle(ctl)
    ask_answer(ctl, api, api.suite_mods_restore_stock()['asked'], 'restore')
    assert 'on the Mods tab first' in ctl.status['text'] or view(ctl, 'question')
    for override in (False, True):
        with pytest.raises(SuiteError):
            suite_engine.restore_stock(str(root), suite_dir(), override=override, processes=lambda: [])
    assert fake_mods.tree_hashes(root / 'game') == installed
    if view(ctl, 'question'):
        api.answer(view(ctl, 'question')['id'], 'cancel')
    do_revert(app)
    assert fake_mods.tree_hashes(root / 'game') == edited


def test_a_record_that_planned_more_is_not_replayed_either(app):
    root = app['root']
    path, _toc = second_table(root)
    shutil.copytree(root / 'game', app['tmp'] / 'fresh')
    n = root.joinpath(*fm.CAS.split('\\')).stat().st_size
    snap = suite_engine.snapshot(str(root), suite_dir(), 'texture', 'killed')
    for table in (root.joinpath(*fm.TOC.split('\\')), path):
        table.write_bytes(table.read_bytes()[:-1] + b'x')
    suite_engine._write_journal(snap['dir'], {'schema': 1, 'when': snap['when'], 'toc_written': [fm.TOC, TOC2],
                                              'appends': {fm.CAS: {'before': n, 'after': n + 5_000_000}}})
    shutil.rmtree(root / 'game')
    shutil.copytree(app['tmp'] / 'fresh', root / 'game')
    do_import(app)
    do_check(app)
    s = go(app)
    assert s['item']['status'] == 'installed', s['message']
    installed = fake_mods.tree_hashes(root / 'game')
    with pytest.raises(SuiteError, match='on the Mods tab first'):
        suite_engine.undo_last(str(root), suite_dir(), processes=lambda: [])
    assert fake_mods.tree_hashes(root / 'game') == installed


def test_a_clock_set_back_after_the_install_blocks_nothing(app, monkeypatch):
    root, real = app['root'], time.time
    stock = fake_mods.tree_hashes(root / 'game')
    do_import(app)
    do_check(app)
    assert go(app)['item']['status'] == 'installed'
    installed = fake_mods.tree_hashes(root / 'game')
    with monkeypatch.context() as m:
        m.setattr(suite_engine.time, 'time', lambda: real() - 3600)
        own_edit(root, b'later' * 20)
    suite_engine.undo_last(str(root), suite_dir(), processes=lambda: [])
    assert fake_mods.tree_hashes(root / 'game') == installed
    do_revert(app)
    assert fake_mods.tree_hashes(root / 'game') == stock


class Killed(BaseException):
    pass


@pytest.mark.parametrize('how', ['killed', 'write error'])
def test_an_edit_that_stopped_between_two_writes_is_cut_back(app, monkeypatch, how):
    """The .cas is then longer than before but shorter than planned."""
    root, real, calls = app['root'], suite_engine.append_cas, []
    stock = fake_mods.tree_hashes(root / 'game')

    def stops(path, data):
        calls.append(1)
        if len(calls) == 2:
            raise Killed() if how == 'killed' else PermissionError('in use')
        return real(path, data)
    with monkeypatch.context() as m:
        m.setattr(suite_engine, 'append_cas', stops)
        with pytest.raises(Killed if how == 'killed' else SuiteError):
            own_edit(root, b'logo' * 50)
    if how == 'killed':
        assert mods_own.half_done(str(root))
        suite_engine.undo_last(str(root), suite_dir(), processes=lambda: [])
    assert fake_mods.tree_hashes(root / 'game') == stock


@pytest.mark.parametrize('newer', ['wrote nothing', 'damaged'])
def test_the_repair_asked_for_is_one_undo_last_can_do(app, newer):
    root = app['root']
    path, _toc = second_table(root)
    half_on_second(root, path)
    time.sleep(.02)
    snap = suite_engine.snapshot(str(root), suite_dir(), 'texture', 'newer')
    if newer == 'damaged':
        pathlib.Path(snap['dir'], 'snapshot.json').write_bytes(b'')
    assert mods_own.half_done(str(root)) == (newer == 'wrote nothing')


def test_restore_waits_while_the_install_record_is_busy(app, monkeypatch):
    root, real = app['root'], open
    edit_outside(root)
    do_import(app)
    do_check(app)
    assert go(app)['item']['status'] == 'installed'
    own_edit(root, b'on top' * 20)
    installed = fake_mods.tree_hashes(root / 'game')

    def busy(path, *a, **k):
        if str(path).endswith('state.json'):
            raise PermissionError(13, 'in use')
        return real(path, *a, **k)
    with monkeypatch.context() as m:
        m.setattr('builtins.open', busy)
        with pytest.raises(SuiteError, match='Try again'):
            suite_engine.restore_stock(str(root), suite_dir(), processes=lambda: [])
    assert fake_mods.tree_hashes(root / 'game') == installed
