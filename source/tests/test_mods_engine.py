"""The headless mods engine on synthetic packages and temp fake game trees (needs no S:/ and no real package)."""
import hashlib
import json
import os
import pathlib
import shutil

import pytest

import fake_mods
from overtime_roster.app import mods_engine, mods_pkg, patch_ctl, paths, procs

GI = 1 << 30
FILES = [
    {'path': 'game\\Data\\Gen4b\\a.bin', 'action': 'patch',
     'stock_bytes': b'0123456789' * 20, 'mod_bytes': b'0123456789' * 1 + b'XXXX' + b'23456789' * 19 + b'TAIL'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\new.bin', 'action': 'add', 'mod_bytes': b'brand new file'},
    {'path': 'game\\Data\\Gen4b\\b.bin', 'action': 'patch',
     'stock_bytes': b'B' * 40, 'mod_bytes': b'C' * 40},
]


class Usage:
    def __init__(self, free):
        self.free = free
        self.total = free
        self.used = 0


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))


def build(tmp_path, files=None, update='01.60', version='01.00', title='CUSA37933', region='us', stock=True,
          name='m.cimspkg'):
    root = pathlib.Path(tmp_path) / 'root'
    if not root.exists():
        fake_mods.make_game(root, version=version, title=title, region=region, update=update)
    p = fake_mods.make_package(pathlib.Path(tmp_path) / name, files if files is not None else FILES)
    pkg = mods_pkg.read_package(str(p))
    snap = mods_pkg.snapshot_model(pkg)
    if stock:
        fake_mods.set_stock(root, p)
    return root, p, pkg, snap, paths.app_path(paths.BACKUPS, 'mods')


def test_gate_refusal_matrix_exact_messages(tmp_path):
    assert mods_engine.gate('', mods_engine.game_facts('')) == {
        'gate': 'refuse', 'code': 'no-root', 'message': mods_engine.MSG_NO_GAME}
    bad = pathlib.Path(tmp_path) / 'empty'
    bad.mkdir()
    f = mods_engine.game_facts(str(bad))
    assert f['shape_ok'] is False and f['problem'] == mods_engine.MSG_BAD_SHAPE
    assert mods_engine.gate(str(bad), f)['message'] == mods_engine.MSG_BAD_SHAPE

    root = pathlib.Path(tmp_path) / 'g1'
    fake_mods.make_game(root, update=None)
    f = mods_engine.game_facts(str(root))
    g = mods_engine.gate(str(root), f)
    assert g['code'] == 'us-base-only' and g['message'] == (
        'Your game is the US 01.00 base only. This mod needs the US 01.00 + US 1.60 update (game-UPDATE). '
        'Nothing was changed.')

    root = pathlib.Path(tmp_path) / 'g2'
    fake_mods.make_game(root, version='01.60', title='CUSA37934', region='eu', update='01.60')
    g = mods_engine.gate(str(root), mods_engine.game_facts(str(root)))
    assert g['code'] == 'eu' and g['message'] == (
        'Your game is the EU 01.60 build (CUSA37934). This mod was built for the US game (CUSA37933) and will not be '
        'installed here.')

    root = pathlib.Path(tmp_path) / 'g3'
    fake_mods.make_game(root, update='01.50')
    g = mods_engine.gate(str(root), mods_engine.game_facts(str(root)))
    assert g['code'] == 'wrong-update' and g['message'] == (
        'Your game has the US 01.00 base with update 01.50; this mod needs the US 1.60 update. Nothing was changed.')

    root = pathlib.Path(tmp_path) / 'g4'
    fake_mods.make_game(root, version='01.60', update=None)
    g = mods_engine.gate(str(root), mods_engine.game_facts(str(root)))
    assert g['code'] == 'wrong-base' and g['message'] == (
        'Your game is the US 01.60 build; this mod needs the US 01.00 base with the US 1.60 update. Nothing was changed.')

    root = pathlib.Path(tmp_path) / 'g5'
    fake_mods.make_game(root, version='', update='01.60')
    g = mods_engine.gate(str(root), mods_engine.game_facts(str(root)))
    assert g['code'] == 'unknown-version' and g['message'] == 'Your game version could not be read, so nothing was changed.'

    root = pathlib.Path(tmp_path) / 'ok'
    fake_mods.make_game(root, update='01.60')
    f = mods_engine.game_facts(str(root))
    assert f['title'] == 'CUSA37933' and f['region'] == 'US' and f['version'] == '01.00' and f['update'] == '01.60'
    assert f['product_code'] == 'CUSA37933' and f['game_region'] == 'us' and f['has_update'] is True
    assert f['update_tree_present'] is True
    assert mods_engine.gate(str(root), f) == {'gate': 'ok', 'code': '', 'message': ''}


def test_centre_ice_backup_present_refuses_and_is_untouched(tmp_path):
    root, p, pkg, snap, backups = build(tmp_path)
    cidir = root / 'user' / 'cims_mod_backup'
    cidir.mkdir(parents=True)
    state = cidir / 'state.json'
    state.write_bytes(b'{"keep": true}')
    before = {x.name: (x.stat().st_size, fake_mods.sha(x.read_bytes())) for x in cidir.iterdir()}
    g = mods_engine.gate(str(root), mods_engine.game_facts(str(root)))
    assert g['code'] == 'centre-ice-backup' and g['message'] == mods_engine.MSG_CENTRE_ICE_BACKUP
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert str(err.value) == mods_engine.MSG_CENTRE_ICE_BACKUP
    after = {x.name: (x.stat().st_size, fake_mods.sha(x.read_bytes())) for x in cidir.iterdir()}
    assert before == after == {'state.json': (14, fake_mods.sha(b'{"keep": true}'))}
    assert not pathlib.Path(backups).exists()


