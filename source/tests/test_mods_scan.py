"""The package scan, the checklist and the install by type, on a tiny made-up game and package."""
import gzip
import json
import os
import pathlib

import pytest

import fake_mods
import fake_modscan as fm
from overtime_roster.app import mods_engine, mods_part, mods_pkg, mods_scan, suite_gen4b as g4, suite_legacy, suite_t3db
from overtime_roster.app.mods_pkg import ModsError

ALL = {'jerseys', 'portraits', 'text', 'sound', 'rosters', 'other'}


def scan_of(game, tmp_path, **kw):
    package = mods_pkg.read_package(str(game['p']))
    return package, fm.plain_json(mods_scan.scan(str(game['root']), package, str(tmp_path / 'work'), **kw))


def install(game, tmp_path, scan, package, chosen, **kw):
    root, backups = str(game['root']), str(tmp_path / 'backups')
    finish = kw.pop('finish', None) or (
        lambda state, save, data: mods_part.leave_out(root, state, save, data, scan, chosen))
    mods_engine.apply(root, package, mods_pkg.snapshot_model(package), backups, game_problem=lambda: '',
                      skip=mods_part.skipped_files(scan, chosen), finish=finish, **kw)
    return mods_engine.find_states(root, backups)['states'][0]


def table_bytes(root, name):
    """What the chunk table gives for one thing now."""
    toc = g4.TocFile.load((pathlib.Path(root) / fm.TOC.replace('\\', '/')).read_bytes())
    e = toc.find(fm.G[name])
    raw = g4._read_cas_strict(str(root), g4.cas_rel(str(root), e['patch'], e['catalog'], e['cas']), e['offset'], e['size'])
    return g4.ChunkBlocks.decode_or_raw(raw)


def bundle_bytes(root):
    """{(kind, name): stored bytes} of every bundle, each checked against its manifest."""
    index = g4.build_index(str(root))
    out = {}
    for b in index['bundles'].values():
        data = (pathlib.Path(root) / fm.TOC.replace('\\', '/')).read_bytes()
        walk = g4.walk_bundle_record(data, b['record_at'])
        read = [g4.read_location(index, e) for e in walk]
        for kind, name, item, _e, n in mods_scan._items(walk, g4.Manifest.parse(read[0])):
            assert fm.fg.sha1(read[n]) == item['sha1'], name
            out[kind, name] = read[n]
    return out


def test_scan_lists_types_and_changes_nothing(tmp_path):
    game = fm.make(tmp_path)
    before = fake_mods.tree_hashes(game['root'])
    steps = []
    _package, scan = scan_of(game, tmp_path, say=lambda part, share: steps.append((part, share)))
    rows = {t['id']: t for t in scan['types']}
    assert set(rows) == ALL
    assert rows['portraits']['pictures'] == 1 and rows['jerseys']['pictures'] == 2 and rows['jerseys']['new'] == 1
    assert rows['rosters']['files'] == 1 and rows['text']['files'] == 1 and rows['sound']['pieces'] and rows['other']['pieces']
    assert [t for t in rows if not rows[t]['on']] == ['rosters', 'other']
    assert not any(t['locked'] for t in rows.values())
    assert fake_mods.tree_hashes(game['root']) == before
    assert os.listdir(tmp_path / 'work') == []                      # the temporary file is gone
    assert [p for p, _s in steps][0] == 'tables' and max(s for _p, s in steps) <= 1


def test_a_sound_and_its_samples_get_the_same_type(tmp_path):
    _package, scan = scan_of(fm.make(tmp_path), tmp_path)
    kinds = {row[2] for row in scan['table_refs']}
    assert kinds == {'portraits', 'jerseys', 'sound', 'other'}      # the samples have no name of their own