def test_m9_missing_update_sfo_passes_provisionally_and_game_patch_is_seen(tmp_path):
    root, p, pkg, snap, backups = build(tmp_path, update='')
    f = mods_engine.game_facts(str(root))
    assert f['has_update'] is True and f['update'] == ''
    assert mods_engine.gate(str(root), f)['gate'] == 'ok'
    res = mods_engine.check_entries(str(root), snap['entries'])
    assert res['counts'] == {'stock': 3, 'installed': 0, 'missing': 0, 'different': 0}
    out = mods_engine.apply(str(root), pkg, snap, backups)
    assert out['files'] == 3
    # one wrong stock hash with a present but unreadable update param.sfo is row 8
    root2 = pathlib.Path(tmp_path) / 'root2'
    bad_files = [dict(FILES[0])]
    p2 = fake_mods.make_package(pathlib.Path(tmp_path) / 'm2.cimspkg', bad_files)
    pkg2 = mods_pkg.read_package(str(p2))
    snap2 = mods_pkg.snapshot_model(pkg2)
    fake_mods.make_game(root2, update='')
    fake_mods.set_stock(root2, p2)
    (root2 / 'game' / 'Data' / 'Gen4b' / 'a.bin').write_bytes(b'wrong bytes')
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root2), pkg2, snap2, pathlib.Path(tmp_path) / 'b2')
    assert str(err.value).startswith('Your game files do not match the stock version this mod needs:')
    assert 'game\\Data\\Gen4b\\a.bin: different' in str(err.value)
    assert str(err.value).endswith('This mod needs: NHL24PC V3.2 with NHL 24 1.00 (CUSA37933) and the 1.60 update')
    # game-patch folder is accepted for update version detection
    root3 = pathlib.Path(tmp_path) / 'root3'
    fake_mods.make_game(root3, update=None)
    upd = root3 / 'game-patch'
    (upd / 'sce_sys').mkdir(parents=True)
    (upd / 'sce_sys' / 'param.sfo').write_bytes(fake_mods._sfo({'APP_VER': '01.60', 'TITLE_ID': 'CUSA37933'}))
    f3 = mods_engine.game_facts(str(root3))
    assert f3['update'] == '01.60' and f3['has_update'] is True and f3['update_tree_present'] is False


def test_root_precedence_and_warnings(tmp_path):
    setup = pathlib.Path(tmp_path) / 'setup'
    build_root = pathlib.Path(tmp_path) / 'build'
    fake_mods.make_game(setup, update='01.60')
    fake_mods.make_game(build_root, update='01.60')
    builds = [{'name': 'Hilals', 'root': str(build_root), 'eboot': str(build_root / 'game' / 'eboot.bin')}]
    res = mods_engine.find_game_root(builds, str(setup / 'game'))
    assert res['root'] == str(setup)
    assert res['problem'] == ''
    assert res['candidates'] == [str(setup), str(build_root)]
    assert res['warnings'] == [
        f'The game folder set in Settings is different from the one Hilals uses; Overtime will change {setup}.']
    assert mods_engine.find_game_root(builds, '')['root'] == str(build_root)
    empty = pathlib.Path(tmp_path) / 'nothing'
    empty.mkdir()
    res = mods_engine.find_game_root([], str(empty))
    assert res['root'] == '' and res['problem'] == mods_engine.MSG_BAD_SHAPE and res['candidates'] == [str(empty)]
    res = mods_engine.find_game_root([], '')
    assert res['problem'] == mods_engine.MSG_NO_GAME and res['candidates'] == []


def test_game_problem_process_matrix_and_build_root_launcher(tmp_path):
    root = pathlib.Path(tmp_path) / 'R'
    build_root = pathlib.Path(tmp_path) / 'B'
    root.mkdir()
    build_root.mkdir()
    launcher_b = str(build_root / 'launcher.exe')
    assert mods_engine.game_problem(str(root), [str(build_root)], processes=lambda: [(1, 'NHL24.exe')],
                                    program_path=lambda pid: '') == mods_engine.MSG_GAME_RUNNING
    assert mods_engine.game_problem(str(root), [str(build_root)], processes=lambda: [(7, 'launcher.exe')],
                                    program_path=lambda pid: launcher_b) == mods_engine.MSG_LAUNCHER
    assert mods_engine.game_problem(str(root), [str(build_root)], processes=lambda: [(7, 'launcher.exe')],
                                    program_path=lambda pid: '') == mods_engine.MSG_LAUNCHER_UNKNOWN
    assert mods_engine.game_problem(str(root), [str(build_root)], processes=lambda: [(7, 'launcher.exe')],
                                    program_path=lambda pid: str(pathlib.Path(tmp_path) / 'other' / 'launcher.exe')) == ''

    def boom():
        raise OSError('no list')
    assert mods_engine.game_problem(str(root), processes=boom) == mods_engine.MSG_PROCESSES


def test_process_refusals_in_apply_and_revert_jobs(tmp_path, monkeypatch):
    root, p, pkg, snap, backups = build(tmp_path)
    monkeypatch.setattr(procs, 'processes', lambda: (_ for _ in ()).throw(OSError('no list')))
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert str(err.value) == mods_engine.MSG_PROCESSES
    assert not pathlib.Path(backups).exists()
    # revert refuses too with the same exact message and leaves the tree alone
    monkeypatch.setattr(procs, 'processes', lambda: [])
    res = mods_engine.apply(str(root), pkg, snap, backups)
    state = mods_engine.find_states(str(root), backups)['states'][0]
    before = fake_mods.tree_hashes(root)
    monkeypatch.setattr(procs, 'processes', lambda: (_ for _ in ()).throw(OSError('no list')))
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.revert(str(root), state, res['backup_dir'])
    assert str(err.value) == mods_engine.MSG_PROCESSES
    assert fake_mods.tree_hashes(root) == before