def test_scan_stops_on_cancel_and_on_damage(tmp_path):
    game = fm.make(tmp_path)
    with pytest.raises(mods_engine.Cancelled):
        scan_of(game, tmp_path, cancelled=lambda: True)
    package = mods_pkg.read_package(str(game['p']))
    entry = next(e for e in package['entries'] if e['path'] == fm.CAS)
    data = bytearray(game['p'].read_bytes())
    data[entry['blob_offset']] ^= 0xFF
    game['p'].write_bytes(data)
    with pytest.raises(ModsError, match='damaged'):
        mods_scan.scan(str(game['root']), package, str(tmp_path / 'work'))
    assert os.listdir(tmp_path / 'work') == []


def test_a_game_that_is_not_stock_is_noticed(tmp_path):
    game = fm.make(tmp_path)
    package = mods_pkg.read_package(str(game['p']))
    assert mods_scan.is_stock_tocs(str(game['root']), package)
    toc = pathlib.Path(game['root'], *fm.TOC.split('\\'))
    toc.write_bytes(toc.read_bytes()[:-1] + b'x')
    assert not mods_scan.is_stock_tocs(str(game['root']), package)


CHOICES = [{'portraits'}, {'jerseys', 'sound'}, {'rosters'}, {'jerseys', 'portraits', 'text', 'sound'}, {'other', 'text'},
           ALL - {'jerseys'}]


@pytest.mark.parametrize('same_cas', [True, False])
@pytest.mark.parametrize('chosen', CHOICES, ids=lambda c: '+'.join(sorted(c)))
def test_only_the_ticked_types_change_and_revert_is_exact(tmp_path, chosen, same_cas):
    game = fm.make(tmp_path, same_cas)
    root = game['root']
    before = fake_mods.tree_hashes(root)
    old = bundle_bytes(root)
    package, scan = scan_of(game, tmp_path)
    state = install(game, tmp_path, scan, package, chosen)
    assert state['status'] == 'installed' and state['types'] == sorted(chosen)

    def expect(name, kind):
        return game['mod' if kind in chosen else 'stock'][name]
    for name, kind in ((fm.PORTRAIT, 'portraits'), (fm.JERSEY, 'jerseys'), (fm.SOUND, 'sound'), (fm.THING, 'other')):
        assert table_bytes(root, name) == expect(name, kind), name
    now = bundle_bytes(root)
    for name, kind in ((fm.PORTRAIT, 'portraits'), (fm.JERSEY, 'jerseys')):
        assert now['chunk', fm.G[name]] == fm.fg.stored_blocks(expect(name, kind))
    assert (now['ebx', fm.SOUND] == old['ebx', fm.SOUND]) is ('sound' not in chosen)
    assert suite_legacy.read_legacy(str(root), {}, fm.TEXT) == expect(fm.TEXT, 'text')
    db = suite_legacy.read_legacy(str(root), {}, fm.DB)
    cell = lambda tag, row, field: suite_t3db.get_cell(db, tag, row, field)  # noqa: E731
    assert cell('kOtt', 0, 'UERs') == ('89' if 'rosters' in chosen else '80')             # a team rating is not art
    assert suite_t3db._table_map(db)['xjgw'].count == (2 if 'jerseys' in chosen else 1)   # the jersey list follows the art
    if 'rosters' not in chosen:
        assert [cell('ubPc', i, 'rATE') for i in (0, 1)] == ['70', '71']
        assert cell('ubPc', 1, 'lOnr') == ('77' if 'portraits' in chosen else '0')
        assert cell('fMVl', 0, 'JOlt') == '40'
    mods_engine.revert(str(root), state, state['dir'], game_problem=lambda: '')
    assert fake_mods.tree_hashes(root) == before


def test_an_original_whose_manifest_hash_is_not_its_bytes(tmp_path):
    """The real stock game has these: the proof goes by the original bytes, not by the manifest."""
    game = fm.make(tmp_path, odd=b'x' * 20)
    package, scan = scan_of(game, tmp_path)
    install(game, tmp_path, scan, package, {'jerseys'})
    assert table_bytes(game['root'], fm.PORTRAIT) == game['stock'][fm.PORTRAIT]
    index = g4.build_index(str(game['root']))
    ref = index['chunks'][fm.G[fm.PORTRAIT]][0]
    assert g4.read_location(index, ref['loc']) == fm.fg.stored_blocks(game['stock'][fm.PORTRAIT])