def test_disk_plan_formula_messages_and_boundaries(tmp_path, monkeypatch):
    root, p, pkg, snap, backups = build(tmp_path)
    plan = mods_engine.disk_plan(str(root), snap['entries'], str(backups))
    entries = snap['entries']
    growth = sum(max(0, e['mod_size'] - e['stock_size']) for e in entries)
    largest = max(max(e['stock_size'], e['mod_size']) for e in entries if e['action'] == 'patch')
    saved = sum(mods_pkg.saved_bytes(e) for e in entries if e['action'] == 'patch')
    assert plan['growth'] == growth and plan['largest'] == largest and plan['backup_bytes'] == saved
    assert plan['need_game'] == growth + largest + mods_engine.SAFETY
    assert plan['need_backup'] == saved + mods_engine.BACKUP_SAFETY
    assert plan['same_volume'] is True and plan['ok'] is True and plan['message'] == ''
    need = plan['need_game'] + plan['need_backup']
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(need))
    assert mods_engine.disk_plan(str(root), entries, str(backups))['ok'] is True
    free = need - 1
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(free))
    bad = mods_engine.disk_plan(str(root), entries, str(backups))
    assert bad['ok'] is False
    assert bad['message'] == (
        f'Not enough disk space: Overtime needs {mods_engine.pcinfo.gb(need)} ({need:,} bytes) on that drive; '
        f'{mods_engine.pcinfo.gb(free)} ({free:,} bytes) free.')
    # both drives, different volumes: game too small
    monkeypatch.setattr(mods_engine, '_same_volume', lambda a, b: False)
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(plan['need_game'] + 1 if str(path) == str(root)
                                                                 else plan['need_backup']))
    # make game free short
    def usage(path):
        return Usage(plan['need_game'] - 1 if str(path).lower().startswith(str(root).lower())
                     else plan['need_backup'])
    monkeypatch.setattr(shutil, 'disk_usage', usage)
    bad2 = mods_engine.disk_plan(str(root), entries, str(backups))
    assert bad2['ok'] is False
    assert bad2['message'].startswith('Not enough disk space: Overtime needs ')
    assert 'on the game drive and' in bad2['message'] and 'Centre Ice' not in bad2['message']
    assert f'({plan["need_game"]:,} bytes)' in bad2['message'] and f'({plan["need_backup"]:,} bytes)' in bad2['message']
    # exact 2026.12.15-like totals: refuse Centre Ice's old free value, pass Overtime's need
    monkeypatch.setattr(mods_engine, '_same_volume', lambda a, b: False)
    real_plan_entry = mods_engine.plan_entry_disk

    def fake_entry(entry, root_, actual_size, hash_file=None):
        if entry.get('id') == 0:
            return {'growth': 14485443674, 'saved': 3485600823, 'peak_temp': 3700092097, 'action': 'patch'}
        return {'growth': 0, 'saved': 0, 'peak_temp': 0, 'action': 'add'}
    monkeypatch.setattr(mods_engine, 'plan_entry_disk', fake_entry)
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(18239479953))
    p_old = mods_engine.disk_plan(str(root), [{'id': 0, 'path': entries[0]['path']}, {'id': 1, 'path': entries[1]['path']}],
                                  str(backups))
    assert p_old['need_game'] == 18453971227 and p_old['need_backup'] == 3552709687
    assert p_old['ok'] is False
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(18453971227))
    p_new = mods_engine.disk_plan(str(root), [{'id': 0, 'path': entries[0]['path']}, {'id': 1, 'path': entries[1]['path']}],
                                  str(backups))
    assert p_new['ok'] is True
    monkeypatch.setattr(mods_engine, 'plan_entry_disk', real_plan_entry)


def test_put_existing_actual_size_peak_growth_and_roundtrip(tmp_path, monkeypatch):
    root = pathlib.Path(tmp_path) / 'root'
    fake_mods.make_game(root, update='01.60')
    target = root / 'game' / 'Data' / 'Gen4b' / 'put.bin'
    original = b'Z' * 1000
    target.write_bytes(original)
    p = fake_mods.make_package(pathlib.Path(tmp_path) / 'put.cimspkg', [
        {'path': 'game\\Data\\Gen4b\\put.bin', 'action': 'put', 'mod_bytes': b'new'},
    ])
    pkg = mods_pkg.read_package(str(p))
    snap = mods_pkg.snapshot_model(pkg)
    backups = paths.app_path(paths.BACKUPS, 'mods')
    assert mods_engine.entry_state(snap['entries'][0], str(root))['state'] == 'stock'
    chk = mods_engine.check_entries(str(root), snap['entries'])
    assert chk['counts']['stock'] == 1
    plan = mods_engine.disk_plan(str(root), snap['entries'], backups)
    assert plan['growth'] == 0 and plan['largest'] == 1000 and plan['backup_bytes'] == 1000
    row = plan['entries'][0]
    assert row['growth'] == 0 and row['peak_temp'] == 1000
    need = plan['need_game'] + plan['need_backup']
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(need - 1))
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert 'Not enough disk space' in str(err.value)
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))
    res = mods_engine.apply(str(root), pkg, snap, backups)
    assert target.read_bytes() == b'new'
    state = mods_engine.find_states(str(root), backups)['states'][0]
    rec = state['entries'][0]
    assert rec['action'] == 'put' and rec['stock_size'] == 1000
    assert rec['stock_sha256'] == fake_mods.sha(original)
    assert state['status'] == 'installed'
    data = pathlib.Path(res['backup_dir']) / 'data.bin'
    assert data.read_bytes() == original
    mods_engine.revert(str(root), state, res['backup_dir'])
    assert target.read_bytes() == original
    assert not pathlib.Path(res['backup_dir']).exists()


def test_apply_and_revert_exactness_files_and_state(tmp_path):
    root, p, pkg, snap, backups = build(tmp_path)
    before = fake_mods.tree_hashes(root)
    out = mods_engine.apply(str(root), pkg, snap, backups)
    assert out['files'] == 3 and out['backed_up_bytes'] > 0
    assert out['created_dirs'] == []
    assert (root / 'game' / 'Data' / 'Gen4b' / 'a.bin').read_bytes() == FILES[0]['mod_bytes']
    assert (root / 'game-UPDATE' / 'Patch' / 'Gen4b' / 'new.bin').read_bytes() == FILES[1]['mod_bytes']
    assert (root / 'game' / 'Data' / 'Gen4b' / 'b.bin').read_bytes() == FILES[2]['mod_bytes']
    bdir = pathlib.Path(out['backup_dir'])
    assert bdir.parent == pathlib.Path(backups)
    assert (bdir / 'manifest.json').is_file() and (bdir / 'data.bin').is_file()
    state = json.loads((bdir / 'state.json').read_text(encoding='utf-8'))
    assert state['schema'] == 1 and state['status'] == 'installed'
    assert state['root'] == os.path.abspath(str(root))
    assert [e['path'] for e in state['entries']] == [e['path'] for e in snap['entries']]
    assert state['entries'][0]['action'] == 'patch' and state['entries'][1]['action'] == 'add'
    assert not (root / 'user' / 'cims_mod_backup').exists()
    assert not list(root.rglob('*.ot24-mod-new'))
    # second apply refused (#12)
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert str(err.value) == '"Center Ice mod" 2026.12.15 is already installed by Overtime. Revert it first.'
    st = mods_engine.find_states(str(root), backups)
    assert len(st['states']) == 1 and st['problems'] == []
    res = mods_engine.revert(str(root), st['states'][0], st['states'][0]['dir'])
    assert res['files'] == 3
    assert fake_mods.tree_hashes(root) == before
    assert not bdir.exists()
    assert mods_engine.find_states(str(root), backups)['states'] == []
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.revert(str(root), st['states'][0], st['states'][0]['dir'])
    assert str(err.value) == mods_engine.MSG_NO_OVERTIME_STATE


def test_created_dirs_record_and_cleanup(tmp_path):
    root = pathlib.Path(tmp_path) / 'root'
    fake_mods.make_game(root, update='01.60')
    pre = root / 'game' / 'Data' / 'Gen4b' / 'PreExisting'
    pre.mkdir(parents=True)
    files = [
        {'path': 'game\\Data\\Gen4b\\NewDir\\deep\\x.bin', 'action': 'add', 'mod_bytes': b'deep'},
    ]
    p = fake_mods.make_package(pathlib.Path(tmp_path) / 'm.cimspkg', files)
    pkg = mods_pkg.read_package(str(p))
    snap = mods_pkg.snapshot_model(pkg)
    backups = paths.app_path(paths.BACKUPS, 'mods')
    before = fake_mods.tree_hashes(root)
    out = mods_engine.apply(str(root), pkg, snap, backups)
    assert out['created_dirs'] == ['game\\Data\\Gen4b\\NewDir', 'game\\Data\\Gen4b\\NewDir\\deep']
    state = mods_engine.find_states(str(root), backups)['states'][0]
    assert state['created_dirs'] == out['created_dirs']
    assert (root / 'game' / 'Data' / 'Gen4b' / 'NewDir' / 'deep' / 'x.bin').read_bytes() == b'deep'
    mods_engine.revert(str(root), state, out['backup_dir'])
    assert not (root / 'game' / 'Data' / 'Gen4b' / 'NewDir').exists()
    assert pre.is_dir()                                   # pre-existing empty folder was never recorded or removed
    assert fake_mods.tree_hashes(root) == before
    # a user file placed in the new folder keeps the folder
    out = mods_engine.apply(str(root), pkg, snap, backups)
    (root / 'game' / 'Data' / 'Gen4b' / 'NewDir' / 'mine.txt').write_text('x', encoding='utf-8')
    state = mods_engine.find_states(str(root), backups)['states'][0]
    mods_engine.revert(str(root), state, out['backup_dir'])
    assert (root / 'game' / 'Data' / 'Gen4b' / 'NewDir').is_dir()
    assert not (root / 'game' / 'Data' / 'Gen4b' / 'NewDir' / 'deep').exists()


def test_put_absent_and_delete_roundtrip_and_delete_absent(tmp_path):
    root = pathlib.Path(tmp_path) / 'root'
    fake_mods.make_game(root, update='01.60')
    (root / 'game' / 'Data' / 'Gen4b').mkdir(parents=True, exist_ok=True)
    # delete target stock exists; put existing target exists; put absent target is absent
    (root / 'game' / 'Data' / 'Gen4b' / 'gone.bin').write_bytes(b'GONE-STOCK')
    (root / 'game' / 'Data' / 'Gen4b' / 'put.bin').write_bytes(b'OLD-PUT-BYTES')
    files = [
        {'path': 'game\\Data\\Gen4b\\put.bin', 'action': 'put', 'mod_bytes': b'NEW-PUT'},
        {'path': 'game\\Data\\Gen4b\\absent.bin', 'action': 'put', 'mod_bytes': b'ABSENT-PUT'},
        {'path': 'game\\Data\\Gen4b\\gone.bin', 'action': 'delete', 'stock_bytes': b'GONE-STOCK'},
    ]
    p = fake_mods.make_package(pathlib.Path(tmp_path) / 'm.cimspkg', files)
    pkg = mods_pkg.read_package(str(p))
    snap = mods_pkg.snapshot_model(pkg)
    backups = paths.app_path(paths.BACKUPS, 'mods')
    before = fake_mods.tree_hashes(root)
    out = mods_engine.apply(str(root), pkg, snap, backups)
    assert (root / 'game' / 'Data' / 'Gen4b' / 'put.bin').read_bytes() == b'NEW-PUT'
    assert (root / 'game' / 'Data' / 'Gen4b' / 'absent.bin').read_bytes() == b'ABSENT-PUT'
    assert not (root / 'game' / 'Data' / 'Gen4b' / 'gone.bin').exists()
    state = mods_engine.find_states(str(root), backups)['states'][0]
    actions = {e['path']: e['action'] for e in state['entries']}
    assert actions['game\\Data\\Gen4b\\put.bin'] == 'put'
    assert actions['game\\Data\\Gen4b\\absent.bin'] == 'add'
    assert actions['game\\Data\\Gen4b\\gone.bin'] == 'delete'
    # completed delete: target absent is accepted by revert conflict check and stock comes back
    mods_engine.revert(str(root), state, out['backup_dir'])
    assert fake_mods.tree_hashes(root) == before
    assert (root / 'game' / 'Data' / 'Gen4b' / 'gone.bin').read_bytes() == b'GONE-STOCK'
    assert (root / 'game' / 'Data' / 'Gen4b' / 'put.bin').read_bytes() == b'OLD-PUT-BYTES'
    assert not (root / 'game' / 'Data' / 'Gen4b' / 'absent.bin').exists()
    # delete on an already-absent target: installed (M8) -> conflict / row 14 before any backup
    root2 = pathlib.Path(tmp_path) / 'root2'
    fake_mods.make_game(root2, update='01.60')
    (root2 / 'game' / 'Data' / 'Gen4b' / 'gone.bin').parent.mkdir(parents=True, exist_ok=True)
    p2 = fake_mods.make_package(pathlib.Path(tmp_path) / 'm2.cimspkg', [
        {'path': 'game\\Data\\Gen4b\\gone.bin', 'action': 'delete', 'stock_bytes': b'GONE-STOCK'}])
    pkg2 = mods_pkg.read_package(str(p2))
    snap2 = mods_pkg.snapshot_model(pkg2)
    assert mods_engine.entry_state(snap2['entries'][0], str(root2))['state'] == 'installed'
    assert mods_engine.check_entries(str(root2), snap2['entries'])['counts']['installed'] == 1
    backups2 = paths.app_path(paths.BACKUPS, 'mods')
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root2), pkg2, snap2, backups2)
    assert str(err.value) == mods_engine.MSG_ALREADY_IN_PLACE
    assert not list(pathlib.Path(backups2).glob('*')) if pathlib.Path(backups2).exists() else True