def test_masks_follow_the_goalie_not_the_row():
    out = mods_scan.art_db(fm.STOCK_DB, fm.MOD_DB, {'masks'})
    assert suite_t3db.get_cell(out, 'fMVl', 0, 'JOlt') == '41' and suite_t3db.get_cell(out, 'fMVl', 0, 'wBIz') == '2'
    assert mods_scan.art_db(fm.STOCK_DB, fm.MOD_DB, set()) == fm.STOCK_DB


@pytest.mark.parametrize('where', ['after', 'torn', 'saved'])
def test_a_stop_part_way_can_be_reverted(tmp_path, monkeypatch, where):
    """The app is killed inside the second step: the backup alone puts the stock files back."""
    game = fm.make(tmp_path)
    root = game['root']
    before = fake_mods.tree_hashes(root)
    package, scan = scan_of(game, tmp_path)

    class Killed(BaseException):
        pass
    real = mods_part.durable.flush

    def flush(path):
        if str(path).endswith('.cas') and where != 'saved':
            if where == 'torn':
                with open(path, 'r+b') as f:
                    f.truncate(os.path.getsize(path) - 3)
            raise Killed
        return real(path)

    def finish(state, save, data):
        monkeypatch.setattr(mods_part.durable, 'flush', flush)
        if where == 'saved':
            def save_then_die():
                save()
                raise Killed
            mods_part.leave_out(str(root), state, save_then_die, data, scan, {'portraits'})
        mods_part.leave_out(str(root), state, save, data, scan, {'portraits'})
    monkeypatch.setattr(mods_engine, '_rollback', lambda *a: ['killed'])
    with pytest.raises(ModsError):
        install(game, tmp_path, scan, package, {'portraits'}, finish=finish)
    monkeypatch.setattr(mods_part.durable, 'flush', real)
    state = mods_engine.find_states(str(root), str(tmp_path / 'backups'))['states'][0]
    assert state['status'] == 'installing'
    mods_engine.revert(str(root), state, state['dir'], game_problem=lambda: '')
    assert fake_mods.tree_hashes(root) == before


def test_a_failed_proof_puts_the_stock_files_back(tmp_path, monkeypatch):
    game = fm.make(tmp_path)
    before = fake_mods.tree_hashes(game['root'])
    package, scan = scan_of(game, tmp_path)

    def wrong(*_a):
        raise ModsError(mods_part.MSG_PROOF)
    monkeypatch.setattr(mods_part, '_prove', wrong)
    with pytest.raises(ModsError, match='did not come back'):
        install(game, tmp_path, scan, package, {'portraits'})
    assert fake_mods.tree_hashes(game['root']) == before


def test_revert_still_refuses_a_file_changed_by_something_else(tmp_path):
    game = fm.make(tmp_path)
    package, scan = scan_of(game, tmp_path)
    state = install(game, tmp_path, scan, package, {'portraits'})
    cas = pathlib.Path(game['root'], *fm.CAS.split('\\'))
    data = bytearray(cas.read_bytes())
    data[10] ^= 1
    cas.write_bytes(data)
    with pytest.raises(ModsError, match='changed by something else'):
        mods_engine.revert(str(game['root']), state, state['dir'], game_problem=lambda: '')


def test_a_type_that_cannot_be_split_is_locked(tmp_path):
    game = fm.make(tmp_path, meta=b'rebuilt')
    _package, scan = scan_of(game, tmp_path)
    rows = {t['id']: t for t in scan['types']}
    assert rows['portraits']['locked'] and rows['jerseys']['locked'] and not rows['sound']['locked']
    assert 'cannot be left out' in mods_part.problem(scan, {'sound'})
    assert mods_part.problem(scan, {'portraits', 'jerseys'}) == ''
    assert 'at least one' in mods_part.problem(dict(scan, types=[rows['sound']]), set())