def test_stock_mismatch_messages_list_up_to_15(tmp_path):
    root = pathlib.Path(tmp_path) / 'root'
    fake_mods.make_game(root, update='01.60')
    files = [{'path': f'game\\Data\\Gen4b\\f{i}.bin', 'action': 'add', 'mod_bytes': b'x'}
             for i in range(20)]
    p = fake_mods.make_package(pathlib.Path(tmp_path) / 'm.cimspkg', files)
    pkg = mods_pkg.read_package(str(p))
    snap = mods_pkg.snapshot_model(pkg)
    for i in range(20):
        (root / 'game' / 'Data' / 'Gen4b' / f'f{i}.bin').write_bytes(b'different')
    backups = paths.app_path(paths.BACKUPS, 'mods')
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    text = str(err.value)
    assert text.startswith('Your game files do not match the stock version this mod needs:\n')
    assert text.count(': different') == 15
    assert '  ... and 5 more' in text
    assert text.endswith('This mod needs: NHL24PC V3.2 with NHL 24 1.00 (CUSA37933) and the 1.60 update')
    assert not pathlib.Path(backups).exists()


def test_revert_disk_headroom_and_disk_filled_between_install_and_revert(tmp_path, monkeypatch):
    root, p, pkg, snap, backups = build(tmp_path)
    out = mods_engine.apply(str(root), pkg, snap, backups)
    state = mods_engine.find_states(str(root), backups)['states'][0]
    plan = mods_engine.disk_plan_revert(str(root), state, out['backup_dir'])
    assert plan['largest_restore'] > 0 and plan['need_game'] == plan['largest_restore'] + mods_engine.SAFETY
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(plan['need_game'] - 1))
    before = fake_mods.tree_hashes(root)
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.revert(str(root), state, out['backup_dir'])
    assert str(err.value) == (
        f'Not enough disk space to put the stock files back: this needs {mods_engine.pcinfo.gb(plan["need_game"])} '
        f'({plan["need_game"]:,} bytes) on the game drive; {mods_engine.pcinfo.gb(plan["need_game"] - 1)} '
        f'({plan["need_game"] - 1:,} bytes) free. Nothing was changed.')
    assert fake_mods.tree_hashes(root) == before and pathlib.Path(out['backup_dir']).is_dir()
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(plan['need_game']))
    mods_engine.revert(str(root), state, out['backup_dir'])
    assert not pathlib.Path(out['backup_dir']).exists()
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))
    # add-only state: largest_restore == 0 -> no disk refusal
    root2 = pathlib.Path(tmp_path) / 'root2'
    fake_mods.make_game(root2, update='01.60')
    p2 = fake_mods.make_package(pathlib.Path(tmp_path) / 'm2.cimspkg', [
        {'path': 'game\\Data\\Gen4b\\add.bin', 'action': 'add', 'mod_bytes': b'abc'}])
    pkg2 = mods_pkg.read_package(str(p2))
    snap2 = mods_pkg.snapshot_model(pkg2)
    backups2 = paths.app_path(paths.BACKUPS, 'mods')
    out2 = mods_engine.apply(str(root2), pkg2, snap2, backups2)
    st2 = mods_engine.find_states(str(root2), backups2)['states'][0]
    plan2 = mods_engine.disk_plan_revert(str(root2), st2, out2['backup_dir'])
    assert plan2['largest_restore'] == 0
    calls = []
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: calls.append(path) or Usage(0))
    mods_engine.revert(str(root2), st2, out2['backup_dir'])
    assert calls == [] and plan2['ok'] is True
    assert not (root2 / 'game' / 'Data' / 'Gen4b' / 'add.bin').exists()


def test_revert_conflict_and_cancel_phases(tmp_path):
    root, p, pkg, snap, backups = build(tmp_path)
    out = mods_engine.apply(str(root), pkg, snap, backups)
    state = mods_engine.find_states(str(root), backups)['states'][0]
    target = root / 'game' / 'Data' / 'Gen4b' / 'a.bin'
    target.write_bytes(b'someone else changed this')
    changed = fake_mods.tree_hashes(root)
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.revert(str(root), state, out['backup_dir'])
    assert str(err.value) == (
        f'These files were changed by something else since the mod was installed: '
        f'game\\Data\\Gen4b\\a.bin. The backup was kept at {out["backup_dir"]}.')
    assert fake_mods.tree_hashes(root) == changed and pathlib.Path(out['backup_dir']).is_dir()
    # put the mod bytes back, then cancel during the conflict-check hashing
    target.write_bytes(FILES[0]['mod_bytes'])
    before = fake_mods.tree_hashes(root)
    with pytest.raises(mods_engine.Cancelled) as err:
        mods_engine.revert(str(root), state, out['backup_dir'], cancelled=lambda: True)
    assert str(err.value) == 'Cancelled. Nothing was changed.'
    assert fake_mods.tree_hashes(root) == before and pathlib.Path(out['backup_dir']).is_dir()
    # cancel after the first restored entry: retry resumes and passes the already-stock entry
    flag = {'on': False}

    def report(text, progress=None, amount=''):
        if text.startswith('Restoring') and flag.get('seen'):
            flag['on'] = True
        if text.startswith('Restoring'):
            flag['seen'] = True
    with pytest.raises(mods_engine.Cancelled) as err:
        mods_engine.revert(str(root), state, out['backup_dir'], report=report, cancelled=lambda: flag['on'])
    msg = str(err.value)
    assert msg.startswith('Cancelled. Put back 1 of 3 files. Press Revert to try again; the backup is kept at ')
    assert out['backup_dir'] in msg
    assert pathlib.Path(out['backup_dir']).is_dir()
    assert not list(root.rglob('*.ot24-mod-restore'))
    res = mods_engine.revert(str(root), state, out['backup_dir'])
    assert res['already_stock'] == 1 and res['files'] == 3
    assert not pathlib.Path(out['backup_dir']).exists()


def test_corrupt_state_manifest_created_dirs_and_other_root(tmp_path):
    root, p, pkg, snap, backups = build(tmp_path)
    out = mods_engine.apply(str(root), pkg, snap, backups)
    bdir = pathlib.Path(out['backup_dir'])
    # corrupt state.json
    good_state = (bdir / 'state.json').read_text(encoding='utf-8')
    (bdir / 'state.json').write_text('{bad json', encoding='utf-8')
    scan = mods_engine.find_states(str(root), backups)
    assert scan['states'] == [] and len(scan['problems']) == 1
    assert scan['problems'][0]['root'] is None          # invalid JSON: root cannot be parsed
    assert scan['problems'][0]['message'] == 'A saved mod backup could not be read and was left alone.'
    # a readable root with a bad schema does block the current root with #16
    (bdir / 'state.json').write_text(json.dumps({'root': str(root), 'schema': 99}), encoding='utf-8')
    scan2 = mods_engine.find_states(str(root), backups)
    assert scan2['problems'][0]['root'] == str(root)
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert str(err.value) == mods_engine.MSG_BACKUP_UNREADABLE
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.revert(str(root), {'schema': 1}, out['backup_dir'])
    assert str(err.value) == mods_engine.MSG_BACKUP_UNREADABLE
    # corrupt manifest.json
    (bdir / 'state.json').write_text(good_state, encoding='utf-8')
    (bdir / 'manifest.json').write_text('{bad', encoding='utf-8')
    scan = mods_engine.find_states(str(root), backups)
    assert scan['states'] == [] and len(scan['problems']) == 1
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert str(err.value) == mods_engine.MSG_BACKUP_UNREADABLE
    # tampered created_dirs: find_states problems, revert #16, os.rmdir never called outside root
    (bdir / 'manifest.json').write_text(json.dumps(snap), encoding='utf-8')
    state = json.loads(good_state)
    state['created_dirs'] = ['..\\..\\escape']
    (bdir / 'state.json').write_text(json.dumps(state), encoding='utf-8')
    scan = mods_engine.find_states(str(root), backups)
    assert scan['states'] == [] and len(scan['problems']) == 1
    calls = []
    real_rmdir = os.rmdir
    original = os.rmdir

    def spy(path, *a, **k):
        calls.append(path)
        return original(path, *a, **k)
    os.rmdir = spy
    try:
        with pytest.raises(mods_engine.ModsError) as err:
            mods_engine.revert(str(root), state, str(bdir))
        assert str(err.value) == mods_engine.MSG_BACKUP_UNREADABLE
    finally:
        os.rmdir = original
    assert calls == []
    # corrupt backup naming an unknown/different root is noted, does not block the current root
    other = pathlib.Path(tmp_path) / 'other_root'
    fake_mods.make_game(other, update='01.60')
    state2 = dict(state)
    state2['root'] = str(other)
    state2['created_dirs'] = []
    state2['schema'] = 99          # corrupt, but its root is readable and names another game folder
    other_dir = pathlib.Path(backups) / 'other'
    other_dir.mkdir(parents=True)
    (other_dir / 'state.json').write_text(json.dumps(state2), encoding='utf-8')
    (other_dir / 'manifest.json').write_text(json.dumps(snap), encoding='utf-8')
    scan = mods_engine.find_states(str(root), backups)
    assert any(pr['root'] == str(other) for pr in scan['problems'])
    # restore the real bdir state so apply is not blocked by the current root's corrupt one
    state['created_dirs'] = []
    (bdir / 'state.json').write_text(json.dumps(state), encoding='utf-8')
    assert mods_engine.find_states(str(root), backups)['states']
    assert mods_engine.find_states('', backups) == {'states': [], 'problems': []}
    assert mods_engine.find_states(None, backups) == {'states': [], 'problems': []}