def test_types_that_share_one_place_are_locked(tmp_path):
    parts = fm.content(True)
    parts[fm.JERSEY] = parts[fm.PORTRAIT]
    _package, scan = scan_of(fm.make(tmp_path, mod_parts=parts), tmp_path)
    assert {t['id'] for t in scan['types'] if t['locked']} == {'portraits', 'jerseys'}


def test_all_types_ticked_keeps_package_database_art(tmp_path):
    game = fm.make(tmp_path)
    package, scan = scan_of(game, tmp_path)
    chosen = {t['id'] for t in scan['types']}
    install(game, tmp_path, scan, package, chosen)
    assert suite_legacy.read_legacy(str(game['root']), {}, fm.DB) == game['mod'][fm.DB]


def test_tab_ignores_scan_cache_from_older_schema(app):
    ctl, api = app['ctl'], app['api']
    do_import(app)
    run(ctl, api.mods_scan)
    part = ctl.parts['mods']
    from overtime_roster.app import paths
    path = pathlib.Path(paths.app_path(paths.CACHE, part._scan_file(part.package['package']['manifest_sha256'])))
    data = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
    data['schema'] = 2
    data.pop('portrait_refs', None)
    path.write_bytes(gzip.compress(json.dumps(data).encode('utf-8')))
    part._scans.clear()
    assert not view(ctl)['scan']['ready']


def test_loose_package_files_go_by_their_type(tmp_path):
    plain = [{'path': 'game\\Data\\readme.txt', 'action': 'add', 'mod_bytes': b'hello'}]
    game = fm.make(tmp_path, plain=plain)
    package, scan = scan_of(game, tmp_path)
    state = install(game, tmp_path, scan, package, {'portraits'})
    assert not (game['root'] / 'game' / 'Data' / 'readme.txt').exists() and state['left_out'] == 1


def test_no_package_is_named_in_the_scan():
    text = pathlib.Path(mods_scan.__file__).read_text(encoding='utf-8') + \
        pathlib.Path(mods_part.__file__).read_text(encoding='utf-8')
    assert 'centre ice' not in text.lower() and 'center ice mod' not in text.lower()


# ---------------------------------------------------------------- the tab

from jobwait import settle  # noqa: E402,F401
from test_mods_tab import ask_answer, do_check, do_import, do_revert, run, view  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    import shutil

    from overtime_roster.app import patch_ctl, procs
    from overtime_roster.window import main as app_main
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    free = type('Usage', (), {'free': 100 << 30, 'total': 100 << 30, 'used': 0})
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: free)
    game = fm.make(tmp_path)
    for name in ('nhl24.exe', 'bbport_dlss.dll'):
        (game['root'] / name).write_bytes(b'MZ')
    (game['root'] / 'user' / 'texture_override').mkdir(parents=True)
    monkeypatch.setenv('OT24_HILALS_ROOT', str(game['root']))
    monkeypatch.setenv('OT24_HAJDEO_ROOT', str(tmp_path / 'none-hajdeo'))
    monkeypatch.setenv('OT24_VRAM_ROOT', str(tmp_path / 'none-vram'))
    host, ctl, api = app_main.build(reopen=False)
    return {**game, 'host': host, 'ctl': ctl, 'api': api, 'tmp': tmp_path}