def test_revert_incomplete_and_corrupt_data_bin(tmp_path):
    root, p, pkg, snap, backups = build(tmp_path)
    out = mods_engine.apply(str(root), pkg, snap, backups)
    state = mods_engine.find_states(str(root), backups)['states'][0]
    data = pathlib.Path(out['backup_dir']) / 'data.bin'
    before = fake_mods.tree_hashes(root)
    original = data.read_bytes()
    data.write_bytes(original[:1])
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.revert(str(root), state, out['backup_dir'])
    assert str(err.value).startswith(
        'The Overtime mod backup is incomplete, so its files could not be put back: ')
    assert str(err.value).endswith('. Nothing was changed.')
    assert fake_mods.tree_hashes(root) == before and pathlib.Path(out['backup_dir']).is_dir()
    data.unlink()
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.revert(str(root), state, out['backup_dir'])
    assert 'could not be put back:' in str(err.value) and str(err.value).endswith('. Nothing was changed.')
    # wrong backup bytes of the right length: restore verification fails, backup kept
    bad = bytearray(original)
    bad[0] ^= 0xFF
    data.write_bytes(bytes(bad))
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.revert(str(root), state, out['backup_dir'])
    assert str(err.value).startswith('These files did not come back to stock: ')
    assert str(err.value).endswith(f'. The backup was kept in {out["backup_dir"]}.')
    assert pathlib.Path(out['backup_dir']).is_dir()


def test_failure_rollback_injections_and_messages(tmp_path, monkeypatch):
    # failure during data.bin flush on the first entry -> rollback, backup removed, stock put back
    root, p, pkg, snap, backups = build(tmp_path)
    before = fake_mods.tree_hashes(root)
    real_flush = mods_engine.durable.flush
    calls = {'n': 0}

    def flush(path, *a, **k):
        if str(path).endswith('data.bin') and calls['n'] == 0:
            calls['n'] += 1
            raise OSError('disk push failed')
        return real_flush(path, *a, **k)
    monkeypatch.setattr(mods_engine.durable, 'flush', flush)
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert str(err.value) == 'disk push failed. Nothing was changed.'
    assert fake_mods.tree_hashes(root) == before
    assert not list(pathlib.Path(backups).glob('*')) if pathlib.Path(backups).exists() else True
    monkeypatch.setattr(mods_engine.durable, 'flush', real_flush)

    # os.replace fails on a target write once -> rollback
    real_replace = os.replace
    state = {'failed': False}

    def replace(src, dst, *a, **k):
        if str(src).endswith(mods_engine.NEW_SUFFIX) and not state['failed']:
            state['failed'] = True
            raise OSError('replace failed')
        return real_replace(src, dst, *a, **k)
    monkeypatch.setattr(os, 'replace', replace)
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert str(err.value) == 'replace failed. The stock files were put back.'
    assert fake_mods.tree_hashes(root) == before
    monkeypatch.setattr(os, 'replace', real_replace)

    # step 2 failure: durable.replace on manifest raises -> no backup dir left, Nothing was changed
    calls2 = {'n': 0}

    def replace_fail(src, dst, *a, **k):
        if str(dst).endswith('manifest.json') and calls2['n'] == 0:
            calls2['n'] += 1
            raise OSError('cannot write manifest')
        return real_replace(src, dst, *a, **k)
    monkeypatch.setattr(os, 'replace', replace_fail)
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert str(err.value) == 'cannot write manifest. Nothing was changed.'
    assert not list(pathlib.Path(backups).glob('*')) if pathlib.Path(backups).exists() else True
    monkeypatch.setattr(os, 'replace', real_replace)


def test_rollback_failure_keeps_backup_and_game_problem_rechecks(tmp_path, monkeypatch):
    # rollback fails too -> backup kept, exact message (a.bin is written, b.bin is not, and a.bin cannot be put back)
    root, p, pkg, snap, backups = build(tmp_path)
    real_replace = os.replace

    def fail_new_and_restore(src, dst, *a, **k):
        if str(src).endswith('b.bin' + mods_engine.NEW_SUFFIX) or str(src).endswith(mods_engine.RESTORE_SUFFIX) \
                or str(dst).endswith(mods_engine.RESTORE_SUFFIX):
            raise OSError('cannot replace')
        return real_replace(src, dst, *a, **k)
    monkeypatch.setattr(os, 'replace', fail_new_and_restore)
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    text = str(err.value)
    assert text.startswith('Install failed (')
    assert 'and the stock files could not all be put back. The backup is kept at ' in text
    assert '; press Revert to try again.' in text
    kept = list(pathlib.Path(backups).glob('*'))
    assert len(kept) == 1 and (kept[0] / 'state.json').is_file()
    monkeypatch.setattr(os, 'replace', real_replace)

    # m36: refusal on the game_problem re-check after step 2 before any entry -> backup dir removed
    monkeypatch.setenv('OT24_APP_DIR', str(pathlib.Path(tmp_path) / 'app2'))
    root2, p2, pkg2, snap2, backups2 = build(pathlib.Path(tmp_path) / 'second')
    calls = {'n': 0}

    def gp():
        calls['n'] += 1
        return mods_engine.MSG_GAME_RUNNING if calls['n'] >= 3 else ''
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root2), pkg2, snap2, backups2, game_problem=gp)
    assert str(err.value) == mods_engine.MSG_GAME_RUNNING + ' Nothing was changed.'
    assert not list(pathlib.Path(backups2).glob('*')) if pathlib.Path(backups2).exists() else True
    # refusal after one entry was written -> rollback, stock put back
    before = fake_mods.tree_hashes(root2)
    calls2 = {'n': 0}

    def gp2():
        calls2['n'] += 1
        return mods_engine.MSG_GAME_RUNNING if calls2['n'] >= 4 else ''
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root2), pkg2, snap2, backups2, game_problem=gp2)
    assert str(err.value) == mods_engine.MSG_GAME_RUNNING + ' The stock files were put back.'
    assert fake_mods.tree_hashes(root2) == before
    assert not list(pathlib.Path(backups2).glob('*')) if pathlib.Path(backups2).exists() else True