def test_tab_scan_tick_install_and_revert(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    before = fake_mods.tree_hashes(root / 'game')
    do_import(app)
    s = view(ctl)['scan']
    assert not s['ready'] and s['expected'] == 'about 1 minute' and view(ctl)['can']['scan']
    run(ctl, api.mods_scan)
    s = view(ctl)['scan']
    assert s['ready'] and {t['id']: t['on'] for t in s['types']} == {
        'jerseys': True, 'portraits': True, 'text': True, 'sound': True, 'rosters': False, 'other': False}
    assert next(t for t in s['types'] if t['id'] == 'jerseys')['text'] == '2 pictures, 1 of them new'
    assert view(ctl)['can']['scan'] and not s['all']            # Scan again
    do_check(app)
    for ident in ('jerseys', 'text', 'sound', 'portraits'):
        api.mods_choose(ident, False)
    assert 'at least one' in view(ctl)['scan']['problem'] and not view(ctl)['can']['apply']
    api.mods_choose('portraits', True)
    api.mods_choose('nonsense', True)
    ident = api.mods_apply()['asked']
    question = json.dumps(ctl.host.sources['question']() if 'question' in ctl.host.sources else '')
    assert ident and (question == '""' or 'Stays original' in question)
    ask_answer(ctl, api, ident, 'install')
    s = view(ctl)
    assert s['item']['status'] == 'installed' and s['item']['types'] == ['portraits'], s['message']
    assert [t['id'] for t in s['scan']['types'] if t['on']] == ['portraits'] and s['scan']['installed']
    assert table_bytes(root, fm.PORTRAIT) == app['mod'][fm.PORTRAIT]
    assert table_bytes(root, fm.JERSEY) == app['stock'][fm.JERSEY]
    do_revert(app)
    assert fake_mods.tree_hashes(root / 'game') == before and view(ctl)['item']['status'] == 'stock'


def test_tab_even_portraits_option_is_off_by_default_and_toggles(app):
    ctl, api = app['ctl'], app['api']
    do_import(app)
    run(ctl, api.mods_scan)
    assert view(ctl)['even_portraits'] is False
    api.mods_even_portraits(True)
    assert view(ctl)['even_portraits'] is True
    api.mods_even_portraits(False)
    assert view(ctl)['even_portraits'] is False


def test_tab_remembers_a_scan_and_ignores_a_broken_one(app, monkeypatch):
    ctl, api = app['ctl'], app['api']
    do_import(app)
    run(ctl, api.mods_scan)
    part = ctl.parts['mods']
    monkeypatch.setattr(mods_scan, 'scan', lambda *a, **k: pytest.fail('scanned again'))
    part._scans.clear()
    assert view(ctl)['scan']['ready']
    from overtime_roster.app import paths
    path = pathlib.Path(paths.app_path(paths.CACHE, part._scan_file(part.package['package']['manifest_sha256'])))
    assert path.is_file()
    path.write_bytes(b'not a gzip')
    part._scans.clear()
    assert not view(ctl)['scan']['ready']


def test_tab_scan_refuses_files_changed_by_something_else(app):
    ctl, api = app['ctl'], app['api']
    do_import(app)
    toc = pathlib.Path(app['root'], *fm.TOC.split('\\'))
    toc.write_bytes(toc.read_bytes()[:-1] + b'x')
    run(ctl, api.mods_scan)
    assert 'not original' in view(ctl)['message'] and 'Copy fresh' in view(ctl)['message']


def test_utah_colours_leave_an_installed_package_alone(app):
    ctl, api = app['ctl'], app['api']
    setup = ctl.parts['setup']
    do_import(app)
    do_check(app)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    files = fake_mods.tree_hashes(app['root'])
    assert setup._utah_colours_need(str(app['root'])) is False
    assert setup._apply_utah_colours(str(app['root']))['state'] == 'noupdate'
    assert fake_mods.tree_hashes(app['root']) == files


# --- Overtime's own edits in the files (Utah colours, Suite pictures) -------------------------------------------------

def own_edit(root, text, kind='centerice', note='Center ice slot 0'):
    from overtime_roster.app import paths, suite_gen4b, suite_legacy
    index = suite_gen4b.build_index(str(root))
    out = suite_legacy.replace_legacy(str(root), index, {fm.TEXT: text}, backups_dir=paths.app_path(paths.BACKUPS, 'suite'),
                                    kind=kind, note=note)
    assert out['changed']


def loose(root):
    from overtime_roster.app import suite_legacy
    return suite_legacy.read_legacy(str(root), {}, fm.TEXT)


def test_own_edits_do_not_stop_a_check_a_scan_or_an_install(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    stock = fake_mods.tree_hashes(root / 'game')
    own_edit(root, b'utah' * 30, 'utah-colours', 'Utah Mammoth team colours')
    own_edit(root, b'logo' * 50)
    ctl.remember(setup={**(ctl.prefs.get('setup') or {}), 'utah_colours': {'applied': True, 'root': str(root)}})
    edited = fake_mods.tree_hashes(root / 'game')
    assert edited != stock
    do_import(app)
    do_check(app)
    s = view(ctl)
    assert s['item']['status'] == 'stock' and s['can']['apply'] and not s['changes']['problems'], s['message']
    assert s['changes']['own'] == 'Utah team colours and a centre ice logo'
    run(ctl, api.mods_scan)
    assert view(ctl)['scan']['ready'], view(ctl)['message']
    assert fake_mods.tree_hashes(root / 'game') == edited       # neither changed a byte
    for ident in ('jerseys', 'text', 'sound'):
        api.mods_choose(ident, False)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    s = view(ctl)
    assert s['item']['status'] == 'installed' and s['item']['types'] == ['portraits'], s['message']
    assert loose(root) == app['stock'][fm.TEXT] and table_bytes(root, fm.PORTRAIT) == app['mod'][fm.PORTRAIT]
    assert 'utah_colours' not in ctl.prefs['setup']              # so they can go on again by themselves
    do_revert(app)
    assert fake_mods.tree_hashes(root / 'game') == stock


def test_the_scan_is_the_same_with_and_without_own_edits(app, tmp_path):
    from overtime_roster.app import mods_own
    root, package = app['root'], mods_pkg.read_package(str(app['p']))
    clean = mods_scan.scan(root, package, str(tmp_path))
    own_edit(root, b'logo' * 50)
    under = mods_own.look(str(root))['tocs']
    assert not mods_scan.is_stock_tocs(root, package) and mods_scan.is_stock_tocs(root, package, under)
    again = mods_scan.scan(root, package, str(tmp_path), under=under)
    assert {**again, 'seconds': 0} == {**clean, 'seconds': 0}


def test_revert_takes_off_edits_made_on_top_of_a_package(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    stock = fake_mods.tree_hashes(root / 'game')
    do_import(app)
    do_check(app)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    own_edit(root, b'on top' * 20)
    do_revert(app)
    assert view(ctl)['item']['status'] == 'stock', view(ctl)['message']
    assert fake_mods.tree_hashes(root / 'game') == stock


def test_other_changes_still_stop_an_install(app):
    from overtime_roster.app import mods_own
    ctl, root = app['ctl'], app['root']
    own_edit(root, b'logo' * 50)
    cas = pathlib.Path(root, *fm.CAS.split('\\'))
    data = bytearray(cas.read_bytes())
    data[3] ^= 1                                    # a byte of the original, under the edit
    cas.write_bytes(data)
    do_import(app)
    do_check(app)
    s = view(ctl)
    assert s['item']['status'] == 'conflict' and not s['can']['apply']
    assert [p['path'] for p in s['changes']['problems']] == [fm.CAS]
    # old history that no longer fits the files is not used at all
    toc = pathlib.Path(root, *fm.TOC.split('\\'))
    toc.write_bytes(toc.read_bytes()[:-1] + b'x')
    before = fake_mods.tree_hashes(root / 'game')
    assert mods_own.look(str(root)) is None and mods_own.take_off(str(root), []) == []
    assert fake_mods.tree_hashes(root / 'game') == before


def test_a_failed_install_says_the_own_edits_came_off(app, monkeypatch):
    from overtime_roster.app import mods_engine
    from overtime_roster.app.mods_pkg import ModsError
    ctl, api, root = app['ctl'], app['api'], app['root']
    stock = fake_mods.tree_hashes(root / 'game')
    own_edit(root, b'logo' * 50)
    do_import(app)
    do_check(app)

    def broken(*a, **k):
        raise ModsError('No room.', code='disk')
    monkeypatch.setattr(mods_engine, 'apply', broken)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    assert 'already taken off: a centre ice logo' in view(ctl)['message']
    assert fake_mods.tree_hashes(root / 'game') == stock


@pytest.mark.parametrize('chosen,sets', [(['portraits'], False), (['jerseys'], True), (['arena', 'ice'], True)])
def test_utah_colours_may_go_on_a_package_without_team_art(app, monkeypatch, chosen, sets):
    from overtime_roster.app import mods_engine
    state = {'status': 'installed', 'types': chosen}
    monkeypatch.setattr(mods_engine, 'find_states', lambda *a: {'states': [state], 'problems': []})
    assert mods_engine.sets_teams('x') is sets
    state['status'] = 'installing'
    assert mods_engine.sets_teams('x')


def test_rosters_alone_leave_the_team_colours_to_utah(tmp_path, monkeypatch):
    """By type, Rosters and ratings keep the original team, jersey and arena tables, so the Utah colours may go on."""
    game = fm.make(tmp_path)
    root, backups = str(game['root']), str(tmp_path / 'backups')
    found = mods_engine.find_states
    monkeypatch.setattr(mods_engine, 'find_states', lambda here, _folder: found(here, backups))
    package, scan = scan_of(game, tmp_path)
    state = install(game, tmp_path, scan, package, {'rosters'})
    db = suite_legacy.read_legacy(root, {}, fm.DB)
    assert suite_t3db.get_cell(db, 'kOtt', 0, 'UERs') == '89'                  # the package's ratings
    assert suite_t3db._table_map(db)['xjgw'].count == 1                       # the original jersey list
    assert suite_t3db.get_cell(db, 'kOtt', 0, 'cOLR') == '7'                  # and the original team art
    assert not mods_engine.sets_teams(root)
    mods_engine.revert(root, state, state['dir'], game_problem=lambda: '')
    whole = install(game, tmp_path, scan, package, ALL, finish=lambda state, save, data: state.update(types=sorted(ALL)))
    assert suite_t3db.get_cell(suite_legacy.read_legacy(root, {}, fm.DB), 'kOtt', 0, 'cOLR') == '16'
    assert mods_engine.sets_teams(root)                                        # the package as made: its own team art
    mods_engine.revert(root, whole, whole['dir'], game_problem=lambda: '')


@pytest.mark.parametrize('ticked,said', [(('portraits',), False), (('portraits', 'rosters'), False), (('jerseys', 'portraits'), True)])
def test_custom_rosters_are_named_when_the_jersey_lists_change(app, ticked, said):
    """A RosterCustom save carries its own jersey and team lists: the player hears so when the package changes them."""
    from overtime_roster.app import mods_ctl
    ctl, api = app['ctl'], app['api']
    do_import(app)
    run(ctl, api.mods_scan)
    do_check(app)
    for t in view(ctl)['scan']['types']:
        if not t['locked']:
            api.mods_choose(t['id'], t['id'] in ticked)
    ask_answer(ctl, api, api.mods_apply()['asked'], 'install')
    s = view(ctl)
    assert s['item']['status'] == 'installed', s['message']
    assert (mods_ctl.MSG_ROSTERS_IN.strip() in ctl.status['text']) is said
    assert f"Installed types: {', '.join(ticked)}. Left out:" in '\n'.join(app['host'].lines)
    do_revert(app)
    assert (mods_ctl.MSG_ROSTERS_OUT.strip() in ctl.status['text']) is said