def test_cancel_and_rollback_ignores_cancel(tmp_path):
    root, p, pkg, snap, backups = build(tmp_path)
    with pytest.raises(mods_engine.Cancelled) as err:
        mods_engine.apply(str(root), pkg, snap, backups, cancelled=lambda: True)
    assert str(err.value) == 'Cancelled. Nothing was changed.'
    assert not pathlib.Path(backups).exists()
    # cancel during the first entry's report: before any entry recorded -> backup dir removed
    flag = {'on': False}

    def report(text, progress=None, amount=''):
        if text.startswith('Installing'):
            flag['on'] = True
    with pytest.raises(mods_engine.Cancelled) as err:
        mods_engine.apply(str(root), pkg, snap, backups, report=report, cancelled=lambda: flag['on'])
    assert str(err.value) == 'Cancelled. Nothing was changed.'
    assert not list(pathlib.Path(backups).glob('*')) if pathlib.Path(backups).exists() else True
    # cancel after the first entry: rollback ignores the still-set cancel and puts stock back
    root2, p2, pkg2, snap2, backups2 = build(pathlib.Path(tmp_path) / 'second')
    before = fake_mods.tree_hashes(root2)
    seen = {'n': 0}

    def report2(text, progress=None, amount=''):
        if text.startswith('Installing'):
            seen['n'] += 1
    with pytest.raises(mods_engine.Cancelled) as err:
        mods_engine.apply(str(root2), pkg2, snap2, backups2, report=report2,
                          cancelled=lambda: seen['n'] >= 2)
    assert str(err.value) == 'Cancelled. The stock files were put back.'
    assert fake_mods.tree_hashes(root2) == before
    assert not list(pathlib.Path(backups2).glob('*')) if pathlib.Path(backups2).exists() else True


def test_damaged_blob_and_protected_paths_and_identity(tmp_path):
    root, p, pkg, snap, backups = build(tmp_path)
    raw = bytearray(pathlib.Path(p).read_bytes())
    n = int.from_bytes(raw[-16:-8], 'little', signed=True)
    start = len(raw) - 16 - n
    raw[8:start] = b'\xff' * (start - 8)
    pathlib.Path(p).write_bytes(raw)
    before = fake_mods.tree_hashes(root)
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert str(err.value).startswith('This mod package is damaged: its file data for ')
    assert str(err.value).endswith('is not valid. The stock files were put back.')
    assert fake_mods.tree_hashes(root) == before
    assert not list(pathlib.Path(backups).glob('*')) if pathlib.Path(backups).exists() else True
    # package changed after read: identity check
    bad_snap = json.loads(json.dumps(snap))
    bad_snap['package']['manifest_sha256'] = '0' * 64
    bad_pkg = json.loads(json.dumps(pkg))
    bad_pkg['package']['manifest_sha256'] = '0' * 64
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), bad_pkg, bad_snap, backups)
    assert str(err.value) == mods_engine.IDENTITY_MESSAGE
    # protected metadata / unsafe paths in hand-built snapshot and state
    for bad_path in ('game\\sce_sys\\param.sfo', 'game\\package.mft', 'game-UPDATE\\sce_sys\\param.sfo'):
        mut_snap = json.loads(json.dumps(snap))
        mut_pkg = json.loads(json.dumps(pkg))
        mut_snap['entries'][0]['path'] = bad_path
        mut_pkg['entries'][0]['path'] = bad_path
        with pytest.raises(mods_engine.ModsError) as err:
            mods_engine.apply(str(root), mut_pkg, mut_snap, backups)
        assert str(err.value) == f'This mod package has an unsafe path: {bad_path}.'
        state = {'schema': 1, 'name': 'x', 'version': '1', 'root': str(root),
                 'package': snap['package'], 'status': 'installed', 'started': 1.0, 'updated': 1.0,
                 'created_dirs': [], 'entries': [{**snap['entries'][0], 'path': bad_path, 'saved': []}]}
        with pytest.raises(mods_engine.ModsError) as err:
            mods_engine.revert(str(root), state, str(backups))
        assert str(err.value) == f'This mod package has an unsafe path: {bad_path}.'


def test_path_safety_reparse_and_stale_temp(tmp_path, monkeypatch):
    root, p, pkg, snap, backups = build(tmp_path)
    target = root / 'game' / 'Data' / 'Gen4b' / 'a.bin'
    # stale temp as a directory is not a plain file -> refused
    temp_dir = pathlib.Path(str(target) + mods_engine.NEW_SUFFIX)
    temp_dir.mkdir()
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert str(err.value).startswith('A game file this mod changes is not a plain file inside the game folder: ')
    assert str(err.value).endswith('. Nothing was changed.')
    temp_dir.rmdir()
    # symlink/reparse on target via monkeypatched islink
    real_islink = os.path.islink
    monkeypatch.setattr(os.path, 'islink', lambda path: True if os.path.normcase(str(path)) == os.path.normcase(str(target)) else real_islink(path))
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert str(err.value).startswith('A game file this mod changes is not a plain file inside the game folder: ')
    monkeypatch.setattr(os.path, 'islink', real_islink)
    # tampered snapshot escaping root via traversal is rejected by the parser rule in the engine
    mut_snap = json.loads(json.dumps(snap))
    mut_pkg = json.loads(json.dumps(pkg))
    mut_snap['entries'][0]['path'] = 'game\\..\\outside.bin'
    mut_pkg['entries'][0]['path'] = 'game\\..\\outside.bin'
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), mut_pkg, mut_snap, backups)
    assert str(err.value) == 'This mod package has an unsafe path: game\\..\\outside.bin.'
    # invalid created_dirs rollback never calls os.rmdir outside root
    state = {'created_dirs': ['..\\..\\escape']}
    calls = []
    real_rmdir = os.rmdir
    monkeypatch.setattr(os, 'rmdir', lambda p, *a, **k: calls.append(p))
    mods_engine._remove_created_dirs(str(root), state)
    assert calls == []
    monkeypatch.setattr(os, 'rmdir', real_rmdir)
